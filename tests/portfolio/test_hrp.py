"""Hierarchical Risk Parity: the three stages, and the singular matrix.

The load-bearing test here is
:func:`test_hrp_allocates_where_matrix_inversion_fails`. `skill.md` §9 chooses
HRP *because* it needs no inverse, and that claim is worth demonstrating against
an inversion that actually fails on the same input rather than asserting it in
a docstring.
"""

from __future__ import annotations

import numpy as np
import pytest

from qrp.portfolio.covariance import Covariance
from qrp.portfolio.errors import AllocationError
from qrp.portfolio.hrp import (
    allocate,
    quasi_diagonalise,
    recursive_bisection,
    tree_clustering,
)
from tests.portfolio.conftest import (
    EPOCH,
    SINGULAR_ASSETS,
    SINGULAR_MATRIX,
    covariance_from,
    structured_returns,
)

# --- the property HRP is chosen for -------------------------------------------


def test_hrp_allocates_where_matrix_inversion_fails(
    singular_covariance: Covariance,
) -> None:
    """The singular-covariance claim, demonstrated rather than asserted.

    ``numpy.linalg.inv`` raises on this matrix. Any allocator that inverts a
    covariance — which is every mean-variance variant — inherits that failure.
    HRP does not, because its only division is by the diagonal, elementwise.

    Args:
        singular_covariance: A rank-2 covariance over three assets.
    """
    matrix = singular_covariance.as_array()
    assert np.linalg.matrix_rank(matrix) < len(SINGULAR_ASSETS)

    with pytest.raises(np.linalg.LinAlgError):
        np.linalg.inv(matrix)

    weights = allocate(singular_covariance)

    assert weights.assets == SINGULAR_ASSETS
    assert sum(weights.values) == pytest.approx(1.0)


def test_perfectly_correlated_assets_split_one_asset_worth_of_risk(
    singular_covariance: Covariance,
) -> None:
    """XRAY and ZULU are identical, so together they get what YANKEE gets alone.

    The economically right answer, and the reason rank deficiency is tolerable
    rather than merely survivable: duplicated exposure is diversified away, not
    double-counted.
    """
    weights = allocate(singular_covariance)

    assert weights.weight_of("XRAY") == pytest.approx(weights.weight_of("ZULU"))
    assert weights.weight_of("XRAY") + weights.weight_of("ZULU") == pytest.approx(
        weights.weight_of("YANKEE")
    )


def test_no_module_level_matrix_inversion_is_reachable_from_allocate() -> None:
    """The no-inversion claim, asserted against the source rather than trusted.

    A future contributor reaching for ``np.linalg.inv`` inside HRP would
    reintroduce exactly the instability the allocator was chosen to avoid, and
    every existing test would still pass.
    """
    from pathlib import Path

    source = Path("qrp/portfolio/hrp.py").read_text(encoding="utf-8")
    code = "\n".join(
        line for line in source.splitlines() if not line.lstrip().startswith("#")
    )

    for forbidden in ("linalg.inv", "linalg.pinv", "linalg.solve"):
        assert forbidden not in code, (
            f"{forbidden} appeared in hrp.py. HRP is chosen precisely because it "
            f"needs no inverse (skill.md 9); an inversion here silently "
            f"reintroduces Markowitz's curse."
        )


# --- stage 1: tree clustering -------------------------------------------------


def test_clustering_pairs_the_assets_that_share_a_factor() -> None:
    """The block structure in the fixture must survive into the linkage."""
    returns, assets = structured_returns()
    covariance = Covariance.ledoit_wolf(returns, assets, EPOCH)

    links = tree_clustering(covariance.as_array())

    assert links.shape == (len(assets) - 1, 4)
    first_merge = {int(links[0, 0]), int(links[0, 1])}
    assert first_merge in ({0, 1}, {2, 3}), (
        f"the first merge joined {first_merge}, which crosses the two factor "
        f"blocks the fixture builds"
    )


def test_clustering_is_deterministic() -> None:
    """Identical input gives an identical tree, with no seeding involved."""
    returns, assets = structured_returns()
    matrix = Covariance.ledoit_wolf(returns, assets, EPOCH).as_array()

    assert np.array_equal(tree_clustering(matrix), tree_clustering(matrix))


# --- stage 2: quasi-diagonalisation -------------------------------------------


