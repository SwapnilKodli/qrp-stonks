"""Measured cost of the event engine across the FFI boundary, with no budget pinned.

`governance.md` §8.8 pins a performance budget with its invocation **and** its
environment, and `scripts/check_performance_budgets.py` refuses to compare across
machines. **No CI run has ever executed**, so a budget pinned here would carry a
fingerprint nothing has corroborated. The numbers are recorded; no gate reads
them.

Only the FFI-crossing half of `roadmap.md` P8.1a T7 is here. The criterion half
is **not** implemented, and `docs/event_engine.md` records why.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

from pytest_benchmark.fixture import BenchmarkFixture

from qrp._event_engine import EventEngine
from qrp.backtesting.costs import CostModel, CostSchedule, Side, TradeCost
from qrp.backtesting.fills import QueuePosition, simulate_fill
from qrp.backtesting.impact import (
    LinearPermanentImpact,
    SquareRootImpact,
    TemporaryImpactExponent,
)
from qrp.core.money import Currency, Money

#: Timestamps repeat every four events, so the tie-break comparator is exercised
#: rather than bypassed by a strictly increasing stream.
STREAM: Final = tuple(
    (index // 4, index // 4, f"kind{index % 3}", f"payload{index % 7}")
    for index in range(10_000)
)


def _submit_and_drain() -> int:
    """Submit ten thousand events and deliver all of them.

    Returns:
        The number delivered.
    """
    engine = EventEngine()
    for event_ts, available_ts, kind, payload in STREAM:
        engine.submit(event_ts, available_ts, kind, payload)
    return sum(1 for _ in engine)


def test_submitting_and_draining_ten_thousand_events(
    benchmark: BenchmarkFixture,
) -> None:
    """The whole hot path, measured across the PyO3 boundary.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    assert benchmark(_submit_and_drain) == len(STREAM)


def test_submitting_one_event(benchmark: BenchmarkFixture) -> None:
    """One boundary crossing in isolation, so the per-call cost is visible.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    engine = EventEngine()
    counter = iter(range(10_000_000))

    def submit() -> None:
        """Submit one event at a strictly increasing timestamp."""
        index = next(counter)
        engine.submit(index, index, "bar", "AAA")

    benchmark(submit)

    assert engine.delivered == 0


def _cost_model() -> CostModel:
    """Build the default cost model for benchmarking.

    Returns:
        The model.
    """
    return CostModel(
        temporary=SquareRootImpact(
            coefficient=Decimal("1"), exponent=TemporaryImpactExponent.square_root()
        ),
        permanent=LinearPermanentImpact(coefficient=Decimal("0.1")),
        schedule=CostSchedule(
            half_spread=Decimal("0.0005"),
            commission_rate=Decimal("0.0002"),
            exchange_fee_rate=Decimal("0.00003"),
            regulatory_fee_rate=Decimal("0.0000229"),
            tax_rate=Decimal("0.005"),
            tax_on_sells_only=False,
            financing_rate_annual=Decimal("0.05"),
            slippage_rate=Decimal("0.0001"),
        ),
    )


def test_evaluating_one_trades_cost(benchmark: BenchmarkFixture) -> None:
    """One full nine-component evaluation, the hot replay-path unit.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    model = _cost_model()
    price = Money.of("100", Currency("USD"))

    def evaluate() -> TradeCost:
        """Price one trade.

        Returns:
            The decomposed cost.
        """
        return model.evaluate(
            price=price,
            quantity=Decimal(10_000),
            side=Side.BUY,
            volatility=Decimal("0.02"),
            market_volume=Decimal(1_000_000),
            financed_days=Decimal(5),
        )

    assert benchmark(evaluate).total.amount > 0


def test_a_replay_of_ten_thousand_events_with_a_cost_evaluation_each(
    benchmark: BenchmarkFixture,
) -> None:
    """Cost evaluation on the replay path, so §0.6's question is measurable.

    Compared against ``test_submitting_and_draining_ten_thousand_events``, this
    says how much of a replay the cost model accounts for. **Measured, not
    optimised**: `skill.md` §17 optimises the measured bottleneck, never on
    intuition, and porting this to Rust is out of scope for P8.1b.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    model = _cost_model()
    price = Money.of("100", Currency("USD"))

    def replay() -> int:
        """Drain the stream, pricing a trade per event.

        Returns:
            The number of events priced.
        """
        engine = EventEngine()
        for event_ts, available_ts, kind, payload in STREAM:
            engine.submit(event_ts, available_ts, kind, payload)
        priced = 0
        for _ in engine:
            model.evaluate(
                price=price,
                quantity=Decimal(10_000),
                side=Side.BUY,
                volatility=Decimal("0.02"),
                market_volume=Decimal(1_000_000),
                financed_days=Decimal(5),
            )
            priced += 1
        return priced

    assert benchmark(replay) == len(STREAM)


def test_simulating_one_fill(benchmark: BenchmarkFixture) -> None:
    """One fill decision, including the content-derived draw.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    from tests.backtesting.test_fills import POLICY, depth, order

    resting = QueuePosition(Decimal(0))
    subject = order(100)
    book = depth(1_000)

    assert benchmark(simulate_fill, subject, book, resting, POLICY, 1_000).quantity > 0


def test_a_replay_of_ten_thousand_events_with_a_fill_each(
    benchmark: BenchmarkFixture,
) -> None:
    """Fill simulation on the replay path, so its share is measurable.

    Compared against the cost-model figure from P8.1b, this says how much of a
    replay each layer accounts for. **Measured, not optimised.**

    Args:
        benchmark: pytest-benchmark fixture.
    """
    from tests.backtesting.test_fills import POLICY, depth, order

    resting = QueuePosition(Decimal(0))
    subject = order(100)
    book = depth(1_000)

    def replay() -> int:
        """Drain the stream, simulating a fill per event.

        Returns:
            The number of fills simulated.
        """
        engine = EventEngine()
        for event_ts, available_ts, kind, payload in STREAM:
            engine.submit(event_ts, available_ts, kind, payload)
        simulated = 0
        for event in engine:
            simulate_fill(subject, book, resting, POLICY, event.event_ts)
            simulated += 1
        return simulated

    assert benchmark(replay) == len(STREAM)


def test_the_golden_master_reference_run(benchmark: BenchmarkFixture) -> None:
    """The reference run's cost, since it executes on every CI run.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    from pathlib import Path

    from qrp.backtesting.golden import load_events, run_reference

    fixture = (
        Path(__file__).resolve().parents[2]
        / "tests"
        / "backtesting"
        / "fixtures"
        / "reference_stream.json"
    )
    events = load_events(fixture)

    assert benchmark(run_reference, events).events_delivered == 40


def test_screening_five_hundred_candidates(benchmark: BenchmarkFixture) -> None:
    """The triage tier's throughput, against the engine's.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    import polars as pl

    from qrp.backtesting.screen import CoarseCostRate, screen

    frame = pl.DataFrame(
        {
            "candidate": [f"cand{index:04d}" for index in range(500)],
            "gross_edge": [float(index) for index in range(500)],
            "notional": [10_000.0] * 500,
        }
    )
    rate = CoarseCostRate(Decimal("0.002"))

    assert len(benchmark(screen, frame, rate)) == 500
