"""Fixtures for the portfolio-allocation suite.

Nothing here reads a wall clock or an unseeded generator. Every returns matrix
is drawn from a seeded ``default_rng`` so a failure is reproducible from the
test name alone, which is the property `contributing.md` §17 asks for when it
forbids flaky tests.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Final

import numpy as np
import pytest
from numpy.typing import NDArray

from qrp.core.event import Timestamp
from qrp.portfolio.covariance import Covariance, CovarianceEstimator

#: A fixed decision instant. No test in this suite calls ``datetime.now()``.
EPOCH: Final = datetime(2026, 3, 2, 16, 0, tzinfo=UTC)

#: Seed for every generator here. Fixed so a failing property shrinks to the
#: same counterexample on a rerun.
SEED: Final = 20260302


def structured_returns(
    n_obs: int = 500, seed: int = SEED
) -> tuple[NDArray[np.float64], tuple[str, ...]]:
    """Return a two-block correlated returns matrix and its asset labels.

    Two latent factors drive two pairs of assets, so the covariance has genuine
    block structure for the clustering stage to find. Pure noise would shrink to
    the identity and make every HRP weight equal, which would pass a
    sum-to-one test while exercising nothing.

    Args:
        n_obs: Number of observations.
        seed: Generator seed.

    Returns:
        The returns matrix and the asset identifiers.
    """
    rng = np.random.default_rng(seed)
    first = rng.normal(0.0, 0.01, n_obs)
    second = rng.normal(0.0, 0.01, n_obs)
    columns = [
        first + rng.normal(0.0, 0.003, n_obs),
        first + rng.normal(0.0, 0.004, n_obs),
        second + rng.normal(0.0, 0.003, n_obs),
        second + rng.normal(0.0, 0.005, n_obs),
    ]
    return np.column_stack(columns), ("ALPHA", "BRAVO", "CHARLIE", "DELTA")


def covariance_from(
    matrix: tuple[tuple[float, ...], ...],
    assets: tuple[str, ...],
    available_ts: Timestamp = EPOCH,
) -> Covariance:
    """Build a :class:`Covariance` from an explicit matrix, for tests only.

    **This deliberately reaches for the module-private construction token.** Both
    public estimators regularise their output — Ledoit-Wolf shrinks toward a
    structured target and the factor model floors its residual variance — so
    neither can produce the rank-deficient matrix the singular-covariance tests
    need. That regularisation is correct and is the reason the type exists; it
    just means an exactly singular input has to be constructed rather than
    estimated.

    Using the real token rather than a stub keeps these tests exercising the
    same validation every production path does.

    Args:
        matrix: The covariance, row-major.
        assets: Asset identifiers matching the matrix order.
        available_ts: Knowability of the estimate.

    Returns:
        The covariance.
    """
    from qrp.portfolio.covariance import _CONSTRUCTION_TOKEN

    return Covariance(
        assets=assets,
        matrix=matrix,
        estimator=CovarianceEstimator.LEDOIT_WOLF,
        shrinkage=0.0,
        available_ts=available_ts,
        token=_CONSTRUCTION_TOKEN,
    )


#: A rank-2 covariance over three assets: ZULU duplicates XRAY exactly, so the
#: third row is a copy of the first. ``numpy.linalg.inv`` raises on it; HRP does
#: not. This is the input SV-3 demonstrates against.
SINGULAR_MATRIX: Final = (
    (1.0, 0.0, 1.0),
    (0.0, 1.0, 0.0),
    (1.0, 0.0, 1.0),
)

#: Assets for :data:`SINGULAR_MATRIX`.
SINGULAR_ASSETS: Final = ("XRAY", "YANKEE", "ZULU")


class FakeSignal:
    """A minimal stand-in satisfying ``KnowableSignal`` structurally.

    ``qrp.portfolio`` may not import ``qrp.strategies`` (import-linter contract
    6), so the suite cannot use the real ``Signal`` either without making the
    test package the place those two meet. A structural stub is the point of the
    Protocol.

    Attributes:
        available_ts: When this signal became actionable.
    """

    def __init__(self, available_ts: Timestamp) -> None:
        """Record the knowability.

        Args:
            available_ts: When this signal became actionable.
        """
        self.available_ts = available_ts


@pytest.fixture
def shrunk_covariance() -> Covariance:
    """Return a Ledoit-Wolf covariance over the structured returns.

    Returns:
        The shrunk covariance.
    """
    returns, assets = structured_returns()
    return Covariance.ledoit_wolf(returns, assets, EPOCH)


@pytest.fixture
def singular_covariance() -> Covariance:
    """Return an exactly singular covariance.

    Returns:
        A rank-2 covariance over three assets.
    """
    return covariance_from(SINGULAR_MATRIX, SINGULAR_ASSETS)
