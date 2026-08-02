"""The leakage gate: no read may return what the platform could not have known.

This is the milestone's reason for existing. `skill.md` §8 calls the
point-in-time trap — *timestamp when YOU could have received it* — the leading
cause of backtests that look brilliant and lose money, and §11 lists look-ahead
first among the biases. Everything downstream (P4 features, P8 backtesting, P12
the learning loop) reads history through this port, so a leak here voids every
validation result built on it.

The cases below are chosen to separate the two temporal axes, because a store can
be wrong on either one independently:

- a row **written early** about a fact **knowable late** (the backfill /
  restatement shape) — caught only by the ``available_ts`` predicate;
- a row **written late** about a fact **knowable early** — visible under current
  beliefs, and correctly excluded when travelling transaction time.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import polars as pl
import pytest
from hypothesis import given
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError, LeakageError
from qrp.core.instrument import Instrument
from qrp.data.historical import (
    AVAILABLE_TS,
    EVENT_TS,
    TX_TS,
    ArcticHistoricalStore,
    filter_knowable,
)
from tests.data.historical.conftest import EPOCH, bar, day, frame


def test_row_knowable_after_asof_is_excluded(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """A late-knowable row is not returned by an earlier as-of read.

    The canonical leak. Both rows are physically present in the version being
    read; only the knowability predicate separates them.
    """
    store.write_prices(
        instrument,
        frame(
            [
                bar(event_day=1, available_day=1, close=10.0),
                bar(event_day=2, available_day=9, close=20.0),
            ]
        ),
    )

    assert store.read(instrument, day(5), adjusted=False)["close"].to_list() == [10.0]


def test_the_same_row_appears_once_it_is_knowable(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """The excluded row is withheld, not lost: it appears at a later ``asof``."""
    store.write_prices(
        instrument,
        frame(
            [
                bar(event_day=1, available_day=1, close=10.0),
                bar(event_day=2, available_day=9, close=20.0),
            ]
        ),
    )

    assert store.read(instrument, day(10), adjusted=False)["close"].to_list() == [
        10.0,
        20.0,
    ]


def test_knowability_boundary_is_inclusive(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """A fact knowable at exactly ``asof`` is usable.

    ``asof`` *is* the decision instant (``asof ≡ decision_ts``), so information
    available at that instant is available to the decision.
    """
    store.write_prices(
        instrument, frame([bar(event_day=1, available_day=5, close=1.0)])
    )

    assert store.read(instrument, day(5), adjusted=False).height == 1
    assert store.read(instrument, day(4), adjusted=False).height == 0


def test_a_late_written_row_is_hidden_when_travelling_transaction_time(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """The transaction-time leg hides beliefs the store did not yet hold.

    The second write is a *correction*: a new version, never an overwrite. Reading
    with ``tx_asof`` pinned to before that write answers "what did we believe
    then", and must not show it.
    """
    store.write_prices(
        instrument, frame([bar(event_day=1, available_day=1, close=10.0)])
    )
    before_correction = datetime.now(UTC)
    store.write_prices(
        instrument,
        frame(
            [
                bar(event_day=1, available_day=1, close=10.0),
                bar(event_day=2, available_day=2, close=99.0),
            ]
        ),
    )

    current = store.read(instrument, day(10), adjusted=False)
    historical = store.read(
        instrument, day(10), adjusted=False, tx_asof=before_correction
    )

    assert current["close"].to_list() == [10.0, 99.0]
    assert historical["close"].to_list() == [10.0]


def test_both_legs_apply_together(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """Transaction time and knowability compose; neither substitutes for the other.

    The correcting version contains a row that is knowable late. Reading under
    current beliefs still excludes it, proving the knowability predicate is
    applied *after* the version has been selected rather than instead of it.
    """
    store.write_prices(
        instrument, frame([bar(event_day=1, available_day=1, close=10.0)])
    )
    store.write_prices(
        instrument,
        frame(
            [
                bar(event_day=1, available_day=1, close=10.0),
                bar(event_day=2, available_day=30, close=99.0),
            ]
        ),
    )

    assert store.read(instrument, day(10), adjusted=False)["close"].to_list() == [10.0]


def test_asof_before_any_data_returns_empty(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """Reading before anything was knowable returns nothing, and is not an error.

    "The platform knew nothing then" is a correct point-in-time answer.
    """
    store.write_prices(
        instrument, frame([bar(event_day=5, available_day=5, close=1.0)])
    )

    assert store.read(instrument, day(1), adjusted=False).height == 0


def test_unknown_symbol_returns_empty(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """An absent symbol is nothing-known, not a crash."""
    assert store.read(instrument, day(5), adjusted=False).height == 0


# --- write-side guard -------------------------------------------------------


def test_available_before_event_is_rejected_at_write(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """A row claiming knowability before it happened cannot be stored."""
    with pytest.raises(LeakageError, match="available_ts before event_ts"):
        store.write_prices(
            instrument, frame([bar(event_day=9, available_day=1, close=1.0)])
        )


def test_missing_bitemporal_columns_are_rejected(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """A frame without the triple cannot be point-in-time correct."""
    with pytest.raises(InvariantViolationError, match="missing bitemporal columns"):
        store.write_prices(instrument, pl.DataFrame({"close": [1.0]}))


def test_naive_timestamps_are_rejected(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """A naive timestamp has no defined instant, so the guard would be undefined."""
    naive = pl.DataFrame(
        {
            EVENT_TS: [datetime(2026, 1, 1)],
            AVAILABLE_TS: [datetime(2026, 1, 1)],
            TX_TS: [datetime(2026, 1, 1)],
            "close": [1.0],
        }
    )
    with pytest.raises(InvariantViolationError, match="timezone-aware UTC"):
        store.write_prices(instrument, naive)


def test_naive_asof_is_rejected(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """The decision instant itself must be timezone-aware."""
    with pytest.raises(InvariantViolationError, match="timezone-aware"):
        store.read(instrument, datetime(2026, 1, 5), adjusted=False)


# --- the property -----------------------------------------------------------


@given(offset_days=st.integers(min_value=-5, max_value=40))
def test_no_returned_row_is_ever_unknowable(offset_days: int) -> None:
    """For any ``asof``, no returned row has ``available_ts > asof``.

    The strongest available statement of the guarantee: not "the cases we thought
    of are safe" but "no input produces a leak". Exercised directly against
    :func:`filter_knowable`, which every read path routes through, so the property
    holds for reads that do not exist yet.
    """
    rows = frame(
        [
            bar(
                event_day=event_day,
                available_day=event_day + lag,
                close=float(event_day),
            )
            for event_day in range(0, 20, 2)
            for lag in (0, 7)
        ]
    )
    asof = EPOCH + timedelta(days=offset_days)

    result = filter_knowable(rows, asof)

    assert result.filter(pl.col(AVAILABLE_TS) > asof).height == 0


@given(offset_days=st.integers(min_value=0, max_value=40))
def test_knowable_rows_are_never_dropped(offset_days: int) -> None:
    """The guard withholds only the unknowable; it never loses a knowable row.

    A filter that returned nothing would trivially satisfy the leakage property,
    so the converse is asserted too.
    """
    rows = frame(
        [
            bar(event_day=event_day, available_day=event_day, close=float(event_day))
            for event_day in range(0, 20, 2)
        ]
    )
    asof = EPOCH + timedelta(days=offset_days)

    expected = rows.filter(pl.col(AVAILABLE_TS) <= asof).height

    assert filter_knowable(rows, asof).height == expected
