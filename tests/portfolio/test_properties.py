"""Property tests for allocation, over generated covariances and signal sets.

Unit tests pin the cases someone thought of. These assert the invariants hold
across inputs nobody chose — which is where an allocator's edge cases actually
live, since a covariance matrix has more degenerate shapes than anyone
enumerates by hand.

No test here sleeps, seeds a wall clock, or reaches the network.
"""

from __future__ import annotations

from datetime import timedelta

import numpy as np
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.portfolio.hrp import allocate
from qrp.portfolio.weights import WEIGHT_SUM_TOLERANCE, TargetWeights, Weights
from tests.portfolio.conftest import EPOCH, FakeSignal, covariance_from

#: Hypothesis defaults are tuned for cheap examples; a covariance build plus a
#: full HRP pass is heavier, so the budget is trimmed to keep the suite fast
#: while still exploring meaningfully.
SETTINGS = settings(
    max_examples=60,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)


@st.composite
def covariance_matrices(
    draw: st.DrawFn,
) -> tuple[tuple[tuple[float, ...], ...], tuple[str, ...]]:
    """Generate a valid covariance matrix and its asset labels.

    Built as ``A Aᵀ`` plus a positive diagonal, which is symmetric and
    positive-semidefinite by construction — including rank-deficient cases when
    the inner dimension is smaller than the number of assets, which is exactly
    the singular input HRP must tolerate.

    Args:
        draw: Hypothesis draw function.

    Returns:
        The matrix as nested tuples, and the asset identifiers.
    """
    size = draw(st.integers(min_value=1, max_value=6))
    rank = draw(st.integers(min_value=1, max_value=size))
    entries = draw(
        st.lists(
            st.floats(
                min_value=-2.0, max_value=2.0, allow_nan=False, allow_infinity=False
            ),
            min_size=size * rank,
            max_size=size * rank,
        )
    )
    loadings = np.array(entries, dtype=np.float64).reshape(size, rank)
    matrix = loadings @ loadings.T + np.eye(size) * draw(
        st.floats(min_value=1e-4, max_value=1.0)
    )
    matrix = (matrix + matrix.T) / 2.0
    assets = tuple(f"ASSET_{index}" for index in range(size))
    return tuple(tuple(float(v) for v in row) for row in matrix), assets


@SETTINGS
@given(generated=covariance_matrices())
def test_weights_are_non_negative_and_sum_to_one(
    generated: tuple[tuple[tuple[float, ...], ...], tuple[str, ...]],
) -> None:
    """The allocation invariant, over arbitrary valid covariances.

    Args:
        generated: A covariance matrix and its assets.
    """
    matrix, assets = generated

    weights = allocate(covariance_from(matrix, assets))

    assert all(value >= 0.0 for value in weights.values)
    assert abs(sum(weights.values) - 1.0) <= WEIGHT_SUM_TOLERANCE


@SETTINGS
@given(generated=covariance_matrices())
def test_allocation_is_deterministic(
    generated: tuple[tuple[tuple[float, ...], ...], tuple[str, ...]],
) -> None:
    """Identical inputs give byte-identical outputs, with no seeding.

    Args:
        generated: A covariance matrix and its assets.
    """
    matrix, assets = generated
    covariance = covariance_from(matrix, assets)

    assert allocate(covariance).values == allocate(covariance).values


@SETTINGS
@given(generated=covariance_matrices(), seed=st.integers(0, 2**32 - 1))
def test_permuting_the_assets_permutes_the_weights(
    generated: tuple[tuple[tuple[float, ...], ...], tuple[str, ...]], seed: int
) -> None:
    """Allocation is a function of the covariance, not of row order.

    An allocator whose answer depended on the order assets happened to arrive in
    would give a different portfolio for the same market.

    Args:
        generated: A covariance matrix and its assets.
        seed: Seed for the permutation.
    """
    matrix, assets = generated
    original = allocate(covariance_from(matrix, assets))

    order = np.random.default_rng(seed).permutation(len(assets))
    array = np.array(matrix, dtype=np.float64)
    permuted_matrix = array[np.ix_(order, order)]
    permuted_assets = tuple(assets[index] for index in order)

    permuted = allocate(
        covariance_from(
            tuple(tuple(float(v) for v in row) for row in permuted_matrix),
            permuted_assets,
        )
    )

    for asset in assets:
        assert permuted.weight_of(asset) == pytest.approx(
            original.weight_of(asset), abs=1e-9
        )


@SETTINGS
@given(
    offsets=st.lists(
        st.integers(min_value=0, max_value=100_000), min_size=1, max_size=25
    )
)
def test_knowability_is_always_the_maximum_over_the_signals(
    offsets: list[int],
) -> None:
    """No allocation is ever knowable earlier than its last input.

    The property M4.1 established for features and M5.1 for signals, asserted
    here over arbitrary signal sets and arrival orders.

    Args:
        offsets: Seconds each signal precedes the decision instant.
    """
    stamps = [EPOCH - timedelta(seconds=offset) for offset in offsets]
    weights = Weights(assets=("A",), values=(1.0,))

    target = TargetWeights.from_signals(
        weights, [FakeSignal(stamp) for stamp in stamps], EPOCH
    )

    assert target.available_ts == max(stamps)
    assert target.available_ts <= target.asof


@SETTINGS
@given(
    offsets=st.lists(
        st.integers(min_value=0, max_value=100_000), min_size=1, max_size=25
    )
)
def test_no_allocation_depends_on_a_signal_knowable_after_asof(
    offsets: list[int],
) -> None:
    """The causality guarantee: a later-knowable signal is always refused.

    Args:
        offsets: Seconds each signal precedes the decision instant.
    """
    from qrp.portfolio.errors import AllocationError

    stamps = [EPOCH - timedelta(seconds=offset) for offset in offsets]
    stamps.append(EPOCH + timedelta(seconds=1))
    weights = Weights(assets=("A",), values=(1.0,))

    with pytest.raises(AllocationError, match="after the decision instant"):
        TargetWeights.from_signals(
            weights, [FakeSignal(stamp) for stamp in stamps], EPOCH
        )
