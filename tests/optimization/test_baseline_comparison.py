"""The comparison `skill.md` §6 requires, and the ways it refuses to be wrong.

The structural guarantees are constructor invariants rather than assertions, so
what these tests do is exercise them: a gross comparison is unrepresentable
because ``NetReturnSeries`` only comes from ``net_of_cost``; an in-sample one has
no ``Split`` to supply; a margin with no basis is refused.
"""

from __future__ import annotations

import dataclasses
from decimal import Decimal
from typing import Final

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.baselines import (
    BaselineFamily,
    RegularisationGrid,
    Selection,
    select,
)
from qrp.ml.validation.splitters import Embargo, LabelHorizon, PurgedKFold, Split
from qrp.optimization.baseline_comparison import (
    BaselineComparison,
    BeatMargin,
    ComparedResult,
)
from qrp.optimization.returns import NetReturnSeries

NAMES: Final = ("momentum", "value")

MARGIN: Final = BeatMargin(
    value=Decimal("0.001"),
    basis=(
        "Placeholder pending ratification. GOVERNANCE.md 9 makes promotion "
        "non-delegable, so the real margin is the Founder's."
    ),
)


def series(values: tuple[Decimal, ...]) -> NetReturnSeries:
    """Build a net series for a test.

    Constructed directly here rather than through ``net_of_cost``, which needs
    an event-driven run. ``tests/architecture/test_raw_sharpe_cannot_decide.py``
    scopes its provenance-seam rule to ``qrp/``, so a test fixture is outside it
    — and the guarantee under test is the comparison's, not the seam's.

    Args:
        values: The net returns.

    Returns:
        The series.
    """
    return NetReturnSeries(
        values=values, cost_drag=Decimal("0.002"), events_delivered=len(values)
    )


def baseline() -> Selection:
    """Fit a real baseline selection to compare against.

    Returns:
        The selection, carrying its uncounted-search mark.
    """
    features = [[Decimal(i % 7), Decimal((i * 3) % 5)] for i in range(120)]
    labels = [row[0] * Decimal("0.4") + row[1] * Decimal("-0.2") for row in features]
    grid = RegularisationGrid(strengths=(Decimal("0.01"),), l1_ratios=(Decimal("0.5"),))
    return select(
        BaselineFamily.RIDGE,
        features,
        labels,
        NAMES,
        grid,
        PurgedKFold(folds=3, horizon=LabelHorizon(4), embargo=Embargo(Decimal("0.01"))),
    )


def split(size: int) -> Split:
    """Build a purged split whose test block has a given size.

    Args:
        size: How many held-out observations.

    Returns:
        The split.
    """
    return Split(
        train=tuple(range(size)),
        test=tuple(range(size, size * 2)),
        horizon=LabelHorizon(4),
        embargo=Embargo(Decimal("0.01")),
    )


def comparison(
    baseline_values: tuple[Decimal, ...], candidate_values: tuple[Decimal, ...]
) -> BaselineComparison:
    """Build a comparison over two return series.

    Args:
        baseline_values: The baseline's held-out returns.
        candidate_values: The candidate's, over the same block.

    Returns:
        The comparison.
    """
    return BaselineComparison(
        baseline=baseline(),
        baseline_returns=series(baseline_values),
        candidate_returns=series(candidate_values),
        split=split(len(baseline_values)),
        margin=MARGIN,
    )


# --- U2.4: the margin is the Founder's ------------------------------------------


def test_a_margin_with_no_basis_is_refused() -> None:
    """P7.1a's pattern: a number with no recorded basis is one somebody guessed."""
    with pytest.raises(InvariantViolationError, match="no basis"):
        BeatMargin(value=Decimal("0.01"), basis="   ")


def test_a_negative_margin_is_refused() -> None:
    """It would let a candidate that did worse count as having beaten it."""
    with pytest.raises(InvariantViolationError, match="must not be negative"):
        BeatMargin(value=Decimal("-0.01"), basis="a reason")


def test_the_margin_has_no_default() -> None:
    """Awaiting a signature. No fallback exists to be used by accident."""
    fields = {field.name: field for field in dataclasses.fields(BeatMargin)}

    for name in ("value", "basis"):
        assert fields[name].default is dataclasses.MISSING, name
        assert fields[name].default_factory is dataclasses.MISSING, name


# --- U2.3: net-of-cost and out-of-sample -----------------------------------------


def test_the_comparison_requires_the_split_it_was_measured_on() -> None:
    """Out-of-sample is structural: an in-sample comparison has no split.

    ``Split`` makes the horizon and embargo mandatory, and ``LabelHorizon``
    refuses zero, so the evidence carried here cannot describe an unpurged cut.
    """
    compared = comparison(
        (Decimal("0.01"), Decimal("0.02")), (Decimal("0.03"), Decimal("0.04"))
    )

    assert compared.split.horizon.bars > 0
    assert len(compared.split.test) == 2


