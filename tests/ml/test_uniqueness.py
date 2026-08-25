"""Uniqueness weights, and a sequential bootstrap whose draws are distinct."""

from __future__ import annotations

import inspect
from decimal import Decimal

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.labelling import LabelSpan
from qrp.ml.validation.resampling import _mix
from qrp.ml.validation.uniqueness import (
    MIN_DRAWS,
    NORMALISATION_TOLERANCE,
    SequentialBootstrap,
    average_uniqueness,
    concurrency,
    sample_weights,
)


def overlapping(count: int, stride: int, length: int) -> tuple[LabelSpan, ...]:
    """Return evenly spaced, overlapping spans.

    Args:
        count: How many labels.
        stride: Bars between successive event bars.
        length: How many bars each label spans, inclusive.

    Returns:
        The spans.
    """
    return tuple(
        LabelSpan(start=index * stride, end=index * stride + length - 1)
        for index in range(count)
    )


def test_concurrency_counts_labels_per_bar() -> None:
    """By hand: two labels overlapping on bars 2 and 3."""
    spans = (LabelSpan(0, 3), LabelSpan(2, 5))

    assert concurrency(spans, 6) == (1, 1, 2, 2, 1, 1)


def test_a_bar_no_label_touches_counts_zero() -> None:
    """Reported rather than omitted, so a gap in coverage is visible."""
    spans = (LabelSpan(0, 1), LabelSpan(4, 5))

    assert concurrency(spans, 6) == (1, 1, 0, 0, 1, 1)


def test_a_label_nothing_overlaps_is_fully_unique() -> None:
    """Uniqueness one, exactly, in Decimal."""
    spans = (LabelSpan(0, 1), LabelSpan(4, 5))

    assert average_uniqueness(spans, 6) == (Decimal(1), Decimal(1))


def test_uniqueness_matches_the_estimator_written_out() -> None:
    """`governance.md` §8.8 — measured against the formula, not self-consistency.

    Label 0 spans bars 0..3 with concurrency (1, 1, 2, 2), so its uniqueness is
    ``(1 + 1 + 1/2 + 1/2) / 4``.
    """
    spans = (LabelSpan(0, 3), LabelSpan(2, 5))

    unique = average_uniqueness(spans, 6)

    assert unique[0] == (Decimal(1) + 1 + Decimal(1) / 2 + Decimal(1) / 2) / 4
    assert unique[1] == unique[0]


def test_a_heavily_overlapped_label_is_down_weighted() -> None:
    """SV-1.3's demonstration, and the whole reason the module exists.

    One label sits alone; three others sit on top of each other. The lonely one
    must carry more weight than any of the crowd.
    """
    crowd = (LabelSpan(0, 4), LabelSpan(0, 4), LabelSpan(0, 4))
    alone = (LabelSpan(10, 14),)
    spans = (*crowd, *alone)

    weights = sample_weights(spans, 20)

    assert weights.uniqueness[3] == Decimal(1)
    # A third has no terminating decimal expansion, so this is the one place in
    # the package where a tolerance is honest rather than a shortcut.
    assert abs(weights.uniqueness[0] - Decimal(1) / 3) < NORMALISATION_TOLERANCE
    assert weights.weights[3] > weights.weights[0]
    assert abs(weights.weights[3] - weights.weights[0] * 3) < NORMALISATION_TOLERANCE


def test_the_weights_sum_to_one() -> None:
    """A probability vector over the training set."""
    weights = sample_weights(overlapping(8, 3, 7), 40)
    residual = abs(sum(weights.weights, Decimal(0)) - Decimal(1))

    assert residual <= NORMALISATION_TOLERANCE * len(weights.weights)
    # And the residual is real, not zero -- so the tolerance above is doing
    # work rather than hiding an exact result behind a bound.
    assert residual > Decimal(0)


def test_the_weights_carry_the_overlap_they_came_from() -> None:
    """A weight vector divorced from its concurrency can only be believed."""
    spans = (LabelSpan(0, 3), LabelSpan(2, 5))

    weights = sample_weights(spans, 6)

    assert weights.concurrency == concurrency(spans, 6)
    assert weights.overlapped_bars == 2


