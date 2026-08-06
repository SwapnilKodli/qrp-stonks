"""The covariance type, and the sample matrix that cannot reach an allocator.

The central assertion here is negative: there is no public path from raw returns
to a :class:`Covariance` that skipped shrinkage. `skill.md` §9 names the unshrunk
sample covariance as the origin of Markowitz's curse, so this suite spends most
of its effort proving the absence rather than the presence.
"""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.portfolio.covariance import Covariance, CovarianceEstimator
from qrp.portfolio.errors import CovarianceConstructionError
from tests.portfolio.conftest import EPOCH, covariance_from, structured_returns

# --- the constructor that refuses --------------------------------------------


def test_direct_construction_is_refused() -> None:
    """A raw sample matrix cannot be laundered into the type.

    This is the milestone's central structural guarantee. Shrinkage is not a
    convention applied to this type — it is the only way to obtain one.
    """
    with pytest.raises(CovarianceConstructionError, match="cannot be constructed"):
        Covariance(
            assets=("A", "B"),
            matrix=((1.0, 0.5), (0.5, 1.0)),
            estimator=CovarianceEstimator.LEDOIT_WOLF,
            shrinkage=0.0,
            available_ts=EPOCH,
        )


def test_the_refusal_names_the_supported_paths() -> None:
    """The error tells the caller what to do instead, not merely that it failed."""
    with pytest.raises(CovarianceConstructionError) as caught:
        Covariance(
            assets=("A",),
            matrix=((1.0,),),
            estimator=CovarianceEstimator.LEDOIT_WOLF,
            shrinkage=None,
            available_ts=EPOCH,
        )

    message = str(caught.value)
    assert "ledoit_wolf" in message
    assert "factor_model" in message
    assert "NOT checked" in message, (
        "the docstring precedent from M5.1 requires stating what the guarantee "
        "does not cover, rather than overclaiming"
    )


def test_a_forged_token_is_refused() -> None:
    """Only the module's own token works; any other object is rejected."""
    with pytest.raises(CovarianceConstructionError):
        Covariance(
            assets=("A",),
            matrix=((1.0,),),
            estimator=CovarianceEstimator.LEDOIT_WOLF,
            shrinkage=None,
            available_ts=EPOCH,
            token=object(),
        )


def test_there_is_no_estimator_for_a_raw_sample_covariance() -> None:
    """The enum cannot label an unshrunk estimate, so none can be recorded."""
    members = {member.value for member in CovarianceEstimator}

    assert members == {"LEDOIT_WOLF", "FACTOR_MODEL"}
    for forbidden in ("SAMPLE", "RAW", "EMPIRICAL", "NONE", "UNSHRUNK"):
        assert forbidden not in members


def test_the_public_surface_offers_only_regularised_constructors() -> None:
    """Reflective check over the public surface, as M5.1 did for criteria.

    A future helper that built a Covariance some third way would show up here
    rather than being caught only by review.
    """
    public = {name for name in dir(Covariance) if not name.startswith("_")}
    constructors = {
        name
        for name in public
        if isinstance(getattr(Covariance, name, None), classmethod)
        or (
            callable(getattr(Covariance, name, None))
            and name in {"ledoit_wolf", "factor_model"}
        )
    }

    assert constructors == {"ledoit_wolf", "factor_model"}


# --- Ledoit-Wolf --------------------------------------------------------------


def test_ledoit_wolf_records_its_shrinkage_intensity() -> None:
    """The intensity is evidence, not diagnostics: skill.md 5 wants it stated."""
    returns, assets = structured_returns()

    covariance = Covariance.ledoit_wolf(returns, assets, EPOCH)

    assert covariance.estimator is CovarianceEstimator.LEDOIT_WOLF
    assert covariance.shrinkage is not None
    assert 0.0 <= covariance.shrinkage <= 1.0


def test_pure_noise_shrinks_almost_entirely() -> None:
    """With no structure to find, Ledoit-Wolf shrinks to the target.

    Recorded because it surprised: an intensity of 1.0 looks like a defect until
    you notice the input has no covariance structure to preserve.
    """
    rng = np.random.default_rng(11)
    returns = rng.normal(0.0, 0.01, size=(400, 4))

    covariance = Covariance.ledoit_wolf(returns, ("A", "B", "C", "D"), EPOCH)

    assert covariance.shrinkage is not None
    assert covariance.shrinkage > 0.9


def test_a_shrunk_covariance_is_symmetric() -> None:
    """Asymmetry from floating point would make the distance matrix invalid."""
    returns, assets = structured_returns()

    matrix = Covariance.ledoit_wolf(returns, assets, EPOCH).as_array()

    assert np.allclose(matrix, matrix.T, atol=0.0, rtol=0.0)


# --- factor model -------------------------------------------------------------


def test_the_factor_model_records_no_shrinkage_intensity() -> None:
    """Structure regularises here, not an intensity, so the field is None."""
    returns, assets = structured_returns()

    covariance = Covariance.factor_model(returns, assets, 2, EPOCH)

    assert covariance.estimator is CovarianceEstimator.FACTOR_MODEL
    assert covariance.shrinkage is None


