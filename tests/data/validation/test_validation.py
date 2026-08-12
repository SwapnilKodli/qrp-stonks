"""The validation gate: report everything, decide nothing.

Two properties matter here and are easy to lose.

**All violations, not the first.** A validator that raises on the first problem
turns fixing a bad feed into one error per run. Every check appends to a result,
and the caller decides whether to reject, annotate, or escalate.

**Severity is not a formality.** `skill.md` §3 is explicit that financial returns
are fat-tailed, so a duplicate or an extreme value is a ``REVIEW``, not an
``ERROR``. Calling a genuine tail observation an error is how the observations
that determine risk of ruin get scrubbed out of a dataset — and the frame that
holds them must stay usable.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, timedelta
from inspect import Parameter, signature

import polars as pl
import pytest

from qrp.data.validation import (
    FrameValidator,
    Severity,
    ValidationResult,
    Violation,
    bars_contract,
    check_freshness,
    check_ohlc_ordering,
    check_prices_are_finite,
    check_required_columns,
    check_temporal_columns_are_utc,
    check_volume_non_negative,
    validate_structure,
)
from qrp.data.validation.schema import (
    check_duplicate_events,
    check_event_time_monotonic,
)
from qrp.knowability import AVAILABLE_TS_COLUMN
from tests.data.conftest import at, quality_frame, quality_row

#: Generous enough that only tests aiming at freshness trip it.
TOLERANT = timedelta(days=365)


@pytest.fixture
def validator() -> FrameValidator:
    """A validator whose staleness tolerance comes from a value, not a literal."""
    return FrameValidator(max_staleness=TOLERANT)


# --- report everything ------------------------------------------------------


def test_validator_reports_every_violation_not_the_first(
    validator: FrameValidator,
) -> None:
    """One pass enumerates the whole problem.

    The frame here is wrong in four independent ways. A validator that stopped at
    the first would take four runs to diagnose, and each run would need the
    previous fix applied.
    """
    frame = pl.DataFrame(
        {
            "event_ts": [at(3), at(1)],
            AVAILABLE_TS_COLUMN: [at(3), at(1)],
            "tx_ts": [at(3), at(1)],
            "symbol": ["AAPL", "AAPL"],
            "open": [10.0, 10.0],
            "high": [9.0, 10.0],
            "low": [11.0, 10.0],
            "close": [float("nan"), 10.0],
            "volume": [-5, 10],
        }
    )

    result = validator.validate(frame, bars_contract(), at(5))

    fired = set(result.checks_fired())
    assert {
        "range.non_finite_price",
        "range.ohlc_ordering",
        "range.negative_volume",
        "time.non_monotonic_event_ts",
    } <= fired, f"expected four independent failures, got {sorted(fired)}"
    assert not result.is_valid


def test_validator_accepts_a_well_formed_frame(validator: FrameValidator) -> None:
    """A clean frame produces no violations at all."""
    frame = quality_frame(
        [
            quality_row(event_day=1, available_day=1, close=10.0),
            quality_row(event_day=2, available_day=2, close=10.5),
        ]
    )

    result = validator.validate(frame, bars_contract(), at(3))

    assert result.violations == ()
    assert result.is_valid


def test_validator_reports_leakage_alongside_structural_faults(
    validator: FrameValidator,
) -> None:
    """The leakage check runs in the same pass as the structural ones."""
    frame = quality_frame(
        [
            quality_row(event_day=1, available_day=1, close=10.0),
            quality_row(event_day=2, available_day=40, close=10.5),
        ]
    )

    result = validator.validate(frame, bars_contract(), at(5))

    assert "leakage.unknowable_row" in result.checks_fired()
    assert not result.is_valid


def test_validator_is_silent_about_leakage_when_the_column_is_absent(
    validator: FrameValidator,
) -> None:
    """A missing knowability column is a schema fault, reported once.

    Reporting it twice — as a missing column *and* as a leakage failure — buries
    the actionable message under a consequence of it.
    """
    frame = pl.DataFrame({"event_ts": [at(1)], "symbol": ["AAPL"], "close": [10.0]})

    fired = validator.validate(frame, bars_contract(), at(5)).checks_fired()

    assert "schema.missing_columns" in fired
    assert "leakage.unknowable_row" not in fired


# --- severity ---------------------------------------------------------------


def test_a_duplicate_is_review_not_error() -> None:
    """A duplicate may be a genuine restatement, which the store can hold.

    Marking it ``ERROR`` would invite a caller to discard the batch, throwing away
    a correction the bitemporal model exists to represent.
    """
    frame = quality_frame(
        [
            quality_row(event_day=2, available_day=2, close=10.0),
            quality_row(event_day=2, available_day=9, close=10.5),
        ]
    )

    violations = check_duplicate_events(frame, bars_contract())

    assert [v.severity for v in violations] == [Severity.REVIEW]


def test_a_review_only_frame_stays_valid() -> None:
    """``REVIEW`` flags a frame for attention; it does not condemn it."""
    result = ValidationResult.of(
        [Violation(check="x", severity=Severity.REVIEW, message="look at this")]
    )

    assert result.is_valid
    assert len(result.reviews) == 1
    assert result.errors == ()


def test_duplicates_are_reported_never_removed() -> None:
    """Validation does not decide. Both rows survive the pass."""
    frame = quality_frame(
        [
            quality_row(event_day=2, available_day=2, close=10.0),
            quality_row(event_day=2, available_day=9, close=10.5),
        ]
    )

    FrameValidator(max_staleness=TOLERANT).validate(frame, bars_contract(), at(20))

    assert frame.height == 2


# --- individual checks ------------------------------------------------------


def test_missing_columns_are_named_together() -> None:
    """One violation naming every absent column, not one violation each."""
    violations = check_required_columns(pl.DataFrame({"close": [1.0]}), bars_contract())

    assert len(violations) == 1
    assert "event_ts" in violations[0].message
    assert AVAILABLE_TS_COLUMN in violations[0].message


def test_naive_temporal_columns_are_reported_per_column() -> None:
    """Each naive column is separately actionable, so each gets its own report."""
    frame = pl.DataFrame(
        {"a": pl.Series([1], dtype=pl.Datetime("us")), "b": pl.Series([1.0])}
    )

    violations = check_temporal_columns_are_utc(frame)

    assert [v.column for v in violations] == ["a"]


def test_null_and_infinite_prices_are_both_non_finite() -> None:
    """Null, NaN and infinity all mean "unusable as a price"."""
    frame = pl.DataFrame(
        {
            "open": [1.0, 1.0, 1.0],
            "high": [1.0, 1.0, 1.0],
            "low": [1.0, 1.0, 1.0],
            "close": [None, float("inf"), float("nan")],
        }
    )

    violations = check_prices_are_finite(frame, bars_contract())

    assert [v.column for v in violations] == ["close"]
    assert violations[0].row_count == 3


def test_ohlc_ordering_uses_the_relation_core_bar_enforces() -> None:
    """The same invariant, applied column-wise rather than re-invented."""
    frame = pl.DataFrame({"open": [5.0], "high": [4.0], "low": [6.0], "close": [5.0]})

    violations = check_ohlc_ordering(frame)

    assert [v.check for v in violations] == ["range.ohlc_ordering"]
    assert "qrp.core.Bar" in violations[0].message


def test_ohlc_ordering_is_skipped_when_the_columns_are_absent() -> None:
    """A frame that is not a bar frame is not judged as one."""
    assert check_ohlc_ordering(pl.DataFrame({"close": [1.0]})) == []


def test_negative_volume_is_an_error() -> None:
    """Unlike an extreme price, negative volume is not a fat tail."""
    frame = quality_frame([quality_row(event_day=1, available_day=1, close=1.0)])
    frame = frame.with_columns(pl.lit(-1).alias("volume"))

    violations = check_volume_non_negative(frame, bars_contract())

    assert [v.severity for v in violations] == [Severity.ERROR]


def test_an_integer_price_column_is_still_checked_for_nulls() -> None:
    """Finiteness is a float concern; nullness is not.

    An integer price column has no NaN or infinity to look for, but a null still
    means "no price", and skipping the column because it is not a float would let
    that through.
    """
    frame = pl.DataFrame(
        {
            "open": [1, 2],
            "high": [1, 2],
            "low": [1, 2],
            "close": pl.Series([1, None], dtype=pl.Int64),
        }
    )

    violations = check_prices_are_finite(frame, bars_contract())

    assert [(v.column, v.row_count) for v in violations] == [("close", 1)]


def test_checks_needing_absent_columns_stay_silent() -> None:
    """A frame that is not a bar frame is not judged as one.

    Reported once by the missing-columns check; repeating the same fact through
    every downstream check would bury the actionable message.
    """
    frame = pl.DataFrame({"close": [1.0]})
    contract = bars_contract()

    assert check_event_time_monotonic(frame, contract) == []
    assert check_duplicate_events(frame, contract) == []
    assert check_volume_non_negative(frame, contract) == []


def test_monotonicity_is_scoped_per_symbol() -> None:
    """Two symbols interleaved in one frame do not fault each other."""
    frame = quality_frame(
        [
            quality_row(symbol="AAPL", event_day=1, available_day=1, close=1.0),
            quality_row(symbol="MSFT", event_day=1, available_day=1, close=1.0),
            quality_row(symbol="AAPL", event_day=2, available_day=2, close=1.0),
            quality_row(symbol="MSFT", event_day=2, available_day=2, close=1.0),
        ]
    )

    assert check_event_time_monotonic(frame, bars_contract()) == []


def test_monotonicity_can_be_waived_by_contract() -> None:
    """An unordered feed is a contract choice, not a silent exception."""
    frame = quality_frame(
        [
            quality_row(event_day=3, available_day=3, close=1.0),
            quality_row(event_day=1, available_day=1, close=1.0),
        ]
    )
    contract = bars_contract()
    waived = type(contract)(
        required_columns=contract.required_columns,
        symbol_column=contract.symbol_column,
        event_ts_column=contract.event_ts_column,
        price_columns=contract.price_columns,
        volume_column=contract.volume_column,
        require_monotonic_event_time=False,
    )

    assert check_event_time_monotonic(frame, waived) == []


# --- freshness --------------------------------------------------------------


def test_freshness_is_measured_against_asof_not_the_wall_clock() -> None:
    """A backtest and production must mean the same thing by "stale".

    Measured against the wall clock, every historical frame is stale by years and
    the check is useless in a backtest. Measured against ``asof``, it asks the
    question that matters at every decision instant, in both regimes.
    """
    frame = quality_frame([quality_row(event_day=1, available_day=1, close=10.0)])

    fresh = check_freshness(frame, at(2), timedelta(days=3))
    stale = check_freshness(frame, at(20), timedelta(days=3))

    assert fresh.violations == ()
    assert stale.checks_fired() == ("freshness.stale",)


def test_an_empty_frame_is_stale_by_definition() -> None:
    """A dead feed returns nothing; silence must not read as health."""
    frame = quality_frame([quality_row(event_day=30, available_day=30, close=10.0)])

    result = check_freshness(frame, at(5), timedelta(days=3))

    assert result.checks_fired() == ("freshness.no_knowable_rows",)


def test_freshness_needs_a_knowability_column() -> None:
    """Without knowability there is no age to measure."""
    result = check_freshness(pl.DataFrame({"close": [1.0]}), at(5), timedelta(days=3))

    assert result.checks_fired() == ("freshness.missing_column",)


def test_a_date_valued_knowability_column_cannot_be_aged() -> None:
    """A whole-day column names no instant, so freshness declines to guess.

    Polars will happily compare a ``Date`` column against an aware ``asof`` — the
    filter succeeds and the maximum comes back as a ``date``. Subtracting that
    from an instant would be arithmetic on two different kinds of thing, so the
    check reports rather than inventing a time of day.
    """
    frame = pl.DataFrame({AVAILABLE_TS_COLUMN: [date(2026, 1, 1), date(2026, 1, 3)]})

    result = check_freshness(frame, at(5), timedelta(days=3))

    assert result.checks_fired() == ("freshness.unreadable_timestamp",)


def test_staleness_exactly_at_the_tolerance_is_accepted() -> None:
    """The tolerance is inclusive, so the boundary is not silently strict."""
    frame = quality_frame([quality_row(event_day=1, available_day=1, close=10.0)])

    assert check_freshness(frame, at(4), timedelta(days=3)).violations == ()


# --- structure --------------------------------------------------------------


@pytest.mark.parametrize(
    "function", [validate_structure, check_freshness, FrameValidator.validate]
)
def test_asof_is_mandatory_on_every_read_time_entry_point(
    function: Callable[..., object],
) -> None:
    """No entry point offers a way to omit the decision instant.

    Not a stylistic preference: a defaulted ``asof`` is an invitation to omit it,
    and the omission is invisible until a backtest reports an impossible Sharpe.
    Asserted on the signature rather than by calling, because a default that
    happens to be correct today would still pass a call-based test.
    """
    parameter = signature(function).parameters["asof"]

    assert parameter.default is Parameter.empty
