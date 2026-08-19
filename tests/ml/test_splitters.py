"""Purging and embargo, each proved on a leak the other does not reach.

A demonstration that both together work does not show that either is doing
anything. So each mechanism is measured on data constructed for it:

* **Purging** is shown on overlapping labels, where an unpurged split leaks a
  measurable number of training rows whose outcome window sits inside the test
  window.
* **Embargo** is shown on serially correlated data *after purging has already
  run*, where the leak purging cannot see is the training rows immediately
  adjacent to the test block.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation import (
    Embargo,
    HoldOut,
    LabelHorizon,
    PurgedKFold,
    Split,
    WalkForward,
    WalkForwardMode,
)

SAMPLE: Final = 100
HORIZON: Final = LabelHorizon(bars=5)
NO_EMBARGO: Final = Embargo(Decimal(0))
EMBARGO: Final = Embargo(Decimal("0.05"))


def leaking_rows(split: Split, horizon: int) -> tuple[int, ...]:
    """Return training rows whose label window reaches into the test block.

    **This is the leak, counted.** A training row at index ``i`` has an outcome
    window ``[i, i + horizon]``; if that window touches the test block, the row
    has already seen the test period's answer.

    Args:
        split: The split to inspect.
        horizon: The label horizon in bars.

    Returns:
        The offending training indices.
    """
    test = set(split.test)
    return tuple(
        index
        for index in split.train
        if any(index + offset in test for offset in range(horizon + 1))
    )


def adjacent_rows(split: Split, buffer: int) -> tuple[int, ...]:
    """Return training rows within ``buffer`` bars **after** the test block.

    The leak purging does not reach: these rows' label windows do not overlap
    the test set, but they share an autocorrelated regime with it.

    Args:
        split: The split to inspect.
        buffer: How many bars after the test block to consider adjacent.

    Returns:
        The offending training indices.
    """
    last = max(split.test)
    return tuple(index for index in split.train if last < index <= last + buffer)


def unpurged_split(sample: int, test: tuple[int, int]) -> Split:
    """Build a split with **no** purging, for the leak measurement.

    Constructed by hand rather than by any splitter in the package, because no
    splitter in the package can produce one — which is the point.

    Args:
        sample: Total observations.
        test: ``(start, stop)`` of the test block.

    Returns:
        The unpurged split.
    """
    start, stop = test
    return Split(
        train=tuple(index for index in range(sample) if not start <= index < stop),
        test=tuple(range(start, stop)),
        horizon=HORIZON,
        embargo=NO_EMBARGO,
    )


def test_an_unpurged_split_leaks_and_the_leak_is_countable() -> None:
    """The baseline: without purging, five training rows have seen the answer."""
    leaking = leaking_rows(unpurged_split(SAMPLE, (40, 60)), HORIZON.bars)

    assert leaking == (35, 36, 37, 38, 39)
    assert len(leaking) == HORIZON.bars


def test_purging_removes_exactly_that_leak() -> None:
    """The same test block, cut by the splitter: the leak is gone."""
    splits = PurgedKFold(folds=5, horizon=HORIZON, embargo=NO_EMBARGO).split(SAMPLE)
    third = splits[2]

    assert third.test == tuple(range(40, 60))
    assert leaking_rows(third, HORIZON.bars) == ()


def test_embargo_removes_a_leak_purging_does_not_reach() -> None:
    """The second mechanism, measured **after** purging has already run.

    Rows 60 to 64 sit immediately after the test block. Their label windows do
    not overlap it, so purging leaves them — and on serially correlated data they
    carry the test period's regime. Only the embargo removes them.
    """
    purged_only = PurgedKFold(folds=5, horizon=HORIZON, embargo=NO_EMBARGO).split(
        SAMPLE
    )[2]
    embargoed = PurgedKFold(folds=5, horizon=HORIZON, embargo=EMBARGO).split(SAMPLE)[2]
    buffer = EMBARGO.bars(SAMPLE)

    assert leaking_rows(purged_only, HORIZON.bars) == ()
    assert adjacent_rows(purged_only, buffer) == (60, 61, 62, 63, 64)
    assert adjacent_rows(embargoed, buffer) == ()


def test_the_two_mechanisms_are_independent() -> None:
    """Neither subsumes the other, shown on one split.

    Purge-only leaves the adjacency leak; embargo-only leaves the overlap leak.
    """
    purge_only = PurgedKFold(folds=5, horizon=HORIZON, embargo=NO_EMBARGO).split(
        SAMPLE
    )[2]
    unpurged = unpurged_split(SAMPLE, (40, 60))

    assert leaking_rows(purge_only, HORIZON.bars) == ()
    assert adjacent_rows(purge_only, EMBARGO.bars(SAMPLE)) != ()
    assert leaking_rows(unpurged, HORIZON.bars) != ()


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    sample=st.integers(min_value=40, max_value=400),
    folds=st.integers(min_value=2, max_value=6),
    horizon=st.integers(min_value=1, max_value=8),
    embargo=st.integers(min_value=0, max_value=8),
)
def test_no_training_index_ever_overlaps_a_test_label_window(
    sample: int, folds: int, horizon: int, embargo: int
) -> None:
    """The property, over arbitrary shapes rather than one fixture.

    Args:
        sample: Sample size.
        folds: Fold count.
        horizon: Label horizon in bars.
        embargo: Embargo, in percent.
    """
    splitter = PurgedKFold(
        folds=folds,
        horizon=LabelHorizon(bars=horizon),
        embargo=Embargo(Decimal(embargo) / Decimal(100)),
    )

    for split in splitter.split(sample):
        assert leaking_rows(split, horizon) == ()


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    sample=st.integers(min_value=60, max_value=300),
    folds=st.integers(min_value=2, max_value=5),
    embargo=st.integers(min_value=1, max_value=10),
)
def test_the_embargo_always_follows_the_test_set(
    sample: int, folds: int, embargo: int
) -> None:
    """Never before it — that would extend training into the test period.

    Args:
        sample: Sample size.
        folds: Fold count.
        embargo: Embargo, in percent.
    """
    fraction = Embargo(Decimal(embargo) / Decimal(100))
    splitter = PurgedKFold(folds=folds, horizon=HORIZON, embargo=fraction)

    for split in splitter.split(sample):
        assert adjacent_rows(split, fraction.bars(sample)) == ()


def test_a_split_carries_the_horizon_it_purged_against() -> None:
    """A splitter reused on mismatched labels is the same leak, relabelled."""
    split = PurgedKFold(folds=4, horizon=HORIZON, embargo=EMBARGO).split(SAMPLE)[0]

    assert split.horizon == HORIZON
    assert split.embargo == EMBARGO


def test_a_zero_horizon_is_refused() -> None:
    """A label known at its own observation is not a forecast."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        LabelHorizon(bars=0)


