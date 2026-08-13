"""Measured cost of the sizing path, with no budget pinned.

`governance.md` §8.8 pins a performance budget with the invocation **and the
environment** it was measured in, and `scripts/check_performance_budgets.py`
refuses to compare across machines. **No CI run has ever executed**, so a budget
pinned here would carry a fingerprint nothing has corroborated. The numbers are
recorded; the gate is not.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

from pytest_benchmark.fixture import BenchmarkFixture

from qrp.core.sizing import (
    KellyFraction,
    PositionCap,
    RelativeAllocation,
    VolatilityForecast,
)
from qrp.risk.engine import Approval, RiskEngine
from qrp.risk.evt import TailFraction, fit_generalised_pareto
from qrp.risk.limits import (
    BookState,
    ControlStage,
    CorrelationLimit,
    CVaRBudget,
    DrawdownLimit,
    GrossExposureLimit,
    LimitBook,
    NetExposureLimit,
    PositionLimit,
    SectorLimit,
    VolatilityLimit,
)
from qrp.risk.measures import (
    ConditionalValueAtRisk,
    ConfidenceLevel,
    LossSample,
    ValueAtRisk,
)
from qrp.risk.sizing import SizingPolicy, size

KNOWN_AT: Final = datetime(2026, 1, 1, tzinfo=UTC)

POLICY: Final = SizingPolicy(
    kelly=KellyFraction.quarter(),
    cap=PositionCap(Decimal("0.10")),
    volatility_target=Decimal("0.15"),
    max_leverage=Decimal("2.0"),
)


def _universe(count: int) -> tuple[RelativeAllocation, dict[str, Decimal]]:
    """Build an allocation and matching edges.

    Args:
        count: How many instruments.

    Returns:
        The allocation and its edge estimates.
    """
    names = [f"S{index:04d}" for index in range(count)]
    return (
        RelativeAllocation(
            weights=dict.fromkeys(names, Decimal("1")),
            asof=KNOWN_AT,
            available_ts=KNOWN_AT,
        ),
        dict.fromkeys(names, Decimal("0.08")),
    )


def test_sizing_a_five_hundred_name_universe(benchmark: BenchmarkFixture) -> None:
    """The liquid-universe shape: 500 instruments, one sizing pass.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    allocation, edges = _universe(500)
    forecast = VolatilityForecast(Decimal("0.18"), KNOWN_AT)

    result = benchmark(size, allocation, edges, forecast, POLICY)

    assert len(result.positions) == 500


def test_evaluating_a_five_hundred_name_book(benchmark: BenchmarkFixture) -> None:
    """The full pre-trade control table over a 500-name book and 2000 scenarios.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    allocation, edges = _universe(500)
    forecast = VolatilityForecast(Decimal("0.18"), KNOWN_AT)
    proposal = size(allocation, edges, forecast, POLICY)
    level = ConfidenceLevel(Decimal("0.975"))
    limits = LimitBook(
        position=PositionLimit(Decimal("0.15")),
        gross_exposure=GrossExposureLimit(Decimal("2.0")),
        net_exposure=NetExposureLimit(Decimal("1.0")),
        sector=SectorLimit(Decimal("0.30")),
        correlation=CorrelationLimit(Decimal("0.80")),
        volatility=VolatilityLimit(Decimal("0.35")),
        drawdown=DrawdownLimit(Decimal("0.20")),
        cvar=CVaRBudget(Decimal("0.05"), ConditionalValueAtRisk(level)),
    )
    engine = RiskEngine(limits=limits, diagnostic_var=ValueAtRisk(level))
    state = BookState(
        exposures={name: Decimal("0.001") for name in allocation.weights},
        sectors={
            name: f"SECTOR{index % 20}" for index, name in enumerate(allocation.weights)
        },
        equity=Decimal(1_000_000),
        peak_equity=Decimal(1_000_000),
        max_pairwise_correlation=Decimal("0.30"),
        volatility=forecast,
        losses=LossSample(
            losses=tuple(Decimal(index) / Decimal(100000) for index in range(2000)),
            available_ts=KNOWN_AT,
        ),
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )

    ruling = benchmark(engine.evaluate, proposal, state, ControlStage.PRE_TRADE)

    assert isinstance(ruling, Approval)


def test_fitting_an_evt_tail_on_twenty_thousand_scenarios(
    benchmark: BenchmarkFixture,
) -> None:
    """The EVT fit, which is the most expensive thing in the package.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    sample = LossSample(
        losses=tuple(
            Decimal(str((1.0 - (index + 0.5) / 20000) ** (-1.0 / 3.0)))
            for index in range(20000)
        ),
        available_ts=KNOWN_AT,
    )

    fitted = benchmark(fit_generalised_pareto, sample, TailFraction(Decimal("0.10")))

    assert fitted.excess_count == 2000
