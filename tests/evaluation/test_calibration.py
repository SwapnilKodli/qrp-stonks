"""Reliability, the Murphy decomposition, and the term most implementations drop."""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.evaluation.calibration import (
    MIN_BINS,
    SPARSE_BIN_OBSERVATIONS,
    BinEdges,
    BrierDecomposition,
    ReliabilityBin,
    ReliabilityCurve,
    brier_decomposition,
    reliability_curve,
)
from qrp.evaluation.records import ResolvedPrediction, window_over

START: Final = datetime(2026, 1, 1, tzinfo=UTC)

DECILES: Final = BinEdges(
    edges=tuple(Decimal(index) / 10 for index in range(11)),
    basis=(
        "deciles; a fixture only. A real binning is an analytical decision and "
        "governance.md 9 leaves it with whoever reads the diagram."
    ),
)


def records(
    pairs: tuple[tuple[str, int], ...], tag: str = "p"
) -> tuple[ResolvedPrediction, ...]:
    """Return resolved predictions from ``(probability, outcome)`` pairs.

    Args:
        pairs: The forecasts and what happened.
        tag: Prefix for the prediction keys, so two sets do not collide.

    Returns:
        The records, one per pair, each resolved three days after its forecast.
    """
    return tuple(
        ResolvedPrediction(
            prediction_key=f"{tag}-{index}",
            strategy_key="momentum-1",
            probability=Decimal(probability),
            realised=bool(outcome),
            asof=START + timedelta(days=index),
            available_ts=START + timedelta(days=index + 3),
        )
        for index, (probability, outcome) in enumerate(pairs)
    )


#: A forecaster that emits the base rate to everything. Perfectly calibrated,
#: entirely useless -- the case a single Brier score cannot distinguish.
CALIBRATED_BUT_USELESS: Final = records(
    tuple(("0.5", index % 2) for index in range(200)), "a"
)

#: A forecaster that ranks informatively and is overconfident about it: it says
#: 0.9 where 0.7 happens and 0.1 where 0.3 does. Chosen so its reliability and
#: resolution are equal, which makes its Brier score IDENTICAL to the one above.
INFORMATIVE_BUT_OVERCONFIDENT: Final = records(
    tuple(("0.9", 1 if index < 70 else 0) for index in range(100))
    + tuple(("0.1", 1 if index < 30 else 0) for index in range(100)),
    "b",
)


# --------------------------------------------------------------------------
# Binning is configured, never defaulted
# --------------------------------------------------------------------------


def test_no_bin_edges_field_has_a_default() -> None:
    """The binning moves every figure, so it cannot arrive by omission."""
    for parameter in inspect.signature(BinEdges).parameters.values():
        assert parameter.default is inspect.Parameter.empty, parameter.name


def test_a_blank_binning_basis_is_refused() -> None:
    """SV-1.3. An unstated analytical decision is still a decision."""
    with pytest.raises(InvariantViolationError, match="need a written basis"):
        BinEdges(edges=(Decimal(0), Decimal(1) / 2, Decimal(1)), basis="   ")


def test_a_single_bin_is_refused() -> None:
    """With one bin the resolution is identically zero and there is no diagonal."""
    with pytest.raises(InvariantViolationError, match=f"at least {MIN_BINS} bins"):
        BinEdges(edges=(Decimal(0), Decimal(1)), basis="planted")


def test_non_ascending_edges_are_refused() -> None:
    """A forecast would fall into neither bin or both."""
    with pytest.raises(InvariantViolationError, match="strictly ascending"):
        BinEdges(
            edges=(Decimal(0), Decimal("0.6"), Decimal("0.4"), Decimal(1)),
            basis="planted",
        )


def test_edges_that_do_not_span_the_axis_are_refused() -> None:
    """A curve over a subset of its own sample is not a curve over that sample."""
    with pytest.raises(InvariantViolationError, match=r"span the whole probability"):
        BinEdges(
            edges=(Decimal("0.1"), Decimal("0.5"), Decimal("0.9")), basis="planted"
        )


