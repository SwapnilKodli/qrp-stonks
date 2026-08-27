"""Turning EDGAR submissions metadata into typed filings.

Two decisions in this module carry the milestone's weight.

**A ``Filing`` is not a ``qrp.core.Event``.** ``Event`` enforces
``available_ts >= event_ts`` at construction, and that ordering **does not hold
for filings**. An 8-K announcing a merger effective next quarter has an
``event_ts`` in the future; a 10-K reporting last year has one in the past. Making
``Filing`` an ``Event`` would make the first case unrepresentable, exactly as
P2.1 found for corporate actions announced ahead of their ex-date. The bitemporal
triple is carried and each timestamp validated as UTC — only the ordering guard
is absent, and deliberately.

**Malformed records become annotations, never silent drops.** A submission with an
unparseable acceptance timestamp is reported through P2.2's
:class:`~qrp.data.cleaning.annotations.CleaningAnnotation` and excluded from the
frame. Dropping it quietly would make a gap in coverage indistinguishable from a
company that simply did not file.

**Amendments are new versions, never overwrites** (`architecture.md` §6.3). A
10-K/A links to the accession it amends and is stored alongside it; the original
remains readable at any ``asof`` predating the amendment.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from typing import Final

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.data.cleaning.annotations import CleaningAnnotation
from qrp.data.validation.result import Severity
from qrp.intelligence.filings.dissemination import (
    EASTERN,
    DisseminationRule,
    derive_dissemination,
)

#: Rule id recorded on every parse-quality annotation.
PARSE_RULE_ID: Final = "edgar_submission_parse"

#: Bumped when parsing logic changes, so a historical annotation stays
#: attributable to the logic that produced it (the P2.2 convention).
RULE_VERSION: Final = 1

#: EDGAR renders ``acceptanceDateTime`` in Eastern Time without an offset, e.g.
#: ``2026-02-13T17:29:59.000Z`` on the JSON API — which is *labelled* Z but is in
#: fact ET. Both spellings are accepted and interpreted as Eastern; see
#: :func:`parse_acceptance`.
_ACCEPTANCE_FORMATS: Final = (
    "%Y-%m-%dT%H:%M:%S.%fZ",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S.%f",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
)


@dataclass(frozen=True, slots=True, kw_only=True)
class Filing:
    """One EDGAR submission, timestamped by knowability.

    Attributes:
        cik: Ten-digit zero-padded Central Index Key of the filer.
        accession: EDGAR accession number, the filing's unique identity.
        form_type: Form string, e.g. ``10-K``, ``8-K``, ``4/A``.
        event_ts: The period or event date the filing describes, at UTC midnight.
            Derived from ``reportDate`` where present, otherwise ``filingDate``.
            **Never used as an availability time.**
        available_ts: Earliest public dissemination instant, derived by
            :mod:`qrp.intelligence.filings.dissemination` from
            ``acceptanceDateTime``. **Never ``filingDate`` or ``reportDate``.**
        tx_ts: When this platform recorded the filing, from the injected Clock.
        acceptance_ts: The raw ``acceptanceDateTime``, retained so the derivation
            can be re-checked without re-fetching.
        dissemination_rule: Which branch of the model produced ``available_ts``.
        amends: Accession this filing amends, or ``None``. Set for ``/A`` forms.
        primary_document: The filing's primary document name, for provenance.

    Raises:
        InvariantViolationError: If any timestamp is naive or not UTC, or the
            accession or CIK is empty.
    """

    cik: str
    accession: str
    form_type: str
    event_ts: Timestamp
    available_ts: Timestamp
    tx_ts: Timestamp
    acceptance_ts: Timestamp
    dissemination_rule: DisseminationRule
    amends: str | None = None
    primary_document: str = ""

    def __post_init__(self) -> None:
        """Validate identity and every timestamp.

        The ``available_ts >= event_ts`` guard that :class:`~qrp.core.event.Event`
        applies is deliberately **absent**: see the module docstring.

        Raises:
            InvariantViolationError: If identity is missing or a timestamp is not
                timezone-aware UTC.
        """
        if not self.cik.strip():
            raise InvariantViolationError("a filing must name its CIK")
        if not self.accession.strip():
            raise InvariantViolationError(
                "a filing must carry its accession number: it is the filing's "
                "identity, and without it an amendment cannot be linked to what "
                "it amends"
            )
        for name in ("event_ts", "available_ts", "tx_ts", "acceptance_ts"):
            require_utc(getattr(self, name), name)

    @property
    def is_amendment(self) -> bool:
        """Whether this filing amends an earlier one."""
        return self.form_type.strip().upper().endswith("/A")


@dataclass(frozen=True, slots=True, kw_only=True)
class ParseResult:
    """Everything one parse pass produced.

    Attributes:
        filings: Successfully parsed filings, in EDGAR's order.
        annotations: Parse-quality problems, one per rejected record.
    """

    filings: tuple[Filing, ...]
    annotations: tuple[CleaningAnnotation, ...]


def parse_acceptance(raw: str) -> Timestamp:
    """Parse an EDGAR ``acceptanceDateTime`` into UTC.

    EDGAR renders acceptance in **Eastern Time**, and the JSON API sometimes
    appends a ``Z`` that does not mean UTC. Trusting that ``Z`` would shift every
    acceptance by four or five hours — enough to move a 17:29 filing across the
    17:30 cutoff and produce a same-day ``available_ts`` for something that was
    actually held overnight. So the offset is **imposed**, not read.

    Args:
        raw: The raw ``acceptanceDateTime`` string.

    Returns:
        The acceptance instant in UTC.

    Raises:
        InvariantViolationError: If the string matches no known format. Raised
            rather than defaulted: a guessed acceptance time is a guessed
            dissemination time, which is a guessed leakage boundary.
    """
    text = raw.strip()
    for pattern in _ACCEPTANCE_FORMATS:
        try:
            naive = datetime.strptime(text, pattern)
        except ValueError:
            continue
        return naive.replace(tzinfo=EASTERN).astimezone(UTC)
    raise InvariantViolationError(
        f"unparseable acceptanceDateTime {raw!r}; tried {list(_ACCEPTANCE_FORMATS)}"
    )


def parse_event_date(report_date: str, filing_date: str) -> Timestamp:
    """Derive the ``event_ts`` a filing describes.

    ``reportDate`` is the period or event date and is preferred. Where EDGAR
    omits it — many 8-Ks carry none — ``filingDate`` stands in as the closest
    available statement of when the described thing happened.

    Neither is ever used as an availability time. That is the whole point of the
    separation.

    Args:
        report_date: EDGAR ``reportDate``, possibly empty.
        filing_date: EDGAR ``filingDate``.

    Returns:
        UTC midnight on the derived date.

    Raises:
        InvariantViolationError: If neither field is a parseable date.
    """
    for candidate in (report_date.strip(), filing_date.strip()):
        if not candidate:
            continue
        try:
            parsed = date.fromisoformat(candidate)
        except ValueError:
            continue
        return datetime(parsed.year, parsed.month, parsed.day, tzinfo=UTC)
    raise InvariantViolationError(
        f"neither reportDate {report_date!r} nor filingDate {filing_date!r} is a "
        f"parseable date, so the filing describes no locatable instant"
    )


def parse_submissions(
    document: Mapping[str, object], *, tx_ts: Timestamp, cik: str
) -> ParseResult:
    """Parse an EDGAR submissions document into filings.

    EDGAR's ``filings.recent`` block is **column-oriented**: parallel arrays that
    must be zipped by index. A short or ragged array is a malformed document, and
    zipping it loosely would silently pair a form type with another filing's
    acceptance time — which is a fabricated timestamp wearing correct types.

    Args:
        document: The decoded submissions document.
        tx_ts: When this platform is recording, from the injected Clock.
        cik: Zero-padded CIK of the filer.

    Returns:
        The parsed filings and any parse-quality annotations.
    """
    recent = _recent_block(document)
    if recent is None:
        return ParseResult(
            filings=(),
            annotations=(
                _annotation(
                    cik=cik,
                    accession="",
                    detail="submissions document has no filings.recent block",
                    tx_ts=tx_ts,
                ),
            ),
        )

    filings: list[Filing] = []
    annotations: list[CleaningAnnotation] = []
    for index in range(_row_count(recent)):
        row = {name: _at(values, index) for name, values in recent.items()}
        try:
            filings.append(_build(row, tx_ts=tx_ts, cik=cik))
        except InvariantViolationError as exc:
            annotations.append(
                _annotation(
                    cik=cik,
                    accession=str(row.get("accessionNumber", "")),
                    detail=str(exc),
                    tx_ts=tx_ts,
                )
            )
    return ParseResult(filings=tuple(filings), annotations=tuple(annotations))


def link_amendments(filings: Sequence[Filing]) -> tuple[Filing, ...]:
    """Link each amendment to the most recent earlier filing it amends.

    **Nothing is overwritten.** The original filing is returned unchanged
    alongside its amendment; linking records the relationship so a later reader
    can follow the chain, and an as-of read predating the amendment still returns
    only the original (`architecture.md` §6.3).

    The parent is the latest filing of the same base form with an earlier
    ``available_ts``. EDGAR does not state the link in the submissions metadata,
    so it is inferred — and where it cannot be inferred, ``amends`` stays
    ``None`` rather than pointing at a guess.

    Args:
        filings: Filings for one CIK.

    Returns:
        The same filings, with ``amends`` populated where a parent was found.

    """
    ordered = sorted(filings, key=lambda f: (f.available_ts, f.accession))
    linked: list[Filing] = []
    for filing in ordered:
        if not filing.is_amendment:
            linked.append(filing)
            continue
        base = filing.form_type.strip().upper().removesuffix("/A")
        parents = [
            candidate
            for candidate in ordered
            if candidate.form_type.strip().upper() == base
            and candidate.available_ts < filing.available_ts
        ]
        parent = parents[-1].accession if parents else None
        linked.append(replace(filing, amends=parent))
    return tuple(linked)


def _build(row: Mapping[str, str], *, tx_ts: Timestamp, cik: str) -> Filing:
    """Build one filing from a zipped submissions row.

    Args:
        row: One row of the column-oriented block.
        tx_ts: Recording instant.
        cik: Zero-padded CIK.

    Returns:
        The parsed filing.

    Raises:
        InvariantViolationError: If a required field is missing or unparseable.
    """
    form_type = row.get("form", "").strip()
    if not form_type:
        raise InvariantViolationError("submission row has no form type")
    acceptance = parse_acceptance(row.get("acceptanceDateTime", ""))
    dissemination = derive_dissemination(acceptance, form_type)
    return Filing(
        cik=cik,
        accession=row.get("accessionNumber", "").strip(),
        form_type=form_type,
        event_ts=parse_event_date(row.get("reportDate", ""), row.get("filingDate", "")),
        available_ts=dissemination.available_ts,
        tx_ts=tx_ts,
        acceptance_ts=acceptance,
        dissemination_rule=dissemination.rule,
        primary_document=row.get("primaryDocument", "").strip(),
    )


def _recent_block(document: Mapping[str, object]) -> dict[str, list[str]] | None:
    """Extract the column-oriented ``filings.recent`` block.

    Args:
        document: The decoded submissions document.

    Returns:
        The block as string columns, or ``None`` if absent or malformed.
    """
    filings = document.get("filings")
    if not isinstance(filings, dict):
        return None
    recent = filings.get("recent")
    if not isinstance(recent, dict):
        return None
    return {
        name: [_text(value) for value in values]
        for name, values in recent.items()
        if isinstance(values, list)
    }


def _row_count(recent: Mapping[str, list[str]]) -> int:
    """Return how many complete rows the block holds.

    The **shortest** column bounds the count. A ragged block means EDGAR sent
    something malformed, and zipping to the longest column would pair one
    filing's form with another's acceptance time.

    Args:
        recent: The column-oriented block.

    Returns:
        The number of rows that are complete across every column.
    """
    return min((len(values) for values in recent.values()), default=0)


def _at(values: list[str], index: int) -> str:
    """Return a column value, or empty when the column is short.

    Args:
        values: The column.
        index: Row index.

    Returns:
        The value, or an empty string.
    """
    return values[index] if index < len(values) else ""


def _text(value: object) -> str:
    """Render a JSON scalar as text.

    Args:
        value: The raw JSON value.

    Returns:
        Its string form; ``None`` becomes empty.
    """
    return "" if value is None else str(value)


def _annotation(
    *, cik: str, accession: str, detail: str, tx_ts: Timestamp
) -> CleaningAnnotation:
    """Build a parse-quality annotation using P2.2's model.

    Severity is ``REVIEW``: a record this parser could not read is evidence for a
    human, not grounds to reject a whole company's history.

    Args:
        cik: The filer.
        accession: The offending accession, where known.
        detail: What went wrong.
        tx_ts: Recording instant, which is also when the problem became knowable.

    Returns:
        The annotation.
    """
    return CleaningAnnotation(
        rule_id=PARSE_RULE_ID,
        rule_version=RULE_VERSION,
        parameters=f'{{"accession":"{accession}"}}',
        symbol=cik,
        target_event_ts=tx_ts,
        severity=Severity.REVIEW,
        detail=f"submission {accession or '<unknown>'} not parsed: {detail}",
        event_ts=tx_ts,
        available_ts=tx_ts,
        tx_ts=tx_ts,
    )
