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
