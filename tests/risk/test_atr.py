"""ATR sizing caps: Wilder's arithmetic, and composition with M6.1b's cap."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from qrp.core.bar import Bar
from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency, Money
from qrp.core.sizing import PositionCap
from qrp.risk.atr import (
    ATRSettings,
    atr_capped,
    atr_position_fraction,
    average_true_range,
    true_range,
)

KNOWN_AT: Final = datetime(2026, 1, 1, tzinfo=UTC)
SETTINGS: Final = ATRSettings(
    period=14, multiple=Decimal("2.0"), risk_per_trade=Decimal("0.01")
)


def _instrument() -> Instrument:
    """Return a test instrument.

    Returns:
        A single equity.
    """
    return Instrument(
        figi=InstrumentId("BBG000000AAA"),
        symbol="AAA",
        asset_class=AssetClass.EQUITY,
        currency=Currency("USD"),
        tick_size=Decimal("0.01"),
        lot_size=Decimal("1"),
    )


def _bar(index: int, high: str, low: str, close: str) -> Bar:
    """Build a bar at a fixed cadence.

    Args:
        index: Bar ordinal, used for the timestamp.
        high: High price.
        low: Low price.
        close: Close price.

    Returns:
        The bar.
    """
    at = KNOWN_AT + timedelta(days=index)
    usd = Currency("USD")
    return Bar(
        event_ts=at,
        available_ts=at,
        instrument=_instrument(),
        open=Money(Decimal(low), usd),
        high=Money(Decimal(high), usd),
        low=Money(Decimal(low), usd),
        close=Money(Decimal(close), usd),
        volume=Decimal(1),
    )


def _flat_series(count: int, span: str) -> list[Bar]:
    """Build a series whose every true range is exactly ``span``.

    Args:
        count: Number of bars.
        span: The high-minus-low of each bar, with the close at the midpoint of
            the next bar's range so the gap terms never dominate.

    Returns:
        The bars.
    """
    return [_bar(index, high=span, low="0", close=span) for index in range(count)]


def test_true_range_takes_the_overnight_gap_into_account() -> None:
    """The two gap terms are what make it a *true* range.

    A bar spanning 10-12 after a close at 20 has an intrabar range of 2 but a
    true range of 10, and the second is the one a stop has to survive.
    """
    bar = _bar(1, high="12", low="10", close="11")

    assert true_range(bar, previous_close=Decimal(20)) == Decimal(10)
    assert true_range(bar, previous_close=Decimal(11)) == Decimal(2)


def test_the_average_is_wilders_recursive_smoothing_not_a_rolling_mean() -> None:
    """Seeded with the simple mean, then smoothed as ``(prev*(n-1) + tr)/n``.

    Verified against the recursion computed independently here, so a change to
    the implementation that turned it into a rolling mean would be caught.
    """
    bars = [
        _bar(0, high="10", low="10", close="10"),
        *[_bar(index, high="12", low="10", close="11") for index in range(1, 4)],
        *[_bar(index, high="20", low="10", close="11") for index in range(4, 7)],
    ]
    ranges = [
        true_range(bar, bars[index].close.amount)
        for index, bar in enumerate(bars[1:], start=0)
    ]
    period = 3
    expected = sum(ranges[:period], Decimal(0)) / Decimal(period)
    for value in ranges[period:]:
        expected = (expected * Decimal(period - 1) + value) / Decimal(period)

    assert average_true_range(bars, period) == expected


def test_a_constant_range_series_averages_to_that_range() -> None:
    """The fixed point of Wilder's recursion is the constant it is fed."""
    assert average_true_range(_flat_series(30, "4"), 14) == Decimal(4)


def test_a_partial_window_is_refused() -> None:
    """A three-bar figure must not be reported under an ATR(14) name."""
    with pytest.raises(InvariantViolationError, match="partial window"):
        average_true_range(_flat_series(5, "4"), 14)


def test_the_sizing_rule_is_the_stated_arithmetic() -> None:
    """``risk_per_trade * price / (multiple * atr)``, computed independently."""
    fraction = atr_position_fraction(
        atr=Decimal(2), price=Decimal(100), settings=SETTINGS
    )

    assert fraction == Decimal("0.01") * Decimal(100) / (Decimal(2) * Decimal(2))
    assert fraction == Decimal("0.25")


def test_a_zero_atr_is_refused_rather_than_implying_an_unbounded_position() -> None:
    """An instrument that has not moved is not one that cannot move."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        atr_position_fraction(atr=Decimal(0), price=Decimal(100), settings=SETTINGS)


def test_a_non_positive_price_is_refused() -> None:
    """Sizing against a zero price is not a smaller position."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        atr_position_fraction(atr=Decimal(2), price=Decimal(0), settings=SETTINGS)


def test_the_atr_rule_tightens_the_existing_cap_and_returns_the_same_type() -> None:
    """Composition, not a second capping mechanism.

    A volatile instrument (ATR 20 on a price of 100) implies a 0.025 position,
    which is stricter than the 0.10 cap in force, so the cap tightens.
    """
    cap = PositionCap(Decimal("0.10"))
    tightened = atr_capped(cap, atr=Decimal(20), price=Decimal(100), settings=SETTINGS)

    assert isinstance(tightened, PositionCap)
    assert tightened.fraction == Decimal("0.025")
    assert tightened.fraction < cap.fraction


def test_the_atr_rule_cannot_widen_a_cap() -> None:
    """A quiet instrument leaves the cap exactly where it was.

    The only mutator reachable from :func:`atr_capped` is ``tighten``, so a
    looser implied fraction has nowhere to go.
    """
    cap = PositionCap(Decimal("0.10"))
    unchanged = atr_capped(cap, atr=Decimal(1), price=Decimal(100), settings=SETTINGS)

    assert unchanged is cap
    assert unchanged.fraction == Decimal("0.10")


@settings(max_examples=200, deadline=None)
@given(
    atr=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("500"), places=2),
    price=st.decimals(min_value=Decimal("1"), max_value=Decimal("5000"), places=2),
)
def test_the_atr_rule_never_widens_for_any_input(atr: Decimal, price: Decimal) -> None:
    """Over the whole input space the cap only ever moves down.

    Args:
        atr: The average true range.
        price: The instrument price.
    """
    cap = PositionCap(Decimal("0.10"))

    assert atr_capped(cap, atr, price, SETTINGS).fraction <= cap.fraction


def test_atr_settings_refuse_a_one_bar_period() -> None:
    """A one-bar average is that bar, and carries none of the smoothing."""
    with pytest.raises(InvariantViolationError, match="at least two bars"):
        ATRSettings(period=1, multiple=Decimal(2), risk_per_trade=Decimal("0.01"))


def test_atr_settings_refuse_a_zero_stop_multiple() -> None:
    """A stop at the entry price implies an unbounded position."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        ATRSettings(period=14, multiple=Decimal(0), risk_per_trade=Decimal("0.01"))


def test_atr_settings_refuse_a_zero_risk_budget() -> None:
    """Forbidding every position is a kill switch, and that is P7.1b."""
    with pytest.raises(InvariantViolationError, match="kill switch"):
        ATRSettings(period=14, multiple=Decimal(2), risk_per_trade=Decimal(0))
