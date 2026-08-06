"""Covariance estimation, where an unshrunk sample matrix is unobtainable.

`skill.md` §9 names the sample covariance as the origin of Markowitz's curse:
the more correlated the assets — that is, the more diversification is needed —
the more ill-conditioned Σ becomes and the more unstable anything derived from
it. §17 directs the platform to "guard against ill-conditioned covariance
inversion (prefer HRP/shrinkage)".

**So shrinkage is not applied by convention here; it is the only way to obtain
the type.** :class:`Covariance` refuses direct construction. Its only public
paths are :meth:`Covariance.ledoit_wolf` and :meth:`Covariance.factor_model`,
and :class:`CovarianceEstimator` has no member naming a raw sample estimate.
This follows the house pattern (`PROJECT_HANDOFF.md` §7.3): remove the
affordance rather than test for its absence.

**State plainly what this does not check.** It cannot verify that the returns fed
to an estimator are themselves point-in-time correct, survivorship-free, or
drawn from the period the caller believes. It checks that *shrinkage was
applied*, which is the enforceable part — the same limit `governance.md` §8.8
states for a measured reversal cost.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

import numpy as np
from numpy.typing import NDArray
from sklearn.covariance import LedoitWolf
from sklearn.decomposition import PCA

from qrp.core.event import Timestamp, require_utc
from qrp.portfolio.errors import CovarianceConstructionError

#: Floor applied to idiosyncratic variance in a factor model. A residual
#: variance of exactly zero would make an asset perfectly explained by the
#: factors, and the reciprocal of it infinite one step later.
_RESIDUAL_VARIANCE_FLOOR: Final = 1e-12

#: Handed to :class:`Covariance` by the estimator classmethods and by nothing
#: else. Module-private: a caller outside this module has no supported way to
#: obtain it, which is what makes direct construction fail rather than merely
#: being discouraged.
_CONSTRUCTION_TOKEN: Final = object()


class CovarianceEstimator(StrEnum):
    """How a covariance matrix was estimated.

    There is deliberately **no member for a raw sample covariance.** The absence
    is part of the guarantee: a caller cannot label one, so a matrix that reached
    an allocator has a shrinkage or factor provenance recorded on it.
    """

    LEDOIT_WOLF = "LEDOIT_WOLF"
    FACTOR_MODEL = "FACTOR_MODEL"


@dataclass(frozen=True, slots=True)
class Covariance:
    """A shrunk or factor-model covariance matrix with its provenance.

    The concrete type for ``qrp.core.ports._payloads.CovarianceEstimate``
    (`roadmap.md` P6.1).

    **Cannot be constructed directly.** Use :meth:`ledoit_wolf` or
    :meth:`factor_model`.

    Attributes:
        assets: Asset identifiers, in the row/column order of ``matrix``.
        matrix: The covariance, row-major and symmetric.
        estimator: Which estimator produced it.
        shrinkage: Ledoit-Wolf shrinkage intensity in ``[0, 1]``, or ``None``
            for a factor model. Recorded because it is **evidence**: `skill.md`
            §5 requires assumptions be stated rather than buried, and an
            intensity near zero means the estimator found little to shrink.
        available_ts: When the last observation behind this estimate was
            knowable.
    """

    assets: tuple[str, ...]
    matrix: tuple[tuple[float, ...], ...]
    estimator: CovarianceEstimator
    shrinkage: float | None
    available_ts: Timestamp
    token: object = None

    def __post_init__(self) -> None:
        """Refuse construction that did not come through an estimator.

        Raises:
            CovarianceConstructionError: If the construction token is absent, or
                the matrix is not square, symmetric and finite.
        """
        if self.token is not _CONSTRUCTION_TOKEN:
            raise CovarianceConstructionError(
                "Covariance cannot be constructed directly. Use "
                "Covariance.ledoit_wolf(...) or Covariance.factor_model(...). "
                "An unshrunk sample covariance is what skill.md 9 identifies as "
                "the cause of Markowitz's curse -- the more correlated the "
                "assets, the more ill-conditioned the matrix and the more "
                "unstable everything derived from it -- so shrinkage is the only "
                "way to obtain this type rather than a convention applied to it. "
                "What is NOT checked: whether the returns you passed are "
                "point-in-time correct or survivorship-free. Only that shrinkage "
                "was applied."
            )
        require_utc(self.available_ts, "available_ts")
        self._validate_matrix()

    def _validate_matrix(self) -> None:
        """Validate shape, symmetry and finiteness.

        Raises:
            CovarianceConstructionError: If any structural property fails.
        """
        size = len(self.assets)
        if not size:
            raise CovarianceConstructionError("a covariance over no assets is empty")
        if len(set(self.assets)) != size:
            raise CovarianceConstructionError(
                f"assets are not unique: {sorted(self.assets)}"
            )
        if len(self.matrix) != size or any(len(row) != size for row in self.matrix):
            raise CovarianceConstructionError(
                f"covariance must be {size}x{size} to match its assets; got "
                f"{len(self.matrix)} rows"
            )
        for i in range(size):
            for j in range(size):
                if not math.isfinite(self.matrix[i][j]):
                    raise CovarianceConstructionError(
                        f"covariance[{i}][{j}] is {self.matrix[i][j]}, not finite"
                    )
                if abs(self.matrix[i][j] - self.matrix[j][i]) > 1e-10:
                    raise CovarianceConstructionError(
                        f"covariance is not symmetric at ({i}, {j}): "
                        f"{self.matrix[i][j]} vs {self.matrix[j][i]}"
                    )

    def as_array(self) -> NDArray[np.float64]:
        """Return the matrix as a NumPy array.

        Returns:
            A fresh array; the value object is not aliased.
        """
        return np.array(self.matrix, dtype=np.float64)

    def variances(self) -> tuple[float, ...]:
        """Return the diagonal.

        Returns:
            Each asset's variance, in ``assets`` order.
        """
        return tuple(self.matrix[i][i] for i in range(len(self.assets)))

    @classmethod
    def ledoit_wolf(
        cls,
        returns: NDArray[np.float64],
        assets: tuple[str, ...],
        available_ts: Timestamp,
    ) -> Covariance:
        """Estimate covariance with Ledoit-Wolf shrinkage.

        Shrinks the sample covariance toward a structured target, trading a
        little bias for a large reduction in estimation variance — the defense
        `skill.md` §9 names for ill-conditioned Σ.

        Args:
            returns: Observations by assets, shape ``(n_obs, n_assets)``.
            assets: Asset identifiers matching the columns.
            available_ts: When the last observation became knowable.

        Returns:
            The shrunk covariance, carrying its shrinkage intensity.

        Raises:
            CovarianceConstructionError: If the returns are malformed.
        """
        matrix = _validate_returns(returns, assets)
        estimate = LedoitWolf().fit(matrix)
        covariance: NDArray[np.float64] = np.asarray(
            estimate.covariance_, dtype=np.float64
        )
        return cls(
            assets=assets,
            matrix=_to_rows(_symmetrise(covariance)),
            estimator=CovarianceEstimator.LEDOIT_WOLF,
            shrinkage=float(estimate.shrinkage_),
            available_ts=available_ts,
            token=_CONSTRUCTION_TOKEN,
        )

    @classmethod
    def factor_model(
        cls,
        returns: NDArray[np.float64],
        assets: tuple[str, ...],
        n_factors: int,
        available_ts: Timestamp,
    ) -> Covariance:
        """Estimate covariance from a principal-component factor model.

        Systematic risk is carried by ``n_factors`` components and the remainder
        is treated as diagonal idiosyncratic variance. `skill.md` §9 names a
        factor model as the defense for high-dimensional covariance, where the
        number of parameters in a full matrix outruns the observations.

        Args:
            returns: Observations by assets, shape ``(n_obs, n_assets)``.
            assets: Asset identifiers matching the columns.
            n_factors: Number of components to retain. Must be at least one and
                no more than the smaller of the two dimensions.
            available_ts: When the last observation became knowable.

        Returns:
            The factor-model covariance. ``shrinkage`` is ``None`` — the
            structure, not an intensity, is what regularises here.

        Raises:
            CovarianceConstructionError: If the returns are malformed or
                ``n_factors`` does not fit them.
        """
        matrix = _validate_returns(returns, assets)
        limit = min(matrix.shape)
        if not 1 <= n_factors <= limit:
            raise CovarianceConstructionError(
                f"n_factors must lie in [1, {limit}] for returns of shape "
                f"{matrix.shape}; got {n_factors}"
            )
        return cls(
            assets=assets,
            matrix=_to_rows(_symmetrise(_factor_covariance(matrix, n_factors))),
            estimator=CovarianceEstimator.FACTOR_MODEL,
            shrinkage=None,
            available_ts=available_ts,
            token=_CONSTRUCTION_TOKEN,
        )


def _factor_covariance(
    returns: NDArray[np.float64], n_factors: int
) -> NDArray[np.float64]:
    """Build a factor-model covariance from returns.

    Args:
        returns: Observations by assets.
        n_factors: Components to retain.

    Returns:
        Systematic covariance plus a floored diagonal of residual variance.
    """
    pca = PCA(n_components=n_factors).fit(returns)
    loadings: NDArray[np.float64] = np.asarray(pca.components_, dtype=np.float64).T
    factor_variance = np.diag(np.asarray(pca.explained_variance_, dtype=np.float64))
    systematic: NDArray[np.float64] = loadings @ factor_variance @ loadings.T

    total = np.var(returns, axis=0, ddof=1)
    residual = np.maximum(total - np.diag(systematic), _RESIDUAL_VARIANCE_FLOOR)
    return np.asarray(systematic + np.diag(residual), dtype=np.float64)


def _validate_returns(
    returns: NDArray[np.float64], assets: tuple[str, ...]
) -> NDArray[np.float64]:
    """Validate a returns matrix against its asset labels.

    Args:
        returns: Observations by assets.
        assets: Asset identifiers matching the columns.

    Returns:
        The returns as a float64 array.

    Raises:
        CovarianceConstructionError: If the shape, labels or values are unusable.
    """
    matrix = np.asarray(returns, dtype=np.float64)
    if matrix.ndim != 2:
        raise CovarianceConstructionError(
            f"returns must be two-dimensional (observations by assets); got "
            f"shape {matrix.shape}"
        )
    if matrix.shape[1] != len(assets):
        raise CovarianceConstructionError(
            f"returns have {matrix.shape[1]} columns but {len(assets)} assets "
            f"were named; the two are positional and must correspond"
        )
    if matrix.shape[0] < 2:
        raise CovarianceConstructionError(
            f"covariance needs at least two observations; got {matrix.shape[0]}"
        )
    if not np.all(np.isfinite(matrix)):
        raise CovarianceConstructionError(
            "returns carry a non-finite value. A NaN here propagates silently "
            "into every weight; skill.md 17 requires it be caught at the module "
            "boundary and fail loudly."
        )
    return matrix


def _symmetrise(matrix: NDArray[np.float64]) -> NDArray[np.float64]:
    """Remove floating-point asymmetry from a covariance estimate.

    Args:
        matrix: A covariance that should be symmetric up to rounding.

    Returns:
        The symmetric part.
    """
    return (matrix + matrix.T) / 2.0


def _to_rows(matrix: NDArray[np.float64]) -> tuple[tuple[float, ...], ...]:
    """Convert an array to nested tuples for storage on a frozen value object.

    Args:
        matrix: The array to convert.

    Returns:
        Row-major nested tuples of Python floats.
    """
    return tuple(tuple(float(value) for value in row) for row in matrix)
