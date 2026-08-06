"""Black-Litterman posteriors, and the weights they cannot become.

`skill.md` §9 names treating Black-Litterman output as weights an anti-pattern.
The structural half of that is asserted in
``tests/architecture/test_mvo_unrepresentable.py``; this suite covers the blend
itself and the required-parameter discipline around τ and Ω.
"""

from __future__ import annotations

import numpy as np
import pytest

from qrp.portfolio.black_litterman import (
    PosteriorExpectedReturns,
    ViewSpecificationError,
    posterior_expected_returns,
)
from qrp.portfolio.covariance import Covariance
from tests.portfolio.conftest import EPOCH, structured_returns

EQUILIBRIUM = np.array([0.05, 0.04, 0.03, 0.02])
#: One view: ALPHA outperforms BRAVO. Tight uncertainty, so it moves the posterior.
LOADINGS = np.array([[1.0, -1.0, 0.0, 0.0]])
CONFIDENT = np.array([[1e-6]])


@pytest.fixture
def prior() -> Covariance:
    """Return the prior covariance.

    Returns:
        A Ledoit-Wolf covariance over the structured returns.
    """
    returns, assets = structured_returns()
    return Covariance.ledoit_wolf(returns, assets, EPOCH)


# --- the blend ----------------------------------------------------------------


def test_a_view_agreeing_with_the_prior_leaves_it_unmoved(prior: Covariance) -> None:
    """The equilibrium already implies ALPHA - BRAVO = 0.01, so nothing moves.

    Worth pinning because it looks like a no-op defect on first reading, and is
    in fact the correct Bayesian answer.

    Args:
        prior: The prior covariance.
    """
    posterior = posterior_expected_returns(
        prior, EQUILIBRIUM, LOADINGS, np.array([0.01]), CONFIDENT, tau=0.05
    )

    assert posterior.values == pytest.approx(tuple(EQUILIBRIUM), abs=1e-9)


def test_a_confident_disagreeing_view_moves_the_posterior_toward_it(
    prior: Covariance,
) -> None:
    """The substance of Black-Litterman: views tilt the equilibrium.

    Args:
        prior: The prior covariance.
    """
    posterior = posterior_expected_returns(
        prior, EQUILIBRIUM, LOADINGS, np.array([0.05]), CONFIDENT, tau=0.05
    )

    prior_spread = EQUILIBRIUM[0] - EQUILIBRIUM[1]
    posterior_spread = posterior.values[0] - posterior.values[1]

    assert posterior_spread > prior_spread


def test_a_less_confident_view_moves_the_posterior_less(prior: Covariance) -> None:
    """Omega is the dial, and it must actually turn.

    Args:
        prior: The prior covariance.
    """
    confident = posterior_expected_returns(
        prior, EQUILIBRIUM, LOADINGS, np.array([0.05]), CONFIDENT, tau=0.05
    )
    vague = posterior_expected_returns(
        prior, EQUILIBRIUM, LOADINGS, np.array([0.05]), np.array([[1e-2]]), tau=0.05
    )

    confident_spread = confident.values[0] - confident.values[1]
    vague_spread = vague.values[0] - vague.values[1]

    assert confident_spread > vague_spread


def test_the_posterior_tilts_assets_the_view_did_not_name(prior: Covariance) -> None:
    """Covariance carries the view into correlated names — the diversified tilt.

    Args:
        prior: The prior covariance.
    """
    posterior = posterior_expected_returns(
        prior, EQUILIBRIUM, LOADINGS, np.array([0.05]), CONFIDENT, tau=0.05
    )

    assert posterior.values[2] != pytest.approx(EQUILIBRIUM[2], abs=1e-9)


def test_the_posterior_records_the_tau_it_used(prior: Covariance) -> None:
    """The result is sensitive to tau, so tau travels with it (skill.md 5).

    Args:
        prior: The prior covariance.
    """
    posterior = posterior_expected_returns(
        prior, EQUILIBRIUM, LOADINGS, np.array([0.01]), CONFIDENT, tau=0.031
    )

    assert posterior.tau == 0.031


def test_the_posterior_inherits_the_priors_knowability(prior: Covariance) -> None:
    """A posterior is knowable no earlier than the covariance behind it.

    Args:
        prior: The prior covariance.
    """
    posterior = posterior_expected_returns(
        prior, EQUILIBRIUM, LOADINGS, np.array([0.01]), CONFIDENT, tau=0.05
    )

    assert posterior.available_ts == prior.available_ts


# --- required parameters ------------------------------------------------------


@pytest.mark.parametrize("tau", [0.0, -0.1, float("nan")])
def test_a_non_positive_tau_is_refused(prior: Covariance, tau: float) -> None:
    """Zero tau asserts the equilibrium is known exactly and no view can move it.

    Args:
        prior: The prior covariance.
        tau: An unusable prior-uncertainty scalar.
    """
    with pytest.raises(ViewSpecificationError, match="tau"):
        posterior_expected_returns(
            prior, EQUILIBRIUM, LOADINGS, np.array([0.01]), CONFIDENT, tau=tau
        )


