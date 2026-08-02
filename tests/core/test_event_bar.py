"""Tests for the bitemporal timestamp guard and the Bar, Fill and Instrument invariants.

``available_ts < event_ts`` is the shape look-ahead takes when it enters through
the data layer: an artifact claiming to have been knowable before it happened.
Making that unrepresentable as a value is what "structural impossibility of
look-ahead" means in practice (ARCHITECTURE.md 8.3).

Variants are built with :func:`dataclasses.replace` from a known-good baseline, so
every mutation stays type-checked and ``__post_init__`` re-runs on each one.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import cast

import pytest

from qrp.core.bar import Bar
from qrp.core.event import Event, require_utc
from qrp.core.exceptions import (
    CurrencyMismatchError,
    FloatPrecisionError,
    InvariantViolationError,
    LeakageError,
)
from qrp.core.fill import Fill
from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency, Money
from qrp.core.order import ClientOrderId
from tests.core.conftest import (
    FIXED_TS,
    IMMUTABILITY_ERRORS,
    LATER_TS,
    set_attribute,
    usd,
)

NAIVE_TS = datetime(2026, 1, 15, 14, 30)
EASTERN_TS = datetime(2026, 1, 15, 9, 30, tzinfo=timezone(timedelta(hours=-5)))


def _valid_bar(instrument: Instrument) -> Bar:
    """Build a well-formed bar to derive variants from.

    Args:
        instrument: The instrument the bar describes.

    Returns:
        A valid bar.
    """
    return Bar(
        instrument=instrument,
        event_ts=FIXED_TS,
        available_ts=FIXED_TS,
        open=usd("100"),
        high=usd("110"),
        low=usd("95"),
        close=usd("105"),
        volume=Decimal("1000"),
    )


def _valid_fill(instrument: Instrument) -> Fill:
    """Build a well-formed fill to derive variants from.

    Args:
        instrument: The instrument traded.

    Returns:
        A valid fill.
    """
    return Fill(
        client_order_id=ClientOrderId("coid"),
        instrument=instrument,
        price=usd("187.25"),
        quantity=Decimal("100"),
        fee=usd("0.35"),
        venue="XNAS",
        event_ts=FIXED_TS,
        available_ts=FIXED_TS,
    )


def _valid_instrument() -> Instrument:
    """Build a well-formed instrument to derive variants from."""
    return Instrument(
        figi=InstrumentId("BBG000B9XRY4"),
        symbol="AAPL",
        asset_class=AssetClass.EQUITY,
        currency=Currency.USD,
        tick_size=Decimal("0.01"),
        lot_size=Decimal(1),
    )


# --- The bitemporal guard ---------------------------------------------------


def test_available_before_event_raises_leakage_error() -> None:
    """An event knowable before it happened cannot be constructed."""
    with pytest.raises(LeakageError, match="precedes event_ts"):
        Event(event_ts=LATER_TS, available_ts=FIXED_TS)


def test_available_equal_to_event_is_allowed() -> None:
    """Simultaneous occurrence and availability is legitimate, e.g. a live tick."""
    assert Event(event_ts=FIXED_TS, available_ts=FIXED_TS).event_ts == FIXED_TS


def test_available_after_event_is_allowed() -> None:
    """The normal case: a filing is disseminated after its period of report."""
    assert Event(event_ts=FIXED_TS, available_ts=LATER_TS).available_ts == LATER_TS


def test_naive_event_ts_is_rejected() -> None:
    """A naive datetime has no defined instant, so ordering would be undefined."""
    with pytest.raises(InvariantViolationError, match="timezone-aware"):
        Event(event_ts=NAIVE_TS, available_ts=FIXED_TS)


def test_naive_available_ts_is_rejected() -> None:
    """The guard applies to both timestamps, not only the first."""
    with pytest.raises(InvariantViolationError, match="timezone-aware"):
        Event(event_ts=FIXED_TS, available_ts=NAIVE_TS)


def test_non_utc_timezone_is_rejected() -> None:
    """The platform runs on one UTC event clock; a local offset is ambiguous."""
    with pytest.raises(InvariantViolationError, match="UTC"):
        Event(event_ts=EASTERN_TS, available_ts=EASTERN_TS)


def test_require_utc_rejects_non_datetime() -> None:
    """A non-datetime is rejected before any comparison is attempted."""
    with pytest.raises(InvariantViolationError, match="datetime"):
        require_utc(cast("datetime", "2026-01-15"), "event_ts")


def test_is_available_at_implements_the_as_of_rule() -> None:
    """An event is visible at ``asof`` only once ``available_ts`` has passed."""
    event = Event(event_ts=FIXED_TS, available_ts=LATER_TS)
    assert not event.is_available_at(FIXED_TS)
    assert event.is_available_at(LATER_TS)
    assert event.is_available_at(LATER_TS + timedelta(seconds=1))


def test_event_rejects_attribute_assignment() -> None:
    """Frozen: timestamps cannot be rewritten after validation."""
    event = Event(event_ts=FIXED_TS, available_ts=FIXED_TS)
    with pytest.raises(AttributeError):
        set_attribute(event, "event_ts", LATER_TS)


def test_fixtures_are_utc() -> None:
    """The shared fixtures satisfy the guard they are used to test."""
    assert FIXED_TS.tzinfo is UTC


# --- Bar invariants ---------------------------------------------------------


def test_valid_bar_constructs(instrument: Instrument) -> None:
    """A well-formed bar is accepted."""
    assert _valid_bar(instrument).close == usd("105")


def test_bar_inherits_the_leakage_guard(instrument: Instrument) -> None:
    """A bar is an Event, so the timestamp guard applies to it too."""
    with pytest.raises(LeakageError):
        dataclasses.replace(
            _valid_bar(instrument), event_ts=LATER_TS, available_ts=FIXED_TS
        )


def test_low_above_high_is_rejected(instrument: Instrument) -> None:
    """A bar whose low exceeds its high is incoherent."""
    with pytest.raises(InvariantViolationError, match="exceeds high"):
        dataclasses.replace(_valid_bar(instrument), low=usd("200"))


def test_open_outside_the_range_is_rejected(instrument: Instrument) -> None:
    """Open is bounded by low and high by definition."""
    with pytest.raises(InvariantViolationError, match="outside"):
        dataclasses.replace(_valid_bar(instrument), open=usd("999"))


def test_close_outside_the_range_is_rejected(instrument: Instrument) -> None:
    """Close is bounded by low and high by definition."""
    with pytest.raises(InvariantViolationError, match="outside"):
        dataclasses.replace(_valid_bar(instrument), close=usd("999"))


def test_mixed_currency_prices_are_rejected(instrument: Instrument) -> None:
    """A bar's four prices must share one currency."""
    with pytest.raises(CurrencyMismatchError):
        dataclasses.replace(_valid_bar(instrument), close=Money.of("105", Currency.EUR))


