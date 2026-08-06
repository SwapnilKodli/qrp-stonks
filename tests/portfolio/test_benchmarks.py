"""Benchmarks for allocation over a representative universe.

Recorded, not budgeted (`governance.md` §8.8: measure, do not estimate). P6.1b,
P8 and P12 inherit a baseline here rather than a guess — a backtester that
reallocates on every rebalance multiplies whatever this costs by the number of
rebalances, and that multiplication should start from a measurement.

No assertion on wall-clock time. A timing assertion fails on a loaded machine
and gets marked flaky rather than fixed (`contributing.md` §17).
"""

from __future__ import annotations

import numpy as np
from pytest_benchmark.fixture import BenchmarkFixture

from qrp.portfolio.black_litterman import posterior_expected_returns
from qrp.portfolio.covariance import Covariance
from qrp.portfolio.hrp import allocate
from tests.portfolio.conftest import EPOCH, SEED

#: A mid-frequency equity universe. Not the S&P 500, and deliberately so: the
#: platform targets seconds-to-days over a research universe, and a 500-name
#: benchmark would measure BLAS rather than the allocator.
UNIVERSE_SIZE = 50

#: Two years of daily observations.
OBSERVATIONS = 504


def _universe() -> tuple[np.ndarray, tuple[str, ...]]:
    """Build a factor-driven returns matrix over the benchmark universe.

    Returns:
        The returns matrix and asset identifiers.
    """
    rng = np.random.default_rng(SEED)
    factors = rng.normal(0.0, 0.01, size=(OBSERVATIONS, 5))
    loadings = rng.normal(0.0, 1.0, size=(5, UNIVERSE_SIZE))
    idiosyncratic = rng.normal(0.0, 0.004, size=(OBSERVATIONS, UNIVERSE_SIZE))
    returns = factors @ loadings + idiosyncratic
    return returns, tuple(f"ASSET_{index:03d}" for index in range(UNIVERSE_SIZE))


def test_ledoit_wolf_estimation(benchmark: BenchmarkFixture) -> None:
    """Shrinkage estimation over the representative universe.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    returns, assets = _universe()

    benchmark(lambda: Covariance.ledoit_wolf(returns, assets, EPOCH))


def test_hrp_allocation(benchmark: BenchmarkFixture) -> None:
    """The full three-stage allocation over the representative universe.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    returns, assets = _universe()
    covariance = Covariance.ledoit_wolf(returns, assets, EPOCH)

    benchmark(lambda: allocate(covariance))


def test_black_litterman_blend(benchmark: BenchmarkFixture) -> None:
    """The posterior blend, which inverts and so scales differently from HRP.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    returns, assets = _universe()
    covariance = Covariance.ledoit_wolf(returns, assets, EPOCH)
    equilibrium = np.full(UNIVERSE_SIZE, 0.04)
    loadings = np.zeros((1, UNIVERSE_SIZE))
    loadings[0, 0] = 1.0
    loadings[0, 1] = -1.0

    benchmark(
        lambda: posterior_expected_returns(
            covariance,
            equilibrium,
            loadings,
            np.array([0.02]),
            np.array([[1e-6]]),
            tau=0.05,
        )
    )
