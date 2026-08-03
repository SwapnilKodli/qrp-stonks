"""Macro vintages: the value as published, not the value as revised.

**This is look-ahead in its purest form, and it is easy to commit by accident.**
FRED serves *revised* series; ALFRED serves *vintages* — the numbers as they stood
at a past date. US GDP for Q1 as known in April differs from Q1 as known a year
later, sometimes by more than the quarter's entire growth rate. A backtest reading
the revised number is reading a value that did not exist on the day it trades on
it, and every macro-conditioned result built on it is invalid.

`skill.md` §8 names this as the canonical point-in-time trap. `ARCHITECTURE.md`
§19 requires ALFRED vintages for exactly this reason.

The model
---------

Two timestamps, and neither is the other:

``event_ts``
    The period the observation covers — 2026-Q1, or a specific month.
``available_ts``
    The **vintage date**: when that value was first published. This is the
    knowability leg.

A revision is a **new version, never an overwrite** (`ARCHITECTURE.md` §6.3), the
same discipline M3.1 applies to a 10-K/A. Q1 GDP published in April and revised in
May produces *two* observations sharing an ``event_ts`` and differing in
``available_ts``. An as-of read in April returns the April value; the same read
run today still returns the April value. That is what makes a macro-conditioned
backtest reproducible.

Series without vintage support
------------------------------

Some series have no vintage history. Such a series is **not ingestible in this
milestone** — it is reported and skipped. Substituting the revised series would
be silently answering a different question, and the failure would be invisible in
every downstream number.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Final

import polars as pl

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.data.cleaning.annotations import CleaningAnnotation
from qrp.data.validation.result import Severity

#: Rule id recorded on every vintage-quality annotation.
VINTAGE_RULE_ID: Final = "macro_vintage"

#: Bumped when the vintage logic changes.
RULE_VERSION: Final = 1

#: ALFRED's marker for a missing observation. Not zero, and not to be coerced to
#: one: a missing GDP print and a GDP of zero are very different facts.
MISSING_VALUE: Final = "."

#: Columns a stored vintage frame carries.
VINTAGE_COLUMNS: Final = (
    "event_ts",
    "available_ts",
    "tx_ts",
    "series_id",
    "value",
    "vintage_date",
    "period",
)


@dataclass(frozen=True, slots=True, kw_only=True)
class Vintage:
    """One observation as published at one vintage date.

    Attributes:
        series_id: ALFRED series identifier, e.g. ``GDPC1``.
        event_ts: Start of the period the observation covers, at UTC midnight.
        available_ts: The vintage date — when this value was first published.
            **The knowability leg.**
        tx_ts: When this platform recorded it.
        value: The published value, exact. ``None`` for a missing observation,
            which is a fact rather than a zero.
        period: The period label as the source renders it, retained for audit.

    Raises:
        InvariantViolationError: If identity is missing or a timestamp is naive.
    """

    series_id: str
    event_ts: Timestamp
    available_ts: Timestamp
    tx_ts: Timestamp
    value: Decimal | None
    period: str = ""

    def __post_init__(self) -> None:
        """Validate identity and every timestamp.

        ``available_ts >= event_ts`` is **not** enforced. A nowcast or a
        provisional estimate can be published before the period it covers has
        ended, so the ordering guard would reject legitimate data — the same
        reasoning as corporate actions announced ahead of their ex-date at P2.1.

        Raises:
            InvariantViolationError: If the series id is empty or a timestamp is
                not timezone-aware UTC.
        """
        if not self.series_id.strip():
            raise InvariantViolationError(
                "a vintage must name its series; without it the observation "
                "cannot be joined to anything"
            )
        for name in ("event_ts", "available_ts", "tx_ts"):
            require_utc(getattr(self, name), name)


@dataclass(frozen=True, slots=True, kw_only=True)
class VintageParseResult:
    """Everything one vintage parse produced.

    Attributes:
        vintages: Successfully parsed observations.
        annotations: Vintage-quality problems, including a series with no
            vintage support.
    """

    vintages: tuple[Vintage, ...]
    annotations: tuple[CleaningAnnotation, ...]


def parse_period(raw: str) -> Timestamp:
    """Parse an observation period into its starting instant.

    Args:
        raw: An ISO date, e.g. ``2026-01-01`` for 2026-Q1 or January 2026.

    Returns:
        UTC midnight on the period's first day.

    Raises:
        InvariantViolationError: If the value is not a parseable date.
    """
    try:
        parsed = date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise InvariantViolationError(
            f"unparseable observation period {raw!r}"
        ) from exc
    return datetime(parsed.year, parsed.month, parsed.day, tzinfo=UTC)


def parse_vintage_date(raw: str) -> Timestamp:
    """Parse a vintage date into its release instant.

    ALFRED reports a vintage as a date, not an instant. It is anchored at UTC
    midnight on that date, which is **conservative in the right direction**:
    treating a value as knowable from the start of its release day can only make
    a backtest more optimistic than reality by hours, whereas anchoring at the
    end of the day would hide a value that was genuinely published that morning.

    The residual imprecision is real and is documented rather than hidden. A
    strategy trading intraday on a macro release needs the release *time*, which
    ALFRED does not provide, and should not rely on this field for that purpose.

    Args:
        raw: An ISO date.

    Returns:
        UTC midnight on the vintage date.

    Raises:
        InvariantViolationError: If the value is not a parseable date.
    """
    try:
        parsed = date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise InvariantViolationError(f"unparseable vintage date {raw!r}") from exc
    return datetime(parsed.year, parsed.month, parsed.day, tzinfo=UTC)


def parse_value(raw: str) -> Decimal | None:
    """Parse an observation value exactly.

    Args:
        raw: The raw value, or :data:`MISSING_VALUE`.

    Returns:
        The value as a ``Decimal``, or ``None`` when missing. Never a float: a
        macro series compared against a threshold must not drift by a binary
        rounding error, and never zero for a missing print.

    Raises:
        InvariantViolationError: If the value is neither a number nor the
            missing marker.
    """
    text = raw.strip()
    if not text or text == MISSING_VALUE:
        return None
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise InvariantViolationError(
            f"unparseable observation value {raw!r}; a guessed macro value is "
            f"indistinguishable downstream from a published one"
        ) from exc


def vintages_to_frame(vintages: list[Vintage]) -> pl.DataFrame:
    """Render vintages as a storable frame.

    Args:
        vintages: The observations to render. May be empty.

    Returns:
        A frame carrying :data:`VINTAGE_COLUMNS`. Values are rendered as strings
        so exact decimals survive the storage round trip — a float column would
        reintroduce the drift ``Decimal`` was chosen to avoid.
    """
    if not vintages:
        return _empty_frame()
    return pl.DataFrame(
        [
            {
                "event_ts": vintage.event_ts,
                "available_ts": vintage.available_ts,
                "tx_ts": vintage.tx_ts,
                "series_id": vintage.series_id,
                "value": None if vintage.value is None else str(vintage.value),
                "vintage_date": vintage.available_ts.date().isoformat(),
                "period": vintage.period,
            }
            for vintage in vintages
        ]
    ).select(VINTAGE_COLUMNS)


def _empty_frame() -> pl.DataFrame:
    """Return an empty vintage frame with the canonical schema.

    Returns:
        An empty frame typed so downstream filters behave identically.
    """
    utc = pl.Datetime(time_unit="us", time_zone="UTC")
    return pl.DataFrame(
        schema={
            "event_ts": utc,
            "available_ts": utc,
            "tx_ts": utc,
            "series_id": pl.String,
            "value": pl.String,
            "vintage_date": pl.String,
            "period": pl.String,
        }
    )


def latest_vintage_per_period(frame: pl.DataFrame) -> pl.DataFrame:
    """Collapse a knowable vintage set to one observation per period.

    Applied **after** the leakage guard has narrowed the frame to what was
    knowable at ``asof``. Within that narrowed set, the latest vintage for a
    period is the value that was current then — which is exactly the value a
    decision at ``asof`` would have used.

    This is not a merge and destroys nothing: the store still holds every
    vintage, and a read at an earlier ``asof`` still returns the earlier one.
    It is a projection of an already-filtered set.

    Args:
        frame: A vintage frame, already narrowed by knowability.

    Returns:
        One row per period, carrying the latest knowable vintage.
    """
    if frame.is_empty():
        return frame
    return (
        frame.sort(["series_id", "event_ts", "available_ts"])
        .group_by(["series_id", "event_ts"], maintain_order=True)
        .last()
        .select(frame.columns)
        .sort(["series_id", "event_ts"])
    )


def annotate_unsupported(
    series_id: str, *, reason: str, tx_ts: Timestamp
) -> CleaningAnnotation:
    """Report a series that cannot be ingested vintage-correctly.

    Reported and **skipped**, never substituted with the revised series. A
    revised value standing in for a vintage is the exact failure this module
    exists to prevent, and it would be invisible in every downstream number.

    Args:
        series_id: The series that cannot be ingested.
        reason: Why it cannot.
        tx_ts: Recording instant.

    Returns:
        The annotation.
    """
    return CleaningAnnotation(
        rule_id=VINTAGE_RULE_ID,
        rule_version=RULE_VERSION,
        parameters=f'{{"series_id":"{series_id}"}}',
        symbol=series_id,
        target_event_ts=tx_ts,
        severity=Severity.REVIEW,
        detail=(
            f"series {series_id} not ingested: {reason}. The revised series was "
            f"NOT substituted — a revised value where a vintage is required is "
            f"look-ahead, and it would be invisible downstream (skill.md 8)"
        ),
        event_ts=tx_ts,
        available_ts=tx_ts,
        tx_ts=tx_ts,
    )
