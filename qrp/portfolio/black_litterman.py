"""Black-Litterman posterior expected returns — and nothing that consumes them.

A Bayesian blend of equilibrium-implied returns (the prior) with explicit
investor views, producing stable, well-diversified tilts instead of the
concentrated ones sample means produce.

**The output is posterior expected returns, not weights**, and `skill.md` §9 is
explicit that treating Black-Litterman output as weights is an anti-pattern.
This module enforces that structurally: :class:`PosteriorExpectedReturns` has
**no consumer anywhere in** ``qrp.portfolio`` **that returns**
:class:`~qrp.portfolio.weights.Weights`. The absence is the guarantee, and
``tests/architecture/test_mvo_unrepresentable.py`` walks the package's AST to
prove no such function was added later.

That is what makes mean-variance optimization unrepresentable rather than
merely forbidden. MVO needs expected returns *and* a covariance to produce
weights. No function in this package accepts both, so the operation cannot be
spelled — not because a reviewer would object, but because there is no signature
to write it against.

**τ and Ω are required with no defaults.** `skill.md` §9 records that they are
"notoriously very difficult to specify," and a default would let a caller skip
the choice while appearing to have made one. An unstated assumption is the thing
`skill.md` §5 exists to prevent.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from qrp.core.event import Timestamp, require_utc
from qrp.portfolio.covariance import Covariance
from qrp.portfolio.errors import PortfolioError


class ViewSpecificationError(PortfolioError):
    """A set of Black-Litterman views could not be reconciled with the prior."""


@dataclass(frozen=True, slots=True)
class PosteriorExpectedReturns:
    """Expected returns after blending equilibrium with views.

    **Not weights, and not convertible to weights inside this package.** Feeding
    these to a constrained optimizer is a downstream act that does not exist
    here; `skill.md` §9 names treating them as weights an anti-pattern.

    Attributes:
        assets: Asset identifiers, in the order the values correspond to.
        values: Posterior expected return per asset.
        tau: The prior-uncertainty scalar used. Recorded because the result is
            sensitive to it and `skill.md` §5 requires assumptions be stated.
        available_ts: When the last input behind the posterior was knowable.
    """

    assets: tuple[str, ...]
    values: tuple[float, ...]
    tau: float
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the posterior is well formed.

        Raises:
            ViewSpecificationError: If lengths disagree or a value is non-finite.
        """
        if len(self.assets) != len(self.values):
            raise ViewSpecificationError(
                f"posterior has {len(self.assets)} assets but {len(self.values)} values"
            )
        for asset, value in zip(self.assets, self.values, strict=True):
            if not math.isfinite(value):
                raise ViewSpecificationError(
                    f"posterior expected return for {asset!r} is {value}, not "
                    f"finite. A non-finite posterior means the view uncertainty "
                    f"Omega was singular or the prior degenerate."
                )
        require_utc(self.available_ts, "available_ts")


def posterior_expected_returns(
    covariance: Covariance,
    equilibrium_returns: NDArray[np.float64],
    view_loadings: NDArray[np.float64],
    view_returns: NDArray[np.float64],
    view_uncertainty: NDArray[np.float64],
    tau: float,
) -> PosteriorExpectedReturns:
    """Blend equilibrium returns with views into a posterior.

    Implements the standard master formula::

        E[R] = [(tau*Sigma)^-1 + P' Omega^-1 P]^-1 [(tau*Sigma)^-1 pi + P' Omega^-1 Q]

    solved rather than inverted where possible, because a solve is better
    conditioned than forming an explicit inverse.

    **The inversion here is not the one `skill.md` §9 bans.** The ban is on
    inverting Σ to produce *weights* — the error-maximizing step. Blending two
    distributions is a different operation, and its output is explicitly not a
    weight.

    Args:
        covariance: The prior covariance, already shrunk by its type.
        equilibrium_returns: The prior mean ``pi``, one per asset.
        view_loadings: The matrix ``P``, one row per view, one column per asset.
        view_returns: The vector ``Q``, one entry per view.
        view_uncertainty: The matrix ``Omega``, view-by-view. **Required** —
            `skill.md` §9 calls it notoriously hard to specify, so it is not
            defaulted.
        tau: The prior-uncertainty scalar. **Required**, strictly positive, for
            the same reason.

    Returns:
        The posterior expected returns.

    Raises:
        ViewSpecificationError: If ``tau`` is not positive, shapes disagree, or
            the blend is singular.
    """
    if not math.isfinite(tau) or tau <= 0.0:
        raise ViewSpecificationError(
            f"tau must be finite and strictly positive; got {tau}. It scales the "
            f"uncertainty of the prior, so zero asserts the equilibrium is known "
            f"exactly and no view could ever move it."
        )

    sigma = covariance.as_array()
    pi = _column(equilibrium_returns, len(covariance.assets), "equilibrium_returns")
    loadings = np.asarray(view_loadings, dtype=np.float64)
    views = _column(
        view_returns, _view_count(loadings, len(covariance.assets)), "views"
    )
    omega = _validate_omega(view_uncertainty, loadings.shape[0])

    posterior = _blend(sigma * tau, pi, loadings, views, omega)
    return PosteriorExpectedReturns(
        assets=covariance.assets,
        values=tuple(float(value) for value in posterior.ravel()),
        tau=tau,
        available_ts=covariance.available_ts,
    )