@pytest.mark.parametrize(
    ("probability", "expected"),
    [("0", 0), ("0.05", 0), ("0.1", 1), ("0.55", 5), ("0.99", 9), ("1", 9)],
)
def test_a_forecast_lands_in_exactly_one_bin(probability: str, expected: int) -> None:
    """Half-open bins, and the last one closes so a forecast of one has a home."""
    assert DECILES.index_of(Decimal(probability)) == expected


# --------------------------------------------------------------------------
# Reliability
# --------------------------------------------------------------------------


def test_a_perfectly_calibrated_forecaster_sits_on_the_diagonal() -> None:
    """Every populated bin's gap is zero."""
    curve = reliability_curve(CALIBRATED_BUT_USELESS, DECILES)

    for item in curve.populated_bins:
        assert item.gap == Decimal(0)


def test_an_overconfident_forecaster_shows_a_positive_gap() -> None:
    """SV-1.1's direction, and the one `skill.md` §9 warns about.

    Over-confidence is what over-bets: Kelly consumes the forecast, so a
    forecaster saying 0.9 where 0.7 happens sizes as though it were 0.9.
    """
    curve = reliability_curve(INFORMATIVE_BUT_OVERCONFIDENT, DECILES)
    high = next(item for item in curve.populated_bins if item.lower == Decimal("0.9"))
    # 0.1 lands in the bin [0.1, 0.2), not the first one -- the bins are
    # half-open from below, so an edge value opens the bin above it.
    low = next(item for item in curve.populated_bins if item.lower == Decimal("0.1"))

    assert high.mean_predicted == Decimal("0.9")
    assert high.realised_frequency == Decimal("0.7")
    assert high.gap == Decimal("0.2")
    assert low.gap == Decimal("-0.2")


def test_empty_bins_are_reported_not_dropped() -> None:
    """An empty bin is a region the forecaster never visited."""
    curve = reliability_curve(INFORMATIVE_BUT_OVERCONFIDENT, DECILES)

    assert len(curve.bins) == 10
    assert len(curve.populated_bins) == 2
    assert all(item.count == 0 for item in curve.bins if not item.populated)


def test_an_empty_bins_zero_gap_does_not_mean_calibrated() -> None:
    """It means nothing measured there, and the count is what says so."""
    curve = reliability_curve(INFORMATIVE_BUT_OVERCONFIDENT, DECILES)
    empty = next(item for item in curve.bins if not item.populated)

    assert empty.gap == Decimal(0)
    assert empty.count == 0
    assert empty not in curve.populated_bins


def test_sparse_bins_are_named_rather_than_filtered() -> None:
    """A bin of three reports a frequency from {0, 1/3, 2/3, 1} — no estimate."""
    sparse = records(
        (("0.15", 1), ("0.15", 0), ("0.15", 1), ("0.85", 1), ("0.85", 1)), "sparse"
    )

    curve = reliability_curve(sparse, DECILES)

    assert {item.count for item in curve.sparse_bins} == {3, 2}
    assert len(curve.populated_bins) == 2
    assert all(item.count < SPARSE_BIN_OBSERVATIONS for item in curve.sparse_bins)


def test_a_well_populated_bin_is_not_called_sparse() -> None:
    """The control: a rule that flagged everything would say nothing."""
    curve = reliability_curve(CALIBRATED_BUT_USELESS, DECILES)

    assert curve.sparse_bins == ()
    assert curve.populated_bins[0].count == 200


def test_the_curve_carries_its_sample_size_and_its_period() -> None:
    """U1.3. A curve from 40 observations and one from 40,000 are different claims."""
    curve = reliability_curve(INFORMATIVE_BUT_OVERCONFIDENT, DECILES)

    assert curve.observations == 200
    assert curve.window == window_over(INFORMATIVE_BUT_OVERCONFIDENT)
    assert curve.window.start == START
    assert curve.edges is DECILES


def test_the_largest_gap_names_the_worst_bin() -> None:
    """So a reader is pointed at the miscalibration rather than hunting it."""
    curve = reliability_curve(INFORMATIVE_BUT_OVERCONFIDENT, DECILES)

    assert abs(curve.largest_gap.gap) == Decimal("0.2")


