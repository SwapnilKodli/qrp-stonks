"""The block bootstrap: derived block length, deterministic enumeration."""

from __future__ import annotations

from decimal import Decimal
from typing import Final

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation import (
    MIN_BLOCK_LENGTH,
    BlockBootstrap,
    BlockLength,
    autocorrelation,
    block_length_from_autocorrelation,
)

THRESHOLD: Final = Decimal("0.2")


def persistent(length: int, decay: str = "0.9") -> tuple[Decimal, ...]:
    """Build a deterministic AR(1)-like series with strong persistence.

    No RNG: the series is a decaying alternation, so its autocorrelation is a
    property of the construction rather than of a seed.

    Args:
        length: How many observations.
        decay: The per-step decay.

    Returns:
        The series.
    """
    factor = Decimal(decay)
    value = Decimal(1)
    series: list[Decimal] = []
    for index in range(length):
        series.append(value + Decimal(index) / Decimal(1000))
        value *= factor
    return tuple(series)


def test_autocorrelation_is_one_at_lag_zero_by_construction() -> None:
    """Lag zero is not measurable and is refused rather than returning one."""
    with pytest.raises(InvariantViolationError, match="a lag must lie"):
        autocorrelation(persistent(50), 0)


def test_a_lag_beyond_the_series_is_refused() -> None:
    """There is nothing to correlate against."""
    with pytest.raises(InvariantViolationError, match="a lag must lie"):
        autocorrelation(persistent(10), 10)


def test_a_constant_series_has_no_measurable_autocorrelation() -> None:
    """Returning zero would read as "no dependence" rather than "no information"."""
    with pytest.raises(InvariantViolationError, match="no information"):
        autocorrelation((Decimal(5),) * 20, 1)


def test_the_block_length_is_derived_from_the_measured_autocorrelation() -> None:
    """Not defaulted: the number carries the series it came from."""
    series = persistent(60)

    block = block_length_from_autocorrelation(series, THRESHOLD)

    assert block.bars >= MIN_BLOCK_LENGTH
    assert block.threshold == THRESHOLD
    assert abs(block.measured_autocorrelation) >= THRESHOLD
    assert abs(autocorrelation(series, block.bars)) < THRESHOLD


def test_a_more_persistent_series_yields_a_longer_block() -> None:
    """The derivation responds to the data rather than to the caller."""
    slow = block_length_from_autocorrelation(persistent(120, "0.99"), THRESHOLD)
    fast = block_length_from_autocorrelation(persistent(120, "0.5"), THRESHOLD)

    assert slow.bars > fast.bars


def test_a_series_too_short_to_characterise_is_refused() -> None:
    """A derived number from three observations is a guess with a provenance."""
    with pytest.raises(InvariantViolationError, match="at least four"):
        block_length_from_autocorrelation(
            (Decimal(1), Decimal(2), Decimal(3)), THRESHOLD
        )


@pytest.mark.parametrize("threshold", ["0", "1", "1.5", "-0.2"])
def test_a_threshold_outside_the_open_interval_is_refused(threshold: str) -> None:
    """The threshold is a correlation magnitude, not an arbitrary knob.

    Args:
        threshold: The rejected threshold.
    """
    with pytest.raises(InvariantViolationError, match=r"\(0, 1\)"):
        block_length_from_autocorrelation(persistent(50), Decimal(threshold))


def test_a_series_that_never_decorrelates_is_reported_not_truncated() -> None:
    """Truncating would understate the dependence rather than measure it.

    A perfect alternation stays correlated in magnitude at every measurable lag:
    -0.75, 0.5, -0.25. The derivation refuses rather than returning the longest
    lag it happened to reach.
    """
    alternating = (Decimal(1), Decimal(-1), Decimal(1), Decimal(-1))

    assert all(abs(autocorrelation(alternating, lag)) >= THRESHOLD for lag in (1, 2, 3))
    with pytest.raises(InvariantViolationError, match="never fell below"):
        block_length_from_autocorrelation(alternating, THRESHOLD)


def test_a_block_length_of_one_is_refused() -> None:
    """An IID resample wearing a block bootstrap's name."""
    with pytest.raises(InvariantViolationError, match="is not a block"):
        BlockLength(
            bars=1, threshold=THRESHOLD, measured_autocorrelation=Decimal("0.5")
        )


def test_the_bootstrap_preserves_the_series_length() -> None:
    """Every resample is the same length as what it resamples."""
    block = block_length_from_autocorrelation(persistent(80), THRESHOLD)
    bootstrap = BlockBootstrap(block=block, resamples=50)

    for resample in bootstrap.indices(80):
        assert len(resample) == 80
        assert all(0 <= index < 80 for index in resample)


def test_the_bootstrap_is_deterministic_across_calls() -> None:
    """No RNG, no seed, no call-order dependence — resample r is resample r."""
    block = block_length_from_autocorrelation(persistent(80), THRESHOLD)

    first = BlockBootstrap(block=block, resamples=20).indices(80)
    second = BlockBootstrap(block=block, resamples=20).indices(80)

    assert first == second


