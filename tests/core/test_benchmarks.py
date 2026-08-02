"""Allocation and latency baselines for the hottest kernel value objects.

Recorded, **not budgeted**. ROADMAP.md M1.1 asks for baselines so that a later
milestone has something to regress against; enforcing a threshold now would be
guessing at a budget before any hot path exists, and CONTRIBUTING.md 19 is
explicit that optimisation follows a profile rather than intuition.

``Money`` arithmetic and ``Bar`` construction are measured because they are the
two operations an event-driven backtest performs most: every bar replayed
constructs one ``Bar``, and every position revaluation performs ``Money``
arithmetic.
"""

from __future__ import annotations

from decimal import Decimal

from pytest_benchmark.fixture import BenchmarkFixture

from qrp.core.bar import Bar
from qrp.core.instrument import Instrument
from qrp.core.money import Currency, Money
from tests.core.conftest import FIXED_TS, usd


def test_money_addition_baseline(benchmark: BenchmarkFixture) -> None:
    """Baseline for the single most frequent monetary operation."""
    left = usd("187.25")
    right = usd("0.35")
    result = benchmark(lambda: left + right)
    assert result == usd("187.60")


def test_money_construction_baseline(benchmark: BenchmarkFixture) -> None:
    """Baseline for constructing a validated monetary amount."""
    amount = Decimal("187.25")
    result = benchmark(lambda: Money(amount=amount, currency=Currency.USD))
    assert result.currency is Currency.USD


def test_bar_construction_baseline(
    benchmark: BenchmarkFixture, instrument: Instrument
) -> None:
    """Baseline for constructing a fully validated OHLCV bar.

    Covers the timestamp guard, the currency check and the OHLC ordering check,
    since a backtest pays all three per replayed bar.
    """
    open_, high, low, close = usd("100"), usd("110"), usd("95"), usd("105")
    volume = Decimal("1000")

    result = benchmark(
        lambda: Bar(
            instrument=instrument,
            event_ts=FIXED_TS,
            available_ts=FIXED_TS,
            open=open_,
            high=high,
            low=low,
            close=close,
            volume=volume,
        )
    )
    assert result.volume == volume
