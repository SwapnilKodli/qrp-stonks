"""The Probability of Backtest Overfitting, by Combinatorially Symmetric CV.

Bailey, Borwein, López de Prado & Zhu (2017), *"The Probability of Backtest
Overfitting"*, *Journal of Computational Finance* 20(4): 39-69. `skill.md` §11
states the quantity in one line: **the probability that the in-sample best is
below-median out-of-sample.** A high PBO says the selection procedure is picking
noise, and it says so without needing to know which strategy is real.

The procedure
-------------

Given ``N`` configurations each scored on the same ``S`` out-of-sample paths:

1. Take every way of splitting the ``S`` paths into an in-sample half and an
   out-of-sample half — ``C(S, S/2)`` of them. Both a split and its mirror are
   enumerated: the two assign different roles to the same halves, so they are
   distinct trials of the selection procedure, not a double count.
2. In each split, pick the configuration with the best in-sample mean.
3. Find that configuration's rank among all ``N`` out-of-sample, worst first, and
   form the relative rank ``ω = rank / (N + 1)``.
4. PBO is the fraction of splits in which the pick landed **at or below the
   median** — Bailey et al. write this as ``P(λ ≤ 0)`` for the logit
   ``λ = ln(ω / (1 - ω))``, and since the logit crosses zero exactly at
   ``ω = 1/2`` and is monotone, the test is applied directly to ``ω``. Taking a
   logarithm to compare its sign would add a rounding step and answer the same
   question.

Why the paths and not the calendar
-----------------------------------

Bailey et al. partition the *observation* axis. This implementation partitions
the **CPCV paths** produced by :class:`~qrp.ml.validation.CombinatorialPurgedCV`,
which are already purged and embargoed combinations of the observation axis. The
difference is stated because it is real: the paths overlap in the underlying
data, so they are less independent than ``S`` disjoint calendar blocks would be,
and PBO computed this way is correspondingly **less able to distinguish** a good
selection procedure from a lucky one. It errs toward the middle rather than
toward optimism, and the alternative — re-partitioning raw observations here —
would rebuild the purging machinery `roadmap.md` M8.2 already built, in a package
that must not own it.

Where it stops working — `skill.md` Core Axiom 5
--------------------------------------------------

* **Resolution is ``1 / C(S, S/2)``.** At the minimum of four paths that is one
  sixth: a PBO of 0.17 and a PBO of 0.33 are one split apart. The count is
  reported so the number is never read at more precision than it has.
* **It measures the selection procedure, not the strategy.** A study of one
  configuration has no selection to measure and is refused.
* **It assumes the configurations are comparable** — same paths, same periods,
  same costs. Different universes scored on the same path indices produce a
  number that means nothing.
* **Ties are broken by configuration name.** With many identical configurations
  the winner is determined by that tie-break rather than by performance, and PBO
  degenerates toward the rank of whichever name sorts last.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations
from math import comb

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation import PathDistribution
from qrp.optimization.trials import TrialUniverse

#: The fewest CPCV paths a PBO may be computed from. **Four.** Two paths admit
#: only ``C(2, 1) = 2`` splits, which are mirror images, so PBO could take only
#: the values 0, 1/2 and 1 — three outcomes dressed as a probability. Four is
#: the smallest even count that gives more than one split per direction.
MIN_CSCV_PATHS = 4

#: The fewest configurations. **Two.** With one, the in-sample best is the only
#: candidate and its out-of-sample rank is always the same, so PBO reports a
#: constant. There is no selection to measure.
MIN_CONFIGURATIONS = 2


@dataclass(frozen=True, slots=True)
class BacktestOverfitting:
    """A PBO figure with the evidence it rests on attached.

    Attributes:
        value: The probability, in ``[0, 1]``.
        path_count: How many CPCV paths were partitioned — ``S``.
        combination_count: How many splits were evaluated — ``C(S, S/2)``. This
            is the reciprocal of the figure's resolution.
        configuration_count: How many configurations competed — ``N``.
        universe: Every trial the study ran. **Required**, like every other
            metric in this package.
    """

    value: Decimal
    path_count: int
    combination_count: int
    configuration_count: int
    universe: TrialUniverse


def _mean(scores: tuple[Decimal, ...], positions: tuple[int, ...]) -> Decimal:
    """Return the mean of the scores at the given positions.

    Args:
        scores: One score per path.
        positions: Which paths to average over.

    Returns:
        The mean.
    """
    return sum((scores[position] for position in positions), Decimal(0)) / Decimal(
        len(positions)
    )


def probability_of_backtest_overfitting(
    distributions: Mapping[str, PathDistribution], universe: TrialUniverse
) -> BacktestOverfitting:
    """Compute PBO by CSCV over a study's CPCV path distributions.

    Args:
        distributions: One :class:`~qrp.ml.validation.PathDistribution` per
            configuration, keyed by the same configuration name the trial ledger
            recorded. All must hold the same number of paths.
        universe: Every trial the study ran. Every key above must name one of
            them, so the PBO and the trial count cannot describe different
            searches.

    Returns:
        The PBO, with the path, split and configuration counts it consumed.

    Raises:
        InvariantViolationError: If fewer than :data:`MIN_CONFIGURATIONS`
            configurations; if any configuration is not a recorded trial; if the
            distributions differ in path count; or if the path count is odd or
            below :data:`MIN_CSCV_PATHS`.
    """
    names = tuple(sorted(distributions))
    if len(names) < MIN_CONFIGURATIONS:
        raise InvariantViolationError(
            f"PBO needs at least {MIN_CONFIGURATIONS} configurations to choose "
            f"between; got {len(names)}. PBO measures whether the SELECTION "
            f"procedure picks noise, and there is no selection among one "
            f"candidate -- a number returned here would describe nothing and "
            f"would be read as a clean bill of health."
        )
    recorded = {trial.configuration for trial in universe.trials}
    unknown = tuple(name for name in names if name not in recorded)
    if unknown:
        raise InvariantViolationError(
            f"these configurations have path distributions but were never "
            f"recorded as trials: {unknown}. architecture.md 4.15 makes the "
            f"trial count a first-class output; a PBO computed over "
            f"configurations the ledger never saw would be reported next to a "
            f"trial count describing a different search."
        )
    counts = {name: distributions[name].path_count for name in names}
    if len(set(counts.values())) != 1:
        raise InvariantViolationError(
            f"the path distributions differ in length: {counts}. CSCV partitions "
            f"one shared set of paths, so configurations scored on different "
            f"numbers of paths cannot be ranked against each other."
        )
    paths = counts[names[0]]
    if paths % 2 or paths < MIN_CSCV_PATHS:
        raise InvariantViolationError(
            f"CSCV needs an even number of paths, at least {MIN_CSCV_PATHS}; got "
            f"{paths}. The partition is into two halves of equal size, and at "
            f"two paths the only splits are mirror images -- so PBO could take "
            f"only the values 0, 1/2 and 1, which is three outcomes wearing the "
            f"shape of a probability. Refusing is not a limitation of this "
            f"implementation; a number from {paths} paths would not support the "
            f"decision it would be used for."
        )
    scores = {name: distributions[name].scores for name in names}
    positions = tuple(range(paths))
    half = paths // 2
    total = comb(paths, half)
    below_median = 0
    for in_sample in combinations(positions, half):
        out_of_sample = tuple(
            position for position in positions if position not in in_sample
        )
        best = max(names, key=lambda name: (_mean(scores[name], in_sample), name))
        ordered = sorted(
            names, key=lambda name: (_mean(scores[name], out_of_sample), name)
        )
        rank = Decimal(ordered.index(best) + 1)
        if rank / Decimal(len(names) + 1) <= Decimal("0.5"):
            below_median += 1
    return BacktestOverfitting(
        value=Decimal(below_median) / Decimal(total),
        path_count=paths,
        combination_count=total,
        configuration_count=len(names),
        universe=universe,
    )
