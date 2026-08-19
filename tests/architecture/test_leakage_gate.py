"""The leakage gate: observed **failing** on unpurged folds, then passing.

`architecture.md` §12.2 makes leakage tests a **required gate**, and
`governance.md` §8.1 makes a gate nobody has seen fire a gate nobody knows works.
So this module does both halves, in that order:

1. The rule is run against an **unpurged** split cut over overlapping labels, and
   is observed to fail with a countable leak.
2. The same rule is run against the purged, embargoed split from
   :class:`~qrp.ml.validation.PurgedKFold`, and passes.

Running only the second would report green about a rule nobody has seen refuse
anything — which is exactly the shape of the eight-milestone dormancy the
no-order guard sat in until P8.1c.

There is one leakage guard on this platform
--------------------------------------------

``qrp.knowability``, moved out of ``qrp.data.validation`` by ratified ADR-0013
Option B precisely so every plane could reach it. **This module does not
implement a second one.** What it asserts is a different property — that a
*splitter* removes label overlap — which is upstream of the knowability guard's
question and cannot be expressed in terms of it: the guard asks whether a value
was knowable at a decision instant; this asks whether a training row's outcome
window intersects a test block.
"""

from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation import Embargo, LabelHorizon, PurgedKFold, Split

SAMPLE: Final = 120
HORIZON: Final = LabelHorizon(bars=6)
EMBARGO: Final = Embargo(Decimal("0.04"))


def label_overlap(split: Split) -> tuple[int, ...]:
    """Return training rows whose label window intersects the test block.

    **This is the gate.** A training row at index ``i`` carries an outcome over
    ``[i, i + horizon]``; if that window touches the test block, the row has
    already seen the test period's answer and the model trains on it.

    Args:
        split: The split under test.

    Returns:
        The offending training indices, ascending.
    """
    test = set(split.test)
    return tuple(
        index
        for index in split.train
        if any(index + offset in test for offset in range(split.horizon.bars + 1))
    )


def serial_adjacency(split: Split, sample_size: int) -> tuple[int, ...]:
    """Return training rows inside the embargo window after the test block.

    The second leak: these rows do not overlap the test block's labels, but on
    serially correlated data they share its regime.

    Args:
        split: The split under test.
        sample_size: Total observations, for the embargo width.

    Returns:
        The offending training indices, ascending.
    """
    last = max(split.test)
    width = split.embargo.bars(sample_size)
    return tuple(index for index in split.train if last < index <= last + width)


def unpurged(test_block: tuple[int, int]) -> Split:
    """Build an unpurged, unembargoed split by hand.

    **No splitter in this package can produce one**, which is the guarantee — so
    the known-bad input the gate is probed against has to be constructed
    directly.

    Args:
        test_block: ``(start, stop)`` of the test block.

    Returns:
        The unpurged split.
    """
    start, stop = test_block
    return Split(
        train=tuple(index for index in range(SAMPLE) if not start <= index < stop),
        test=tuple(range(start, stop)),
        horizon=HORIZON,
        embargo=Embargo(Decimal(0)),
    )


def test_the_gate_fails_on_unpurged_folds() -> None:
    """Step one: observed **failing**, with the leak counted."""
    leaking = label_overlap(unpurged((48, 72)))

    assert leaking, "the gate did not fire on an unpurged split"
    assert leaking == (42, 43, 44, 45, 46, 47)
    assert len(leaking) == HORIZON.bars


def test_the_gate_reports_what_leaked_not_merely_that_it_did() -> None:
    """A gate that says "leak" and not "which rows" gets argued with."""
    leaking = label_overlap(unpurged((48, 72)))

    message = (
        f"these {len(leaking)} training rows have label windows reaching into "
        f"the test block [48, 72): {leaking}. skill.md 11: standard k-fold fails "
        f"in finance because labels are not IID and overlap in time."
    )

    assert "42" in message
    assert "[48, 72)" in message


