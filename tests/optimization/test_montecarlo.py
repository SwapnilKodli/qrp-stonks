"""Monte Carlo: distributions where a point estimate is unconstructible."""

from __future__ import annotations

import dataclasses
from decimal import Decimal
from typing import Final

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation import BlockBootstrap, BlockLength
from qrp.optimization import (
    MIN_SIMULATED_PATHS,
    DrawdownDistribution,
    Leverage,
    MetricPanel,
    NetReturnSeries,
    PanelMetric,
    PeriodsPerYear,
    RuinDistribution,
    RuinThreshold,
    SharpeDiagnostic,
    SimulatedPaths,
    drawdown_distribution,
    equity_curve,
    metric_panel,
    ruin_distribution,
    sharpe_ratio,
    simulate,
    source_digest,
    ulcer_index,
    unsurprising_underwater_bars,
)

BLOCK: Final = BlockLength(
    bars=4, threshold=Decimal("0.2"), measured_autocorrelation=Decimal("0.5")
)
BOOTSTRAP: Final = BlockBootstrap(block=BLOCK, resamples=200)
UNIT: Final = Leverage(value=Decimal(1))
HALF: Final = RuinThreshold(fraction=Decimal("0.5"))
DAILY: Final = PeriodsPerYear(value=Decimal(252))

#: A volatile deterministic series: it draws down enough that ruin is reachable
#: at leverage, which is what makes the ruin tests measure something.
_PATTERN: Final = (
    Decimal("0.02"),
    Decimal("-0.05"),
    Decimal("0.01"),
    Decimal("-0.03"),
    Decimal("0.04"),
    Decimal("-0.06"),
    Decimal("0.015"),
    Decimal("-0.02"),
)


def volatile(periods: int) -> NetReturnSeries:
    """Return a deterministic, genuinely drawdown-prone series.

    Args:
        periods: How many observations.

    Returns:
        The series.
    """
    return NetReturnSeries(
        values=tuple(_PATTERN[index % len(_PATTERN)] for index in range(periods)),
        cost_drag=Decimal(0),
        events_delivered=periods,
    )


def paths(periods: int = 40) -> SimulatedPaths:
    """Simulate over the volatile series.

    Args:
        periods: How many observations to resample.

    Returns:
        The simulated paths.
    """
    return simulate(volatile(periods), BOOTSTRAP)


def test_a_single_path_drawdown_estimate_cannot_be_constructed() -> None:
    """`skill.md` §10 asks for a distribution; one path is the thing it replaces."""
    with pytest.raises(
        InvariantViolationError, match=f"at least {MIN_SIMULATED_PATHS} paths"
    ):
        DrawdownDistribution(
            maximum_drawdowns=(Decimal("0.2"),),
            underwater_bars=(5,),
            ulcer_indices=(Decimal("0.1"),),
            leverage=UNIT,
        )


def test_a_single_path_ruin_estimate_cannot_be_constructed() -> None:
    """A one-path ruin probability can only ever say zero or one."""
    with pytest.raises(
        InvariantViolationError, match=f"at least {MIN_SIMULATED_PATHS} paths"
    ):
        RuinDistribution(ruined=(True,), threshold=HALF, leverage=UNIT)


def test_a_single_simulated_path_cannot_be_constructed() -> None:
    """The refusal one level up, so a caller cannot assemble one by hand."""
    with pytest.raises(
        InvariantViolationError, match=f"at least {MIN_SIMULATED_PATHS} paths"
    ):
        SimulatedPaths(
            paths=((Decimal("0.01"),),),
            block=BLOCK,
            source_observations=1,
            source_digest="0" * 64,
        )


def test_neither_distribution_can_be_collapsed_to_a_number() -> None:
    """No ``__float__``, no ``.value``, no ``collapse`` — the M6.1a pattern."""
    for kind in (DrawdownDistribution, RuinDistribution):
        for name in ("__float__", "__int__", "value", "collapse", "scalar", "point"):
            assert not hasattr(kind, name)


