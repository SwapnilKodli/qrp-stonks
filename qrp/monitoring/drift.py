"""The Population Stability Index — `architecture.md` §11.1's drift measure.

§11.1 names PSI by name and gives its bands: *< 0.1* is the objective, *0.1 to 0.25*
warns, *> 0.25* pages. This computes it.

The estimator
-------------

Given a **reference** distribution and a **current** one over the same bins:

.. code-block:: text

    PSI = sum over bins of  (current_share - reference_share)
                            * ln(current_share / reference_share)

Symmetric in its two arguments, zero when the distributions agree, and larger the
further apart they are. It is the sum of the two Kullback-Leibler divergences —
the Jeffreys divergence — which is why it is symmetric where KL is not, and why
it has no interpretation as "how surprised the model is".

Where it stops being valid — `skill.md` Core Axiom 5
------------------------------------------------------

* **The bands are conventional, not derived.** 0.1 and 0.25 come from
  credit-scoring practice, on samples of tens of thousands and on features that
  were binned once and never rebinned. `skill.md` §3's low signal-to-noise makes
  them looser than they look: on a few hundred observations PSI is dominated by
  sampling noise and will cross 0.1 on distributions that did not move.
* **It is a measure over `P(X)`, not over `P(y|X)`.** `skill.md` Register entry 7
  is explicit that under structural label delay a supervised detector is
  inapplicable and unsupervised input monitoring is *only a proxy* for the
  conditional drift that actually matters. A feature distribution can shift
  harmlessly, and it can stay put while the relationship it feeds inverts. **PSI
  cannot tell those apart and this module does not claim it can.**
* **It is bin-dependent.** The same two samples give different PSI under
  different bin edges, and a fine binning inflates it. The bins are therefore an
  **input**, never derived here from the data being tested: deriving them from
  the current sample would let the measurement move because the measurement
  changed.
* **An empty reference bin is undefined, not zero.** ``ln(x/0)`` is infinite, and
  the conventional fix — substituting a small constant — makes the result an
  artefact of the constant. This module refuses instead. A reference bin nothing
  fell into means the reference sample cannot say anything about that region, and
  reporting a number there would be inventing evidence.
* **Register entry 7 again:** trigger-happy detectors *"inflate the effective
  trial count (§13) and can discard valid models into transients"*, and the
  platform's stated position is that **detectors are early-warning requests for
  experiments, never triggers for production change**. Nothing here transitions
  anything.

No LLM. `skill.md` Axiom 6.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal

from qrp.core.exceptions import InvariantViolationError

#: The fewest bins a stability index means anything over. **Two.** With one bin
#: every distribution has all its mass in it, so PSI is identically zero and the
#: monitor reports stability about a comparison it did not make.
MIN_BINS = 2


@dataclass(frozen=True, slots=True)
class Histogram:
    """Counts over a fixed set of bins.

    Attributes:
        bins: The bin labels, in order. **Supplied, never derived here** — see
            the bin-dependence note in this module's docstring.
        counts: One count per bin, non-negative.

    Raises:
        InvariantViolationError: If there are fewer than :data:`MIN_BINS` bins,
            if the labels and counts disagree in length, if a label repeats, if a
            count is negative, or if the total is zero.
    """

    bins: tuple[str, ...]
    counts: tuple[int, ...]

    def __post_init__(self) -> None:
        """Validate the histogram.

        Raises:
            InvariantViolationError: If the shape or the counts are invalid.
        """
        if len(self.bins) < MIN_BINS:
            raise InvariantViolationError(
                f"a stability index needs at least {MIN_BINS} bins; got "
                f"{len(self.bins)}. With one bin every distribution puts all its "
                f"mass there, so PSI is identically zero -- the monitor would "
                f"report stability about a comparison it never made."
            )
        if len(self.bins) != len(self.counts):
            raise InvariantViolationError(
                f"the histogram has {len(self.bins)} bin labels and "
                f"{len(self.counts)} counts."
            )
        if len(set(self.bins)) != len(self.bins):
            raise InvariantViolationError(
                f"the histogram repeats a bin label: "
                f"{sorted({name for name in self.bins if self.bins.count(name) > 1})}. "
                f"Two bins under one name cannot be aligned against a reference."
            )
        if any(count < 0 for count in self.counts):
            raise InvariantViolationError(
                f"a bin count cannot be negative; got {list(self.counts)}."
            )
        if self.total == 0:
            raise InvariantViolationError(
                "the histogram is empty. A distribution over no observations is "
                "not a flat one; it is an absent measurement."
            )

    @property
    def total(self) -> int:
        """Return how many observations the histogram covers.

        Returns:
            The sum of the counts.
        """
        return sum(self.counts)

    @property
    def shares(self) -> tuple[Decimal, ...]:
        """Return the share of the sample in each bin.

        Returns:
            One fraction per bin, summing to one.
        """
        size = Decimal(self.total)
        return tuple(Decimal(count) / size for count in self.counts)


@dataclass(frozen=True, slots=True)
class StabilityIndex:
    """A PSI reading with everything needed to read it honestly.

    Attributes:
        value: The index. Zero when the distributions agree.
        bins: How many bins it was computed over. **Carried because PSI is
            bin-dependent**: the same two samples give a different index under a
            different binning, and a figure quoted without its binning is not
            comparable to another one.
        reference_observations: How large the reference sample was.
        current_observations: How large the current one was.
        contributions: The per-bin contribution, in bin order, so a reader can
            see *which* part of the distribution moved rather than only that
            something did.
    """

    value: Decimal
    bins: int
    reference_observations: int
    current_observations: int
    contributions: tuple[tuple[str, Decimal], ...]

    @property
    def smallest_sample(self) -> int:
        """Return the smaller of the two sample sizes.

        The one that governs how noisy the index is. `skill.md` §3's low
        signal-to-noise means a few hundred observations will cross the 0.1 band
        on distributions that did not move.

        Returns:
            The smaller sample size.
        """
        return min(self.reference_observations, self.current_observations)

    @property
    def largest_contributor(self) -> tuple[str, Decimal]:
        """Return the bin that moved the index most.

        Returns:
            ``(bin label, contribution)`` for the largest contribution.
        """
        return max(self.contributions, key=lambda item: item[1])


def population_stability_index(
    reference: Histogram, current: Histogram
) -> StabilityIndex:
    """Compute PSI between a reference distribution and a current one.

    Args:
        reference: The distribution the model was fitted or validated on.
        current: The distribution being monitored.

    Returns:
        The index, with its binning and both sample sizes attached.

    Raises:
        InvariantViolationError: If the two histograms do not share bins, or if
            a **reference** bin is empty. An empty reference bin makes the
            logarithm infinite, and the conventional fix -- substituting a small
            constant -- makes the answer a property of the constant rather than
            of the data. Refusing says the reference sample has nothing to say
            about that region, which is true.
    """
    if reference.bins != current.bins:
        raise InvariantViolationError(
            f"the two histograms are binned differently: reference "
            f"{list(reference.bins)}, current {list(current.bins)}. PSI is a "
            f"per-bin sum, so misaligned bins would compare one region of the "
            f"distribution against another and report the difference as drift."
        )
    empty = sorted(
        name
        for name, count in zip(reference.bins, reference.counts, strict=True)
        if count == 0
    )
    if empty:
        raise InvariantViolationError(
            f"these reference bins are empty: {empty}. PSI divides by the "
            f"reference share, so an empty bin makes the term infinite. The "
            f"usual fix -- substituting a small constant -- makes the index a "
            f"property of that constant; refusing says what is actually true, "
            f"which is that the reference sample cannot speak about this region."
        )
    contributions: list[tuple[str, Decimal]] = []
    total = Decimal(0)
    for name, expected, observed in zip(
        reference.bins, reference.shares, current.shares, strict=True
    ):
        if observed == 0:
            # A current bin that emptied contributes the limit of
            # (0 - e) * ln(0 / e), which is zero: the term vanishes faster than
            # the logarithm diverges. Computed as zero rather than skipped, so
            # the bin still appears in the contributions.
            contribution = Decimal(0)
        else:
            contribution = (observed - expected) * Decimal(
                str(math.log(float(observed / expected)))
            )
        contributions.append((name, contribution))
        total += contribution
    return StabilityIndex(
        value=total,
        bins=len(reference.bins),
        reference_observations=reference.total,
        current_observations=current.total,
        contributions=tuple(contributions),
    )