def test_no_overlap_means_the_correction_changed_nothing() -> None:
    """And the reader is told so rather than left to infer it."""
    weights = sample_weights((LabelSpan(0, 1), LabelSpan(4, 5)), 6)

    assert weights.overlapped_bars == 0
    assert weights.weights == (Decimal(1) / 2, Decimal(1) / 2)


def test_a_mismatched_weight_vector_cannot_be_constructed() -> None:
    """The guard is on the type."""
    from qrp.ml.validation.uniqueness import SampleWeights

    with pytest.raises(InvariantViolationError, match="weights against"):
        SampleWeights(
            weights=(Decimal(1),),
            uniqueness=(Decimal(1), Decimal(1)),
            concurrency=(1, 1),
        )


def test_weights_that_are_not_a_probability_vector_are_refused() -> None:
    """A tolerance is not a licence: a residual larger than rounding is a defect.

    The bound is derived from the decimal context, so this plants a miss far
    outside it and observes the refusal.
    """
    from qrp.ml.validation.uniqueness import SampleWeights

    with pytest.raises(InvariantViolationError, match="missing one by"):
        SampleWeights(
            weights=(Decimal("0.4"), Decimal("0.4")),
            uniqueness=(Decimal(1), Decimal(1)),
            concurrency=(1, 1),
        )


def test_the_last_candidate_is_reachable() -> None:
    """The inverse-CDF's final branch is a bucket, not an unreachable guard.

    Measured over a whole draw rather than reasoned about: if the last index
    were only ever returned as a fall-through it would never appear.
    """
    spans = (LabelSpan(0, 1), LabelSpan(4, 5), LabelSpan(8, 9))

    drawn = SequentialBootstrap(draws=50, size=3).indices(spans, 12)
    flat = {index for one in drawn for index in one}

    assert flat == {0, 1, 2}


def test_empty_spans_are_refused() -> None:
    """Not a set of fully unique labels; an absent measurement."""
    with pytest.raises(InvariantViolationError, match="no label spans"):
        concurrency((), 10)


def test_an_empty_series_is_refused() -> None:
    """A span cannot be counted against no bars."""
    with pytest.raises(InvariantViolationError, match="cannot carry a label span"):
        concurrency((LabelSpan(0, 0),), 0)


def test_a_span_running_past_the_series_is_refused() -> None:
    """Counting against the wrong series reports concurrency for absent bars."""
    with pytest.raises(InvariantViolationError, match="lie outside a 5-bar series"):
        concurrency((LabelSpan(0, 9),), 5)


# --------------------------------------------------------------------------
# The sequential bootstrap
# --------------------------------------------------------------------------


def test_a_draw_holds_the_requested_number_of_labels() -> None:
    """Sampling is with replacement, so a draw is as long as it was asked to be."""
    spans = overlapping(12, 3, 7)

    drawn = SequentialBootstrap(draws=5, size=12).indices(spans, 40)

    assert len(drawn) == 5
    assert {len(one) for one in drawn} == {12}


def test_every_drawn_index_is_a_real_label() -> None:
    """No draw falls off the end of the candidate list."""
    spans = overlapping(12, 3, 7)

    drawn = SequentialBootstrap(draws=20, size=12).indices(spans, 40)

    assert all(0 <= index < len(spans) for one in drawn for index in one)


@pytest.mark.parametrize("draws", [100, 500])
def test_the_distinct_draw_count_equals_the_requested_count(draws: int) -> None:
    """SV-1.4, and the defect P8.3b found in the block bootstrap.

    M8.2's affine block placement capped distinct resamples at the series
    length: 500 requested produced 40. A sequential draw is MORE susceptible,
    not less, because its per-step distribution collapses toward the same few
    candidates. So the count is measured rather than assumed, at two sizes.
    """
    spans = overlapping(12, 3, 7)

    drawn = SequentialBootstrap(draws=draws, size=12).indices(spans, 40)

    assert len(set(drawn)) == draws


