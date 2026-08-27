"""Macro ingestion, and the vintage-correct point-in-time read over it.

The read is the point. :meth:`MacroIngestor.series_asof` narrows to what was
knowable at ``asof`` using **P2.2's leakage guard**, then takes the latest vintage
per period within that narrowed set. The result is the value a decision at
``asof`` would actually have used — not the value we know today.

A revision is stored **beside** its original, never over it (`architecture.md`
§6.3). Q1 GDP published in April and revised in May is two rows sharing an
``event_ts``. An April read returns the April number, today and forever.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

import polars as pl

from qrp.core.clock import Clock
from qrp.core.event import Timestamp, require_utc
from qrp.core.logging import LoggerPort, LogLevel, LogRecord
from qrp.data.cleaning.annotations import CleaningAnnotation, annotations_to_frame
from qrp.data.historical.arctic_store import ArcticHistoricalStore
from qrp.data.historical.audit import Lineage
from qrp.intelligence.macro.client import MacroClient
from qrp.intelligence.macro.vintages import (
    VINTAGE_COLUMNS,
    Vintage,
    VintageParseResult,
    latest_vintage_per_period,
    vintages_to_frame,
)

#: Library holding macro vintages in the bitemporal store.
MACRO_LIBRARY: Final = "macro"

#: Library holding macro annotations, including unsupported-series reports.
MACRO_ANNOTATIONS_LIBRARY: Final = "macro_annotations"


def canonicalise_vintages(frame: pl.DataFrame) -> str:
    """Render a vintage frame deterministically for comparison.

    Args:
        frame: The frame to render.

    Returns:
        A stable CSV rendering, sorted by every column.
    """
    ordered = list(VINTAGE_COLUMNS)
    return frame.select(ordered).sort(ordered, nulls_last=True).write_csv()


@dataclass(frozen=True, slots=True, kw_only=True)
class MacroIngestor:
    """Ingests ALFRED vintages and serves vintage-correct reads.

    Attributes:
        client: The rate-limited ALFRED client. Its HTTP types never escape it.
        store: P2.1's bitemporal store.
        clock: The only time source.
        logger: Sink for structured ingestion records.
        lineage: Run identity stamped on every log line.
    """

    client: MacroClient
    store: ArcticHistoricalStore
    clock: Clock
    logger: LoggerPort
    lineage: Lineage

    def ingest(self, series_id: str) -> VintageParseResult:
        """Fetch and persist one series' vintage history.

        A series without vintage support is **reported and skipped**. The revised
        series is never substituted: that would answer a different question
        silently, and every downstream number would inherit the error.

        Args:
            series_id: ALFRED series identifier.

        Returns:
            The vintages parsed and any annotations raised.
        """
        tx_ts = self.clock.now()
        parsed = self.client.fetch_series(series_id, tx_ts=tx_ts)

        if parsed.vintages:
            self.store.write_artifacts(
                MACRO_LIBRARY, series_id, vintages_to_frame(list(parsed.vintages))
            )
        if parsed.annotations:
            self.store.write_artifacts(
                MACRO_ANNOTATIONS_LIBRARY,
                series_id,
                annotations_to_frame(list(parsed.annotations)),
            )
        self._log_run(series_id, parsed.vintages, parsed.annotations, tx_ts)
        return parsed

    def series_asof(self, series_id: str, asof: Timestamp) -> pl.DataFrame:
        """Read a series as it was published at a decision instant.

        **The milestone's central read.** Two steps, in this order:

        1. P2.2's leakage guard narrows to vintages released at or before
           ``asof``.
        2. Within that set, the latest vintage per period is taken — the value
           that was current then.

        A revision released after ``asof`` is invisible, so an April read returns
        the April number even when a May revision exists in the store.

        Args:
            series_id: ALFRED series identifier.
            asof: The decision instant. Mandatory and without a default; there is
                no "latest" method on this path and none may be added.

        Returns:
            One row per period, carrying the value as published at ``asof``.

        Raises:
            InvariantViolationError: If ``asof`` is naive or not UTC.
        """
        require_utc(asof, "asof")
        knowable = self.store.artifacts_asof(MACRO_LIBRARY, series_id, asof)
        return latest_vintage_per_period(knowable)

    def all_vintages_asof(self, series_id: str, asof: Timestamp) -> pl.DataFrame:
        """Read every vintage knowable at a decision instant, uncollapsed.

        The audit view. :meth:`series_asof` answers "what would we have used";
        this answers "what had been published", including superseded vintages —
        which is what a reviewer needs to see a revision history.

        Args:
            series_id: ALFRED series identifier.
            asof: The decision instant. Mandatory.

        Returns:
            Every knowable vintage, including superseded ones.

        Raises:
            InvariantViolationError: If ``asof`` is naive or not UTC.
        """
        require_utc(asof, "asof")
        return self.store.artifacts_asof(MACRO_LIBRARY, series_id, asof)

    def annotations_asof(self, series_id: str, asof: Timestamp) -> pl.DataFrame:
        """Read the macro annotations knowable at a decision instant.

        Args:
            series_id: ALFRED series identifier.
            asof: The decision instant. Mandatory.

        Returns:
            The knowable annotations, or an empty frame.
        """
        require_utc(asof, "asof")
        return self.store.artifacts_asof(MACRO_ANNOTATIONS_LIBRARY, series_id, asof)

    def _log_run(
        self,
        series_id: str,
        vintages: Sequence[Vintage],
        annotations: Sequence[CleaningAnnotation],
        tx_ts: Timestamp,
    ) -> None:
        """Emit the structured record for one ingestion run.

        ``revised_series_substituted`` is emitted as ``False`` deliberately: an
        operator should be able to confirm from the record itself that no revised
        value stood in for a vintage.

        Args:
            series_id: The series ingested.
            vintages: What was parsed and stored.
            annotations: Every annotation raised.
            tx_ts: The recording instant.
        """
        periods = {vintage.event_ts for vintage in vintages}
        self.logger.emit(
            LogRecord(
                timestamp=tx_ts,
                level=LogLevel.INFO,
                service="qrp.intelligence.macro",
                event="macro.ingest",
                run_id=self.lineage.run_id,
                config_hash=self.lineage.config_hash,
                correlation_id=self.lineage.correlation_id,
                fields={
                    "series_id": series_id,
                    "vintages": len(vintages),
                    "periods": len(periods),
                    "revisions": len(vintages) - len(periods),
                    "annotations": len(annotations),
                    "revised_series_substituted": False,
                },
            )
        )


def value_at(frame: pl.DataFrame, period: Timestamp) -> Decimal | None:
    """Read one period's value out of an as-of result.

    A convenience for tests and callers that want a scalar rather than a frame.
    Values are stored as strings so exact decimals survive the round trip, and
    this is where they become ``Decimal`` again.

    Args:
        frame: The result of :meth:`MacroIngestor.series_asof`.
        period: The period to read.

    Returns:
        The published value, or ``None`` when the period is absent or the
        observation was missing.
    """
    matching = frame.filter(pl.col("event_ts") == period)
    if matching.height != 1:
        return None
    raw = matching["value"].item()
    return None if raw is None else Decimal(str(raw))
