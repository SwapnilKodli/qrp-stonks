"""Measured cost of the go/no-go statistics, with no budget pinned.

`governance.md` §8.8 pins a performance budget with its invocation **and** its
environment, and `scripts/check_performance_budgets.py` refuses to compare across
machines. **No CI run has ever executed**, so a budget pinned here would carry a
fingerprint nothing has corroborated. The numbers are recorded; no gate reads
them.

PBO is the one worth watching: it is ``C(S, S/2)`` splits, which grows fast in the
path count — 20 splits at six paths, 12,870 at sixteen.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

from pytest_benchmark.fixture import BenchmarkFixture

from qrp.ml.validation import Embargo, LabelHorizon, PathDistribution
from qrp.optimization import (
    NetReturnSeries,
    TrialLedger,
    deflated_sharpe,
    probability_of_backtest_overfitting,
    sharpe_ratio,
)

HORIZON: Final = LabelHorizon(bars=3)
EMBARGO: Final = Embargo(Decimal("0.02"))

#: A deterministic return pattern. No RNG, so a re-run measures the same work.
PATTERN: Final = (Decimal(2), Decimal(-1), Decimal(3), Decimal(-4), Decimal(0))


def _series(periods: int, phase: int) -> NetReturnSeries:
    """Build a net return series of a given length.

    Args:
        periods: How many observations.
        phase: Where in the pattern to start.

    Returns:
        The series.
    """
    return NetReturnSeries(
        values=tuple(
            Decimal("0.004") + Decimal("0.0009") * PATTERN[(index + phase) % 5]
            for index in range(periods)
        ),
        cost_drag=Decimal(0),
        events_delivered=periods,
    )


def _study(size: int) -> object:
    """Build a sealed universe of a given size.

    Args:
        size: How many configurations were evaluated.

    Returns:
        The universe.
    """
    book = TrialLedger()
    for index in range(size):
        book.evaluate(f"config-{index}", _series(250, index % 5))
    return book.seal()


def test_a_five_hundred_trial_study_is_recorded(benchmark: BenchmarkFixture) -> None:
    """The counter's cost across a realistic search.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    benchmark(_study, 500)


def test_deflating_one_sharpe(benchmark: BenchmarkFixture) -> None:
    """DSR over a 500-trial universe and 250 observations.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    universe = _study(500)
    diagnostic = sharpe_ratio(_series(250, 0))

    benchmark(deflated_sharpe, diagnostic, universe)


def test_pbo_over_eight_paths(benchmark: BenchmarkFixture) -> None:
    """``C(8, 4) = 70`` splits across five configurations.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    book = TrialLedger()
    distributions = {}
    for index in range(5):
        name = f"config-{index}"
        book.evaluate(name, _series(250, index % 5))
        distributions[name] = PathDistribution(
            scores=tuple(Decimal(index + step) for step in range(8)),
            horizon=HORIZON,
            embargo=EMBARGO,
        )
    universe = book.seal()

    benchmark(probability_of_backtest_overfitting, distributions, universe)


def test_pbo_over_twelve_paths(benchmark: BenchmarkFixture) -> None:
    """``C(12, 6) = 924`` splits — where the combinatorics start to be felt.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    book = TrialLedger()
    distributions = {}
    for index in range(5):
        name = f"config-{index}"
        book.evaluate(name, _series(250, index % 5))
        distributions[name] = PathDistribution(
            scores=tuple(Decimal(index + step) for step in range(12)),
            horizon=HORIZON,
            embargo=EMBARGO,
        )
    universe = book.seal()

    benchmark(probability_of_backtest_overfitting, distributions, universe)
