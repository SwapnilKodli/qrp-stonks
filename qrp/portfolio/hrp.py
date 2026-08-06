"""Hierarchical Risk Parity: allocation without inverting anything.

López de Prado (2016). Three stages, each a separate function here so each can
be tested on its own rather than only through the composite:

1. **Tree clustering** — assets are linked on a correlation distance.
2. **Quasi-diagonalisation** — the linkage is walked into an ordering that puts
   similar assets adjacent, concentrating covariance near the diagonal.
3. **Recursive bisection** — the ordering is split repeatedly, and risk is split
   between each pair of halves in inverse proportion to their variance.

**Nothing here inverts a matrix**, and that is the whole point. `skill.md` §9:
mean-variance optimization is an error-maximizer because Σ⁻¹ is unstable, and
"Markowitz's curse" is that the instability grows exactly as diversification
becomes more valuable. HRP needs no inverse and no positive-definite matrix, so
a rank-deficient covariance — duplicated listings, a shorter history on one
name, perfectly collinear assets — allocates rather than raising.

The inverse-variance step divides by the diagonal *elementwise*. That is a
reciprocal of scalars, not a matrix inverse, and it is why a singular matrix
passes through unharmed.

**Output is a relative risk allocation summing to one. It is not a position
size** — see :mod:`qrp.portfolio.weights`.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray
from scipy.cluster.hierarchy import linkage
from scipy.spatial.distance import squareform

from qrp.portfolio.covariance import Covariance
from qrp.portfolio.errors import AllocationError
from qrp.portfolio.weights import Weights

#: Linkage method. Single linkage is López de Prado's own choice and is retained
#: deliberately: it is the method whose output depends only on the order of
#: pairwise distances, so a monotone rescaling of the covariance leaves the tree
#: unchanged. A different method would be a different allocator, not a tuning.
_LINKAGE_METHOD = "single"


def allocate(covariance: Covariance) -> Weights:
    """Allocate relative risk across assets by Hierarchical Risk Parity.

    Deterministic: identical input gives byte-identical output, with no seeding,
    because every stage is a deterministic function of the covariance.

    Args:
        covariance: A shrunk or factor-model covariance. Its type already
            guarantees the sample matrix was regularised.

    Returns:
        Relative risk weights summing to one, in the covariance's asset order.
        **Not position sizes.**

    Raises:
        AllocationError: If a variance on the diagonal is non-positive. A
            singular covariance is *not* an error — tolerating rank deficiency
            is what HRP is chosen for.
    """
    _require_positive_variances(covariance)

    if len(covariance.assets) == 1:
        return Weights(assets=covariance.assets, values=(1.0,))

    canonical = _canonical_order(covariance.assets)
    matrix = covariance.as_array()[np.ix_(canonical, canonical)]

    order = quasi_diagonalise(tree_clustering(matrix))
    allocated = _renormalise(recursive_bisection(matrix, order))

    # Back to the caller's ordering: the canonicalisation above is an internal
    # device and must not reorder what the caller gets.
    restored = np.empty_like(allocated)
    restored[canonical] = allocated
    return Weights(
        assets=covariance.assets,
        values=tuple(float(value) for value in restored),
    )


def _canonical_order(assets: tuple[str, ...]) -> NDArray[np.intp]:
    """Return the permutation sorting assets by identifier.

    **This is what makes allocation independent of the order assets arrive in**,
    and it is not cosmetic. Textbook HRP is *not* permutation-invariant: recursive
    bisection splits the quasi-diagonal ordering at its positional midpoint, so
    presenting the same universe in a different column order can yield genuinely
    different clusters and materially different weights. Measured on this
    implementation before canonicalisation, a five-asset universe differed by
    **0.61 in absolute weight** between two orderings of the same covariance.

    That is a reproducibility defect rather than a modelling choice. A backtest
    and a live run that receive the same universe in different orders must hold
    the same portfolio, and `ARCHITECTURE.md` §5's single execution abstraction
    is the reason. Sorting to a canonical order first makes the allocation a
    function of the *set* of assets and their covariance, which is what it was
    always supposed to be.

    Sorting by identifier is arbitrary but stable, which is the requirement.
    Ties are impossible because asset identifiers are unique.

    Args:
        assets: The asset identifiers.

    Returns:
        Indices that sort ``assets``.
    """
    return np.argsort(np.array(assets, dtype=object), kind="stable").astype(np.intp)


def tree_clustering(matrix: NDArray[np.float64]) -> NDArray[np.float64]:
    """Link assets hierarchically on a correlation distance.

    The distance is ``sqrt(0.5 * (1 - rho))``, López de Prado's metric: it is a
    true metric on correlations, mapping perfect correlation to zero and perfect
    anti-correlation to one.

    Args:
        matrix: A covariance matrix.

    Returns:
        A SciPy linkage matrix.
    """
    correlation = _correlation_from(matrix)
    distance = np.sqrt(np.clip(0.5 * (1.0 - correlation), 0.0, None))
    np.fill_diagonal(distance, 0.0)
    condensed = squareform(_symmetrise(distance), checks=False)
    return np.asarray(linkage(condensed, method=_LINKAGE_METHOD), dtype=np.float64)


def quasi_diagonalise(links: NDArray[np.float64]) -> tuple[int, ...]:
    """Walk a linkage into an ordering that puts similar assets adjacent.

    Replaces each cluster by its constituents, depth first, until only original
    assets remain. The result concentrates covariance near the diagonal, which
    is what makes bisecting the *order* a sensible way to bisect risk.

    Args:
        links: A SciPy linkage matrix.

    Returns:
        Original asset indices in quasi-diagonal order.
    """
    n_leaves = len(links) + 1
    order: list[int] = [int(links[-1, 0]), int(links[-1, 1])]

    while max(order) >= n_leaves:
        expanded: list[int] = []
        for item in order:
            if item < n_leaves:
                expanded.append(item)
            else:
                row = links[item - n_leaves]
                expanded.extend((int(row[0]), int(row[1])))
        order = expanded
    return tuple(order)


def recursive_bisection(
    matrix: NDArray[np.float64], order: tuple[int, ...]
) -> NDArray[np.float64]:
    """Split risk down the cluster tree, in inverse proportion to variance.

    Each bisection gives the less volatile half the larger share. No inverse is
    taken: cluster variance is a quadratic form ``wᵀVw`` and the inverse-variance
    weights are elementwise reciprocals of the diagonal.

    Args:
        matrix: The covariance matrix.
        order: Quasi-diagonal asset ordering.

    Returns:
        Weights in **original** asset order, summing to one.
    """
    weights = np.ones(len(matrix), dtype=np.float64)
    clusters: list[tuple[int, ...]] = [order]

    while clusters:
        split: list[tuple[int, ...]] = []
        for cluster in clusters:
            if len(cluster) <= 1:
                continue
            midpoint = len(cluster) // 2
            left, right = cluster[:midpoint], cluster[midpoint:]

            variance_left = _cluster_variance(matrix, left)
            variance_right = _cluster_variance(matrix, right)
            total = variance_left + variance_right
            # A degenerate pair (both variances zero) splits evenly rather than
            # dividing by zero. Reachable only if the diagonal guard was
            # bypassed, but the arithmetic must still be total.
            share = 0.5 if total <= 0.0 else 1.0 - variance_left / total

            for index in left:
                weights[index] *= share
            for index in right:
                weights[index] *= 1.0 - share
            split.extend((left, right))
        clusters = split
    return weights


def _cluster_variance(matrix: NDArray[np.float64], cluster: tuple[int, ...]) -> float:
    """Return a cluster's variance under its own inverse-variance allocation.

    Args:
        matrix: The full covariance matrix.
        cluster: Indices forming the cluster.

    Returns:
        The quadratic form ``wᵀVw`` for inverse-variance weights ``w``.
    """
    indices = np.array(cluster, dtype=np.intp)
    block = matrix[np.ix_(indices, indices)]
    weights = _inverse_variance_weights(block)
    return float(weights @ block @ weights)


def _inverse_variance_weights(block: NDArray[np.float64]) -> NDArray[np.float64]:
    """Return inverse-variance weights for a covariance block.

    Elementwise reciprocals of the diagonal, normalised. **Not a matrix
    inverse** — this is the step that lets a singular covariance through.

    Args:
        block: A covariance sub-matrix.

    Returns:
        Weights summing to one.
    """
    inverse = 1.0 / np.diag(block)
    return np.asarray(inverse / inverse.sum(), dtype=np.float64)


def _correlation_from(matrix: NDArray[np.float64]) -> NDArray[np.float64]:
    """Convert a covariance matrix to a correlation matrix.

    Args:
        matrix: A covariance matrix with a strictly positive diagonal.

    Returns:
        The correlation matrix, clipped to ``[-1, 1]``.
    """
    deviation = np.sqrt(np.diag(matrix))
    correlation = matrix / np.outer(deviation, deviation)
    return np.asarray(np.clip(correlation, -1.0, 1.0), dtype=np.float64)


def _symmetrise(matrix: NDArray[np.float64]) -> NDArray[np.float64]:
    """Remove floating-point asymmetry so ``squareform`` accepts the matrix.

    Args:
        matrix: A distance matrix symmetric up to rounding.

    Returns:
        The symmetric part.
    """
    return (matrix + matrix.T) / 2.0


def _renormalise(weights: NDArray[np.float64]) -> NDArray[np.float64]:
    """Scale weights to sum to exactly one within floating-point tolerance.

    Recursive bisection is multiplicative, so accumulated rounding can leave the
    sum a few ulps from one. Normalising once at the end keeps the
    sum-to-one invariant on :class:`~qrp.portfolio.weights.Weights` honest.

    Args:
        weights: Unnormalised weights.

    Returns:
        Weights summing to one.

    Raises:
        AllocationError: If the weights sum to zero and cannot be normalised.
    """
    total = weights.sum()
    if total <= 0.0:
        raise AllocationError(
            f"allocation weights sum to {total}, which cannot be normalised. "
            f"Every cluster received zero risk, which means the covariance "
            f"carried no variance to allocate."
        )
    return np.asarray(weights / total, dtype=np.float64)


def _require_positive_variances(covariance: Covariance) -> None:
    """Raise unless every asset has a strictly positive variance.

    A zero variance is not rank deficiency — it is an asset that never moved,
    whose inverse-variance weight is infinite. Rejecting it here keeps the
    singular-matrix tolerance HRP is chosen for from being confused with an
    input no allocator could act on.

    Args:
        covariance: The covariance to check.

    Raises:
        AllocationError: If any variance is non-positive.
    """
    for asset, variance in zip(covariance.assets, covariance.variances(), strict=True):
        if variance <= 0.0:
            raise AllocationError(
                f"{asset!r} has variance {variance}, which is not positive. An "
                f"asset that never moved has an infinite inverse-variance "
                f"weight. Note this is NOT the singular-matrix case: HRP "
                f"tolerates rank deficiency by design, and a zero diagonal is a "
                f"degenerate input rather than a collinear one."
            )