def test_negative_volume_is_rejected(instrument: Instrument) -> None:
    """Volume is a count and cannot be negative."""
    with pytest.raises(InvariantViolationError, match="non-negative"):
        dataclasses.replace(_valid_bar(instrument), volume=Decimal("-1"))


def test_zero_volume_is_allowed(instrument: Instrument) -> None:
    """A bar with no trades is legitimate and must not be rejected."""
    quiet = dataclasses.replace(_valid_bar(instrument), volume=Decimal(0))
    assert quiet.volume == Decimal(0)


def test_float_volume_is_rejected(instrument: Instrument) -> None:
    """Volume is exact; a float would accumulate error across aggregation."""
    with pytest.raises(FloatPrecisionError):
        dataclasses.replace(_valid_bar(instrument), volume=cast("Decimal", 1000.0))


def test_non_decimal_volume_is_rejected(instrument: Instrument) -> None:
    """A string volume is rejected rather than parsed on the caller's behalf."""
    with pytest.raises(InvariantViolationError, match="Decimal"):
        dataclasses.replace(_valid_bar(instrument), volume=cast("Decimal", "1000"))


def test_bar_rejects_attribute_injection(instrument: Instrument) -> None:
    """Slotted: no new attribute can be attached."""
    bar = _valid_bar(instrument)
    with pytest.raises(IMMUTABILITY_ERRORS):
        set_attribute(bar, "sneaky", "value")
    assert not hasattr(bar, "sneaky")


