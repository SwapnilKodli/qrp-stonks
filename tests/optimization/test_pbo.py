"""PBO via CSCV: the combinatorics, the refusals, and the two extremes."""

from __future__ import annotations

from decimal import Decimal
from math import comb

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation import PathDistribution
from qrp.optimization import (
    MIN_CONFIGURATIONS,
    MIN_CSCV_PATHS,
    TrialUniverse,
    probability_of_backtest_overfitting,
)
from tests.optimization.conftest import EMBARGO, HORIZON


def distribution(*scores: str) -> PathDistribution:
    """Build a path distribution from decimal strings.

    Args:
        scores: One score per path.

    Returns:
        The distribution.
    """
    return PathDistribution(
        scores=tuple(Decimal(score) for score in scores),
        horizon=HORIZON,
        embargo=EMBARGO,
    )


def test_a_uniformly_dominant_configuration_gives_a_low_pbo(
    distributions: dict[str, PathDistribution], universe: TrialUniverse
) -> None:
    """The selection procedure picks the same one in and out of sample.

    Args:
        distributions: Six-path distributions, ``config-0`` uniformly strongest.
        universe: The matching trial universe.
    """
    result = probability_of_backtest_overfitting(distributions, universe)

    assert result.value == Decimal(0)
    assert result.path_count == 6
    assert result.combination_count == comb(6, 3)
    assert result.configuration_count == 3


def test_a_selection_that_reverses_out_of_sample_gives_a_high_pbo(
    universe: TrialUniverse,
) -> None:
    """Constructed so whatever wins the first half loses the second.

    This is the failure PBO exists to name: the in-sample winner is systematically
    below median out of sample, and no single OOS path would have shown it.

    Args:
        universe: The matching trial universe.
    """
    mirrored = {
        "config-0": distribution("9", "9", "9", "0", "0", "0"),
        "config-1": distribution("5", "5", "5", "5", "5", "5"),
        "config-2": distribution("0", "0", "0", "9", "9", "9"),
    }

    result = probability_of_backtest_overfitting(mirrored, universe)

    assert result.value > Decimal("0.5")


def test_the_pbo_is_a_probability(
    distributions: dict[str, PathDistribution], universe: TrialUniverse
) -> None:
    """It is a fraction of enumerated splits and cannot leave ``[0, 1]``.

    Args:
        distributions: The distributions.
        universe: The matching trial universe.
    """
    result = probability_of_backtest_overfitting(distributions, universe)

    assert Decimal(0) <= result.value <= Decimal(1)


def test_the_split_count_is_reported_so_the_resolution_is_visible(
    distributions: dict[str, PathDistribution], universe: TrialUniverse
) -> None:
    """A PBO read at more precision than ``1 / C(S, S/2)`` is over-read.

    Args:
        distributions: The distributions.
        universe: The matching trial universe.
    """
    result = probability_of_backtest_overfitting(distributions, universe)

    assert result.combination_count == 20
    assert result.value * result.combination_count == (
        (result.value * result.combination_count).to_integral_value()
    )


def test_one_configuration_has_no_selection_to_measure(
    universe: TrialUniverse,
) -> None:
    """A number here would describe nothing and be read as a clean bill of health.

    Args:
        universe: The matching trial universe.
    """
    with pytest.raises(
        InvariantViolationError, match=f"at least {MIN_CONFIGURATIONS} configurations"
    ):
        probability_of_backtest_overfitting(
            {"config-0": distribution("1", "2", "3", "4")}, universe
        )


def test_an_undersized_distribution_is_refused_rather_than_answered(
    universe: TrialUniverse,
) -> None:
    """Two paths admit two mirror-image splits, so PBO could take three values.

    Args:
        universe: The matching trial universe.
    """
    with pytest.raises(
        InvariantViolationError, match=f"at least {MIN_CSCV_PATHS}"
    ) as raised:
        probability_of_backtest_overfitting(
            {
                "config-0": distribution("1", "2"),
                "config-1": distribution("2", "1"),
            },
            universe,
        )

    assert "0, 1/2 and 1" in str(raised.value)


def test_an_odd_path_count_is_refused(universe: TrialUniverse) -> None:
    """The partition is into two halves of equal size.

    Args:
        universe: The matching trial universe.
    """
    with pytest.raises(InvariantViolationError, match="even number of paths"):
        probability_of_backtest_overfitting(
            {
                "config-0": distribution("1", "2", "3", "4", "5"),
                "config-1": distribution("5", "4", "3", "2", "1"),
            },
            universe,
        )


def test_distributions_of_different_lengths_are_refused(
    universe: TrialUniverse,
) -> None:
    """CSCV partitions one shared set of paths.

    Args:
        universe: The matching trial universe.
    """
    with pytest.raises(InvariantViolationError, match="differ in length"):
        probability_of_backtest_overfitting(
            {
                "config-0": distribution("1", "2", "3", "4"),
                "config-1": distribution("1", "2", "3", "4", "5", "6"),
            },
            universe,
        )


def test_a_configuration_the_ledger_never_saw_is_refused(
    universe: TrialUniverse,
) -> None:
    """Otherwise the PBO and the trial count describe different searches.

    Args:
        universe: The matching trial universe.
    """
    with pytest.raises(InvariantViolationError, match="never recorded as trials"):
        probability_of_backtest_overfitting(
            {
                "config-0": distribution("1", "2", "3", "4"),
                "unrecorded": distribution("4", "3", "2", "1"),
            },
            universe,
        )


def test_the_result_carries_the_trial_universe(
    distributions: dict[str, PathDistribution], universe: TrialUniverse
) -> None:
    """Every metric in this package travels with the count.

    Args:
        distributions: The distributions.
        universe: The matching trial universe.
    """
    assert probability_of_backtest_overfitting(distributions, universe).universe is (
        universe
    )


def test_the_result_does_not_depend_on_mapping_insertion_order(
    distributions: dict[str, PathDistribution], universe: TrialUniverse
) -> None:
    """Ordering derives from sorted names, per P8.1d's hash-seed lesson.

    Args:
        distributions: The distributions.
        universe: The matching trial universe.
    """
    reversed_order = dict(reversed(list(distributions.items())))

    assert probability_of_backtest_overfitting(distributions, universe).value == (
        probability_of_backtest_overfitting(reversed_order, universe).value
    )


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    scores=st.lists(
        st.lists(st.integers(min_value=-50, max_value=50), min_size=4, max_size=4),
        min_size=2,
        max_size=4,
    )
)
def test_the_pbo_always_lies_in_the_unit_interval(scores: list[list[int]]) -> None:
    """Over arbitrary score matrices.

    Args:
        scores: One row of four path scores per configuration.
    """
    from qrp.optimization import NetReturnSeries, TrialLedger
    from tests.optimization.conftest import wave

    book = TrialLedger()
    built: dict[str, PathDistribution] = {}
    for index, row in enumerate(scores):
        name = f"config-{index}"
        book.evaluate(
            name,
            NetReturnSeries(
                values=wave(12, Decimal("0.004"), Decimal("0.0009"), index % 5),
                cost_drag=Decimal(0),
                events_delivered=12,
            ),
        )
        built[name] = PathDistribution(
            scores=tuple(Decimal(value) for value in row),
            horizon=HORIZON,
            embargo=EMBARGO,
        )

    result = probability_of_backtest_overfitting(built, book.seal())

    assert Decimal(0) <= result.value <= Decimal(1)
    assert result.combination_count == comb(4, 2)