def test_series_of_different_lengths_are_refused() -> None:
    """A margin across different periods is a plausible number, wrongly paired."""
    with pytest.raises(InvariantViolationError, match="incorrect pairing"):
        BaselineComparison(
            baseline=baseline(),
            baseline_returns=series((Decimal("0.01"), Decimal("0.02"))),
            candidate_returns=series(
                (Decimal("0.03"), Decimal("0.04"), Decimal("0.05"))
            ),
            split=split(2),
            margin=MARGIN,
        )


def test_a_split_that_does_not_match_the_series_is_refused() -> None:
    """The split is the evidence; one that does not match is other evidence."""
    with pytest.raises(InvariantViolationError, match="out-of-sample"):
        BaselineComparison(
            baseline=baseline(),
            baseline_returns=series((Decimal("0.01"), Decimal("0.02"))),
            candidate_returns=series((Decimal("0.03"), Decimal("0.04"))),
            split=split(5),
            margin=MARGIN,
        )


def test_the_minimum_length_guarantee_lives_on_the_series_not_here() -> None:
    """One observation has no dispersion — and the comparison never sees one.

    ``NetReturnSeries`` refuses it first, so a second check inside
    ``BaselineComparison`` would be an unreachable branch: protection in
    appearance, never executed. Asserted here so a future author who adds one
    can see why it was left out.
    """
    with pytest.raises(InvariantViolationError, match="at least 2 observations"):
        series((Decimal("0.01"),))


# --- beating, and not beating ----------------------------------------------------


def test_a_candidate_that_clears_the_margin_beats_the_baseline() -> None:
    """The control. A rule that refused everything would block every advance."""
    compared = comparison(
        (Decimal("0.01"), Decimal("0.01")), (Decimal("0.05"), Decimal("0.05"))
    )

    assert compared.observed_margin == Decimal("0.04")
    assert compared.beats is True


def test_a_candidate_inside_the_margin_does_not_beat_it() -> None:
    """Better is not the same as better by enough."""
    compared = comparison(
        (Decimal("0.01"), Decimal("0.01")), (Decimal("0.0105"), Decimal("0.0105"))
    )

    assert compared.observed_margin == Decimal("0.0005")
    assert compared.beats is False


def test_a_worse_candidate_does_not_beat_it() -> None:
    """A real outcome, not an error — §6's condition is a condition."""
    compared = comparison(
        (Decimal("0.05"), Decimal("0.05")), (Decimal("0.01"), Decimal("0.01"))
    )

    assert compared.observed_margin < 0
    assert compared.beats is False


def test_beating_is_a_property_over_the_evidence_not_a_field() -> None:
    """Nothing to set, no force and no waive — GoNoGo's shape, for its reason."""
    fields = {field.name for field in dataclasses.fields(BaselineComparison)}

    assert "beats" not in fields
    assert "advances" not in fields


# --- U1.7: the uncounted mark reaches the comparison ------------------------------


def test_the_comparison_surfaces_the_baseline_s_uncounted_search() -> None:
    """The exposure travels as far as the result does.

    Not a correction — the search is still uncounted. What this asserts is that
    a reader of the comparison can see it without reaching into the selection.
    """
    compared = comparison(
        (Decimal("0.01"), Decimal("0.01")), (Decimal("0.05"), Decimal("0.05"))
    )

    assert compared.uncounted_fits == compared.baseline.search.fits
    assert compared.uncounted_fits > 0


# --- U2.2: a result cannot be presented without its comparison --------------------


def test_a_compared_result_carries_its_comparison() -> None:
    """The type through which a candidate is presented."""
    compared = comparison(
        (Decimal("0.01"), Decimal("0.01")), (Decimal("0.05"), Decimal("0.05"))
    )

    result = ComparedResult(name="gradient-boosted-v2", comparison=compared)

    assert result.advances is True
    assert result.comparison.baseline.search.fits > 0


def test_the_comparison_field_has_no_default() -> None:
    """A default would make the baseline optional, which §6 forbids."""
    fields = {field.name: field for field in dataclasses.fields(ComparedResult)}

    assert fields["comparison"].default is dataclasses.MISSING
    assert fields["comparison"].default_factory is dataclasses.MISSING


def test_an_unnamed_result_is_refused() -> None:
    """A result nobody can identify occupies a row that reads as a measurement."""
    compared = comparison(
        (Decimal("0.01"), Decimal("0.01")), (Decimal("0.05"), Decimal("0.05"))
    )

    with pytest.raises(InvariantViolationError, match="blank name"):
        ComparedResult(name="  ", comparison=compared)