# --- Fill invariants --------------------------------------------------------


def test_valid_fill_constructs(instrument: Instrument) -> None:
    """A well-formed fill is accepted."""
    assert _valid_fill(instrument).venue == "XNAS"


def test_fee_in_a_different_currency_is_rejected(instrument: Instrument) -> None:
    """A fee must be commensurable with the price it accompanies."""
    with pytest.raises(CurrencyMismatchError):
        dataclasses.replace(_valid_fill(instrument), fee=Money.of("0.35", Currency.EUR))


def test_non_positive_fill_quantity_is_rejected(instrument: Instrument) -> None:
    """A fill of zero size is not a fill."""
    with pytest.raises(InvariantViolationError):
        dataclasses.replace(_valid_fill(instrument), quantity=Decimal(0))


def test_empty_venue_is_rejected(instrument: Instrument) -> None:
    """Attribution and reconciliation both need the venue."""
    with pytest.raises(InvariantViolationError, match="venue"):
        dataclasses.replace(_valid_fill(instrument), venue="  ")


def test_fill_inherits_the_leakage_guard(instrument: Instrument) -> None:
    """A fill is an Event, so the timestamp guard applies."""
    with pytest.raises(LeakageError):
        dataclasses.replace(
            _valid_fill(instrument), event_ts=LATER_TS, available_ts=FIXED_TS
        )


def test_float_fill_quantity_is_rejected(instrument: Instrument) -> None:
    """Fill quantities are exact, like every other quantity in the kernel."""
    with pytest.raises(FloatPrecisionError):
        dataclasses.replace(_valid_fill(instrument), quantity=cast("Decimal", 100.0))


def test_non_decimal_fill_quantity_is_rejected(instrument: Instrument) -> None:
    """A string quantity is rejected rather than parsed."""
    with pytest.raises(InvariantViolationError, match="Decimal"):
        dataclasses.replace(_valid_fill(instrument), quantity=cast("Decimal", "100"))


def test_fee_is_not_netted_into_price(instrument: Instrument) -> None:
    """Fees stay a separate field so transaction-cost analysis can see them."""
    fill = _valid_fill(instrument)
    assert fill.fee == usd("0.35")
    assert fill.price == usd("187.25")


# --- Instrument invariants --------------------------------------------------


def test_non_positive_tick_size_is_rejected() -> None:
    """A tick size of zero would make every price valid."""
    with pytest.raises(InvariantViolationError, match="tick_size"):
        dataclasses.replace(_valid_instrument(), tick_size=Decimal(0))


def test_non_positive_lot_size_is_rejected() -> None:
    """A lot size of zero would make every quantity valid."""
    with pytest.raises(InvariantViolationError, match="lot_size"):
        dataclasses.replace(_valid_instrument(), lot_size=Decimal(0))


def test_empty_figi_is_rejected() -> None:
    """FIGI is the primary key; an empty one is not an identity."""
    with pytest.raises(InvariantViolationError, match="figi"):
        dataclasses.replace(_valid_instrument(), figi=InstrumentId("   "))


def test_empty_symbol_is_rejected() -> None:
    """A blank symbol would make the instrument unreadable in every report."""
    with pytest.raises(InvariantViolationError, match="symbol"):
        dataclasses.replace(_valid_instrument(), symbol="")


def test_non_decimal_tick_size_is_rejected() -> None:
    """A string tick size is rejected rather than parsed."""
    with pytest.raises(InvariantViolationError, match="Decimal"):
        dataclasses.replace(_valid_instrument(), tick_size=cast("Decimal", "0.01"))


def test_float_tick_size_is_rejected() -> None:
    """Tick sizes are compared for exact divisibility, which floats break."""
    with pytest.raises(FloatPrecisionError):
        dataclasses.replace(_valid_instrument(), tick_size=cast("Decimal", 0.01))