def test_quasi_diagonalisation_returns_a_permutation() -> None:
    """Every asset appears exactly once, or an allocation would lose one."""
    returns, assets = structured_returns()
    matrix = Covariance.ledoit_wolf(returns, assets, EPOCH).as_array()

    order = quasi_diagonalise(tree_clustering(matrix))

    assert sorted(order) == list(range(len(assets)))


def test_quasi_diagonalisation_places_correlated_assets_adjacent() -> None:
    """The ordering is what makes bisecting position a proxy for bisecting risk."""
    returns, assets = structured_returns()
    matrix = Covariance.ledoit_wolf(returns, assets, EPOCH).as_array()

    order = quasi_diagonalise(tree_clustering(matrix))
    positions = {asset: order.index(index) for index, asset in enumerate(assets)}

    assert abs(positions["ALPHA"] - positions["BRAVO"]) == 1
    assert abs(positions["CHARLIE"] - positions["DELTA"]) == 1


# --- stage 3: recursive bisection ---------------------------------------------


def test_bisection_returns_weights_in_original_asset_order() -> None:
    """The ordering is internal; weights come back aligned to the covariance."""
    returns, assets = structured_returns()
    matrix = Covariance.ledoit_wolf(returns, assets, EPOCH).as_array()
    order = quasi_diagonalise(tree_clustering(matrix))

    weights = recursive_bisection(matrix, order)

    assert weights.shape == (len(assets),)
    assert weights.sum() == pytest.approx(1.0)


def test_the_lower_variance_asset_receives_the_larger_weight() -> None:
    """Inverse-variance splitting, the substance of the allocator."""
    quiet_then_loud = ((0.01, 0.0), (0.0, 0.25))
    covariance = covariance_from(quiet_then_loud, ("QUIET", "LOUD"))

    weights = allocate(covariance)

    assert weights.weight_of("QUIET") > weights.weight_of("LOUD")


# --- whole-allocator behaviour ------------------------------------------------


def test_a_single_asset_receives_everything() -> None:
    """The degenerate case must not fall through the clustering path."""
    weights = allocate(covariance_from(((0.04,),), ("SOLO",)))

    assert weights.assets == ("SOLO",)
    assert weights.values == (1.0,)


def test_allocation_is_deterministic_across_repeated_calls(
    shrunk_covariance: Covariance,
) -> None:
    """Byte-identical output, no seeding: every stage is a pure function.

    Args:
        shrunk_covariance: A Ledoit-Wolf covariance.
    """
    first = allocate(shrunk_covariance)
    second = allocate(shrunk_covariance)

    assert first.values == second.values


def test_a_zero_variance_asset_is_refused_and_the_message_distinguishes_it() -> None:
    """A flat asset is degenerate input, NOT the singular case HRP tolerates.

    Conflating the two would let a genuine data defect hide behind the
    rank-deficiency tolerance that is HRP's selling point.
    """
    with pytest.raises(AllocationError, match="NOT the singular-matrix case"):
        allocate(covariance_from(((0.0, 0.0), (0.0, 0.04)), ("FLAT", "MOVING")))


def test_weights_are_non_negative(shrunk_covariance: Covariance) -> None:
    """This allocator is long-only; a negative weight would be an implicit short.

    Args:
        shrunk_covariance: A Ledoit-Wolf covariance.
    """
    assert all(value >= 0.0 for value in allocate(shrunk_covariance).values)


def test_the_golden_allocation_is_reproduced_bit_for_bit() -> None:
    """A locked reference allocation, so a numerical drift is visible as a diff.

    The values were produced by this implementation and are pinned, not derived
    independently. What this catches is *change*, which is what a golden master
    is for; it is not evidence the allocator is correct.
    """
    weights = allocate(covariance_from(SINGULAR_MATRIX, SINGULAR_ASSETS))

    assert weights.values == (0.25, 0.5, 0.25)


def test_normalisation_refuses_a_zero_sum_allocation() -> None:
    """A defensive guard, exercised directly because nothing public reaches it.

    ``allocate`` rejects a non-positive variance before bisection runs, so every
    weight reaching normalisation is strictly positive and the sum cannot be
    zero. The guard stays because ``_renormalise`` is a total function on its own
    signature and a future caller — P6.1b's sizing step is the obvious candidate
    — should meet a named error rather than a silent division by zero.

    Calling a private function is deliberate: the alternative is an uncovered
    branch, and an uncovered branch is a path on which the decision has never
    been made.
    """
    from qrp.portfolio.hrp import _renormalise

    with pytest.raises(AllocationError, match="cannot be normalised"):
        _renormalise(np.zeros(3, dtype=np.float64))