def test_a_curve_over_no_observations_is_refused() -> None:
    """Every bin empty, every gap zero: indistinguishable from perfection."""
    with pytest.raises(InvariantViolationError, match="reports a perfect diagonal"):
        ReliabilityCurve(
            bins=(
                ReliabilityBin(Decimal(0), Decimal(1), 0, Decimal(0), Decimal(0)),
                ReliabilityBin(Decimal(0), Decimal(1), 0, Decimal(0), Decimal(0)),
            ),
            observations=0,
            window=window_over(CALIBRATED_BUT_USELESS),
            edges=DECILES,
        )


def test_an_empty_sample_is_refused() -> None:
    """A perfect diagonal and a zero Brier score both read like an excellent model."""
    with pytest.raises(InvariantViolationError, match="no resolved predictions"):
        reliability_curve((), DECILES)


def test_a_repeated_prediction_key_is_refused() -> None:
    """One prediction counted twice weights its bin twice."""
    duplicated = records((("0.5", 1),), "dup") * 2

    with pytest.raises(InvariantViolationError, match="prediction keys repeat"):
        reliability_curve(duplicated, DECILES)


def test_a_negative_bin_count_is_refused() -> None:
    """The guard sits on the type."""
    with pytest.raises(InvariantViolationError, match="cannot hold"):
        ReliabilityBin(Decimal(0), Decimal(1), -1, Decimal(0), Decimal(0))


# --------------------------------------------------------------------------
# The Murphy decomposition
# --------------------------------------------------------------------------


def test_the_decomposition_separates_what_the_single_number_cannot() -> None:
    """SV-1.2, and the reason `skill.md` §13's rule exists.

    Two forecasters with the **identical** raw Brier score. One is perfectly
    calibrated and carries no information; the other ranks informatively and is
    overconfident about it. The score says they are equally good. The components
    say they need opposite responses: the first needs a better model, the second
    needs its probabilities corrected before Kelly consumes them.
    """
    useless = brier_decomposition(CALIBRATED_BUT_USELESS, DECILES)
    informative = brier_decomposition(INFORMATIVE_BUT_OVERCONFIDENT, DECILES)

    assert useless.score == informative.score == Decimal("0.25")

    assert useless.reliability == Decimal(0)
    assert useless.resolution == Decimal(0)

    assert informative.reliability == Decimal("0.04")
    assert informative.resolution == Decimal("0.04")

    assert informative.resolution > useless.resolution
    assert informative.reliability > useless.reliability


def test_the_three_terms_reconstruct_the_binned_score() -> None:
    """Murphy's identity, exactly, in Decimal."""
    result = brier_decomposition(INFORMATIVE_BUT_OVERCONFIDENT, DECILES)

    assert (
        result.reliability - result.resolution + result.uncertainty
        == result.binned_score
    )


def test_the_within_bin_term_closes_the_gap_to_the_raw_score() -> None:
    """The identity that actually holds, by construction rather than by luck."""
    result = brier_decomposition(INFORMATIVE_BUT_OVERCONFIDENT, DECILES)

    assert result.binned_score + result.within_bin == result.score


def test_the_within_bin_term_is_zero_when_forecasts_are_constant_in_a_bin() -> None:
    """Both fixtures emit one value per bin, so the binning hid nothing."""
    assert brier_decomposition(CALIBRATED_BUT_USELESS, DECILES).within_bin == Decimal(0)
    assert brier_decomposition(
        INFORMATIVE_BUT_OVERCONFIDENT, DECILES
    ).within_bin == Decimal(0)


def test_the_within_bin_term_is_non_zero_when_a_bin_hides_spread() -> None:
    """The term most implementations drop, measured firing.

    Two bins, each holding forecasts that differ inside it. The decomposition's
    three terms do **not** sum to the raw score, and the difference is exactly
    what the binning threw away — reported rather than silently absorbed.
    """
    coarse = BinEdges(edges=(Decimal(0), Decimal(1) / 2, Decimal(1)), basis="halves")
    spread = records((("0.05", 0), ("0.45", 1), ("0.55", 0), ("0.95", 1)), "spread")

    result = brier_decomposition(spread, coarse)

    assert result.within_bin != Decimal(0)
    assert result.binned_score != result.score
    assert result.binned_score + result.within_bin == result.score


