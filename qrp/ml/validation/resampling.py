"""Block bootstrap, with no IID resampler anywhere in this API.

`skill.md` §10 asks for Monte Carlo with **block bootstrap to preserve
autocorrelation**, and `skill.md` §3 is blunt about why: financial returns are
volatility-clustered and serially dependent, so an IID resample destroys exactly
the structure that determines drawdown and risk of ruin. An IID resampler would
produce confidence intervals that are too narrow, in the direction that flatters.

So there is no ``iid_bootstrap`` here, no ``shuffle`` flag, and no block length
of one reachable by accident.

The block length is derived, not defaulted
------------------------------------------

:func:`block_length_from_autocorrelation` computes it from the **measured**
autocorrelation of the series: the first lag at which the sample autocorrelation
falls below a stated threshold, which is the point past which observations stop
carrying each other's information. A defaulted block length would assert a
dependence structure nobody measured.

Deterministic by enumeration, not by seeding
--------------------------------------------

`skill.md` §17 requires all randomness seeded and a run twice bit-identical.
Rather than seed a generator, this **enumerates** resamples: resample ``r`` takes
its block starts from a fixed affine recurrence in ``r``. There is no RNG, no
seed to lose, and no call-order dependence — the P8.1c reasoning, taken one step
further. Resample ``r`` is the same sequence whenever and wherever it is asked
for.

The cost of that choice, stated: the enumeration is a **deterministic sample of
the resample space**, not a uniform random draw from it. For confidence intervals
over a few hundred resamples the difference is not material; for a claim about
the tail of the resample distribution itself, it would be, and this is the wrong
tool for that.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from qrp.core.exceptions import InvariantViolationError

#: Multipliers separating the resample index from the block position before the
#: mixing step below. Two coprime odd numbers.
_RESAMPLE_STRIDE: Final = 2_654_435_761
_BLOCK_STRIDE: Final = 40_503

#: Constants of a SplitMix64 finalizer (Steele, Lea & Flood 2014), used to place
#: block starts.
#:
#: **This replaces a plain affine placement, and the reason is a measured defect,
#: not a preference.** The original form took ``start = (r*A + p*B) mod n``.
#: Because that is affine in ``r``, resample ``r`` was a *cyclic shift* of
#: resample ``0`` whenever ``A mod n == 1`` — which holds for ``n = 20`` and
#: ``n = 40`` among many others — so the number of **distinct** resamples was
#: capped at ``n`` regardless of how many were requested. Measured at P8.3b: 500
#: requested over 40 observations produced **40** distinct resamples, each
#: repeated twelve or thirteen times, and every one of them a rotation of a
#: single block layout.
#:
#: That made every figure computed from the bootstrap claim a resolution it did
#: not have: a p-value reported over 500 resamples rested on 40, and a ruin
#: probability said to resolve to 1/500 resolved to 1/40. The module's own
#: comment claimed the enumeration "covers the index space rather than a corner
#: of it", which measurement contradicted.
#:
#: A SplitMix64 finalizer is a bijection on 64 bits with good avalanche, so the
#: mapping from ``(resample, position)`` to a start is not affine in either and
#: the distinct-resample count grows with the number requested. It is a pure
#: function of its argument: **still no RNG, still no seed, and resample r is
#: still the same sequence whenever it is asked for.**
_MIX_ADD: Final = 0x9E3779B97F4A7C15
_MIX_ONE: Final = 0xBF58476D1CE4E5B9
_MIX_TWO: Final = 0x94D049BB133111EB
_MASK64: Final = 0xFFFFFFFFFFFFFFFF


def _mix(value: int) -> int:
    """Return a SplitMix64 finalizer of an integer.

    Deterministic, stateless and bijective on 64 bits. See the note on
    :data:`_MIX_ADD` for the measured defect this exists to remove.

    Args:
        value: The counter to mix.

    Returns:
        A well-distributed 64-bit integer.
    """
    mixed = (value + _MIX_ADD) & _MASK64
    mixed = ((mixed ^ (mixed >> 30)) * _MIX_ONE) & _MASK64
    mixed = ((mixed ^ (mixed >> 27)) * _MIX_TWO) & _MASK64
    return mixed ^ (mixed >> 31)


#: The shortest block that preserves anything. **Two.** A block length of one is
#: an IID resample wearing a block bootstrap's name, and is refused rather than
#: allowed as a degenerate case.
MIN_BLOCK_LENGTH: Final = 2


@dataclass(frozen=True, slots=True)
class BlockLength:
    """A block length, with the autocorrelation it was derived from.

    Carrying the evidence is the point. A block length divorced from the series
    it was measured on is a magic number, and the next reader cannot tell whether
    it was derived or guessed.

    Attributes:
        bars: The block length. At least :data:`MIN_BLOCK_LENGTH`.
        threshold: The autocorrelation threshold it was derived at.
        measured_autocorrelation: The autocorrelation at ``bars - 1``, the last
            lag still above the threshold.

    Raises:
        InvariantViolationError: If the block is shorter than two bars.
    """

    bars: int
    threshold: Decimal
    measured_autocorrelation: Decimal

    def __post_init__(self) -> None:
        """Refuse a degenerate block.

        Raises:
            InvariantViolationError: If the block length is below the minimum.
        """
        if self.bars < MIN_BLOCK_LENGTH:
            raise InvariantViolationError(
                f"a block length of {self.bars} is not a block. At one, the "
                f"resample is IID, which destroys the volatility clustering "
                f"skill.md 3 names as a defining property of financial returns "
                f"-- and produces confidence intervals that are too narrow, in "
                f"the direction that flatters."
            )


def autocorrelation(series: Sequence[Decimal], lag: int) -> Decimal:
    """Return the sample autocorrelation of a series at one lag.

    Args:
        series: The observations.
        lag: The lag, strictly positive and shorter than the series.

    Returns:
        The sample autocorrelation.

    Raises:
        InvariantViolationError: If the lag is out of range, or the series has
            zero variance. A constant series has no autocorrelation to measure,
            and returning zero would read as "no dependence" rather than "no
            information".
    """
    if not (0 < lag < len(series)):
        raise InvariantViolationError(
            f"a lag must lie in (0, {len(series)}); got {lag}."
        )
    count = Decimal(len(series))
    mean = sum(series, Decimal(0)) / count
    deviations = [value - mean for value in series]
    variance = sum((value * value for value in deviations), Decimal(0))
    if variance == 0:
        raise InvariantViolationError(
            "cannot measure autocorrelation on a constant series: its variance "
            "is zero, so every lag is undefined. Returning zero would read as "
            "'no dependence' when the truth is 'no information'."
        )
    covariance = sum(
        (
            deviations[index] * deviations[index + lag]
            for index in range(len(series) - lag)
        ),
        Decimal(0),
    )
    return covariance / variance


def block_length_from_autocorrelation(
    series: Sequence[Decimal], threshold: Decimal
) -> BlockLength:
    """Derive a block length from a series' **measured** autocorrelation.

    The block runs to the first lag at which the sample autocorrelation falls
    below ``threshold`` — the point past which observations stop carrying each
    other's information, so a block shorter than this would cut a dependence the
    resample is supposed to preserve.

    Args:
        series: The observations. At least four, or there are too few lags to
            measure anything.
        threshold: The autocorrelation below which dependence is treated as
            spent. **Configured**; a default here would assert a dependence
            structure nobody measured.

    Returns:
        The derived block length, carrying its evidence.

    Raises:
        InvariantViolationError: If the series is too short, or the threshold is
            outside ``(0, 1)``.
    """
    if len(series) < 4:
        raise InvariantViolationError(
            f"deriving a block length needs at least four observations; got "
            f"{len(series)}. Below that there are too few lags to distinguish "
            f"dependence from noise, and a derived number would be a guess with "
            f"a provenance."
        )
    if not (Decimal(0) < threshold < Decimal(1)):
        raise InvariantViolationError(
            f"an autocorrelation threshold must lie in (0, 1); got {threshold}."
        )
    previous = Decimal(1)
    for lag in range(1, len(series)):
        value = autocorrelation(series, lag)
        if abs(value) < threshold:
            return BlockLength(
                bars=max(MIN_BLOCK_LENGTH, lag),
                threshold=threshold,
                measured_autocorrelation=previous,
            )
        previous = value
    raise InvariantViolationError(
        f"the autocorrelation never fell below {threshold} within "
        f"{len(series)} observations. The series is more persistent than the "
        f"sample can characterise; a block length derived by truncating here "
        f"would understate the dependence rather than measure it."
    )


@dataclass(frozen=True, slots=True)
class BlockBootstrap:
    """Circular block bootstrap, enumerated deterministically.

    Attributes:
        block: The derived block length.
        resamples: How many resamples to generate. At least two.

    Raises:
        InvariantViolationError: If fewer than two resamples are asked for.
    """

    block: BlockLength
    resamples: int

    def __post_init__(self) -> None:
        """Refuse a degenerate resample count.

        Raises:
            InvariantViolationError: If below two.
        """
        if self.resamples < 2:
            raise InvariantViolationError(
                f"a bootstrap needs at least two resamples; got "
                f"{self.resamples}. One resample is one sample, and a confidence "
                f"interval from it has no width."
            )

    def indices(self, sample_size: int) -> tuple[tuple[int, ...], ...]:
        """Return every resample as a tuple of indices into the series.

        **Circular**: a block running past the end wraps to the start, so every
        observation has an equal chance of appearing regardless of position.
        Truncating instead would under-sample the tail of the series, which is
        where the interesting behaviour tends to be.

        Args:
            sample_size: Length of the series being resampled.

        Returns:
            One index tuple per resample, each the same length as the series.

        Raises:
            InvariantViolationError: If the block is longer than the series.
        """
        if self.block.bars > sample_size:
            raise InvariantViolationError(
                f"a {self.block.bars}-bar block cannot be drawn from "
                f"{sample_size} observations."
            )
        blocks_needed = -(-sample_size // self.block.bars)
        return tuple(
            self._resample(sample_size, blocks_needed, index)
            for index in range(self.resamples)
        )

    def _resample(
        self, sample_size: int, blocks_needed: int, resample_index: int
    ) -> tuple[int, ...]:
        """Build one resample.

        Block starts come from a fixed, stateless mixing of the resample index
        and the block position — **no RNG, no seed, no call-order dependence**.
        Resample ``r`` is the same sequence whenever it is asked for. See
        :data:`_MIX_ADD` for why the mixing step is not merely affine.

        Args:
            sample_size: Length of the series.
            blocks_needed: How many blocks fill the series.
            resample_index: Which resample this is.

        Returns:
            The resampled indices, truncated to the series length.
        """
        drawn: list[int] = []
        for position in range(blocks_needed):
            start = (
                _mix(resample_index * _RESAMPLE_STRIDE + position * _BLOCK_STRIDE)
                % sample_size
            )
            drawn.extend(
                (start + offset) % sample_size for offset in range(self.block.bars)
            )
        return tuple(drawn[:sample_size])