def test_a_draw_is_the_same_sequence_whenever_it_is_asked_for() -> None:
    """No RNG, no seed, no call-order dependence."""
    spans = overlapping(12, 3, 7)
    bootstrap = SequentialBootstrap(draws=8, size=12)

    first = bootstrap.indices(spans, 40)
    second = bootstrap.indices(spans, 40)

    assert first == second


def test_a_longer_run_extends_the_shorter_one() -> None:
    """Draw ``d`` does not depend on how many draws were requested.

    A draw whose content moved with the requested count would make every figure
    computed from it a property of the batch size.
    """
    spans = overlapping(12, 3, 7)

    short = SequentialBootstrap(draws=4, size=12).indices(spans, 40)
    long = SequentialBootstrap(draws=16, size=12).indices(spans, 40)

    assert long[:4] == short


def test_the_draw_prefers_labels_the_drawn_set_does_not_overlap() -> None:
    """The property that makes this a SEQUENTIAL bootstrap rather than a uniform one.

    Three labels stacked on one stretch of the series and one sitting alone. The
    lonely label must be over-represented relative to a uniform draw, because
    after any of the crowd is drawn the rest of the crowd becomes less likely.
    """
    spans = (LabelSpan(0, 4), LabelSpan(0, 4), LabelSpan(0, 4), LabelSpan(10, 14))

    drawn = SequentialBootstrap(draws=200, size=4).indices(spans, 20)
    flat = [index for one in drawn for index in one]
    lonely = flat.count(3)

    assert lonely > len(flat) / 4


def test_the_draw_is_not_a_uniform_sample() -> None:
    """Measured against the uniform baseline it must beat.

    Without this a bootstrap that ignored uniqueness entirely would pass every
    other test in this file.
    """
    spans = (LabelSpan(0, 4), LabelSpan(0, 4), LabelSpan(0, 4), LabelSpan(10, 14))

    drawn = SequentialBootstrap(draws=200, size=4).indices(spans, 20)
    flat = [index for one in drawn for index in one]
    counts = [flat.count(index) for index in range(4)]

    assert counts[3] > max(counts[:3])


def test_a_single_draw_is_refused() -> None:
    """One draw is one sample, and a distribution over it has no width."""
    with pytest.raises(InvariantViolationError, match=f"at least {MIN_DRAWS} draws"):
        SequentialBootstrap(draws=1, size=4)


def test_an_empty_draw_is_refused() -> None:
    """A draw holding nothing is not a draw."""
    with pytest.raises(InvariantViolationError, match="at least one label"):
        SequentialBootstrap(draws=4, size=0)


def test_the_bootstrap_refuses_spans_it_cannot_count() -> None:
    """The same guard the weights use, not a second one."""
    with pytest.raises(InvariantViolationError, match="no label spans"):
        SequentialBootstrap(draws=4, size=2).indices((), 10)


def test_no_bootstrap_field_has_a_default() -> None:
    """Checked against the signature."""
    for parameter in inspect.signature(SequentialBootstrap).parameters.values():
        assert parameter.default is inspect.Parameter.empty, parameter.name


def test_the_draw_primitive_is_the_block_bootstrap_s_own() -> None:
    """Reuse, proved by identity rather than by a comment.

    ``_mix`` is P8.3b's SplitMix64 finalizer, imported from
    :mod:`qrp.ml.validation.resampling`. If this module had forked it, the two
    would drift the first time either changed — which is the ADR-0013 failure
    shape applied to a numeric primitive.
    """
    import qrp.ml.validation.resampling as resampling
    import qrp.ml.validation.uniqueness as uniqueness

    assert vars(uniqueness)["_mix"] is vars(resampling)["_mix"]
    assert _mix(0) == resampling._mix(0)


def test_no_module_level_randomness_is_imported() -> None:
    """No RNG and no seed anywhere in the resampling package.

    Walked rather than asserted about the source text, so a `random` import
    added later fails here.
    """
    import ast
    from pathlib import Path

    package = Path(__file__).resolve().parents[2] / "qrp" / "ml" / "validation"
    imported: set[str] = set()
    for module in sorted(package.glob("*.py")):
        tree = ast.parse(module.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
            elif isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)

    assert imported, "no imports were found; the walk is not walking anything."
    assert not imported & {"random", "secrets", "numpy"}