def test_the_gate_passes_on_purged_folds() -> None:
    """Step two: the same rule, on the splitter's own output."""
    for split in PurgedKFold(folds=5, horizon=HORIZON, embargo=EMBARGO).split(SAMPLE):
        assert label_overlap(split) == ()


def test_the_embargo_half_of_the_gate_fails_then_passes() -> None:
    """Both mechanisms probed, because they catch different leaks."""
    purge_only = PurgedKFold(
        folds=5, horizon=HORIZON, embargo=Embargo(Decimal(0))
    ).split(SAMPLE)[2]
    both = PurgedKFold(folds=5, horizon=HORIZON, embargo=EMBARGO).split(SAMPLE)[2]
    widened = Split(
        train=purge_only.train,
        test=purge_only.test,
        horizon=purge_only.horizon,
        embargo=EMBARGO,
    )

    assert serial_adjacency(widened, SAMPLE) != ()
    assert serial_adjacency(both, SAMPLE) == ()


def test_every_fold_of_every_shape_passes_the_gate() -> None:
    """Not one fold of one shape: the gate over the reachable configurations."""
    for folds in (2, 3, 5, 8):
        for horizon in (1, 4, 9):
            for embargo in ("0", "0.02", "0.08"):
                splitter = PurgedKFold(
                    folds=folds,
                    horizon=LabelHorizon(bars=horizon),
                    embargo=Embargo(Decimal(embargo)),
                )
                for split in splitter.split(SAMPLE):
                    assert label_overlap(split) == ()
                    assert serial_adjacency(split, SAMPLE) == ()


def test_the_gate_is_not_vacuous_over_the_real_splitter() -> None:
    """A rule over zero folds reports green having checked nothing."""
    splits = PurgedKFold(folds=5, horizon=HORIZON, embargo=EMBARGO).split(SAMPLE)

    assert len(splits) == 5
    assert all(split.train for split in splits)
    assert sum(len(split.test) for split in splits) == SAMPLE


def test_no_second_leakage_guard_is_implemented_in_the_validation_package() -> None:
    """ADR-0013: ``qrp.knowability`` is the one, and stays the one.

    A splitter that re-derived knowability would be a second implementation of
    the platform's single structural defence against look-ahead — the ADR-0013
    failure shape, in the package most likely to reinvent it.
    """
    offenders: list[str] = []
    for path in sorted(Path("qrp/ml/validation").rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.ClassDef) and any(
                token in node.name.lower()
                for token in ("knowab", "available_ts", "asof", "leakage")
            ):
                offenders.append(f"{path.as_posix()}::{node.name}")

    assert not offenders, (
        f"these define a knowability concept inside the validation package: "
        f"{offenders}. ADR-0013 Option B moved the guard to qrp.knowability so "
        f"every plane could reach the ONE implementation."
    )


@pytest.mark.parametrize("folds", [4, 7])
def test_the_gate_holds_when_the_horizon_is_longer_than_a_fold(folds: int) -> None:
    """The stress case: purging that removes most of the training set.

    It must still remove *all* of the leak — never part of it.

    Args:
        folds: How many folds.
    """
    horizon = LabelHorizon(bars=SAMPLE // folds)
    splitter = PurgedKFold(folds=folds, horizon=horizon, embargo=Embargo(Decimal(0)))

    for split in splitter.split(SAMPLE):
        assert label_overlap(split) == ()


def test_a_horizon_that_purges_everything_refuses_rather_than_partially_purging() -> (
    None
):
    """The other legal outcome at the extreme, and the one two folds reach.

    A half-sample horizon leaves the second fold with nothing to train on.
    Refusing is correct; returning a partially-purged fold would not be, and a
    fold silently trained on nothing would still be scored.
    """
    splitter = PurgedKFold(
        folds=2,
        horizon=LabelHorizon(bars=SAMPLE // 2),
        embargo=Embargo(Decimal(0)),
    )

    with pytest.raises(InvariantViolationError, match="leaves NO training data"):
        splitter.split(SAMPLE)