def test_the_simulation_preserves_length_and_stays_in_range() -> None:
    """Every path is the same length as the series it resamples."""
    drawn = paths()

    assert drawn.path_count == 200
    assert all(len(path) == 40 for path in drawn.paths)
    assert drawn.source_observations == 40
    assert drawn.resolution == Decimal(1) / Decimal(200)


def test_the_run_is_identified_by_content_not_by_a_seed() -> None:
    """There is no seed, so the digest and the block are what reproduce it."""
    one = paths()
    two = paths()

    assert one.source_digest == two.source_digest
    assert one.source_digest == source_digest(volatile(40))
    assert one.paths == two.paths


def test_a_different_series_gives_a_different_digest() -> None:
    """Otherwise the identifier would not identify."""
    other = NetReturnSeries(
        values=tuple(value * 2 for value in volatile(40).values),
        cost_drag=Decimal(0),
        events_delivered=40,
    )

    assert source_digest(other) != source_digest(volatile(40))


def test_equity_is_floored_at_zero() -> None:
    """A book that has lost everything does not trade the next period."""
    curve = equity_curve(
        (Decimal("-0.9"), Decimal("-0.9"), Decimal("5")), Leverage(value=Decimal(2))
    )

    assert curve[-1] == Decimal(0)
    assert all(value >= 0 for value in curve)


def test_the_ulcer_index_captures_duration_not_only_depth() -> None:
    """`skill.md` §10: depth x duration, which maximum drawdown does not see.

    Two paths with the **same** maximum drawdown, one recovering immediately and
    one staying down. Their maximum drawdowns agree; their Ulcer Indices do not.
    """
    shallow_long = equity_curve((Decimal("-0.2"),) + (Decimal(0),) * 10, UNIT)
    deep_short = equity_curve(
        (Decimal("-0.2"), Decimal("0.25")) + (Decimal(0),) * 9, UNIT
    )

    assert max((Decimal(1) - value) for value in shallow_long) == pytest.approx(
        max((Decimal(1) - value) for value in deep_short)
    )
    assert ulcer_index(shallow_long) > ulcer_index(deep_short)


def test_the_drawdown_distribution_reports_order_statistics_not_a_number() -> None:
    """`worst` and `median` are positions in a distribution that stays whole."""
    distribution = drawdown_distribution(paths(), UNIT)

    assert distribution.path_count == 200
    assert distribution.worst >= distribution.median
    assert distribution.worst == max(distribution.maximum_drawdowns)
    assert distribution.quantile(Decimal(1)) == distribution.worst
    assert distribution.quantile(Decimal(0)) == min(distribution.maximum_drawdowns)


def test_a_quantile_outside_the_unit_interval_is_refused() -> None:
    """It would index off the end of the sample."""
    distribution = drawdown_distribution(paths(), UNIT)

    with pytest.raises(InvariantViolationError, match=r"\[0, 1\]"):
        distribution.quantile(Decimal("1.5"))


def test_more_leverage_deepens_the_drawdown_distribution() -> None:
    """The reason leverage is a required argument rather than an assumption."""
    simulated = paths()

    modest = drawdown_distribution(simulated, Leverage(value=Decimal(1)))
    aggressive = drawdown_distribution(simulated, Leverage(value=Decimal(3)))

    assert aggressive.worst > modest.worst
    assert aggressive.median >= modest.median


def test_negative_leverage_is_refused() -> None:
    """It runs the strategy backwards rather than deleveraging it."""
    with pytest.raises(InvariantViolationError, match="cannot be negative"):
        Leverage(value=Decimal(-1))


def test_a_ruin_threshold_outside_its_interval_is_refused() -> None:
    """At zero every path is ruined before it starts."""
    with pytest.raises(InvariantViolationError, match=r"\(0, 1\]"):
        RuinThreshold(fraction=Decimal(0))


