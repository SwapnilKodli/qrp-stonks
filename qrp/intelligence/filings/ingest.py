"""The ingestion pipeline, and the point-in-time read over what it stored.

Fetch → parse → derive dissemination → link amendments → persist, then read back
as-of. Implements :class:`~qrp.core.ports.intelligence.IntelligencePort` for
filings.

The invariant every stage exists to preserve: **``available_ts`` is derived
dissemination time**, never ``filingDate`` and never ``reportDate``. It is set
once, in :mod:`qrp.intelligence.filings.dissemination`, and carried unchanged
through the frame, the store and the read.

Persistence goes through P2.1's bitemporal store on its generic artifact path,
which validates with ``validate_schema`` rather than ``validate_observation`` —
filings routinely describe the future, so the ordering guard that holds for
prices would reject them (`ARCHITECTURE.md` §6.3). Reads go through **P2.2's
leakage guard**, this being its fourth consumer; no second guard is written here.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import polars as pl

from qrp.core.clock import Clock
from qrp.core.event import Timestamp, require_utc
from qrp.core.logging import LoggerPort, LogLevel, LogRecord
from qrp.data.cleaning.annotations import CleaningAnnotation, annotations_to_frame
from qrp.data.historical.arctic_store import ArcticHistoricalStore
from qrp.data.historical.audit import Lineage
from qrp.data.validation.leakage import require_knowable_at_write
from qrp.intelligence.filings.client import EdgarClient
from qrp.intelligence.filings.parsing import (
    Filing,
    ParseResult,
    link_amendments,
    parse_submissions,
)

#: Library holding filing artifacts in the bitemporal store.
FILINGS_LIBRARY: Final = "filings"

#: Library holding parse-quality annotations for filings.
FILING_ANNOTATIONS_LIBRARY: Final = "filing_annotations"

#: Columns a stored filing frame carries. Fixed and ordered, so the canonical
#: rendering never depends on dictionary insertion order.
FILING_COLUMNS: Final = (
    "event_ts",
    "available_ts",
    "tx_ts",
    "cik",
    "accession",
    "form_type",
    "acceptance_ts",
    "dissemination_rule",
    "amends",
    "primary_document",
)


def filings_to_frame(filings: Sequence[Filing]) -> pl.DataFrame:
    """Render filings as a storable frame.

    Args:
        filings: The filings to render. May be empty.

    Returns:
        A frame carrying :data:`FILING_COLUMNS` with UTC temporal columns, having
        passed P2.2's write-time knowability guard.

    Raises:
        InvariantViolationError: If knowability cannot be established.
    """
    if not filings:
        return require_knowable_at_write(_empty_frame())
    frame = pl.DataFrame(
        [
            {
                "event_ts": filing.event_ts,
                "available_ts": filing.available_ts,
                "tx_ts": filing.tx_ts,
                "cik": filing.cik,
                "accession": filing.accession,
                "form_type": filing.form_type,
                "acceptance_ts": filing.acceptance_ts,
                "dissemination_rule": filing.dissemination_rule.value,
                "amends": filing.amends,
                "primary_document": filing.primary_document,
            }
            for filing in filings
        ]
    ).select(FILING_COLUMNS)
    return require_knowable_at_write(frame)


def _empty_frame() -> pl.DataFrame:
    """Return an empty filing frame with the canonical schema.

    Returns:
        An empty frame typed so downstream filters behave identically.
    """
    utc = pl.Datetime(time_unit="us", time_zone="UTC")
    return pl.DataFrame(
        schema={
            "event_ts": utc,
            "available_ts": utc,
            "tx_ts": utc,
            "cik": pl.String,
            "accession": pl.String,
            "form_type": pl.String,
            "acceptance_ts": utc,
            "dissemination_rule": pl.String,
            "amends": pl.String,
            "primary_document": pl.String,
        }
    )


def canonicalise_filings(frame: pl.DataFrame) -> str:
    """Render a filing frame deterministically for comparison.

    Sorted by every column so two reads of the same logical content serialise
    identically regardless of the order the store returned rows in.

    Args:
        frame: The frame to render.

    Returns:
        A stable CSV rendering.
    """
    ordered = list(FILING_COLUMNS)
    return frame.select(ordered).sort(ordered, nulls_last=True).write_csv()


@dataclass(frozen=True, slots=True, kw_only=True)
class FilingsIngestor:
    """Ingests EDGAR submissions and serves point-in-time reads.

    Attributes:
        client: The rate-limited EDGAR client. Its HTTP types never escape it.
        store: P2.1's bitemporal store.
        clock: The only time source. Supplies ``tx_ts``; **no**
            ``datetime.now()`` anywhere in this package.
        logger: Sink for structured ingestion records.
        lineage: Run identity stamped on every log line.
    """

    client: EdgarClient
    store: ArcticHistoricalStore
    clock: Clock
    logger: LoggerPort
    lineage: Lineage

    def ingest(self, cik: str) -> ParseResult:
        """Fetch, parse and persist one filer's submissions.

        Amendments are linked to what they amend and stored **alongside** the
        originals. Nothing is overwritten: a 10-K/A does not mutate the 10-K, and
        an as-of read predating the amendment still returns only the original
        (`ARCHITECTURE.md` §6.3).

        Args:
            cik: Ten-digit zero-padded CIK.

        Returns:
            The filings parsed and any parse-quality annotations raised.
        """
        tx_ts = self.clock.now()
        document = self.client.submissions(cik)
        parsed = parse_submissions(document, tx_ts=tx_ts, cik=cik)
        linked = link_amendments(parsed.filings)

        self.store.write_artifacts(FILINGS_LIBRARY, cik, filings_to_frame(linked))
        if parsed.annotations:
            self.store.write_artifacts(
                FILING_ANNOTATIONS_LIBRARY,
                cik,
                annotations_to_frame(list(parsed.annotations)),
            )
        self._log_run(cik, linked, parsed.annotations, tx_ts)
        return ParseResult(filings=linked, annotations=parsed.annotations)

    def filings_asof(self, cik: str, asof: Timestamp) -> pl.DataFrame:
        """Read the filings knowable at a decision instant.

        Args:
            cik: Ten-digit zero-padded CIK.
            asof: The decision instant. Mandatory and without a default; there is
                no "latest" method on this path and none may be added.

        Returns:
            Only the filings whose derived dissemination instant is at or before
            ``asof``.

        Raises:
            InvariantViolationError: If ``asof`` is naive or not UTC.
        """
        require_utc(asof, "asof")
        return self.store.artifacts_asof(FILINGS_LIBRARY, cik, asof)

    def annotations_asof(self, cik: str, asof: Timestamp) -> pl.DataFrame:
        """Read the parse-quality annotations knowable at a decision instant.

        Args:
            cik: Ten-digit zero-padded CIK.
            asof: The decision instant. Mandatory.

        Returns:
            The knowable annotations, or an empty frame.
        """
        require_utc(asof, "asof")
        return self.store.artifacts_asof(FILING_ANNOTATIONS_LIBRARY, cik, asof)

    def _log_run(
        self,
        cik: str,
        filings: Sequence[Filing],
        annotations: Sequence[CleaningAnnotation],
        tx_ts: Timestamp,
    ) -> None:
        """Emit the structured record for one ingestion run.

        Args:
            cik: The filer ingested.
            filings: What was parsed and stored.
            annotations: Parse-quality problems raised.
            tx_ts: The recording instant.
        """
        by_rule: dict[str, int] = {}
        for filing in filings:
            key = filing.dissemination_rule.value
            by_rule[key] = by_rule.get(key, 0) + 1

        self.logger.emit(
            LogRecord(
                timestamp=tx_ts,
                level=LogLevel.INFO,
                service="qrp.intelligence.filings",
                event="edgar.ingest",
                run_id=self.lineage.run_id,
                config_hash=self.lineage.config_hash,
                correlation_id=self.lineage.correlation_id,
                fields={
                    "cik": cik,
                    "filings": len(filings),
                    "amendments": sum(1 for f in filings if f.is_amendment),
                    "annotations": len(annotations),
                    "dissemination_rules": by_rule,
                    "rate_limit_waits": len(self.client.waits),
                },
            )
        )
