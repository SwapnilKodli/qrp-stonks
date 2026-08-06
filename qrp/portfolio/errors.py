"""Errors raised by portfolio allocation.

Each descends from :class:`~qrp.core.exceptions.DomainError`, so a caller can
tell an allocation-invariant violation from an arbitrary numerical failure. The
distinction matters here more than usual: a linear-algebra library's own
exception on a singular matrix is exactly the failure mode `skill.md` §9 says
HRP exists to avoid, and silently letting one propagate would leave the caller
unable to tell "the estimator was misused" from "the market data was degenerate".
"""

from __future__ import annotations

from qrp.core.exceptions import DomainError


class PortfolioError(DomainError):
    """Root of every error raised by ``qrp.portfolio``."""


class CovarianceConstructionError(PortfolioError):
    """A covariance matrix was built by a path the type does not sanction.

    Raised in particular when :class:`~qrp.portfolio.covariance.Covariance` is
    constructed directly rather than through an estimator classmethod. An
    unshrunk sample covariance is the input `skill.md` §9 names as the cause of
    Markowitz's curse, so it is refused at construction rather than discouraged
    in review.
    """


class AllocationError(PortfolioError):
    """An allocation could not be produced from the inputs supplied.

    Raised for degenerate inputs that no allocator could act on — a non-positive
    variance on the diagonal, a mismatched asset ordering, or a non-finite entry.
    Never raised merely because a covariance matrix is singular: tolerating
    rank deficiency is the property HRP is chosen for.
    """
