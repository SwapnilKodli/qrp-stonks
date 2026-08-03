"""The vintage resolver's units, including every path that refuses input.

Parsing macro data is where a guess does the most damage: a fabricated value or a
fabricated vintage date is indistinguishable downstream from a published one, and
it flows into every macro-conditioned result. So each parser raises rather than
defaulting, and each refusal is asserted here.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.intelligence.macro import (
    VINTAGE_COLUMNS,
    Vintage,
    latest_vintage_per_period,
    parse_period,
    parse_value,
    parse_vintage_date,
    vintages_to_frame,
)
from tests.intelligence.macro.conftest import TX_TS

Q1 = datetime(2026, 1, 1, tzinfo=UTC)


def vintage(value: str | None, released: datetime, period: datetime = Q1) -> Vintage:
    """Build one vintage.

    Args:
        value: The published value, or ``None`` for a missing observation.
        released: The vintage date.
        period: The period covered.

    Returns:
        The vintage.
    """
    return Vintage(
        series_id="GDPC1",
        event_ts=period,
        available_ts=released,
        tx_ts=TX_TS,
        value=None if value is None else Decimal(value),
        period=period.date().isoformat(),
    )


# --- identity ---------------------------------------------------------------


def test_a_vintage_must_name_its_series() -> None:
    """An unattributed observation cannot be joined to anything."""
    with pytest.raises(InvariantViolationError, match="must name its series"):
        Vintage(
            series_id="  ",
            event_ts=Q1,
            available_ts=Q1,
            tx_ts=TX_TS,
            value=Decimal(1),
        )


def test_a_naive_timestamp_is_refused() -> None:
    """A naive instant has no defined position against a decision instant."""
    with pytest.raises(InvariantViolationError):
        Vintage(
            series_id="GDPC1",
            event_ts=datetime(2026, 1, 1),
            available_ts=Q1,
            tx_ts=TX_TS,
            value=Decimal(1),
        )


def test_a_nowcast_published_before_its_period_is_representable() -> None:
    """``available_ts >= event_ts`` is deliberately not enforced.

    A provisional estimate can be published before the period it covers has
    ended. Enforcing the ordering would reject legitimate data — the corporate
    action precedent from P2.1.
    """
    nowcast = Vintage(
        series_id="GDPC1",
        event_ts=datetime(2026, 7, 1, tzinfo=UTC),
        available_ts=datetime(2026, 6, 15, tzinfo=UTC),
        tx_ts=TX_TS,
        value=Decimal("22800.0"),
    )

    assert nowcast.available_ts < nowcast.event_ts


# --- parsing ----------------------------------------------------------------


def test_a_period_parses_to_utc_midnight() -> None:
    """The period's first instant, on the platform's single clock."""
    assert parse_period("2026-01-01") == Q1


def test_an_unparseable_period_is_refused() -> None:
    """A guessed period attaches the value to the wrong quarter."""
    with pytest.raises(InvariantViolationError, match="unparseable observation period"):
        parse_period("Q1 2026")


def test_a_vintage_date_parses_to_utc_midnight() -> None:
    """ALFRED reports a date; it is anchored at the start of that day."""
    assert parse_vintage_date("2026-04-29") == datetime(2026, 4, 29, tzinfo=UTC)


def test_an_unparseable_vintage_date_is_refused() -> None:
    """A guessed vintage date is a guessed knowability boundary."""
    with pytest.raises(InvariantViolationError, match="unparseable vintage date"):
        parse_vintage_date("late April")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("22610.500", Decimal("22610.500")),
        ("-1.25", Decimal("-1.25")),
        ("0", Decimal(0)),
    ],
)
def test_a_value_parses_exactly(raw: str, expected: Decimal) -> None:
    """Never a float: a threshold comparison must not flip on binary drift.

    Args:
        raw: The raw value.
        expected: The exact decimal.
    """
    assert parse_value(raw) == expected


@pytest.mark.parametrize("raw", [".", "", "   "])
def test_a_missing_value_is_none_not_zero(raw: str) -> None:
    """A missing print and a print of zero are very different facts.

    Args:
        raw: ALFRED's missing marker, or blank.
    """
    assert parse_value(raw) is None


def test_an_unparseable_value_is_refused() -> None:
    """A guessed macro value looks exactly like a published one."""
    with pytest.raises(InvariantViolationError, match="unparseable observation value"):
        parse_value("about 22600")


# --- frames -----------------------------------------------------------------


def test_an_empty_vintage_set_renders_with_the_canonical_schema() -> None:
    """The degenerate case needs no special path downstream."""
    frame = vintages_to_frame([])

    assert tuple(frame.columns) == VINTAGE_COLUMNS
    assert frame.height == 0


def test_values_are_rendered_as_strings() -> None:
    """A float column would reintroduce the drift ``Decimal`` avoids."""
    frame = vintages_to_frame([vintage("22610.500", datetime(2026, 4, 29, tzinfo=UTC))])

    assert frame.schema["value"] == pl.String
    assert frame["value"].item() == "22610.500"


def test_a_missing_value_renders_as_null() -> None:
    """Not the string "None", and not zero."""
    frame = vintages_to_frame([vintage(None, datetime(2026, 7, 30, tzinfo=UTC))])

    assert frame["value"].item() is None


# --- the as-of projection ---------------------------------------------------


def test_the_latest_knowable_vintage_wins_within_a_period() -> None:
    """Within an already-filtered set, the newest publication is what was current.

    This is a projection of a knowable set, not a merge: the store still holds
    every vintage, and an earlier read still returns the earlier one.
    """
    frame = vintages_to_frame(
        [
            vintage("22610.500", datetime(2026, 4, 29, tzinfo=UTC)),
            vintage("22588.300", datetime(2026, 5, 28, tzinfo=UTC)),
        ]
    )

    latest = latest_vintage_per_period(frame)

    assert latest.height == 1
    assert latest["value"].item() == "22588.300"


def test_an_empty_frame_projects_to_an_empty_frame() -> None:
    """Nothing knowable is a legitimate answer, not an error."""
    empty = vintages_to_frame([])

    assert latest_vintage_per_period(empty).height == 0


def test_distinct_periods_are_kept_separate() -> None:
    """The projection collapses revisions, never periods."""
    frame = vintages_to_frame(
        [
            vintage("22610.500", datetime(2026, 4, 29, tzinfo=UTC), Q1),
            vintage(
                "22701.900",
                datetime(2026, 7, 30, tzinfo=UTC),
                datetime(2026, 4, 1, tzinfo=UTC),
            ),
        ]
    )

    assert latest_vintage_per_period(frame).height == 2


def test_two_vintages_released_the_same_day_are_both_representable() -> None:
    """A same-day correction is a real case and must not crash the projection.

    Which of the two wins is decided by the store's ordering, and the audit view
    still shows both — this asserts only that the projection is total.
    """
    frame = vintages_to_frame(
        [
            vintage("22610.500", datetime(2026, 4, 29, tzinfo=UTC)),
            vintage("22611.000", datetime(2026, 4, 29, tzinfo=UTC)),
        ]
    )

    assert latest_vintage_per_period(frame).height == 1