def test_asking_for_more_resamples_extends_rather_than_reshuffles() -> None:
    """Resample r does not depend on how many were asked for.

    A generator seeded once and drawn from would give a different resample 0 for
    a different total, which is the call-order dependence this design removes.
    """
    block = block_length_from_autocorrelation(persistent(80), THRESHOLD)

    twenty = BlockBootstrap(block=block, resamples=20).indices(80)
    fifty = BlockBootstrap(block=block, resamples=50).indices(80)

    assert fifty[:20] == twenty


def test_the_resample_is_built_from_contiguous_blocks() -> None:
    """Which is the whole point: an IID draw would destroy the dependence."""
    block = BlockLength(
        bars=5, threshold=THRESHOLD, measured_autocorrelation=Decimal("0.5")
    )
    resample = BlockBootstrap(block=block, resamples=2).indices(40)[0]

    for start in range(0, 40 - 5, 5):
        window = resample[start : start + 5]
        expected = tuple((window[0] + offset) % 40 for offset in range(5))
        assert window == expected


def test_the_blocks_wrap_rather_than_truncate() -> None:
    """Truncating would under-sample the tail, where the interesting behaviour is."""
    block = BlockLength(
        bars=7, threshold=THRESHOLD, measured_autocorrelation=Decimal("0.5")
    )
    resamples = BlockBootstrap(block=block, resamples=100).indices(20)
    reached = {index for resample in resamples for index in resample}

    assert reached == set(range(20))


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    sample=st.integers(min_value=10, max_value=200),
    bars=st.integers(min_value=2, max_value=9),
    resamples=st.integers(min_value=2, max_value=12),
)
def test_every_resample_is_in_range_and_the_right_length(
    sample: int, bars: int, resamples: int
) -> None:
    """Over arbitrary shapes.

    Args:
        sample: Series length.
        bars: Block length.
        resamples: How many resamples.
    """
    if bars > sample:
        return
    block = BlockLength(
        bars=bars, threshold=THRESHOLD, measured_autocorrelation=Decimal("0.5")
    )
    drawn = BlockBootstrap(block=block, resamples=resamples).indices(sample)

    assert len(drawn) == resamples
    for resample in drawn:
        assert len(resample) == sample
        assert all(0 <= index < sample for index in resample)


def test_a_block_longer_than_the_series_is_refused() -> None:
    """There is nothing to draw it from."""
    block = BlockLength(
        bars=50, threshold=THRESHOLD, measured_autocorrelation=Decimal("0.5")
    )

    with pytest.raises(InvariantViolationError, match="cannot be drawn"):
        BlockBootstrap(block=block, resamples=5).indices(20)


def test_a_single_resample_is_refused() -> None:
    """A confidence interval from one resample has no width."""
    block = BlockLength(
        bars=5, threshold=THRESHOLD, measured_autocorrelation=Decimal("0.5")
    )

    with pytest.raises(InvariantViolationError, match="at least two resamples"):
        BlockBootstrap(block=block, resamples=1)


def test_no_iid_resampler_exists_on_the_public_surface() -> None:
    """`skill.md` §3: an IID resample destroys volatility clustering."""
    import qrp.ml.validation as validation

    surface = {name for name in dir(validation) if not name.startswith("_")}
    forbidden = {"iid_bootstrap", "IIDBootstrap", "resample_iid", "shuffle"}

    assert not surface & forbidden
    assert "BlockBootstrap" in surface


def test_the_distinct_resample_count_grows_with_the_number_requested() -> None:
    """The P8.3b regression: the enumeration was capped at the series length.

    The original affine placement made resample ``r`` a cyclic shift of resample
    zero whenever ``_RESAMPLE_STRIDE % sample_size == 1``, which holds at 20 and
    40 among many other lengths. Five hundred resamples over forty observations
    produced **forty** distinct ones, each repeated twelve or thirteen times --
    so every figure computed from the bootstrap claimed a resolution it did not
    have.

    Asking for more must yield more. Without this the defect is invisible: every
    other property in this module held throughout.
    """
    block = BlockLength(
        bars=4, threshold=THRESHOLD, measured_autocorrelation=Decimal("0.5")
    )

    for sample in (20, 40, 100):
        for requested in (50, 200, 500):
            drawn = BlockBootstrap(block=block, resamples=requested).indices(sample)
            assert len(set(drawn)) == requested, (
                f"{requested} resamples over {sample} observations produced only "
                f"{len(set(drawn))} distinct ones. A p-value or a ruin "
                f"probability reported at 1/{requested} would actually resolve "
                f"to 1/{len(set(drawn))}."
            )


def test_no_resample_is_a_rotation_of_another() -> None:
    """The precise shape of the defect, asserted directly.

    Under the affine placement every resample was ``resample_0`` shifted by its
    index, so the whole "distribution" explored one block layout viewed from
    forty starting points.
    """
    block = BlockLength(
        bars=4, threshold=THRESHOLD, measured_autocorrelation=Decimal("0.5")
    )
    sample = 40
    drawn = BlockBootstrap(block=block, resamples=sample).indices(sample)

    layouts = {
        tuple((index - shift) % sample for index in resample)
        for shift, resample in enumerate(drawn)
    }

    assert len(layouts) > 1, (
        "every resample is a rotation of a single block layout, so the "
        "enumeration explores one arrangement from n starting points rather than "
        "the resample space."
    )
