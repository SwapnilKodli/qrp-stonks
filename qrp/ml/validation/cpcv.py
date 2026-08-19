"""Combinatorial Purged Cross-Validation, whose result is a distribution.

`skill.md` §11: CPCV generates many train/test paths, producing a **distribution**
of out-of-sample performance rather than the single number a k-fold or a
walk-forward gives. That distribution is what makes PBO computable at P8.3, and
`roadmap.md` M8.2 cites Arian, Norouzi & Seco (*Knowledge-Based Systems*, 2024):
CPCV is markedly superior to K-Fold, Purged K-Fold and **especially
Walk-Forward** at mitigating overfitting — lower PBO, higher DSR.

A single path has no representation
------------------------------------

:class:`PathDistribution` **refuses fewer than two paths**, and there is no
method that collapses one to a scalar — no ``.value``, no ``.score``, no
``__float__``. The M6.1a pattern applied to a result type rather than to a
function signature: a single out-of-sample number is not a small distribution, it
is the thing CPCV exists to replace, and a type that could produce one would be
handed to a gate expecting one.

The combinatorics, stated
-------------------------

With ``N`` groups taken ``k`` at a time there are ``C(N, k)`` splits. Each group
appears in ``C(N-1, k-1)`` of them, so the number of complete **backtest paths**
that can be assembled is ``C(N, k) * k / N``. :meth:`CombinatorialPurgedCV.paths`
reports both, because a caller who thinks the split count is the path count will
over-count their evidence by a factor of ``N / k``.

Nothing here fits a model
-------------------------

This module **splits**. The per-path scores are supplied by whatever ran the
backtest. See the module note in ``qrp/ml/validation/__init__.py`` on why the
type-level binding to event-driven results cannot live in ``qrp.ml``.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation.splitters import Embargo, LabelHorizon, Split, _cut

#: The fewest paths a distribution may hold. **Two.** One path is a point
#: estimate, and CPCV exists precisely because a point estimate of
#: out-of-sample performance is what over-fits get published on.
MIN_PATHS = 2


@dataclass(frozen=True, slots=True)
class PathDistribution:
    """Out-of-sample performance across CPCV paths, never a single number.

    Attributes:
        scores: One score per path. At least :data:`MIN_PATHS`.
        horizon: The label horizon every path was purged against.
        embargo: The embargo every path was cut with.

    Raises:
        InvariantViolationError: If fewer than two scores are supplied.
    """

    scores: tuple[Decimal, ...]
    horizon: LabelHorizon
    embargo: Embargo

    def __post_init__(self) -> None:
        """Refuse a distribution that is not one.

        Raises:
            InvariantViolationError: If fewer than :data:`MIN_PATHS` scores.
        """
        if len(self.scores) < MIN_PATHS:
            raise InvariantViolationError(
                f"a CPCV path distribution needs at least {MIN_PATHS} paths; got "
                f"{len(self.scores)}. One out-of-sample number is a POINT "
                f"ESTIMATE, which is the thing CPCV exists to replace: skill.md "
                f"11 wants the distribution because PBO is computed from its "
                f"shape, and a single value has no shape."
            )

    @property
    def path_count(self) -> int:
        """Return how many paths the distribution holds.

        Returns:
            The path count.
        """
        return len(self.scores)

    @property
    def median(self) -> Decimal:
        """Return the median score.

        **A summary, not a collapse.** It is one order statistic of a
        distribution that remains available in full; there is no method
        returning "the" out-of-sample result, because there is no such thing.

        Returns:
            The median of the scores.
        """
        ordered = sorted(self.scores)
        middle = len(ordered) // 2
        if len(ordered) % 2:
            return ordered[middle]
        return (ordered[middle - 1] + ordered[middle]) / Decimal(2)

    @property
    def worst(self) -> Decimal:
        """Return the worst path's score.

        The one an operator should look at first: `skill.md` §10 makes survival
        the master constraint, and the median path is not the one that ruins you.

        Returns:
            The minimum score.
        """
        return min(self.scores)

    def quantile(self, fraction: Decimal) -> Decimal:
        """Return the score at a quantile of the distribution.

        Args:
            fraction: The quantile, in ``[0, 1]``.

        Returns:
            The score at that position, by nearest-rank.

        Raises:
            InvariantViolationError: If the fraction is outside ``[0, 1]``.
        """
        if not (Decimal(0) <= fraction <= Decimal(1)):
            raise InvariantViolationError(
                f"a quantile must lie in [0, 1]; got {fraction}."
            )
        ordered = sorted(self.scores)
        rank = max(1, math.ceil(Decimal(len(ordered)) * fraction))
        return ordered[rank - 1]


@dataclass(frozen=True, slots=True)
class CombinatorialPurgedCV:
    """CPCV over ``N`` groups taken ``k`` at a time, purged and embargoed.

    Attributes:
        groups: ``N``, the number of contiguous chronological groups.
        test_groups: ``k``, how many are held out per split. Strictly fewer than
            ``groups``.
        horizon: The label horizon. **Required.**
        embargo: The embargo. **Required.**

    Raises:
        InvariantViolationError: If the group counts cannot produce a
            distribution.
    """

    groups: int
    test_groups: int
    horizon: LabelHorizon
    embargo: Embargo

    def __post_init__(self) -> None:
        """Validate the combinatorics.

        There is deliberately **no separate check that the split count reaches**
        :data:`MIN_PATHS`. The two checks above already guarantee it: with
        ``N >= 3`` and ``1 <= k < N``, ``C(N, k) >= N >= 3 > 2`` for every
        reachable pair. A third check would be a branch no input can take --
        dead code claiming to protect something, which is the shape P8.1b found
        in the EVT fit and P8.1c found in the fill guards.

        Raises:
            InvariantViolationError: If the group count is too small for a
                distribution, or ``k`` is out of range.
        """
        if self.groups < MIN_PATHS + 1:
            raise InvariantViolationError(
                f"CPCV needs at least {MIN_PATHS + 1} groups; got {self.groups}. "
                f"Fewer cannot produce a distribution, and a CPCV that returns a "
                f"point estimate is a purged k-fold with a longer name."
            )
        if not (1 <= self.test_groups < self.groups):
            raise InvariantViolationError(
                f"the test-group count must lie in [1, {self.groups}); got "
                f"{self.test_groups}. At or above the group count there is "
                f"nothing left to train on."
            )

    @property
    def split_count(self) -> int:
        """Return ``C(N, k)``, the number of train/test splits.

        Returns:
            The combination count.
        """
        return math.comb(self.groups, self.test_groups)

    @property
    def path_count(self) -> int:
        """Return ``C(N, k) * k / N``, the number of complete backtest paths.

        **Not the same as** :attr:`split_count`, and the difference matters: a
        caller who reads the split count as the path count over-states their
        evidence by a factor of ``N / k``.

        Returns:
            The path count.
        """
        return self.split_count * self.test_groups // self.groups

    def splits(self, sample_size: int) -> tuple[Split, ...]:
        """Generate every purged, embargoed combinatorial split.

        Groups are contiguous and chronological. Each split holds out ``k`` of
        them; training data is purged against the label horizon and embargoed
        after **every** held-out block, not merely the last.

        Args:
            sample_size: Total observations.

        Returns:
            ``C(N, k)`` splits, in combination order — which is deterministic
            because :func:`itertools.combinations` is, and nothing here shuffles.

        Raises:
            InvariantViolationError: If the sample cannot fill the groups.
        """
        if sample_size < self.groups:
            raise InvariantViolationError(
                f"cannot cut {self.groups} groups from {sample_size} "
                f"observations. Reducing the group count to fit would change the "
                f"combinatorics, and therefore the path count, silently."
            )
        bounds = _group_bounds(sample_size, self.groups)
        splits: list[Split] = []
        for held in combinations(range(self.groups), self.test_groups):
            splits.append(self._split_for(sample_size, bounds, held))
        return tuple(splits)

    def _split_for(
        self,
        sample_size: int,
        bounds: tuple[tuple[int, int], ...],
        held: tuple[int, ...],
    ) -> Split:
        """Cut one combinatorial split.

        Args:
            sample_size: Total observations.
            bounds: Group boundaries.
            held: Which group indices are held out.

        Returns:
            The split.
        """
        test_indices: list[int] = []
        train_pool = set(range(sample_size))
        for group in held:
            start, stop = bounds[group]
            block = _cut(sample_size, (start, stop), self.horizon, self.embargo)
            test_indices.extend(block.test)
            train_pool &= set(block.train)
        return Split(
            train=tuple(sorted(train_pool)),
            test=tuple(sorted(test_indices)),
            horizon=self.horizon,
            embargo=self.embargo,
        )

    def distribution(
        self, scores: Sequence[Decimal], sample_size: int
    ) -> PathDistribution:
        """Assemble a distribution from per-path scores.

        Args:
            scores: One score per path. Must match :attr:`path_count` exactly.
            sample_size: The sample the paths were cut from, used only to make
                the mismatch message concrete.

        Returns:
            The distribution.

        Raises:
            InvariantViolationError: If the score count does not match the path
                count. A distribution assembled from the wrong number of paths
                is a distribution of something else, and PBO computed from it
                would be wrong in a way nothing downstream could detect.
        """
        if len(scores) != self.path_count:
            raise InvariantViolationError(
                f"expected {self.path_count} path scores for C({self.groups}, "
                f"{self.test_groups}) over {sample_size} observations; got "
                f"{len(scores)}. The path count is C(N, k) * k / N = "
                f"{self.split_count} * {self.test_groups} / {self.groups}, which "
                f"is NOT the split count -- reading one for the other overstates "
                f"the evidence by a factor of {self.groups}/{self.test_groups}."
            )
        return PathDistribution(
            scores=tuple(scores), horizon=self.horizon, embargo=self.embargo
        )


def _group_bounds(sample_size: int, groups: int) -> tuple[tuple[int, int], ...]:
    """Return contiguous, chronological group boundaries.

    Args:
        sample_size: Total observations.
        groups: How many groups.

    Returns:
        ``(start, stop)`` per group, ascending, with the remainder spread over
        the earliest groups so none is empty.
    """
    base, remainder = divmod(sample_size, groups)
    bounds: list[tuple[int, int]] = []
    start = 0
    for index in range(groups):
        width = base + (1 if index < remainder else 0)
        bounds.append((start, start + width))
        start += width
    return tuple(bounds)
