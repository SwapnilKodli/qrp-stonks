"""The EVT tail: fit, monotonicity, and the conditions under which it stops working."""

from __future__ import annotations

import math
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.risk.evt import (
    GeneralisedParetoTail,
    TailFraction,
    fit_generalised_pareto,
    probability_weighted_moments,
)
from qrp.risk.measures import ConfidenceLevel, LossSample

KNOWN_AT: Final = datetime(2026, 1, 1, tzinfo=UTC)
DECILE: Final = TailFraction(Decimal("0.10"))


def _pareto_losses(count: int, alpha: float) -> LossSample:
    """Build a deterministic Pareto-tailed sample by inverting its CDF.

    No RNG: the sample is the exact quantile function evaluated on an even grid,
    so the fit is reproducible and a failure is a failure of the estimator rather
    than of a seed.

    Args:
        count: Number of scenarios.
        alpha: Pareto tail index. Lower means heavier.

    Returns:
        The loss sample.
    """
    return LossSample(
        losses=tuple(
            Decimal(str((1.0 - (index + 0.5) / count) ** (-1.0 / alpha)))
            for index in range(count)
        ),
        available_ts=KNOWN_AT,
    )


def test_the_fit_recovers_a_known_pareto_shape() -> None:
    """A Pareto(alpha) tail has GPD shape ``1/alpha``; the fit finds it.

    The check that the estimator estimates something, rather than merely
    returning numbers of the right type.
    """
    fitted = fit_generalised_pareto(_pareto_losses(20_000, alpha=3.0), DECILE)

    assert abs(float(fitted.shape) - 1 / 3) < 0.05


def test_a_heavier_tail_fits_a_larger_shape() -> None:
    """Ordering is recovered: alpha 2 is heavier than alpha 4."""
    heavy = fit_generalised_pareto(_pareto_losses(20_000, alpha=2.0), DECILE)
    light = fit_generalised_pareto(_pareto_losses(20_000, alpha=4.0), DECILE)

    assert heavy.shape > light.shape


@settings(max_examples=50, deadline=None)
@given(
    level=st.decimals(min_value=Decimal("0.991"), max_value=Decimal("0.9995"), places=4)
)
def test_expected_shortfall_is_monotone_in_the_confidence_level(level: Decimal) -> None:
    """A stricter level can never report a smaller shortfall.

    The monotonicity theory requires: expected shortfall is an average over a
    nested, shrinking tail, so tightening the level can only move the average up.

    Args:
        level: The confidence level, inside the fitted 10% tail.
    """
    fitted = fit_generalised_pareto(_pareto_losses(5_000, alpha=3.0), DECILE)
    looser = ConfidenceLevel(Decimal("0.99"))
    stricter = ConfidenceLevel(level)

    assert fitted.expected_shortfall(stricter) >= fitted.expected_shortfall(looser)


def test_expected_shortfall_exceeds_the_quantile_it_averages_beyond() -> None:
    """ES is a mean over the region past VaR, so it cannot sit below it."""
    fitted = fit_generalised_pareto(_pareto_losses(5_000, alpha=3.0), DECILE)
    level = ConfidenceLevel(Decimal("0.99"))

    assert fitted.expected_shortfall(level) > fitted.value_at_risk(level)


def test_the_fit_refuses_a_level_below_its_own_threshold() -> None:
    """Below the threshold the GPD says nothing, and it says so."""
    fitted = fit_generalised_pareto(_pareto_losses(5_000, alpha=3.0), DECILE)

    with pytest.raises(
        InvariantViolationError, match="sits BELOW the fitted threshold"
    ):
        fitted.value_at_risk(ConfidenceLevel(Decimal("0.50")))


def test_an_infinite_mean_tail_refuses_to_report_a_shortfall() -> None:
    """`skill.md` Axiom 5: a condition under which the method stops working.

    A GPD shape at or above one has no finite mean, so expected shortfall does
    not exist. A number here would be an artefact of the closed form.
    """
    infinite = GeneralisedParetoTail(
        threshold=Decimal(1),
        scale=Decimal(1),
        shape=Decimal("1.2"),
        exceedance_rate=Decimal("0.1"),
        excess_count=100,
    )

    with pytest.raises(InvariantViolationError, match="INFINITE MEAN"):
        infinite.expected_shortfall(ConfidenceLevel(Decimal("0.99")))


def test_a_shape_just_below_one_still_reports() -> None:
    """The negative control for the boundary: 0.99 is finite and answers."""
    finite = GeneralisedParetoTail(
        threshold=Decimal(1),
        scale=Decimal(1),
        shape=Decimal("0.99"),
        exceedance_rate=Decimal("0.1"),
        excess_count=100,
    )

    assert finite.expected_shortfall(ConfidenceLevel(Decimal("0.99"))) > 0


