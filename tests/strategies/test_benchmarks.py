"""Benchmarks for the strategy framework.

**Recorded, not budgeted.** `ROADMAP.md` P5.1 asks for measurements and sets no
target; inventing one here would create a gate nobody agreed to. These exist so
P6, P8 and P12 inherit a baseline rather than a guess.
"""

from __future__ import annotations

from datetime import timedelta

from pytest_benchmark.fixture import BenchmarkFixture

from qrp.strategies.registry import StrategyRegistry
from qrp.strategies.signals import signal_available_ts
from tests.strategies.conftest import (
    AVAILABLE_TS_COLUMN,
    EPOCH,
    definition,
    feature_frame,
)


def test_signal_knowability_over_a_representative_universe(
    benchmark: BenchmarkFixture,
) -> None:
    """500 instruments' worth of features, four features each.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    frame = feature_frame(rows=500, keys=("a@1", "b@1", "c@1", "d@1"))
    asof = EPOCH + timedelta(days=2)

    benchmark(
        lambda: signal_available_ts(frame, asof, knowability_column=AVAILABLE_TS_COLUMN)
    )


def test_strategy_registration(benchmark: BenchmarkFixture) -> None:
    """Registration including rationale validation and content hashing.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    definitions = [definition(name=f"s{i}") for i in range(50)]

    def register_all() -> None:
        registry = StrategyRegistry()
        for candidate in definitions:
            registry.register(candidate)

    benchmark(register_all)


def test_definition_fingerprinting(benchmark: BenchmarkFixture) -> None:
    """Content hashing one definition.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    candidate = definition()
    benchmark(lambda: candidate.fingerprint)