def test_the_raw_score_matches_the_definition_written_out() -> None:
    """`governance.md` §8.8 — measured against the formula, not self-consistency."""
    sample = records((("0.9", 1), ("0.2", 0), ("0.6", 1), ("0.3", 1)), "raw")
    expected = (
        (Decimal("0.9") - 1) ** 2
        + (Decimal("0.2") - 0) ** 2
        + (Decimal("0.6") - 1) ** 2
        + (Decimal("0.3") - 1) ** 2
    ) / 4

    assert brier_decomposition(sample, DECILES).score == expected


def test_uncertainty_is_a_property_of_the_outcomes_alone() -> None:
    """Nothing a forecaster does moves it, so it is a floor rather than a score."""
    outcomes = tuple(1 if index < 70 else 0 for index in range(100))
    confident = records(tuple(("0.9", o) for o in outcomes), "c")
    timid = records(tuple(("0.5", o) for o in outcomes), "t")

    base = Decimal("0.7") * (Decimal(1) - Decimal("0.7"))

    assert brier_decomposition(confident, DECILES).uncertainty == base
    assert brier_decomposition(timid, DECILES).uncertainty == base


def test_the_skill_score_is_zero_for_a_base_rate_forecaster() -> None:
    """Emitting the base rate beats nothing, whatever its calibration looks like."""
    assert brier_decomposition(
        CALIBRATED_BUT_USELESS, DECILES
    ).skill_against_base_rate == Decimal(0)


def test_the_skill_score_does_not_divide_by_a_zero_base_rate_variance() -> None:
    """When the outcome never varied there was no uncertainty to reduce."""
    invariant = records(tuple(("0.9", 1) for _ in range(20)), "inv")

    result = brier_decomposition(invariant, DECILES)

    assert result.uncertainty == Decimal(0)
    assert result.skill_against_base_rate == Decimal(0)


def test_the_decomposition_carries_its_sample_period_and_binning() -> None:
    """U1.3, on the score as well as the curve."""
    result = brier_decomposition(INFORMATIVE_BUT_OVERCONFIDENT, DECILES)

    assert result.observations == 200
    assert result.bins == 10
    assert result.window.rendered().startswith("2026-01-01T00:00:00+00:00/")


def test_a_decomposition_over_no_observations_is_refused() -> None:
    """A score of zero over nothing is an absent measurement."""
    with pytest.raises(InvariantViolationError, match="absent measurement"):
        BrierDecomposition(
            score=Decimal(0),
            reliability=Decimal(0),
            resolution=Decimal(0),
            uncertainty=Decimal(0),
            within_bin=Decimal(0),
            observations=0,
            window=window_over(CALIBRATED_BUT_USELESS),
            bins=10,
        )


def test_the_within_bin_term_cannot_be_supplied_by_a_caller() -> None:
    """Structural: it is derived from the numbers it reconciles.

    A caller who could state it independently could state an identity that
    holds, over numbers that do not.
    """
    parameters = set(inspect.signature(brier_decomposition).parameters)

    assert parameters == {"records", "edges"}


def test_the_binning_changes_the_decomposition() -> None:
    """The claim the docstring makes, measured rather than asserted.

    If the terms were binning-independent, requiring the edges to be configured
    would be ceremony rather than a decision.
    """
    coarse = BinEdges(edges=(Decimal(0), Decimal(1) / 2, Decimal(1)), basis="halves")
    spread = records((("0.05", 0), ("0.45", 1), ("0.55", 0), ("0.95", 1)), "spread")

    fine = brier_decomposition(spread, DECILES)
    blunt = brier_decomposition(spread, coarse)

    assert fine.score == blunt.score
    assert fine.reliability != blunt.reliability
    assert fine.resolution != blunt.resolution


def test_the_computation_is_deterministic() -> None:
    """Same inputs, same figures, twice."""
    first = brier_decomposition(INFORMATIVE_BUT_OVERCONFIDENT, DECILES)
    second = brier_decomposition(INFORMATIVE_BUT_OVERCONFIDENT, DECILES)

    assert first == second