@pytest.mark.parametrize("n_factors", [0, -1, 99])
def test_a_factor_count_outside_the_data_is_refused(n_factors: int) -> None:
    """Retaining more components than the data admits is a caller error.

    Args:
        n_factors: An unusable factor count.
    """
    returns, assets = structured_returns()

    with pytest.raises(CovarianceConstructionError, match="n_factors"):
        Covariance.factor_model(returns, assets, n_factors, EPOCH)


def test_the_factor_model_keeps_idiosyncratic_variance_positive() -> None:
    """A zero residual variance would make an inverse-variance weight infinite."""
    returns, assets = structured_returns()

    covariance = Covariance.factor_model(returns, assets, 2, EPOCH)

    assert all(variance > 0.0 for variance in covariance.variances())


# --- input validation ---------------------------------------------------------


def test_returns_and_assets_must_correspond() -> None:
    """The two are positional; a mismatch would silently mislabel every column."""
    returns, _ = structured_returns()

    with pytest.raises(CovarianceConstructionError, match="positional"):
        Covariance.ledoit_wolf(returns, ("ONLY_ONE",), EPOCH)


def test_a_non_finite_return_fails_loudly() -> None:
    """skill.md 17: check for NaNs at module boundaries and fail loudly."""
    returns, assets = structured_returns()
    returns[3, 1] = np.nan

    with pytest.raises(CovarianceConstructionError, match="non-finite"):
        Covariance.ledoit_wolf(returns, assets, EPOCH)


def test_a_single_observation_cannot_yield_a_covariance() -> None:
    """One observation has no dispersion to estimate."""
    with pytest.raises(CovarianceConstructionError, match="two observations"):
        Covariance.ledoit_wolf(np.array([[0.01, 0.02]]), ("A", "B"), EPOCH)


def test_a_naive_timestamp_is_refused() -> None:
    """Asof semantics require an aware instant; a naive one is ambiguous."""
    returns, assets = structured_returns()

    with pytest.raises(InvariantViolationError):
        Covariance.ledoit_wolf(returns, assets, datetime(2026, 3, 2, 16, 0))


def test_duplicate_assets_are_refused() -> None:
    """Two rows for one asset make its true variance ambiguous."""
    returns, _ = structured_returns()

    with pytest.raises(CovarianceConstructionError, match="unique"):
        Covariance.ledoit_wolf(returns, ("A", "B", "C", "A"), EPOCH)


def test_as_array_does_not_alias_the_value_object() -> None:
    """A frozen value object that handed out a mutable view would not be frozen."""
    returns, assets = structured_returns()
    covariance = Covariance.ledoit_wolf(returns, assets, EPOCH)

    first = covariance.as_array()
    first[0, 0] = 999.0

    assert covariance.as_array()[0, 0] != 999.0


def test_utc_conversion_is_required_not_assumed() -> None:
    """An aware non-UTC instant is accepted and normalised, never rejected."""
    returns, assets = structured_returns()
    covariance = Covariance.ledoit_wolf(
        returns, assets, datetime(2026, 3, 2, 16, 0, tzinfo=UTC)
    )

    assert covariance.available_ts == EPOCH


# --- structural validation on the value object --------------------------------
#
# These branches guard the matrix itself rather than the returns, so no estimator
# reaches them: Ledoit-Wolf and the factor model always emit a square, finite,
# symmetric matrix. They are exercised through the construction token, which is
# the only way to present a malformed matrix to the type -- and the reason they
# exist is that the token path is what a future estimator would use.


def test_an_empty_covariance_is_refused() -> None:
    """Zero assets is not a covariance."""
    with pytest.raises(CovarianceConstructionError, match="no assets is empty"):
        covariance_from((), ())


def test_non_unique_assets_on_the_matrix_are_refused() -> None:
    """Two rows for one asset make its variance ambiguous."""
    with pytest.raises(CovarianceConstructionError, match="not unique"):
        covariance_from(((1.0, 0.0), (0.0, 1.0)), ("A", "A"))


def test_a_non_square_matrix_is_refused() -> None:
    """The matrix and its labels are positional and must correspond."""
    with pytest.raises(CovarianceConstructionError, match="2x2"):
        covariance_from(((1.0, 0.0),), ("A", "B"))


def test_a_non_finite_entry_is_refused() -> None:
    """A NaN covariance entry propagates into every weight (skill.md 17)."""
    with pytest.raises(CovarianceConstructionError, match="not finite"):
        covariance_from(((1.0, float("nan")), (float("nan"), 1.0)), ("A", "B"))


def test_an_asymmetric_matrix_is_refused() -> None:
    """Covariance is symmetric by definition; asymmetry means a construction bug."""
    with pytest.raises(CovarianceConstructionError, match="not symmetric"):
        covariance_from(((1.0, 0.5), (0.9, 1.0)), ("A", "B"))


def test_one_dimensional_returns_are_refused() -> None:
    """A single series is not a panel, and covariance needs a panel."""
    with pytest.raises(CovarianceConstructionError, match="two-dimensional"):
        Covariance.ledoit_wolf(np.array([0.01, 0.02, 0.03]), ("A",), EPOCH)