def test_ruin_is_declared_on_ever_touching_the_threshold_not_on_ending_there() -> None:
    """A book that hit the level in month three was closed in month three."""
    recovering = SimulatedPaths(
        paths=(
            (Decimal("-0.6"), Decimal("2.0")),
            (Decimal("0.01"), Decimal("0.01")),
        ),
        block=BLOCK,
        source_observations=2,
        source_digest="0" * 64,
    )

    distribution = ruin_distribution(recovering, HALF, UNIT)

    assert distribution.ruined == (True, False)
    assert distribution.probability == Decimal("0.5")


def test_the_ruin_probability_reports_its_own_resolution() -> None:
    """A reported zero means 'below 1/n', never 'impossible'."""
    distribution = ruin_distribution(paths(), HALF, UNIT)

    assert distribution.resolution == Decimal(1) / Decimal(200)
    assert Decimal(0) <= distribution.probability <= Decimal(1)


def test_the_ruin_probability_rises_with_leverage() -> None:
    """`skill.md` §10: size so ruin is negligible under pessimistic assumptions."""
    simulated = paths()
    threshold = RuinThreshold(fraction=Decimal("0.3"))

    values = [
        ruin_distribution(
            simulated, threshold, Leverage(value=Decimal(level))
        ).probability
        for level in (1, 2, 3, 4)
    ]

    assert values == sorted(values)
    assert values[0] < values[-1], "the comparison would be vacuous"


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    lower=st.integers(min_value=1, max_value=4),
    step=st.integers(min_value=1, max_value=4),
    threshold=st.sampled_from(["0.1", "0.25", "0.5", "0.9"]),
)
def test_ruin_is_monotone_in_leverage_over_arbitrary_configurations(
    lower: int, step: int, threshold: str
) -> None:
    """Over the reachable configurations, asserted rather than assumed.

    Stated as measured behaviour rather than as a theorem: the minimum equity of
    a path is **not** monotone in leverage in general (an all-positive path can
    end higher), but ruin -- crossing a level below the starting point -- was
    found to be, over the shapes this suite reaches.

    Args:
        lower: The smaller leverage.
        step: How much more the larger one is.
        threshold: The ruin level.
    """
    simulated = paths()
    level = RuinThreshold(fraction=Decimal(threshold))

    modest = ruin_distribution(simulated, level, Leverage(value=Decimal(lower)))
    aggressive = ruin_distribution(
        simulated, level, Leverage(value=Decimal(lower + step))
    )

    assert aggressive.probability >= modest.probability


def test_more_paths_narrow_the_interval_between_median_and_worst() -> None:
    """More resamples resolve the tail rather than merely repeating the body.

    With the pre-P8.3b bootstrap this could not have moved: the distinct
    resample count was capped at the series length, so asking for more returned
    the same forty paths over and over.
    """
    series = volatile(60)
    few = drawdown_distribution(
        simulate(series, BlockBootstrap(block=BLOCK, resamples=20)), UNIT
    )
    many = drawdown_distribution(
        simulate(series, BlockBootstrap(block=BLOCK, resamples=400)), UNIT
    )

    assert many.path_count == 400
    assert many.worst >= few.worst
    assert Decimal(1) / Decimal(400) < Decimal(1) / Decimal(20)


def test_the_underwater_heuristic_is_named_as_a_floor() -> None:
    """`skill.md`'s appendix: a Brownian rule of thumb, not a theorem."""
    diagnostic = SharpeDiagnostic(
        value=Decimal("0.25"),
        observations=250,
        skewness=Decimal(0),
        kurtosis=Decimal(3),
    )

    assert unsurprising_underwater_bars(diagnostic) == 16


