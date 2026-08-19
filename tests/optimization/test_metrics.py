"""The t-statistic and the Deflated Sharpe, neither constructible without a count."""

from __future__ import annotations

import dataclasses
import inspect
from collections.abc import Callable
from decimal import Decimal

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.backtesting.golden import ReferenceRun
from qrp.core.exceptions import InvariantViolationError
from qrp.optimization import (
    DeflatedSharpe,
    NetReturnSeries,
    SharpeDiagnostic,
    TrialLedger,
    TrialUniverse,
    TStatistic,
    deflated_sharpe,
    expected_maximum_sharpe,
    net_of_cost,
    sharpe_ratio,
    t_statistic,
)
from tests.optimization.conftest import CAPITAL, wave


def study_of(size: int, run: ReferenceRun) -> TrialUniverse:
    """Build a universe of a chosen size whose Sharpe dispersion is fixed.

    The five phases of :func:`~tests.optimization.conftest.wave` repeat, so the
    set of distinct trial Sharpes — and therefore ``V[SR_n]`` — is nearly
    constant as the study grows. That is what isolates the trial **count** as the
    thing being varied; with a dispersion that drifted, a falling Deflated Sharpe
    would not say which input moved it.

    Args:
        size: How many configurations the study evaluated.
        run: The event-driven run.

    Returns:
        The sealed universe.
    """
    book = TrialLedger()
    for index in range(size):
        book.evaluate(
            f"config-{index}",
            net_of_cost(
                wave(len(run.rows), Decimal("0.003"), Decimal("0.0009"), index % 5),
                run,
                CAPITAL,
            ),
        )
    return book.seal()


def test_neither_metric_can_be_constructed_without_a_universe() -> None:
    """The structural claim of T2, on both types."""
    for metric in (TStatistic, DeflatedSharpe):
        names = [field.name for field in dataclasses.fields(metric)]
        assert "universe" in names
        assert all(
            field.default is dataclasses.MISSING
            and field.default_factory is dataclasses.MISSING
            for field in dataclasses.fields(metric)
        )

    # Bound through a permissive alias: writing the incomplete call literally
    # would be a static error, and silencing it is forbidden. The runtime
    # signature is what is under test.
    construct: Callable[..., object] = TStatistic
    with pytest.raises(TypeError, match="universe"):
        construct(value=Decimal(4), observations=40)


def test_neither_constructor_offers_a_universe_free_overload() -> None:
    """A required field is defeated by a factory that fills it in."""
    for function in (t_statistic, deflated_sharpe):
        parameters = inspect.signature(function).parameters
        assert list(parameters) == ["sharpe", "universe"]
        assert parameters["universe"].default is inspect.Parameter.empty


def test_the_t_statistic_is_the_sharpe_times_root_t(
    series: NetReturnSeries, universe: TrialUniverse
) -> None:
    """``t = SR·√T`` holds exactly because both use ddof = 1.

    Args:
        series: A net return series.
        universe: A sealed universe.
    """
    diagnostic = sharpe_ratio(series)

    statistic = t_statistic(diagnostic, universe)

    assert statistic.value == diagnostic.value * Decimal(diagnostic.observations).sqrt()
    assert statistic.observations == diagnostic.observations
    assert statistic.universe is universe


def test_the_expected_maximum_is_zero_at_one_trial() -> None:
    """No selection, no selection bias — and no ``Z^-1(0)`` to evaluate."""
    assert expected_maximum_sharpe(1, Decimal("0.04")) == Decimal(0)
    assert expected_maximum_sharpe(1, Decimal(0)) == Decimal(0)


def test_the_expected_maximum_rises_with_the_trial_count() -> None:
    """The whole mechanism: the best of many looks good for free."""
    variance = Decimal("0.04")
    values = [expected_maximum_sharpe(n, variance) for n in (1, 2, 5, 50, 500, 5000)]

    assert values == sorted(values)
    assert values[0] < values[-1]


def test_the_expected_maximum_rises_with_the_search_dispersion() -> None:
    """Five very different configurations searched more than five near-identical."""
    narrow = expected_maximum_sharpe(100, Decimal("0.01"))
    wide = expected_maximum_sharpe(100, Decimal("0.25"))

    assert wide > narrow