@pytest.mark.parametrize("fraction", ["-0.01", "1", "1.5"])
def test_an_embargo_outside_its_interval_is_refused(fraction: str) -> None:
    """A negative embargo would extend training INTO the test period.

    Args:
        fraction: The rejected fraction.
    """
    with pytest.raises(InvariantViolationError, match=r"\[0, 1\)"):
        Embargo(Decimal(fraction))


def test_a_zero_embargo_must_be_written() -> None:
    """It is expressible, and saying it is a claim rather than a default."""
    assert Embargo(Decimal(0)).bars(1_000) == 0


def test_no_splitter_has_a_default_horizon_or_embargo() -> None:
    """An unpurged splitter is not constructible, read from the signatures."""
    import inspect

    for splitter in (PurgedKFold, WalkForward, HoldOut):
        parameters = inspect.signature(splitter).parameters
        for required in ("horizon", "embargo"):
            assert parameters[required].default is inspect.Parameter.empty


def test_a_single_fold_is_refused() -> None:
    """One fold is a hold-out, and HoldOut is designed to be hard to read."""
    with pytest.raises(InvariantViolationError, match="at least two folds"):
        PurgedKFold(folds=1, horizon=HORIZON, embargo=NO_EMBARGO)


def test_a_split_that_purges_everything_is_refused() -> None:
    """An empty training set is not a small one."""
    with pytest.raises(InvariantViolationError, match="leaves NO training data"):
        PurgedKFold(
            folds=2, horizon=LabelHorizon(bars=1000), embargo=Embargo(Decimal("0.9"))
        ).split(50)


def test_a_split_cannot_hold_overlapping_train_and_test() -> None:
    """Not a leak to be purged; training on the test set."""
    with pytest.raises(InvariantViolationError, match="BOTH train and test"):
        Split(train=(1, 2, 3), test=(3, 4), horizon=HORIZON, embargo=NO_EMBARGO)


def test_a_split_cannot_hold_unordered_indices() -> None:
    """Chronology is the whole content of a time-series split."""
    with pytest.raises(InvariantViolationError, match="not ascending"):
        Split(train=(3, 1, 2), test=(9,), horizon=HORIZON, embargo=NO_EMBARGO)


def test_an_empty_test_set_is_refused() -> None:
    """It scores perfectly and measures nothing."""
    with pytest.raises(InvariantViolationError, match="at least one test"):
        Split(train=(1, 2), test=(), horizon=HORIZON, embargo=NO_EMBARGO)


def test_rolling_walk_forward_is_chronological() -> None:
    """Every training index precedes its test set."""
    splits = WalkForward(
        train_bars=30,
        test_bars=10,
        mode=WalkForwardMode.ROLLING,
        horizon=HORIZON,
        embargo=NO_EMBARGO,
    ).split(SAMPLE)

    assert len(splits) == 7
    for split in splits:
        assert max(split.train) < min(split.test)
        assert len(split.train) <= 30


