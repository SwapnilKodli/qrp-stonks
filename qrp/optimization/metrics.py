"""The t-statistic and the Deflated Sharpe Ratio — neither constructible alone.

Every type here takes a :class:`~qrp.optimization.trials.TrialUniverse` as a
**required field with no default**. `skill.md` §13: *"always report the metric
alongside the number of trials that produced it."* `architecture.md` §4.15 makes
the trial count *"a first-class, non-optional output"*, and non-optional is a
property of a type signature, not of a review checklist.

The t-statistic hurdle
----------------------

Harvey, Liu & Zhu (2016), *"…and the Cross-Section of Expected Returns"*, *Review
of Financial Studies* 29(1): 5-68: *"a newly discovered factor needs to clear a
much higher hurdle, with a t-ratio greater than 3.0… we argue that most claimed
research findings in financial economics are likely false."*

The hurdle is **3.0 and is not configurable** — see
:data:`~qrp.optimization.gates.T_STATISTIC_HURDLE`. It is cited, not chosen.

The Deflated Sharpe Ratio
-------------------------

Bailey & López de Prado (2014), *"The Deflated Sharpe Ratio: Correcting for
Selection Bias, Backtest Overfitting, and Non-Normality"*, *Journal of Portfolio
Management* 40(5): 94-107. Two steps.

**One — the expected maximum Sharpe under the null.** If ``N`` independent trials
all have zero true Sharpe, the *best* of them still looks good. Its expected
value is

.. code-block:: text

    SR* = sqrt(V[SR_n]) * ( (1 - g) * Z^-1(1 - 1/N) + g * Z^-1(1 - 1/(N*e)) )

with ``g`` the Euler-Mascheroni constant, ``Z^-1`` the standard normal quantile,
and ``V[SR_n]`` the **variance across the trial Sharpes**. The variance is why
this is not merely a function of ``N``: five hundred nearly identical
configurations searched less of the space than five very different ones, and the
deflation should say so.

**Two — the probability the observed Sharpe beats it**, corrected for skewness,
kurtosis and sample length:

.. code-block:: text

    DSR = Z( (SR - SR*) * sqrt(T - 1)
             / sqrt(1 - g3*SR + (g4 - 1)/4 * SR^2) )

``g3`` is skewness and ``g4`` is kurtosis **not** in excess form. Negative skew
and fat tails both *raise* the denominator, lowering DSR — which is the correct
direction, because `skill.md` §3 says financial returns have both and a Gaussian
Sharpe overstates them.

Assumptions, and where this stops being valid — `skill.md` Core Axiom 5
------------------------------------------------------------------------

* **The trials are treated as independent draws.** They are not. A grid search
  over a smooth parameter surface produces highly correlated Sharpes, so the true
  effective number of independent trials is smaller than ``N`` and DSR is
  **conservative** — it rejects too often, not too rarely. That is the safe
  direction and it is still a misstatement of the number.
* **The returns are IID within a trial.** They are not: `skill.md` §3 makes them
  volatility-clustered and serially correlated. Serial correlation inflates the
  raw Sharpe before deflation ever runs, and nothing here removes it.
* **The moments are estimated, not known.** At short ``T`` the kurtosis estimate
  is itself extremely noisy — it is a fourth moment — so the correction it drives
  is noisy. Below a few hundred observations the deflation carries real estimation
  error of its own.
* **Non-normality is corrected only to fourth order.** The Gaussian-limit
  argument behind the standard error is asymptotic; a sample with a handful of
  extreme observations is not in the regime where a skew/kurtosis correction
  recovers the right answer.
* **The null is a zero-Sharpe world.** It answers *"could this have come from
  nothing, given the search?"*, not *"will it persist?"* `skill.md` §1 and
  Register entry 2 (McLean & Pontiff) make decay the separate question DSR is
  silent about.
* **It stops working entirely when the trial count is wrong.** Everything above
  is second-order next to that, which is why :mod:`qrp.optimization.trials`
  exists and why the count cannot be passed as an integer.

Conventions
-----------

Sharpe is **per-observation, not annualised**, and the standard deviation uses
ddof = 1, so ``t = SR·√T`` holds exactly. See
:mod:`qrp.optimization.returns` for why annualising here would be a silent error.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from statistics import NormalDist
from typing import Final

from qrp.core.exceptions import InvariantViolationError
from qrp.optimization.returns import SharpeDiagnostic
from qrp.optimization.trials import TrialUniverse

#: The Euler-Mascheroni constant, as it appears in Bailey & López de Prado's
#: expected-maximum expression.
EULER_MASCHERONI: Final = 0.5772156649015329

#: The standard normal distribution. Constructed once: ``NormalDist.inv_cdf``
#: implements Wichura's AS 241, which is deterministic and stateless, so a shared
#: instance carries no cross-call coupling.
_STANDARD_NORMAL: Final = NormalDist()


@dataclass(frozen=True, slots=True)
class TStatistic:
    """The t-statistic of the mean return, carrying the search that produced it.

    ``t = SR · √T``, the t-ratio of the sample mean against a zero null, which is
    the quantity Harvey, Liu & Zhu set the 3.0 hurdle on.

    The universe is a **required field**. A t of 3.2 from one pre-registered
    hypothesis and a t of 3.2 selected from five hundred are not the same
    evidence, and the entire argument of Harvey, Liu & Zhu is that reporting the
    second without the first is how most of the published cross-section got
    there.

    Attributes:
        value: The t-ratio.
        observations: The sample length it was computed over.
        universe: Every trial the study ran.
    """

    value: Decimal
    observations: int
    universe: TrialUniverse


@dataclass(frozen=True, slots=True)
class DeflatedSharpe:
    """The Deflated Sharpe Ratio: a probability, not a ratio.

    Attributes:
        value: ``P(true Sharpe > 0)`` given the search, in ``[0, 1]``. Despite
            the name it is **not** a Sharpe ratio and must never be compared to
            one; the acceptance threshold for it is a probability.
        observed_sharpe: The undeflated ratio, carried so a report can show both.
        expected_maximum: ``SR*`` — what the best of this many trials would look
            like if every one of them had no edge at all.
        universe: Every trial the study ran. **Required.**
    """

    value: Decimal
    observed_sharpe: Decimal
    expected_maximum: Decimal
    universe: TrialUniverse


def expected_maximum_sharpe(trial_count: int, sharpe_variance: Decimal) -> Decimal:
    """Return ``SR*``, the expected best Sharpe of ``N`` trials with no edge.

    At ``N = 1`` this is exactly **zero** and the variance is never consulted:
    with no selection there is no selection bias, and the Deflated Sharpe reduces
    to the Probabilistic Sharpe Ratio against a zero benchmark. That is not a
    special case bolted on — it is what the expression means, and evaluating the
    closed form at ``N = 1`` would ask for ``Z^-1(0)``.

    Args:
        trial_count: How many configurations the study evaluated.
        sharpe_variance: The variance across the trial Sharpes.

    Returns:
        The expected maximum Sharpe under the null.

    Raises:
        InvariantViolationError: If the trial count is below one, or if the
            variance is negative.
    """
    if trial_count < 1:
        raise InvariantViolationError(
            f"the expected maximum Sharpe needs at least one trial; got "
            f"{trial_count}. A study that evaluated nothing has no maximum."
        )
    if sharpe_variance < 0:
        raise InvariantViolationError(
            f"a variance cannot be negative; got {sharpe_variance}."
        )
    if trial_count == 1:
        return Decimal(0)
    trials = float(trial_count)
    first = _STANDARD_NORMAL.inv_cdf(1.0 - 1.0 / trials)
    second = _STANDARD_NORMAL.inv_cdf(1.0 - 1.0 / (trials * math.e))
    scale = math.sqrt(float(sharpe_variance))
    weighted = (1.0 - EULER_MASCHERONI) * first + EULER_MASCHERONI * second
    return Decimal(str(scale * weighted))


def t_statistic(sharpe: SharpeDiagnostic, universe: TrialUniverse) -> TStatistic:
    """Compute the t-ratio of the mean return, against the study that found it.

    Args:
        sharpe: The raw diagnostic.
        universe: Every trial the study ran. There is no overload without it.

    Returns:
        The t-statistic, carrying its trial universe.
    """
    root = Decimal(sharpe.observations).sqrt()
    return TStatistic(
        value=sharpe.value * root,
        observations=sharpe.observations,
        universe=universe,
    )


def deflated_sharpe(
    sharpe: SharpeDiagnostic, universe: TrialUniverse
) -> DeflatedSharpe:
    """Deflate a Sharpe by the search that produced it.

    Args:
        sharpe: The raw diagnostic, with its skewness and kurtosis.
        universe: Every trial the study ran. There is no overload without it,
            and no integer count to pass in its place.

    Returns:
        The deflated ratio: a probability in ``[0, 1]``.

    Raises:
        InvariantViolationError: If the non-normality correction's variance term
            is not positive. That happens on strongly positively skewed returns
            with low kurtosis, where the fourth-order expansion behind the
            Sharpe's standard error has left the region it is valid in. Returning
            a probability from a negative variance would present the estimator's
            breakdown as a result.
    """
    expected = (
        Decimal(0)
        if universe.count == 1
        else expected_maximum_sharpe(universe.count, universe.sharpe_variance)
    )
    observed = float(sharpe.value)
    skewness = float(sharpe.skewness)
    kurtosis = float(sharpe.kurtosis)
    variance = 1.0 - skewness * observed + (kurtosis - 1.0) / 4.0 * observed**2
    if variance <= 0.0:
        raise InvariantViolationError(
            f"the Sharpe's estimated variance term is {variance:.6f}, which is "
            f"not positive, so the Deflated Sharpe is undefined for this sample. "
            f"The term 1 - skew*SR + (kurtosis-1)/4 * SR^2 comes from a "
            f"fourth-order expansion of the Sharpe's standard error (Bailey & "
            f"Lopez de Prado 2014); at skew {skewness:.4f}, kurtosis "
            f"{kurtosis:.4f} and Sharpe {observed:.4f} the expansion has left "
            f"the region it is valid in. skill.md Axiom 5: report where a method "
            f"stops working rather than returning a number from outside it."
        )
    numerator = (observed - float(expected)) * math.sqrt(sharpe.observations - 1)
    return DeflatedSharpe(
        value=Decimal(str(_STANDARD_NORMAL.cdf(numerator / math.sqrt(variance)))),
        observed_sharpe=sharpe.value,
        expected_maximum=expected,
        universe=universe,
    )
