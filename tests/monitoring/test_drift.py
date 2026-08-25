"""The Population Stability Index, and what it refuses to report."""

from __future__ import annotations

import math
from decimal import Decimal

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.monitoring.drift import (
    MIN_BINS,
    Histogram,
    population_stability_index,
)

BINS = ("low", "mid", "high")


def test_identical_distributions_score_zero() -> None:
    """A distribution against itself has not drifted."""
    reference = Histogram(bins=BINS, counts=(100, 200, 100))
    index = population_stability_index(reference, reference)

    assert index.value == Decimal(0)
    assert index.bins == 3
    assert index.reference_observations == 400
    assert index.current_observations == 400


def test_the_index_is_symmetric() -> None:
    """PSI is the Jeffreys divergence, so swapping the arguments changes nothing.

    Asserted because the module's docstring claims it, and a claim in a docstring
    that nothing checks is a claim about the author's intention.
    """
    left = Histogram(bins=BINS, counts=(100, 200, 100))
    right = Histogram(bins=BINS, counts=(40, 300, 60))

    forward = population_stability_index(left, right).value
    backward = population_stability_index(right, left).value

    assert abs(forward - backward) < Decimal("1e-9")


def test_a_larger_shift_scores_higher() -> None:
    """Monotone in how far the distribution moved."""
    reference = Histogram(bins=BINS, counts=(100, 200, 100))
    nudged = Histogram(bins=BINS, counts=(110, 190, 100))
    shoved = Histogram(bins=BINS, counts=(300, 50, 50))

    assert (
        population_stability_index(reference, nudged).value
        < population_stability_index(reference, shoved).value
    )


def test_the_value_matches_the_formula() -> None:
    """Computed against the estimator written out by hand.

    `governance.md` §8.8 -- measure rather than assert a property that would hold
    for any monotone function of the difference.
    """
    reference = Histogram(bins=BINS, counts=(100, 200, 100))
    current = Histogram(bins=BINS, counts=(50, 250, 100))

    expected = 0.0
    for ref, cur in zip(reference.counts, current.counts, strict=True):
        e = ref / 400
        o = cur / 400
        expected += (o - e) * math.log(o / e)

    measured = float(population_stability_index(reference, current).value)
    assert measured == pytest.approx(expected, abs=1e-12)


def test_the_bands_are_crossable_by_a_realistic_shift() -> None:
    """§11.1's 0.1 warn band is reachable, so the threshold is not decorative.

    A monitor whose signal can never reach its own warn level is the vacuous
    pass this repository keeps finding: green forever, measuring nothing.
    """
    reference = Histogram(bins=BINS, counts=(100, 200, 100))
    drifted = Histogram(bins=BINS, counts=(170, 160, 70))

    assert population_stability_index(reference, drifted).value > Decimal("0.1")


def test_contributions_name_the_bin_that_moved() -> None:
    """The reading says *which* region moved, not only that something did."""
    reference = Histogram(bins=BINS, counts=(100, 200, 100))
    current = Histogram(bins=BINS, counts=(100, 200, 400))

    index = population_stability_index(reference, current)

    assert [name for name, _ in index.contributions] == list(BINS)
    assert index.largest_contributor[0] == "high"
    assert sum((value for _, value in index.contributions), Decimal(0)) == index.value


def test_an_empty_reference_bin_is_refused_not_smoothed() -> None:
    """The module's central honesty claim, and the one worth a planted case.

    Substituting a small constant is the conventional fix and it makes the index
    a property of the constant. Refusing says what is true: the reference sample
    cannot speak about that region.
    """
    reference = Histogram(bins=BINS, counts=(100, 0, 100))
    current = Histogram(bins=BINS, counts=(100, 50, 100))

    with pytest.raises(InvariantViolationError, match="reference bins are empty"):
        population_stability_index(reference, current)


def test_an_emptied_current_bin_contributes_zero() -> None:
    """The limit of ``(0 - e) ln(0 / e)`` is zero, and the bin still appears."""
    reference = Histogram(bins=BINS, counts=(100, 200, 100))
    current = Histogram(bins=BINS, counts=(100, 200, 0))

    index = population_stability_index(reference, current)

    assert dict(index.contributions)["high"] == Decimal(0)
    assert len(index.contributions) == 3


def test_misaligned_bins_are_refused() -> None:
    """A per-bin sum over different bins compares one region against another."""
    reference = Histogram(bins=BINS, counts=(100, 200, 100))
    current = Histogram(bins=("low", "mid", "highest"), counts=(100, 200, 100))

    with pytest.raises(InvariantViolationError, match="binned differently"):
        population_stability_index(reference, current)


def test_one_bin_is_refused() -> None:
    """With one bin PSI is identically zero: stability about no comparison."""
    with pytest.raises(InvariantViolationError, match=f"at least {MIN_BINS} bins"):
        Histogram(bins=("everything",), counts=(500,))


def test_a_repeated_bin_label_is_refused() -> None:
    """Two bins under one name cannot be aligned against a reference."""
    with pytest.raises(InvariantViolationError, match="repeats a bin label"):
        Histogram(bins=("low", "low", "high"), counts=(1, 2, 3))


def test_a_negative_count_is_refused() -> None:
    """A count is a count."""
    with pytest.raises(InvariantViolationError, match="cannot be negative"):
        Histogram(bins=BINS, counts=(1, -2, 3))


def test_an_empty_histogram_is_refused() -> None:
    """Zero observations is an absent measurement, not a flat distribution."""
    with pytest.raises(InvariantViolationError, match="histogram is empty"):
        Histogram(bins=BINS, counts=(0, 0, 0))


def test_mismatched_lengths_are_refused() -> None:
    """One count per bin."""
    with pytest.raises(InvariantViolationError, match="bin labels and"):
        Histogram(bins=BINS, counts=(1, 2))


def test_shares_sum_to_one_exactly() -> None:
    """Decimal throughout, so the shares are exact rather than nearly exact."""
    histogram = Histogram(bins=BINS, counts=(1, 1, 2))

    assert sum(histogram.shares, Decimal(0)) == Decimal(1)
    assert histogram.shares == (Decimal("0.25"), Decimal("0.25"), Decimal("0.5"))


def test_the_smallest_sample_is_the_one_that_governs_noise() -> None:
    """Carried so a reader can see when the reading is dominated by sampling."""
    index = population_stability_index(
        Histogram(bins=BINS, counts=(100, 200, 100)),
        Histogram(bins=BINS, counts=(3, 4, 5)),
    )

    assert index.smallest_sample == 12