def test_the_gumbel_limit_is_reached_rather_than_dividing_by_zero() -> None:
    """An exactly-zero shape is the exponential limit form, not an error."""
    gumbel = GeneralisedParetoTail(
        threshold=Decimal(1),
        scale=Decimal(2),
        shape=Decimal(0),
        exceedance_rate=Decimal("0.1"),
        excess_count=100,
    )
    level = ConfidenceLevel(Decimal("0.99"))

    expected = 1.0 - 2.0 * math.log(0.01 / 0.1)
    assert abs(float(gumbel.value_at_risk(level)) - expected) < 1e-9


def test_too_few_excesses_is_reported_not_fitted() -> None:
    """One point identifies no scale, and a fabricated fit would be worse."""
    sample = LossSample(
        losses=tuple(Decimal(index) for index in range(10)), available_ts=KNOWN_AT
    )

    with pytest.raises(InvariantViolationError, match="at least two are needed"):
        fit_generalised_pareto(sample, DECILE)


def test_a_constant_tail_is_reported_not_fitted() -> None:
    """A degenerate sample has no identifiable shape."""
    sample = LossSample(losses=(Decimal(5),) * 100, available_ts=KNOWN_AT)

    with pytest.raises(InvariantViolationError, match="degenerate sample"):
        fit_generalised_pareto(sample, DECILE)


def test_the_fit_records_how_many_observations_it_rests_on() -> None:
    """Eleven points and eleven thousand are not the same claim."""
    fitted = fit_generalised_pareto(_pareto_losses(1_000, alpha=3.0), DECILE)

    assert fitted.excess_count == 100
    assert fitted.exceedance_rate == Decimal("0.1")


@pytest.mark.parametrize("value", ["0", "1", "-0.1", "1.5"])
def test_a_tail_fraction_outside_the_unit_interval_is_refused(value: str) -> None:
    """At zero there is nothing to fit; at one the tail is the whole sample.

    Args:
        value: The rejected fraction.
    """
    with pytest.raises(InvariantViolationError, match="strictly inside"):
        TailFraction(Decimal(value))


def test_a_non_positive_scale_is_refused() -> None:
    """A failed fit must not be constructible as a flat tail."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        GeneralisedParetoTail(
            threshold=Decimal(1),
            scale=Decimal(0),
            shape=Decimal("0.3"),
            exceedance_rate=Decimal("0.1"),
            excess_count=100,
        )


@pytest.mark.parametrize("rate", ["0", "1.5"])
def test_an_impossible_exceedance_rate_is_refused(rate: str) -> None:
    """The rate is a probability and must lie in ``(0, 1]``.

    Args:
        rate: The rejected rate.
    """
    with pytest.raises(InvariantViolationError, match="exceedance rate"):
        GeneralisedParetoTail(
            threshold=Decimal(1),
            scale=Decimal(1),
            shape=Decimal("0.3"),
            exceedance_rate=Decimal(rate),
            excess_count=100,
        )


def test_a_tighter_fraction_selects_a_higher_threshold() -> None:
    """The bias-variance trade the module docstring describes, observed."""
    sample = _pareto_losses(20_000, alpha=3.0)
    wide = fit_generalised_pareto(sample, TailFraction(Decimal("0.20")))
    tight = fit_generalised_pareto(sample, TailFraction(Decimal("0.02")))

    assert tight.threshold > wide.threshold
    assert tight.excess_count < wide.excess_count


def test_the_moment_estimator_refuses_descending_excesses() -> None:
    """The precondition is load-bearing, and the guard that enforces it fires.

    Chebyshev's sum inequality makes ``2*a1 < a0`` for ascending excesses, which
    is what keeps the scale positive. The same numbers descending reverse it and
    the closed form would return a **negative scale** — a well-typed,
    plausible-looking, wrong fit. It is refused instead.
    """
    ascending = [Decimal(value) for value in (0, 0, 0, 0, 1, 2, 3, 50)]
    shape, scale = probability_weighted_moments(ascending)

    assert scale > 0
    assert shape > 0

    with pytest.raises(InvariantViolationError, match="not ascending"):
        probability_weighted_moments(list(reversed(ascending)))


def test_the_moment_estimator_is_the_arithmetic_the_docstring_states() -> None:
    """Hosking & Wallis (1987), recomputed here rather than trusted."""
    excesses = [Decimal(value) for value in (1, 2, 4, 8)]
    size = len(excesses)
    a0 = float(sum(excesses)) / size
    a1 = (
        sum(
            float(value) * (1.0 - (index + 1 - 0.35) / size)
            for index, value in enumerate(excesses)
        )
        / size
    )
    denominator = a0 - 2.0 * a1

    shape, scale = probability_weighted_moments(excesses)

    assert shape == -(a0 / denominator - 2.0)
    assert scale == 2.0 * a0 * a1 / denominator