def test_a_study_of_no_trials_has_no_expected_maximum() -> None:
    """A study that evaluated nothing has no maximum to expect."""
    with pytest.raises(InvariantViolationError, match="at least one trial"):
        expected_maximum_sharpe(0, Decimal("0.04"))


def test_a_negative_variance_is_refused() -> None:
    """It would be square-rooted."""
    with pytest.raises(InvariantViolationError, match="cannot be negative"):
        expected_maximum_sharpe(10, Decimal("-0.01"))


def test_the_deflated_sharpe_falls_as_the_trial_count_rises(
    series: NetReturnSeries, run: ReferenceRun
) -> None:
    """The property `contributing.md` §9 item 6 names: omitting trials inflates.

    Args:
        series: The candidate's returns, held constant.
        run: The event-driven run.
    """
    diagnostic = sharpe_ratio(series)
    values = [
        deflated_sharpe(diagnostic, study_of(size, run)).value
        for size in (1, 10, 50, 200)
    ]

    assert values == sorted(values, reverse=True)
    assert values[0] > values[-1]


def test_the_raw_sharpe_does_not_move_while_the_deflated_one_does(
    series: NetReturnSeries, run: ReferenceRun
) -> None:
    """Which is exactly why the raw one cannot be the thing a gate reads.

    Args:
        series: The candidate's returns, held constant.
        run: The event-driven run.
    """
    diagnostic = sharpe_ratio(series)

    one = deflated_sharpe(diagnostic, study_of(1, run))
    many = deflated_sharpe(diagnostic, study_of(200, run))

    assert one.observed_sharpe == many.observed_sharpe == diagnostic.value
    assert one.expected_maximum == Decimal(0)
    assert many.expected_maximum > one.expected_maximum
    assert many.value < one.value


def test_the_deflated_sharpe_is_a_probability(
    series: NetReturnSeries, universe: TrialUniverse
) -> None:
    """Not a ratio, despite the name.

    Args:
        series: A net return series.
        universe: A sealed universe.
    """
    value = deflated_sharpe(sharpe_ratio(series), universe).value

    assert Decimal(0) <= value <= Decimal(1)


def test_negative_skew_lowers_the_deflated_sharpe(run: ReferenceRun) -> None:
    """`skill.md` §3: returns are negatively skewed, and it should cost them.

    Measured against a **single-trial** universe, so the expected maximum is zero
    and the candidate is above it. That is the regime the direction is stated in:
    the corrections widen the standard error, which pushes the probability toward
    one half — down for a candidate that beats the expected maximum and up for one
    that does not. Asserting a direction without fixing which side of ``SR*`` the
    candidate sits on would be asserting an artefact.

    Args:
        run: The event-driven run.
    """
    universe = study_of(1, run)
    symmetric = SharpeDiagnostic(
        value=Decimal("0.3"), observations=250, skewness=Decimal(0), kurtosis=Decimal(3)
    )
    skewed = dataclasses.replace(symmetric, skewness=Decimal("-2"))

    assert deflated_sharpe(symmetric, universe).value > Decimal("0.5")
    assert (
        deflated_sharpe(skewed, universe).value
        < deflated_sharpe(symmetric, universe).value
    )


def test_fat_tails_lower_the_deflated_sharpe(run: ReferenceRun) -> None:
    """The other half of the non-normality correction, in the same regime.

    Args:
        run: The event-driven run.
    """
    universe = study_of(1, run)
    gaussian = SharpeDiagnostic(
        value=Decimal("0.3"), observations=250, skewness=Decimal(0), kurtosis=Decimal(3)
    )
    fat = dataclasses.replace(gaussian, kurtosis=Decimal(12))

    assert (
        deflated_sharpe(fat, universe).value < deflated_sharpe(gaussian, universe).value
    )


def test_a_longer_sample_raises_the_deflated_sharpe(run: ReferenceRun) -> None:
    """Sample length is the third correction, and it runs the other way.

    Args:
        run: The event-driven run.
    """
    universe = study_of(1, run)
    short = SharpeDiagnostic(
        value=Decimal("0.3"), observations=30, skewness=Decimal(0), kurtosis=Decimal(3)
    )
    long = dataclasses.replace(short, observations=2000)

    assert (
        deflated_sharpe(long, universe).value > deflated_sharpe(short, universe).value
    )


