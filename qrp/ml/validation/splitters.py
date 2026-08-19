"""Purged, embargoed splitting, in which plain k-fold has no expression.

`skill.md` §11 states why, and it is not a preference. Standard k-fold fails in
finance because labels are **not IID and overlap in time**: a training
observation whose label horizon extends into the test window has already seen the
test period's outcome. **The leak is silent** — the model trains, scores well, and
every downstream number stays plausible.

Two mechanisms, and they are different
---------------------------------------

* **Purge** removes training observations whose *labels* overlap the test set in
  time. It addresses the direct leak: the training row's answer is inside the
  test window.
* **Embargo** removes a buffer *after* each test set. It addresses a second leak
  purging does not reach: **serial correlation**. A training row whose label
  window ends just before the test set still shares an autocorrelated regime with
  it, and a model can learn the regime rather than the signal.

Purging alone leaves the second leak open; embargoing alone leaves the first.
``tests/ml/test_splitters.py`` demonstrates each on data where the other's
mechanism does nothing, because a demonstration that both together work does not
show that either is doing anything.

Nothing here is defaulted
-------------------------

**The purge length derives from the label horizon** and the horizon is required.
**The embargo fraction is configured** and is required. A splitter constructed
without either fails loudly, on the standing pattern since P7.1a: a silently
defaulted validation parameter is worse than a missing one, because the missing
one fails at construction and the defaulted one fails at publication.

The split carries what it purged against
----------------------------------------

:class:`Split` holds the :class:`LabelHorizon` and :class:`Embargo` it was cut
with. A splitter cut for a five-bar horizon and reused on twenty-bar labels is
the same leak wearing a different label, and carrying the horizon on the result
is what lets a caller notice.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final

from qrp.core.exceptions import InvariantViolationError

#: The most of a sample any single test block may claim. A test block larger than
#: this leaves too little to train on for the split to mean anything, and the
#: refusal is louder than a fold that silently trains on nothing.
MAX_TEST_FRACTION: Final = Decimal("0.5")


@dataclass(frozen=True, slots=True)
class LabelHorizon:
    """How far past its observation a label's outcome window extends.

    The purge length **is** this number. `skill.md` §11: a training observation
    whose label overlaps the test set has seen the test period's outcome, and the
    horizon is exactly how far that overlap can reach.

    Attributes:
        bars: The horizon, in bars. Strictly positive — a zero-horizon label is
            known at its own observation, which is not a forecast.

    Raises:
        InvariantViolationError: If the horizon is not strictly positive.
    """

    bars: int

    def __post_init__(self) -> None:
        """Refuse a non-positive horizon.

        Raises:
            InvariantViolationError: If the horizon is zero or negative.
        """
        if self.bars <= 0:
            raise InvariantViolationError(
                f"a label horizon must be strictly positive; got {self.bars}. A "
                f"zero-horizon label is known at the instant it is observed, "
                f"which is not a forecast -- and a splitter given one would purge "
                f"nothing while reporting that it had purged."
            )


@dataclass(frozen=True, slots=True)
class Embargo:
    """The buffer dropped **after** each test set, as a fraction of the sample.

    A separate mechanism from purging and aimed at a different leak.
    `skill.md` §11: purging removes overlapping labels; the embargo kills
    leakage through **serial correlation**, which purging alone does not reach.

    Attributes:
        fraction: The buffer, as a fraction of the sample. In ``[0, 1)``. Zero is
            expressible and must be **written**: it says "this data has no serial
            correlation worth embargoing", which is a claim, not a default.

    Raises:
        InvariantViolationError: If outside ``[0, 1)``.
    """

    fraction: Decimal

    def __post_init__(self) -> None:
        """Refuse a fraction outside ``[0, 1)``.

        Raises:
            InvariantViolationError: If negative, or at least one.
        """
        if not (Decimal(0) <= self.fraction < Decimal(1)):
            raise InvariantViolationError(
                f"an embargo fraction must lie in [0, 1); got {self.fraction}. At "
                f"one the embargo consumes the whole sample and no training data "
                f"survives; a negative embargo would extend the training set "
                f"INTO the test period, which is the leak it exists to prevent."
            )

    def bars(self, sample_size: int) -> int:
        """Return the embargo length in bars for a sample.

        Args:
            sample_size: Total observations.

        Returns:
            The buffer length, rounded **up**. Rounding down would shave the
            buffer, which is the direction that leaks.
        """
        return math.ceil(Decimal(sample_size) * self.fraction)


@dataclass(frozen=True, slots=True)
class Split:
    """One train/test split, carrying the parameters it was cut with.

    Attributes:
        train: Training indices, ascending.
        test: Test indices, ascending and contiguous.
        horizon: The label horizon purged against.
        embargo: The embargo applied.

    Raises:
        InvariantViolationError: If the test set is empty, if either side is not
            ascending, or if the two overlap.
    """

    train: tuple[int, ...]
    test: tuple[int, ...]
    horizon: LabelHorizon
    embargo: Embargo

    def __post_init__(self) -> None:
        """Validate the split.

        Raises:
            InvariantViolationError: If empty, unordered, or overlapping.
        """
        if not self.test:
            raise InvariantViolationError(
                "a split must hold at least one test observation; an empty test "
                "set scores perfectly and measures nothing."
            )
        for name, indices in (("train", self.train), ("test", self.test)):
            if list(indices) != sorted(indices):
                raise InvariantViolationError(
                    f"{name} indices are not ascending. Chronology is the whole "
                    f"content of a time-series split; an unordered one has "
                    f"already lost it."
                )
        overlap = sorted(set(self.train) & set(self.test))
        if overlap:
            raise InvariantViolationError(
                f"these indices appear in BOTH train and test: {overlap[:10]}. "
                f"That is not a leak to be purged, it is training on the test set."
            )


class WalkForwardMode(StrEnum):
    """Whether the training window rolls forward or anchors at the start."""

    #: A fixed-width window that moves forward with the test set.
    ROLLING = "ROLLING"

    #: A window that starts at the beginning and grows.
    ANCHORED = "ANCHORED"


@dataclass(frozen=True, slots=True)
class PurgedKFold:
    """K-fold with **purging and embargo as constructor invariants**.

    There is no plain-k-fold constructor, no ``purge=False``, and no way to
    obtain a fold this class did not purge. That is the M6.1a pattern: the
    affordance is absent rather than guarded, so no call site has to remember.

    Attributes:
        folds: How many contiguous test blocks. At least two.
        horizon: The label horizon. **Required.**
        embargo: The embargo. **Required.**

    Raises:
        InvariantViolationError: If fewer than two folds.
    """

    folds: int
    horizon: LabelHorizon
    embargo: Embargo

    def __post_init__(self) -> None:
        """Refuse fewer than two folds.

        Raises:
            InvariantViolationError: If the fold count is below two.
        """
        if self.folds < 2:
            raise InvariantViolationError(
                f"a k-fold split needs at least two folds; got {self.folds}. One "
                f"fold is a single train/test cut, which is a hold-out -- use "
                f"HoldOut, which is designed to be hard to read early."
            )

    def split(self, sample_size: int) -> tuple[Split, ...]:
        """Cut the sample into purged, embargoed folds.

        Test blocks are **contiguous and chronological**; a shuffled k-fold is
        not expressible here because nothing shuffles.

        Args:
            sample_size: Total observations.

        Returns:
            One :class:`Split` per fold, in chronological order of test block.

        Raises:
            InvariantViolationError: If the sample cannot support the folds.
        """
        _require_sample(sample_size, self.folds)
        boundaries = _fold_boundaries(sample_size, self.folds)
        return tuple(
            _cut(sample_size, (start, stop), self.horizon, self.embargo)
            for start, stop in boundaries
        )


@dataclass(frozen=True, slots=True)
class WalkForward:
    """Chronological walk-forward, in which shuffling is unrepresentable.

    There is no ``shuffle`` parameter, no ``random_state``, and no reordering
    anywhere in this class. `contributing.md` §9 permits CPCV or purged/embargoed
    walk-forward and nothing else, and a walk-forward that can be shuffled is a
    k-fold with a misleading name.

    Attributes:
        train_bars: Training window width. For :attr:`WalkForwardMode.ANCHORED`
            this is the *minimum* width before the first test set.
        test_bars: Test window width.
        mode: Rolling or anchored.
        horizon: The label horizon. **Required.**
        embargo: The embargo. **Required.**

    Raises:
        InvariantViolationError: If either window is not strictly positive.
    """

    train_bars: int
    test_bars: int
    mode: WalkForwardMode
    horizon: LabelHorizon
    embargo: Embargo

    def __post_init__(self) -> None:
        """Refuse a non-positive window.

        Raises:
            InvariantViolationError: If either width is not strictly positive.
        """
        for name in ("train_bars", "test_bars"):
            if getattr(self, name) <= 0:
                raise InvariantViolationError(
                    f"{name} must be strictly positive; got {getattr(self, name)}."
                )

    def split(self, sample_size: int) -> tuple[Split, ...]:
        """Walk the sample forward, purging and embargoing at each step.

        Args:
            sample_size: Total observations.

        Returns:
            The splits, in chronological order. Every training index precedes
            its test set, always.

        Raises:
            InvariantViolationError: If the sample is too short for one step.
        """
        first_test = self.train_bars
        if first_test + self.test_bars > sample_size:
            raise InvariantViolationError(
                f"a sample of {sample_size} cannot support a {self.train_bars}-bar "
                f"training window followed by a {self.test_bars}-bar test window. "
                f"Shortening the training window to fit would change the "
                f"experiment silently."
            )
        splits: list[Split] = []
        start = first_test
        while start + self.test_bars <= sample_size:
            stop = start + self.test_bars
            anchor = (
                0 if self.mode is WalkForwardMode.ANCHORED else start - self.train_bars
            )
            candidate = range(anchor, start)
            splits.append(
                _cut(
                    sample_size,
                    (start, stop),
                    self.horizon,
                    self.embargo,
                    eligible=candidate,
                )
            )
            start = stop
        return tuple(splits)


@dataclass(frozen=True, slots=True)
class HoldOut:
    """A true hold-out that is **awkward to read early, by construction**.

    A hold-out you can read is a hold-out you will read. So the indices are not a
    field and not a property: :meth:`release` is the only way to obtain them, it
    demands a written rationale, and the rationale is returned alongside the
    indices so it travels with whatever the caller does next.

    This is not a security boundary — nothing in Python can be one — it is a
    speed bump exactly where `skill.md` §11's discipline needs one.

    Attributes:
        fraction: The tail of the sample reserved. In ``(0, 1)``.
        horizon: The label horizon. **Required.**
        embargo: The embargo. **Required.**

    Raises:
        InvariantViolationError: If the fraction is outside ``(0, 1)``.
    """

    fraction: Decimal
    horizon: LabelHorizon
    embargo: Embargo

    def __post_init__(self) -> None:
        """Refuse a fraction outside ``(0, 1)``.

        Raises:
            InvariantViolationError: If at or outside the open interval.
        """
        if not (Decimal(0) < self.fraction < Decimal(1)):
            raise InvariantViolationError(
                f"a hold-out fraction must lie in (0, 1); got {self.fraction}. At "
                f"zero nothing is held out and at one nothing is left to develop "
                f"on -- neither is a hold-out."
            )

    def development(self, sample_size: int) -> tuple[int, ...]:
        """Return the indices available for development.

        The hold-out itself is **purged and embargoed away** from these, so a
        development run cannot see across the boundary even before anyone reads
        the hold-out.

        Args:
            sample_size: Total observations.

        Returns:
            The development indices, ascending.

        Raises:
            InvariantViolationError: If nothing survives.
        """
        boundary = self._boundary(sample_size)
        cut = _cut(sample_size, (boundary, sample_size), self.horizon, self.embargo)
        return cut.train

    def release(self, sample_size: int, rationale: str) -> tuple[tuple[int, ...], str]:
        """Release the hold-out, with a written reason.

        Args:
            sample_size: Total observations.
            rationale: Why the hold-out is being read. Recorded and returned, so
                it travels with the result rather than staying in someone's head.

        Returns:
            The hold-out indices and the rationale.

        Raises:
            InvariantViolationError: If the rationale is blank. `skill.md` §11's
                whole point is that a hold-out read casually is not a hold-out,
                and an unexplained read is the casual one.
        """
        if not rationale.strip():
            raise InvariantViolationError(
                "releasing a hold-out requires a written rationale. skill.md 11: "
                "the hold-out is the one sample that has not been optimised "
                "against, and it stops being that the moment it is read. An "
                "unexplained read leaves nothing to review afterwards."
            )
        boundary = self._boundary(sample_size)
        return tuple(range(boundary, sample_size)), rationale.strip()

    def _boundary(self, sample_size: int) -> int:
        """Return the index where the hold-out begins.

        Args:
            sample_size: Total observations.

        Returns:
            The first held-out index.

        Raises:
            InvariantViolationError: If the sample is too small to split.
        """
        held = math.ceil(Decimal(sample_size) * self.fraction)
        boundary = sample_size - held
        if boundary <= 0 or held <= 0:
            raise InvariantViolationError(
                f"a sample of {sample_size} cannot be split at a hold-out "
                f"fraction of {self.fraction}: it would leave {boundary} "
                f"development observations."
            )
        return boundary


def _require_sample(sample_size: int, folds: int) -> None:
    """Refuse a sample too small for the requested folds.

    Args:
        sample_size: Total observations.
        folds: Requested fold count.

    Raises:
        InvariantViolationError: If there are fewer observations than folds.
    """
    if sample_size < folds:
        raise InvariantViolationError(
            f"cannot cut {folds} folds from {sample_size} observations. Reducing "
            f"the fold count to fit would change the experiment silently."
        )


def _fold_boundaries(sample_size: int, folds: int) -> tuple[tuple[int, int], ...]:
    """Return contiguous, chronological test blocks.

    Blocks are as equal as integer division allows, with the remainder spread
    over the earliest blocks so no block is empty.

    Args:
        sample_size: Total observations.
        folds: Fold count.

    Returns:
        ``(start, stop)`` per fold, ascending and non-overlapping.
    """
    base, remainder = divmod(sample_size, folds)
    boundaries: list[tuple[int, int]] = []
    start = 0
    for index in range(folds):
        width = base + (1 if index < remainder else 0)
        boundaries.append((start, start + width))
        start += width
    return tuple(boundaries)


def _cut(
    sample_size: int,
    test_block: tuple[int, int],
    horizon: LabelHorizon,
    embargo: Embargo,
    eligible: range | None = None,
) -> Split:
    """Cut one purged, embargoed split around a contiguous test block.

    **Purge** drops any training index whose label window — ``[i, i + bars]`` —
    reaches into the test block. **Embargo** additionally drops a buffer
    immediately after the block.

    Args:
        sample_size: Total observations.
        test_block: ``(start, stop)`` of the test block, stop exclusive.
        horizon: The label horizon to purge against.
        embargo: The embargo to apply.
        eligible: Restrict the training pool to this range, for walk-forward.
            ``None`` means the whole sample outside the test block.

    Returns:
        The split.

    Raises:
        InvariantViolationError: If purging and embargoing leave no training
            data. Returning an empty training set would let a caller "validate"
            a model fitted on nothing.
    """
    start, stop = test_block
    pool = range(sample_size) if eligible is None else eligible
    embargo_end = min(sample_size, stop + embargo.bars(sample_size))
    train = tuple(
        index
        for index in pool
        if not (start <= index < stop)
        and not (index < start and index + horizon.bars >= start)
        and not (stop <= index < embargo_end)
    )
    if not train:
        raise InvariantViolationError(
            f"purging a {horizon.bars}-bar horizon and embargoing "
            f"{embargo.bars(sample_size)} bars around test block [{start}, {stop}) "
            f"leaves NO training data. An empty training set is not a small one; "
            f"a model fitted on it has learned nothing and would still be scored."
        )
    return Split(
        train=train,
        test=tuple(range(start, stop)),
        horizon=horizon,
        embargo=embargo,
    )
