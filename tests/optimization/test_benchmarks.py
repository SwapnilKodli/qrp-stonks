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

from qrp.ml.validation import (
    BlockBootstrap,
    BlockLength,
    Embargo,
    LabelHorizon,
    PathDistribution,
)
from qrp.optimization import (
    Benchmark,
    Leverage,
    NetReturnSeries,
    RuinThreshold,
    TrialLedger,
    aligned_returns,
    deflated_sharpe,
    drawdown_distribution,
    probability_of_backtest_overfitting,
    reality_check,
    ruin_distribution,
    sharpe_ratio,
    simulate,
    superior_predictive_ability,
)

HORIZON: Final = LabelHorizon(bars=3)
EMBARGO: Final = Embargo(Decimal("0.02"))
_BLOCK: Final = BlockLength(
    bars=5, threshold=Decimal("0.2"), measured_autocorrelation=Decimal("0.5")
)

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


def _stress_series(periods: int, phase: int = 0) -> NetReturnSeries:
    """Build a volatile deterministic series for the resampling benchmarks.

    The pattern has eight elements while the block length is five, so a resample
    is not a rotation of a period of the series and its mean actually varies --
    which the five-element pattern used by the P8.3a benchmarks does not do.

    Args:
        periods: How many observations.
        phase: Where in the pattern to start.

    Returns:
        The series.
    """
    shape = (
        Decimal("0.02"),
        Decimal("-0.05"),
        Decimal("0.01"),
        Decimal("-0.03"),
        Decimal("0.04"),
        Decimal("-0.06"),
        Decimal("0.015"),
        Decimal("-0.02"),
    )
    return NetReturnSeries(
        values=tuple(
            shape[(index + phase) % len(shape)] * (Decimal(1) + Decimal(phase) / 20)
            for index in range(periods)
        ),
        cost_drag=Decimal(0),
        events_delivered=periods,
    )


def _matrix(configurations: int, periods: int) -> tuple[object, object]:
    """Build a study and its checked return matrix.

    Args:
        configurations: How many configurations the study evaluated.
        periods: Observations per series.

    Returns:
        ``(matrix, universe)``.
    """
    book = TrialLedger()
    series: dict[str, NetReturnSeries] = {}
    for index in range(configurations):
        name = f"config-{index}"
        series[name] = _stress_series(periods, index % 8)
        book.evaluate(name, series[name])
    universe = book.seal()
    benchmark = Benchmark(
        name="cash (zero return, costlessly held)",
        returns=tuple(Decimal(0) for _ in range(periods)),
    )
    return aligned_returns(series, universe, benchmark), universe


def test_the_series_consistency_check(benchmark: BenchmarkFixture) -> None:
    """Re-scoring twenty configurations against the ledger.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    benchmark(_matrix, 20, 250)


def test_the_reality_check(benchmark: BenchmarkFixture) -> None:
    """White's test over 20 configurations, 250 periods, 500 resamples.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    matrix, universe = _matrix(20, 250)
    bootstrap = BlockBootstrap(block=_BLOCK, resamples=500)

    benchmark(reality_check, matrix, bootstrap, universe)


def test_superior_predictive_ability(benchmark: BenchmarkFixture) -> None:
    """Hansen's test on the same inputs, so the two are comparable.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    matrix, universe = _matrix(20, 250)
    bootstrap = BlockBootstrap(block=_BLOCK, resamples=500)

    benchmark(superior_predictive_ability, matrix, bootstrap, universe)


def test_the_monte_carlo(benchmark: BenchmarkFixture) -> None:
    """One thousand simulated paths over 250 observations.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    series = _stress_series(250)
    bootstrap = BlockBootstrap(block=_BLOCK, resamples=1000)

    benchmark(simulate, series, bootstrap)


def test_the_drawdown_and_ruin_distributions(benchmark: BenchmarkFixture) -> None:
    """Compounding and measuring one thousand paths.

    Args:
        benchmark: pytest-benchmark's fixture.
    """
    paths = simulate(_stress_series(250), BlockBootstrap(block=_BLOCK, resamples=1000))
    leverage = Leverage(value=Decimal(2))
    threshold = RuinThreshold(fraction=Decimal("0.5"))

    def _measure() -> None:
        drawdown_distribution(paths, leverage)
        ruin_distribution(paths, threshold, leverage)

    benchmark(_measure)