def test_a_candidate_below_the_expected_maximum_is_deflated_below_one_half(
    run: ReferenceRun,
) -> None:
    """The other side of the same mechanism, asserted so the regime is explicit.

    A Sharpe selected from a study whose expected maximum under the null is
    higher than it is evidence of nothing, and the probability says so.

    Args:
        run: The event-driven run.
    """
    universe = study_of(200, run)
    diagnostic = SharpeDiagnostic(
        value=Decimal("0.02"),
        observations=250,
        skewness=Decimal(0),
        kurtosis=Decimal(3),
    )

    result = deflated_sharpe(diagnostic, universe)

    assert result.expected_maximum > diagnostic.value
    assert result.value < Decimal("0.5")


def test_the_estimator_refuses_the_sample_it_is_invalid_on(
    universe: TrialUniverse,
) -> None:
    """`skill.md` Axiom 5: report where the method stops, do not extrapolate it.

    Strong positive skew with low kurtosis drives the variance term negative, and
    the fourth-order expansion behind the Sharpe's standard error has left the
    region it is valid in.

    Args:
        universe: A sealed universe.
    """
    invalid = SharpeDiagnostic(
        value=Decimal("0.9"),
        observations=250,
        skewness=Decimal("4"),
        kurtosis=Decimal("1.2"),
    )

    with pytest.raises(InvariantViolationError, match="not positive"):
        deflated_sharpe(invalid, universe)


def test_the_deflated_sharpe_carries_the_universe_it_deflated_by(
    series: NetReturnSeries, universe: TrialUniverse
) -> None:
    """`skill.md` §13: the metric travels with the trial count.

    Args:
        series: A net return series.
        universe: A sealed universe.
    """
    result = deflated_sharpe(sharpe_ratio(series), universe)

    assert result.universe is universe
    assert result.universe.count == 3


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    smaller=st.integers(min_value=1, max_value=200),
    step=st.integers(min_value=1, max_value=500),
    variance=st.integers(min_value=1, max_value=10_000),
)
def test_the_expected_maximum_is_monotone_in_the_trial_count(
    smaller: int, step: int, variance: int
) -> None:
    """Over arbitrary counts, with the dispersion held fixed.

    Args:
        smaller: The smaller trial count.
        step: How many more trials the larger study ran.
        variance: The trial-Sharpe variance, in units of 1e-4.
    """
    dispersion = Decimal(variance) / Decimal(10000)

    assert expected_maximum_sharpe(smaller + step, dispersion) >= (
        expected_maximum_sharpe(smaller, dispersion)
    )


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    sharpe=st.integers(min_value=-80, max_value=80),
    observations=st.integers(min_value=2, max_value=5000),
    skewness=st.integers(min_value=-15, max_value=15),
    kurtosis=st.integers(min_value=15, max_value=200),
)
def test_the_deflated_sharpe_is_always_a_probability(
    sharpe: int, observations: int, skewness: int, kurtosis: int
) -> None:
    """It is a normal CDF value, and must never leave ``[0, 1]``.

    Args:
        sharpe: The raw ratio, in units of 1e-2.
        observations: Sample length.
        skewness: Third moment, in units of 1e-1.
        kurtosis: Fourth moment, in units of 1e-1.
    """
    diagnostic = SharpeDiagnostic(
        value=Decimal(sharpe) / Decimal(100),
        observations=observations,
        skewness=Decimal(skewness) / Decimal(10),
        kurtosis=Decimal(kurtosis) / Decimal(10),
    )
    book = TrialLedger()
    book.evaluate(
        "one",
        NetReturnSeries(
            values=wave(12, Decimal("0.004"), Decimal("0.0009"), 0),
            cost_drag=Decimal(0),
            events_delivered=12,
        ),
    )

    try:
        value = deflated_sharpe(diagnostic, book.seal()).value
    except InvariantViolationError:
        return

    assert Decimal(0) <= value <= Decimal(1)
