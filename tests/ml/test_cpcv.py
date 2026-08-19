"""CPCV: the combinatorics, and a result that cannot become a single number."""

from __future__ import annotations

import inspect
import math
from decimal import Decimal
from typing import Final

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation import (
    MIN_PATHS,
    CombinatorialPurgedCV,
    Embargo,
    LabelHorizon,
    PathDistribution,
)

HORIZON: Final = LabelHorizon(bars=3)
EMBARGO: Final = Embargo(Decimal("0.01"))
SAMPLE: Final = 240


def cpcv(groups: int = 6, test_groups: int = 2) -> CombinatorialPurgedCV:
    """Build a CPCV splitter.

    Args:
        groups: N.
        test_groups: k.

    Returns:
        The splitter.
    """
    return CombinatorialPurgedCV(
        groups=groups, test_groups=test_groups, horizon=HORIZON, embargo=EMBARGO
    )


def test_the_split_count_is_the_combination_count() -> None:
    """C(N, k), stated rather than assumed."""
    splitter = cpcv(groups=6, test_groups=2)

    assert splitter.split_count == math.comb(6, 2)
    assert splitter.split_count == 15
    assert len(splitter.splits(SAMPLE)) == 15


def test_the_path_count_is_not_the_split_count() -> None:
    """C(N, k) * k / N. Reading one for the other overstates evidence by N/k."""
    splitter = cpcv(groups=6, test_groups=2)

    assert splitter.path_count == 5
    assert splitter.path_count != splitter.split_count


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    groups=st.integers(min_value=3, max_value=10),
    test_groups=st.integers(min_value=1, max_value=9),
)
def test_the_counts_match_the_combinatorics_for_any_shape(
    groups: int, test_groups: int
) -> None:
    """The formula, over the whole reachable parameter space.

    Args:
        groups: N.
        test_groups: k.
    """
    if not (1 <= test_groups < groups) or math.comb(groups, test_groups) < MIN_PATHS:
        return
    splitter = cpcv(groups=groups, test_groups=test_groups)

    assert splitter.split_count == math.comb(groups, test_groups)
    assert splitter.path_count == math.comb(groups, test_groups) * test_groups // groups


def test_every_split_is_purged_and_embargoed() -> None:
    """No training index's label window reaches any held-out block."""
    for split in cpcv().splits(SAMPLE):
        test = set(split.test)
        for index in split.train:
            window = set(range(index, index + HORIZON.bars + 1))
            assert not (window & test), (index, split.test[:5])


def test_each_group_is_held_out_the_same_number_of_times() -> None:
    """C(N-1, k-1) each, which is what makes the paths assemblable."""
    splitter = cpcv(groups=6, test_groups=2)
    held = dict.fromkeys(range(SAMPLE), 0)
    for split in splitter.splits(SAMPLE):
        for index in split.test:
            held[index] += 1

    assert set(held.values()) == {math.comb(5, 1)}


def test_splitting_is_deterministic_and_order_independent() -> None:
    """``itertools.combinations`` is deterministic and nothing here shuffles."""
    assert cpcv().splits(SAMPLE) == cpcv().splits(SAMPLE)


def test_a_distribution_needs_at_least_two_paths() -> None:
    """A single OOS number is the thing CPCV exists to replace."""
    with pytest.raises(InvariantViolationError, match="POINT"):
        PathDistribution(scores=(Decimal("1.5"),), horizon=HORIZON, embargo=EMBARGO)


def test_an_empty_distribution_is_refused() -> None:
    """Zero paths is not a small distribution."""
    with pytest.raises(InvariantViolationError, match="at least 2 paths"):
        PathDistribution(scores=(), horizon=HORIZON, embargo=EMBARGO)