def _blend(
    scaled_prior: NDArray[np.float64],
    pi: NDArray[np.float64],
    loadings: NDArray[np.float64],
    views: NDArray[np.float64],
    omega: NDArray[np.float64],
) -> NDArray[np.float64]:
    """Solve the Black-Litterman master formula.

    Args:
        scaled_prior: ``tau * Sigma``.
        pi: Equilibrium returns as a column.
        loadings: The view matrix ``P``.
        views: View returns ``Q`` as a column.
        omega: View uncertainty.

    Returns:
        The posterior mean as a column vector.

    Raises:
        ViewSpecificationError: If the system is singular.
    """
    try:
        prior_precision = np.linalg.inv(scaled_prior)
        omega_precision = np.linalg.inv(omega)
        precision = prior_precision + loadings.T @ omega_precision @ loadings
        target = prior_precision @ pi + loadings.T @ omega_precision @ views
        return np.asarray(np.linalg.solve(precision, target), dtype=np.float64)
    except np.linalg.LinAlgError as exc:
        raise ViewSpecificationError(
            f"the Black-Litterman blend is singular: {exc}. Either the scaled "
            f"prior tau*Sigma or the view uncertainty Omega could not be "
            f"inverted. A singular Omega means two views are perfectly "
            f"redundant, and a singular prior means the covariance is rank "
            f"deficient -- which HRP tolerates but this blend does not."
        ) from exc


def _view_count(loadings: NDArray[np.float64], n_assets: int) -> int:
    """Validate the view matrix and return the number of views.

    Args:
        loadings: The matrix ``P``.
        n_assets: Assets in the prior.

    Returns:
        The number of views.

    Raises:
        ViewSpecificationError: If ``P`` is not two-dimensional or its columns
            do not match the assets.
    """
    if loadings.ndim != 2:
        raise ViewSpecificationError(
            f"view loadings P must be two-dimensional (views by assets); got "
            f"shape {loadings.shape}"
        )
    if loadings.shape[1] != n_assets:
        raise ViewSpecificationError(
            f"view loadings P have {loadings.shape[1]} columns but the prior "
            f"covers {n_assets} assets"
        )
    if not loadings.shape[0]:
        raise ViewSpecificationError(
            "at least one view is required. With none the posterior is the "
            "prior, and calling this function would assert a blend that did not "
            "happen."
        )
    return int(loadings.shape[0])


def _validate_omega(
    view_uncertainty: NDArray[np.float64], n_views: int
) -> NDArray[np.float64]:
    """Validate the view-uncertainty matrix.

    Args:
        view_uncertainty: The matrix ``Omega``.
        n_views: Number of views.

    Returns:
        ``Omega`` as a float64 array.

    Raises:
        ViewSpecificationError: If it is not a square matrix over the views.
    """
    omega = np.asarray(view_uncertainty, dtype=np.float64)
    if omega.shape != (n_views, n_views):
        raise ViewSpecificationError(
            f"view uncertainty Omega must be {n_views}x{n_views} to match the "
            f"views; got shape {omega.shape}"
        )
    if not np.all(np.isfinite(omega)):
        raise ViewSpecificationError(
            "view uncertainty Omega carries a non-finite entry"
        )
    return omega


def _column(
    values: NDArray[np.float64], expected: int, name: str
) -> NDArray[np.float64]:
    """Validate a vector and return it as a column.

    Args:
        values: The vector.
        expected: Required length.
        name: Field name, for the error message.

    Returns:
        The values as an ``(expected, 1)`` column.

    Raises:
        ViewSpecificationError: If the length is wrong or a value is non-finite.
    """
    array = np.asarray(values, dtype=np.float64).ravel()
    if array.size != expected:
        raise ViewSpecificationError(
            f"{name} must have {expected} entries; got {array.size}"
        )
    if not np.all(np.isfinite(array)):
        raise ViewSpecificationError(f"{name} carries a non-finite entry")
    return array.reshape(expected, 1)