def test_tau_and_omega_have_no_defaults() -> None:
    """skill.md 9 calls them notoriously hard to specify, so neither is defaulted.

    A default would let a caller skip the choice while appearing to have made
    it, which is the unstated assumption skill.md 5 exists to prevent.
    """
    import inspect

    parameters = inspect.signature(posterior_expected_returns).parameters

    assert parameters["tau"].default is inspect.Parameter.empty
    assert parameters["view_uncertainty"].default is inspect.Parameter.empty


def test_omega_must_be_square_over_the_views(prior: Covariance) -> None:
    """A mismatched Omega would silently reweight the wrong view.

    Args:
        prior: The prior covariance.
    """
    two_views = np.array([[1.0, -1.0, 0.0, 0.0], [0.0, 0.0, 1.0, -1.0]])

    with pytest.raises(ViewSpecificationError, match="2x2"):
        posterior_expected_returns(
            prior, EQUILIBRIUM, two_views, np.array([0.01, 0.02]), CONFIDENT, tau=0.05
        )


def test_view_loadings_must_span_the_prior_assets(prior: Covariance) -> None:
    """P's columns are positional against the covariance's assets.

    Args:
        prior: The prior covariance.
    """
    with pytest.raises(ViewSpecificationError, match="columns"):
        posterior_expected_returns(
            prior,
            EQUILIBRIUM,
            np.array([[1.0, -1.0]]),
            np.array([0.01]),
            CONFIDENT,
            tau=0.05,
        )


def test_calling_with_no_views_is_refused(prior: Covariance) -> None:
    """With no views the posterior is the prior; calling would assert a blend.

    Args:
        prior: The prior covariance.
    """
    with pytest.raises(ViewSpecificationError, match="at least one view"):
        posterior_expected_returns(
            prior,
            EQUILIBRIUM,
            np.empty((0, 4)),
            np.array([]),
            np.empty((0, 0)),
            tau=0.05,
        )


def test_a_redundant_pair_of_views_is_reported_as_singular(prior: Covariance) -> None:
    """Two identical views make Omega singular, and the message says why.

    Args:
        prior: The prior covariance.
    """
    duplicated = np.array([[1.0, -1.0, 0.0, 0.0], [1.0, -1.0, 0.0, 0.0]])
    singular_omega = np.array([[1e-6, 1e-6], [1e-6, 1e-6]])

    with pytest.raises(ViewSpecificationError, match="perfectly redundant"):
        posterior_expected_returns(
            prior,
            EQUILIBRIUM,
            duplicated,
            np.array([0.05, 0.05]),
            singular_omega,
            tau=0.05,
        )


def test_a_wrong_length_equilibrium_is_refused(prior: Covariance) -> None:
    """Pi is positional against the assets.

    Args:
        prior: The prior covariance.
    """
    with pytest.raises(ViewSpecificationError, match="4 entries"):
        posterior_expected_returns(
            prior,
            np.array([0.05, 0.04]),
            LOADINGS,
            np.array([0.01]),
            CONFIDENT,
            tau=0.05,
        )


def test_a_non_finite_equilibrium_is_refused(prior: Covariance) -> None:
    """skill.md 17: catch NaNs at the boundary.

    Args:
        prior: The prior covariance.
    """
    with pytest.raises(ViewSpecificationError, match="non-finite"):
        posterior_expected_returns(
            prior,
            np.array([0.05, np.nan, 0.03, 0.02]),
            LOADINGS,
            np.array([0.01]),
            CONFIDENT,
            tau=0.05,
        )


def test_a_non_finite_omega_is_refused(prior: Covariance) -> None:
    """An infinite view uncertainty is not "no view"; it is a malformed one.

    Args:
        prior: The prior covariance.
    """
    with pytest.raises(ViewSpecificationError, match="non-finite"):
        posterior_expected_returns(
            prior,
            EQUILIBRIUM,
            LOADINGS,
            np.array([0.01]),
            np.array([[np.inf]]),
            tau=0.05,
        )


# --- the posterior value object -----------------------------------------------


def test_the_posterior_rejects_mismatched_lengths() -> None:
    """Constructed directly, the invariant still holds."""
    with pytest.raises(ViewSpecificationError, match="values"):
        PosteriorExpectedReturns(
            assets=("A", "B"), values=(0.1,), tau=0.05, available_ts=EPOCH
        )


def test_the_posterior_rejects_a_non_finite_value() -> None:
    """A non-finite posterior means Omega was singular or the prior degenerate."""
    with pytest.raises(ViewSpecificationError, match="Omega was singular"):
        PosteriorExpectedReturns(
            assets=("A",), values=(float("inf"),), tau=0.05, available_ts=EPOCH
        )


def test_one_dimensional_view_loadings_are_refused(prior: Covariance) -> None:
    """P is a matrix of views by assets; a bare vector is ambiguous between them.

    Args:
        prior: The prior covariance.
    """
    with pytest.raises(ViewSpecificationError, match="two-dimensional"):
        posterior_expected_returns(
            prior,
            EQUILIBRIUM,
            np.array([1.0, -1.0, 0.0, 0.0]),
            np.array([0.01]),
            CONFIDENT,
            tau=0.05,
        )