def test_anchored_walk_forward_grows_its_training_window() -> None:
    """The other mode: the window starts at zero and extends."""
    splits = WalkForward(
        train_bars=30,
        test_bars=10,
        mode=WalkForwardMode.ANCHORED,
        horizon=HORIZON,
        embargo=NO_EMBARGO,
    ).split(SAMPLE)

    widths = [len(split.train) for split in splits]

    assert widths == sorted(widths)
    assert widths[-1] > widths[0]
    assert min(splits[-1].train) == 0


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    sample=st.integers(min_value=60, max_value=400),
    train=st.integers(min_value=10, max_value=40),
    test=st.integers(min_value=5, max_value=20),
    mode=st.sampled_from(list(WalkForwardMode)),
)
def test_walk_forward_is_chronological_for_any_shape(
    sample: int, train: int, test: int, mode: WalkForwardMode
) -> None:
    """Under any input, training always precedes testing.

    Args:
        sample: Sample size.
        train: Training window.
        test: Test window.
        mode: Rolling or anchored.
    """
    if train + test > sample:
        return
    splits = WalkForward(
        train_bars=train,
        test_bars=test,
        mode=mode,
        horizon=HORIZON,
        embargo=NO_EMBARGO,
    ).split(sample)

    for split in splits:
        assert max(split.train) < min(split.test)
    starts = [min(split.test) for split in splits]
    assert starts == sorted(starts)


def test_a_walk_forward_too_long_for_the_sample_is_refused() -> None:
    """Shortening the window to fit would change the experiment silently."""
    with pytest.raises(InvariantViolationError, match="cannot support"):
        WalkForward(
            train_bars=90,
            test_bars=20,
            mode=WalkForwardMode.ROLLING,
            horizon=HORIZON,
            embargo=NO_EMBARGO,
        ).split(SAMPLE)


@pytest.mark.parametrize("field", ["train_bars", "test_bars"])
def test_a_non_positive_walk_forward_window_is_refused(field: str) -> None:
    """A zero-width window is not a window.

    Args:
        field: Which width to zero.
    """
    widths = {"train_bars": 30, "test_bars": 10}
    widths[field] = 0

    with pytest.raises(InvariantViolationError, match="strictly positive"):
        WalkForward(
            mode=WalkForwardMode.ROLLING,
            horizon=HORIZON,
            embargo=NO_EMBARGO,
            **widths,
        )


def test_the_hold_out_is_purged_away_from_the_development_set() -> None:
    """A development run cannot see across the boundary, even before release."""
    hold_out = HoldOut(fraction=Decimal("0.2"), horizon=HORIZON, embargo=NO_EMBARGO)

    development = hold_out.development(SAMPLE)

    assert max(development) < 80
    assert max(development) <= 80 - HORIZON.bars - 1


def test_releasing_the_hold_out_requires_a_written_rationale() -> None:
    """A hold-out you can read casually is a hold-out you will read casually."""
    hold_out = HoldOut(fraction=Decimal("0.2"), horizon=HORIZON, embargo=NO_EMBARGO)

    with pytest.raises(InvariantViolationError, match="written rationale"):
        hold_out.release(SAMPLE, "   ")


def test_releasing_the_hold_out_returns_the_rationale_with_it() -> None:
    """So the reason travels with whatever the caller does next."""
    hold_out = HoldOut(fraction=Decimal("0.2"), horizon=HORIZON, embargo=NO_EMBARGO)

    indices, rationale = hold_out.release(SAMPLE, "final sign-off before P11")

    assert indices == tuple(range(80, 100))
    assert rationale == "final sign-off before P11"


def test_the_hold_out_is_not_a_field_or_a_property() -> None:
    """The indices are reachable only through the method that demands a reason."""
    surface = {name for name in dir(HoldOut) if not name.startswith("_")}

    assert surface == {"fraction", "horizon", "embargo", "development", "release"}


@pytest.mark.parametrize("fraction", ["0", "1", "1.5", "-0.2"])
def test_a_hold_out_fraction_outside_the_open_interval_is_refused(
    fraction: str,
) -> None:
    """At zero nothing is held out; at one nothing is left to develop on.

    Args:
        fraction: The rejected fraction.
    """
    with pytest.raises(InvariantViolationError, match=r"\(0, 1\)"):
        HoldOut(fraction=Decimal(fraction), horizon=HORIZON, embargo=NO_EMBARGO)


def test_a_hold_out_that_would_leave_no_development_data_is_refused() -> None:
    """A split that consumes the sample is not a hold-out."""
    with pytest.raises(InvariantViolationError, match="development observations"):
        HoldOut(
            fraction=Decimal("0.99"), horizon=HORIZON, embargo=NO_EMBARGO
        ).development(2)


def test_splitting_more_folds_than_observations_is_refused() -> None:
    """Reducing the fold count to fit would change the experiment silently."""
    with pytest.raises(InvariantViolationError, match="cannot cut"):
        PurgedKFold(folds=10, horizon=HORIZON, embargo=NO_EMBARGO).split(5)


def test_the_folds_cover_the_sample_exactly_once() -> None:
    """Every observation is tested once, and no observation twice."""
    splits = PurgedKFold(folds=7, horizon=HORIZON, embargo=NO_EMBARGO).split(SAMPLE)
    tested = [index for split in splits for index in split.test]

    assert sorted(tested) == list(range(SAMPLE))
    assert len(tested) == len(set(tested))