def test_the_distribution_exposes_no_collapsing_method() -> None:
    """Nothing returns "the" out-of-sample result, because there is no such thing."""
    surface = {name for name in dir(PathDistribution) if not name.startswith("_")}

    assert surface == {
        "scores",
        "horizon",
        "embargo",
        "path_count",
        "median",
        "worst",
        "quantile",
    }
    assert not hasattr(PathDistribution, "__float__")
    assert not hasattr(PathDistribution, "value")
    assert not hasattr(PathDistribution, "score")


def test_the_summaries_are_order_statistics_not_collapses() -> None:
    """Median, worst and quantile all read a distribution that stays whole."""
    distribution = PathDistribution(
        scores=tuple(Decimal(value) for value in (3, 1, 4, 1, 5)),
        horizon=HORIZON,
        embargo=EMBARGO,
    )

    assert distribution.path_count == 5
    assert distribution.median == Decimal(3)
    assert distribution.worst == Decimal(1)
    assert distribution.quantile(Decimal("0.2")) == Decimal(1)
    assert distribution.quantile(Decimal(1)) == Decimal(5)
    assert len(distribution.scores) == 5


def test_an_even_length_distribution_averages_its_middle_pair() -> None:
    """The boundary case for the median."""
    distribution = PathDistribution(
        scores=(Decimal(1), Decimal(2), Decimal(3), Decimal(4)),
        horizon=HORIZON,
        embargo=EMBARGO,
    )

    assert distribution.median == Decimal("2.5")


@pytest.mark.parametrize("fraction", ["-0.1", "1.1"])
def test_a_quantile_outside_the_unit_interval_is_refused(fraction: str) -> None:
    """A quantile is a position in a distribution, not an extrapolation.

    Args:
        fraction: The rejected quantile.
    """
    distribution = PathDistribution(
        scores=(Decimal(1), Decimal(2)), horizon=HORIZON, embargo=EMBARGO
    )

    with pytest.raises(InvariantViolationError, match=r"\[0, 1\]"):
        distribution.quantile(Decimal(fraction))


def test_assembling_a_distribution_checks_the_path_count() -> None:
    """The wrong number of scores is a distribution of something else."""
    splitter = cpcv(groups=6, test_groups=2)
    scores = tuple(Decimal(value) for value in range(splitter.path_count))

    assembled = splitter.distribution(scores, SAMPLE)

    assert assembled.path_count == 5
    assert assembled.horizon == HORIZON


def test_supplying_the_split_count_instead_of_the_path_count_is_refused() -> None:
    """The exact mistake the message names, with the factor spelled out."""
    splitter = cpcv(groups=6, test_groups=2)
    too_many = tuple(Decimal(value) for value in range(splitter.split_count))

    with pytest.raises(InvariantViolationError, match="overstates"):
        splitter.distribution(too_many, SAMPLE)


def test_too_few_groups_is_refused() -> None:
    """A CPCV returning a point estimate is a purged k-fold with a longer name."""
    with pytest.raises(InvariantViolationError, match="at least 3 groups"):
        cpcv(groups=2, test_groups=1)


@pytest.mark.parametrize("test_groups", [0, 6, 7])
def test_a_test_group_count_out_of_range_is_refused(test_groups: int) -> None:
    """At or above the group count there is nothing left to train on.

    Args:
        test_groups: The rejected k.
    """
    with pytest.raises(InvariantViolationError, match="test-group count"):
        cpcv(groups=6, test_groups=test_groups)


def test_a_sample_too_small_for_the_groups_is_refused() -> None:
    """Reducing the group count would change the path count silently."""
    with pytest.raises(InvariantViolationError, match="cannot cut"):
        cpcv(groups=6, test_groups=2).splits(3)


def test_the_splitter_has_no_default_horizon_or_embargo() -> None:
    """An unpurged CPCV is not constructible."""
    parameters = inspect.signature(CombinatorialPurgedCV).parameters

    assert parameters["horizon"].default is inspect.Parameter.empty
    assert parameters["embargo"].default is inspect.Parameter.empty