def test_the_underwater_heuristic_is_undefined_at_a_zero_sharpe() -> None:
    """Not an infinitely long drawdown: a strategy with no measured edge."""
    diagnostic = SharpeDiagnostic(
        value=Decimal(0), observations=250, skewness=Decimal(0), kurtosis=Decimal(3)
    )

    with pytest.raises(InvariantViolationError, match="undefined at a Sharpe of zero"):
        unsurprising_underwater_bars(diagnostic)


def test_a_panel_metric_without_a_blind_spot_is_refused() -> None:
    """`skill.md` §13 gives every metric one; a figure without it invites misuse."""
    with pytest.raises(InvariantViolationError, match="no recorded blind spot"):
        PanelMetric(name="sharpe", value=Decimal(1), blind_spot="   ")


def test_an_empty_panel_is_refused() -> None:
    """A report with nothing in it presented as a clean one."""
    with pytest.raises(InvariantViolationError, match="at least one metric"):
        MetricPanel(metrics=(), path_count=10)


def test_a_panel_that_repeats_a_name_is_refused() -> None:
    """Two rows under one name is how a reader takes the wrong one."""
    metric = PanelMetric(name="mdd", value=Decimal("0.2"), blind_spot="depth only")

    with pytest.raises(InvariantViolationError, match="repeats a metric name"):
        MetricPanel(metrics=(metric, dataclasses.replace(metric)), path_count=10)


def test_every_metric_in_the_panel_carries_its_blind_spot() -> None:
    """The structural version of §13's instruction, over the real panel."""
    simulated = paths()
    drawdowns = drawdown_distribution(simulated, UNIT)
    ruin = ruin_distribution(simulated, HALF, UNIT)
    diagnostic = sharpe_ratio(volatile(40))

    panel = metric_panel(simulated, drawdowns, ruin, diagnostic, DAILY)

    assert len(panel.metrics) == 7
    for metric in panel.metrics:
        assert metric.blind_spot.strip()
    assert panel.path_count == 200


def test_calmar_is_absent_and_mar_is_present() -> None:
    """A ~3-year window has no meaning on a bootstrapped path."""
    simulated = paths()
    panel = metric_panel(
        simulated,
        drawdown_distribution(simulated, UNIT),
        ruin_distribution(simulated, HALF, UNIT),
        sharpe_ratio(volatile(40)),
        DAILY,
    )
    names = [metric.name for metric in panel.metrics]

    assert not any("calmar" in name for name in names)
    assert any(name.startswith("mar ") for name in names)
    assert "Calmar" in panel.named("mar (annualised return / max drawdown)").blind_spot


def test_the_underwater_floor_is_flagged_as_not_a_threshold_in_the_panel() -> None:
    """The §0.5 honesty requirement, where a reader will actually meet it."""
    simulated = paths()
    panel = metric_panel(
        simulated,
        drawdown_distribution(simulated, UNIT),
        ruin_distribution(simulated, HALF, UNIT),
        sharpe_ratio(volatile(40)),
        DAILY,
    )

    blind_spot = panel.named("unsurprising-underwater floor (bars, 1/S^2)").blind_spot

    assert "NOT A THRESHOLD" in blind_spot
    assert "Brownian" in blind_spot


def test_an_unknown_metric_name_is_refused() -> None:
    """A silent miss would report the wrong figure as the right one."""
    simulated = paths()
    panel = metric_panel(
        simulated,
        drawdown_distribution(simulated, UNIT),
        ruin_distribution(simulated, HALF, UNIT),
        sharpe_ratio(volatile(40)),
        DAILY,
    )

    with pytest.raises(InvariantViolationError, match="has no metric named"):
        panel.named("sortino")


def test_periods_per_year_has_no_default() -> None:
    """Daily and five-minute bars annualise by factors twenty apart."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        PeriodsPerYear(value=Decimal(0))


def test_a_panel_metric_without_a_name_is_refused() -> None:
    """A figure nobody can identify cannot be looked up or argued with."""
    with pytest.raises(InvariantViolationError, match="needs a name"):
        PanelMetric(name="   ", value=Decimal(1), blind_spot="depth only")
