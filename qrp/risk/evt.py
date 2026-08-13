"""Extreme Value Theory tails: a Generalised Pareto fit above a threshold.

`skill.md` §10: *"do not rely on the estimated covariance in the tail"*, and
*"returns are fat-tailed; use EVT or empirical tails"*. `skill.md` §3 adds that
returns are negatively skewed and volatility-clustered, so any Gaussian closed
form understates precisely the region a risk budget is about.

The empirical estimator in :mod:`qrp.risk.measures` is exact where observations
exist and mute where they do not: with 1000 scenarios there is nothing at all
beyond the 99.9th percentile. EVT is what extends the tail past the last
observation, and this module is the *only* place a parametric assumption enters
the risk package.

The estimator
-------------

**Generalised Pareto**, fitted to threshold excesses by **probability-weighted
moments** (Hosking & Wallis 1987). PWM is closed-form: no optimiser, no starting
value, no convergence failure to handle at a risk boundary, and Hosking & Wallis
report it comparable or superior to maximum likelihood at the small excess
counts a tail actually supplies. That property — small-sample behaviour — is why
it is chosen here rather than for convenience.

Threshold selection
-------------------

**A fixed upper-tail fraction of the order statistics.** The basis is DuMouchel
(1983), who recommends taking the upper 10% of the sample as the tail region for
stable-law and Pareto-type tail estimation; the fraction is a *parameter of that
method*, so it is **configured with no default** rather than chosen here
(`governance.md` §9; §0.4 of this milestone).

The alternative, a mean-residual-life plot, requires a human to read a graph and
pick the point where it goes linear. That is not mechanisable, not reproducible
across operators, and cannot be pinned in configuration, so it is rejected — not
because it is worse statistics, but because it is not a *rule*.

When this stops working
-----------------------

`skill.md` Core Axiom 5 requires stating the conditions under which a method
fails. For this one:

* **The excesses must be approximately independent.** Volatility clustering
  (`skill.md` §3) violates this directly: extremes arrive in bursts, so the
  effective sample is smaller than the excess count suggests and the fitted tail
  is **too thin** during exactly the episode it is needed for. The honest
  mitigation is declustering the sample *before* it reaches this module.
* **The threshold trades bias against variance.** Too low and the
  Pickands-Balkema-de Haan limit has not bitten, so the fit is biased. Too high
  and there are too few excesses, so it is noisy. The 10% rule is a defensible
  midpoint, not an optimum.
* **A shape parameter at or above one means an infinite mean**, and expected
  shortfall does not exist. :meth:`GeneralisedParetoTail.expected_shortfall`
  raises rather than returning a number, because a finite figure there would be
  an arithmetic artefact presented as a risk estimate.
* **It is a stationarity assumption.** A structural break — a new market regime,
  a changed instrument universe — is not slow drift the fit absorbs; it makes the
  sample a mixture of two populations, and nothing in the fit can detect that.

Floats, deliberately
--------------------

The fit needs fractional powers, which ``Decimal`` does not do exactly anyway.
The arithmetic is done in ``float`` and the result returned as ``Decimal``, so
the boundary is explicit rather than a silent ``float`` leaking through a
``Decimal`` API. Money is never a ``float`` here; these are dimensionless
parameters and a fitted quantile.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from qrp.core.exceptions import InvariantViolationError
from qrp.risk.measures import ConfidenceLevel, LossSample


@dataclass(frozen=True, slots=True)
class TailFraction:
    """The share of the sample treated as the tail region.

    A **method parameter**, not a risk limit — but still configured with no
    default, because it decides how much data the tail estimate rests on.

    Attributes:
        value: The fraction, in ``(0, 1)``.

    Raises:
        InvariantViolationError: If outside that interval.
    """

    value: Decimal

    def __post_init__(self) -> None:
        """Refuse a fraction outside ``(0, 1)``.

        Raises:
            InvariantViolationError: If not strictly inside the unit interval.
        """
        if not (Decimal(0) < self.value < Decimal(1)):
            raise InvariantViolationError(
                f"a tail fraction must lie strictly inside (0, 1); got "
                f"{self.value}. At zero there are no excesses to fit and at one "
                f"the 'tail' is the whole sample, which is not a tail."
            )


@dataclass(frozen=True, slots=True)
class GeneralisedParetoTail:
    """A fitted GPD tail: threshold, scale, shape, and the exceedance rate.

    Parameterisation ``F(y) = 1 - (1 + shape * y / scale) ** (-1 / shape)`` for
    excesses ``y = x - threshold > 0``, the standard form in which ``shape > 0``
    is the heavy-tailed (Frechet) domain that financial losses inhabit.

    Attributes:
        threshold: The level above which the fit applies.
        scale: The GPD scale, strictly positive.
        shape: The GPD shape. Positive means heavy-tailed.
        exceedance_rate: Fraction of the original sample above the threshold.
        excess_count: How many observations the fit rests on. Carried because a
            tail estimate from eleven points and one from eleven thousand are not
            the same claim, and the number must survive to the report.

    Raises:
        InvariantViolationError: If the scale is not strictly positive or the
            exceedance rate is outside ``(0, 1]``.
    """

    threshold: Decimal
    scale: Decimal
    shape: Decimal
    exceedance_rate: Decimal
    excess_count: int

    def __post_init__(self) -> None:
        """Validate the fitted parameters.

        Raises:
            InvariantViolationError: If the scale or exceedance rate is invalid.
        """
        if self.scale <= 0:
            raise InvariantViolationError(
                f"a GPD scale must be strictly positive; got {self.scale}. A "
                f"non-positive scale is not a flat tail, it is a failed fit, and "
                f"returning it would let a broken estimate bind a budget."
            )
        if not (Decimal(0) < self.exceedance_rate <= Decimal(1)):
            raise InvariantViolationError(
                f"the exceedance rate must lie in (0, 1]; got {self.exceedance_rate}."
            )

    def value_at_risk(self, level: ConfidenceLevel) -> Decimal:
        """Return the fitted quantile at a confidence level.

        ``u + (scale / shape) * ((tail_prob / exceedance_rate) ** -shape - 1)``,
        the standard EVT quantile (Embrechts, Klueppelberg & Mikosch 1997).

        This is a **diagnostic**, exactly as the empirical VaR is: it is the input
        :meth:`expected_shortfall` needs, not a bindable measure.
        :class:`~qrp.risk.limits.CVaRBudget` accepts only a
        :class:`~qrp.risk.measures.CoherentRiskMeasure`, and no path here reaches
        one.

        Args:
            level: The confidence level. Must sit inside the fitted tail.

        Returns:
            The fitted loss quantile.

        Raises:
            InvariantViolationError: If the level is below the threshold's own
                exceedance level, where the fit says nothing.
        """
        tail_probability = float(level.tail_probability)
        rate = float(self.exceedance_rate)
        if tail_probability >= rate:
            raise InvariantViolationError(
                f"confidence level {level.value} sits BELOW the fitted threshold: "
                f"its tail probability {level.tail_probability} is not smaller "
                f"than the exceedance rate {self.exceedance_rate}. The GPD fit "
                f"describes the region above the threshold only, and evaluating "
                f"it below there would extrapolate a tail model into the body of "
                f"the distribution where it was never fitted."
            )
        shape = float(self.shape)
        scale = float(self.scale)
        ratio = tail_probability / rate
        if shape == 0.0:
            # Gumbel limit: the shape -> 0 form is exponential, not a division
            # by zero. Reached only on an exactly-zero fitted shape.
            excess = -scale * math.log(ratio)
        else:
            excess = (scale / shape) * (ratio**-shape - 1.0)
        return self.threshold + Decimal(str(excess))

    def expected_shortfall(self, level: ConfidenceLevel) -> Decimal:
        """Return the fitted expected shortfall at a confidence level.

        ``ES = VaR / (1 - shape) + (scale - shape * threshold) / (1 - shape)``,
        the closed form for the GPD (Embrechts et al. 1997, §6.5).

        Args:
            level: The confidence level. Must sit inside the fitted tail.

        Returns:
            The fitted expected shortfall.

        Raises:
            InvariantViolationError: If the fitted shape is at or above one, in
                which case the tail has **infinite mean** and expected shortfall
                does not exist. A number returned here would be an arithmetic
                artefact wearing the name of a risk estimate.
        """
        if self.shape >= 1:
            raise InvariantViolationError(
                f"the fitted GPD shape is {self.shape}, at or above one, so the "
                f"tail has INFINITE MEAN and expected shortfall does not exist. "
                f"skill.md Axiom 5: this is one of the conditions under which the "
                f"method stops working, and it is reported rather than papered "
                f"over. A finite figure here would be an artefact of the formula, "
                f"not an estimate of anything."
            )
        quantile = self.value_at_risk(level)
        denominator = Decimal(1) - self.shape
        return (quantile + self.scale - self.shape * self.threshold) / denominator


def probability_weighted_moments(excesses: Sequence[Decimal]) -> tuple[float, float]:
    """Return the GPD ``(shape, scale)`` from ascending threshold excesses.

    Hosking & Wallis (1987), stated in the module docstring. Extracted from
    :func:`fit_generalised_pareto` so its precondition has somewhere to be
    checked and somewhere to be tested from: the guard below is reachable, and
    ``tests/risk/test_evt.py`` fires it.

    **The precondition is that the excesses are sorted ascending**, and it is
    load-bearing rather than stylistic. The weights ``1 - p_i`` decrease in
    ``i``, so Chebyshev's sum inequality gives ``2*a1 < a0`` for any ascending
    sequence — which is exactly what makes the denominator positive and the scale
    feasible. Hand the same numbers in descending order and the inequality
    reverses, the denominator goes negative, and the estimator returns a negative
    scale: a well-typed, plausible-looking, wrong fit.

    Args:
        excesses: Threshold excesses, **sorted ascending**, at least two, not all
            zero.

    Returns:
        The GPD shape and scale.

    Raises:
        InvariantViolationError: If the resulting parameters are infeasible,
            which for ascending input cannot happen and therefore means the
            precondition was violated.
    """
    size = len(excesses)
    a0 = float(sum(excesses, Decimal(0))) / size
    a1 = (
        sum(
            float(value) * (1.0 - (index + 1 - 0.35) / size)
            for index, value in enumerate(excesses)
        )
        / size
    )
    denominator = a0 - 2.0 * a1
    if denominator <= 0.0:
        raise InvariantViolationError(
            f"the probability-weighted moment denominator (a0 - 2*a1) is "
            f"{denominator}, which is not positive. For excesses sorted ASCENDING "
            f"Chebyshev's sum inequality makes it strictly positive, so this "
            f"means the input was not ascending — or was degenerate enough for "
            f"floating point to collapse the difference. Either way the fit is "
            f"not identifiable, and returning the negative scale the formula "
            f"would produce would be a plausible-looking wrong tail."
        )
    return -(a0 / denominator - 2.0), 2.0 * a0 * a1 / denominator


def fit_generalised_pareto(
    sample: LossSample, fraction: TailFraction
) -> GeneralisedParetoTail:
    """Fit a GPD to the upper tail of a loss sample by probability-weighted moments.

    Threshold selection is the fixed upper-fraction rule described in the module
    docstring (DuMouchel 1983). The estimator is Hosking & Wallis (1987):

    ``a0 = mean(y)``, ``a1 = mean(y_i * (1 - p_i))`` with ``p_i = (i - 0.35) / m``
    over excesses sorted ascending, then ``k = a0 / (a0 - 2 a1) - 2`` and
    ``scale = 2 a0 a1 / (a0 - 2 a1)``, with the GPD shape being ``-k``.

    Args:
        sample: The scenario losses.
        fraction: The share of the sample treated as the tail.

    Returns:
        The fitted tail.

    Raises:
        InvariantViolationError: If the chosen fraction yields fewer than two
            excesses, or if every excess is identical. Both are degenerate
            samples on which no scale is identifiable, and both are reported
            rather than returning a fabricated fit.
    """
    ordered = sorted(sample.losses, reverse=True)
    count = int(Decimal(sample.size) * fraction.value)
    if count < 2:
        raise InvariantViolationError(
            f"a tail fraction of {fraction.value} over {sample.size} scenarios "
            f"selects {count} excess(es); at least two are needed to identify a "
            f"scale. Either the sample is too small for EVT or the fraction is "
            f"too tight — both are the caller's to fix, and inventing a fit from "
            f"one point would be the more dangerous answer."
        )
    threshold = ordered[count]
    excesses = sorted(value - threshold for value in ordered[:count])
    total = sum(excesses, Decimal(0))
    if total <= 0:
        raise InvariantViolationError(
            f"every one of the {count} selected excesses is zero: the sample is "
            f"constant at and above the threshold {threshold}, so no tail shape "
            f"is identifiable. A degenerate sample must be reported, not fitted."
        )

    shape, scale = probability_weighted_moments(excesses)
    return GeneralisedParetoTail(
        threshold=threshold,
        scale=Decimal(str(scale)),
        shape=Decimal(str(shape)),
        exceedance_rate=Decimal(count) / Decimal(sample.size),
        excess_count=len(excesses),
    )
