"""Factor attribution: was it beta, and is the residual allowed to be alpha?"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import pytest

from qrp.analytics.factors import (
    FactorAttribution,
    FactorExposure,
    factor_attribution,
)
from qrp.core.exceptions import InvariantViolationError

PERIOD_START: Final = datetime(2026, 7, 1, tzinfo=UTC)
PERIOD_END: Final = datetime(2026, 8, 1, tzinfo=UTC)
ESTIMATED_AT: Final = PERIOD_START - timedelta(days=30)
NOTE: Final = (
    "market, size and value. Momentum and quality deliberately omitted, so a "
    "momentum book will show a large residual that is not skill."
)


def exposure(
    factor: str,
    loading: str,
    factor_return: str,
    *,
    estimated_asof: datetime = ESTIMATED_AT,
) -> FactorExposure:
    """Return one factor exposure.

    Args:
        factor: The factor's name.
        loading: The book's beta on it.
        factor_return: What the factor returned.
        estimated_asof: When the loading was estimated.

    Returns:
        The exposure.
    """
    return FactorExposure(
        factor=factor,
        exposure=Decimal(loading),
        factor_return=Decimal(factor_return),
        estimated_asof=estimated_asof,
        estimation_note="60-month rolling OLS, ending before the period began.",
    )


EXPOSURES: Final = (
    exposure("market", "0.80", "0.030"),
    exposure("size", "0.30", "0.010"),
    exposure("value", "-0.20", "0.005"),
)


def attribution(realised: str = "0.040") -> FactorAttribution:
    """Return one decomposition.

    Args:
        realised: The realised net-of-cost return.

    Returns:
        The decomposition.
    """
    return factor_attribution(
        realised=Decimal(realised),
        exposures=EXPOSURES,
        period_start=PERIOD_START,
        period_end=PERIOD_END,
        factors_note=NOTE,
    )


def test_the_decomposition_reconstructs_the_realised_return() -> None:
    """Explained plus residual is the whole thing, exactly."""
    result = attribution()

    assert result.explained + result.specific == result.realised


def test_each_contribution_is_exposure_times_factor_return() -> None:
    """Measured against the arithmetic by hand, per factor."""
    result = attribution()
    contributions = dict(result.contributions)

    assert contributions["market"] == Decimal("0.80") * Decimal("0.030")
    assert contributions["size"] == Decimal("0.30") * Decimal("0.010")
    assert contributions["value"] == Decimal("-0.20") * Decimal("0.005")


def test_the_residual_is_what_the_factors_leave_over() -> None:
    """Derived, and checked against the subtraction written out."""
    explained = (
        Decimal("0.80") * Decimal("0.030")
        + Decimal("0.30") * Decimal("0.010")
        + Decimal("-0.20") * Decimal("0.005")
    )

    result = attribution("0.040")

    assert result.specific == Decimal("0.040") - explained


def test_a_book_that_is_pure_beta_has_no_residual() -> None:
    """`skill.md` §8: beta you were paid to hold is a return, not skill."""
    explained = (
        Decimal("0.80") * Decimal("0.030")
        + Decimal("0.30") * Decimal("0.010")
        + Decimal("-0.20") * Decimal("0.005")
    )

    result = factor_attribution(
        realised=explained,
        exposures=EXPOSURES,
        period_start=PERIOD_START,
        period_end=PERIOD_END,
        factors_note=NOTE,
    )

    assert result.specific == Decimal(0)


def test_the_residual_cannot_be_supplied() -> None:
    """Structural: there is no argument through which a caller states it.

    The residual is the number people want to be alpha, so it is derived from
    the factors that leave it over and cannot be asserted independently of them.
    """
    parameters = set(inspect.signature(factor_attribution).parameters)

    assert "specific" not in parameters
    assert parameters == {
        "realised",
        "exposures",
        "period_start",
        "period_end",
        "factors_note",
    }


def test_nothing_here_is_called_alpha() -> None:
    """`skill.md` §19.5: alpha decay is a sample-size question, not this one.

    Checked against the type's own members rather than against the module's
    source text -- a test whose assertion string contains the token it asserts
    absent cannot pass, and this repository has shipped that defect before.
    """
    names = set(FactorAttribution.__dataclass_fields__) | {
        name
        for name, _ in inspect.getmembers(FactorAttribution, inspect.isfunction)
        if not name.startswith("_")
    }
    properties = {
        name
        for name, value in vars(FactorAttribution).items()
        if isinstance(value, property)
    }

    assert not {name for name in names | properties if "alpha" in name.lower()}
    assert "specific" in FactorAttribution.__dataclass_fields__


def test_an_exposure_estimated_after_the_period_began_is_refused() -> None:
    """The load-bearing guard: look-ahead wearing an attribution's clothes.

    An exposure fitted over the window it explains is in-sample, and the
    residual then absorbs the fit and reads as skill. A drawdown diagnosed as
    *factor* rather than *alpha decay* on that basis is a reason to keep a book
    running, which makes this diagnostic a decision.
    """
    late = (
        exposure("market", "0.80", "0.030"),
        exposure("size", "0.30", "0.010", estimated_asof=PERIOD_END),
    )

    with pytest.raises(InvariantViolationError, match="estimated after the period"):
        factor_attribution(
            realised=Decimal("0.040"),
            exposures=late,
            period_start=PERIOD_START,
            period_end=PERIOD_END,
            factors_note=NOTE,
        )


def test_an_exposure_estimated_exactly_at_the_period_start_is_accepted() -> None:
    """The boundary is inclusive: knowable *at* the start is knowable."""
    at_the_boundary = (
        exposure("market", "0.80", "0.030", estimated_asof=PERIOD_START),
        exposure("size", "0.30", "0.010", estimated_asof=PERIOD_START),
    )

    result = factor_attribution(
        realised=Decimal("0.040"),
        exposures=at_the_boundary,
        period_start=PERIOD_START,
        period_end=PERIOD_END,
        factors_note=NOTE,
    )

    assert result.explained + result.specific == result.realised


def test_the_refusal_names_every_late_factor_not_just_the_first() -> None:
    """An operator fixing one and rerunning would otherwise find another."""
    late = (
        exposure("market", "0.80", "0.030", estimated_asof=PERIOD_END),
        exposure("size", "0.30", "0.010", estimated_asof=PERIOD_END),
        exposure("value", "-0.20", "0.005"),
    )

    with pytest.raises(InvariantViolationError) as caught:
        factor_attribution(
            realised=Decimal("0.040"),
            exposures=late,
            period_start=PERIOD_START,
            period_end=PERIOD_END,
            factors_note=NOTE,
        )

    assert "'market'" in str(caught.value)
    assert "'size'" in str(caught.value)
    assert "'value'" not in str(caught.value)


def test_a_repeated_factor_is_refused() -> None:
    """One factor entered twice is counted twice and the residual absorbs it."""
    with pytest.raises(InvariantViolationError, match="repeats a factor"):
        factor_attribution(
            realised=Decimal("0.040"),
            exposures=(
                exposure("market", "0.40", "0.030"),
                exposure("market", "0.40", "0.030"),
            ),
            period_start=PERIOD_START,
            period_end=PERIOD_END,
            factors_note=NOTE,
        )


def test_an_empty_factor_set_is_refused() -> None:
    """Reporting 'all of it is specific' about a decomposition never made."""
    with pytest.raises(InvariantViolationError, match="at least 1 factor"):
        factor_attribution(
            realised=Decimal("0.040"),
            exposures=(),
            period_start=PERIOD_START,
            period_end=PERIOD_END,
            factors_note=NOTE,
        )


def test_a_blank_factors_note_is_refused() -> None:
    """The residual is the set's complement and means nothing without it."""
    with pytest.raises(InvariantViolationError, match="what the factor set"):
        factor_attribution(
            realised=Decimal("0.040"),
            exposures=EXPOSURES,
            period_start=PERIOD_START,
            period_end=PERIOD_END,
            factors_note="   ",
        )


def test_a_blank_estimation_note_is_refused() -> None:
    """Without it nobody can tell whether the exposure was fitted in-sample."""
    with pytest.raises(InvariantViolationError, match="no recorded estimation"):
        FactorExposure(
            factor="market",
            exposure=Decimal("0.80"),
            factor_return=Decimal("0.030"),
            estimated_asof=ESTIMATED_AT,
            estimation_note="",
        )


def test_an_unnamed_factor_is_refused() -> None:
    """A column with no name attributes nothing."""
    with pytest.raises(InvariantViolationError, match="needs a factor name"):
        FactorExposure(
            factor=" ",
            exposure=Decimal("0.80"),
            factor_return=Decimal("0.030"),
            estimated_asof=ESTIMATED_AT,
            estimation_note="planted.",
        )


def test_a_period_that_does_not_elapse_is_refused() -> None:
    """A return realised over no time is not one."""
    with pytest.raises(InvariantViolationError, match="at or before its start"):
        factor_attribution(
            realised=Decimal("0.040"),
            exposures=EXPOSURES,
            period_start=PERIOD_END,
            period_end=PERIOD_END,
            factors_note=NOTE,
        )


def test_a_naive_timestamp_is_refused() -> None:
    """Every instant in this system is UTC."""
    with pytest.raises(InvariantViolationError):
        factor_attribution(
            realised=Decimal("0.040"),
            exposures=EXPOSURES,
            period_start=PERIOD_START.replace(tzinfo=None),
            period_end=PERIOD_END,
            factors_note=NOTE,
        )


def test_a_decomposition_that_does_not_add_up_cannot_be_constructed() -> None:
    """The guard sits on the type, so no other producer can bypass it."""
    with pytest.raises(InvariantViolationError, match="does not reconstruct"):
        FactorAttribution(
            contributions=(("market", Decimal("0.020")),),
            specific=Decimal("0.005"),
            realised=Decimal("0.900"),
            period_start=PERIOD_START,
            period_end=PERIOD_END,
            factors_note=NOTE,
        )


def test_the_panel_carries_a_row_per_factor_plus_the_two_totals() -> None:
    """`skill.md` §13, with the residual's blind spot naming what it is not."""
    metrics = attribution().panel()
    names = [metric.name for metric in metrics]

    assert names == [
        "factor-contribution:market",
        "factor-contribution:size",
        "factor-contribution:value",
        "factor-explained",
        "specific-return",
    ]
    for metric in metrics:
        assert metric.blind_spot.strip()
    residual = next(m for m in metrics if m.name == "specific-return")
    assert "NOT alpha" in residual.blind_spot


def test_every_factor_row_names_the_set_it_belongs_to() -> None:
    """A contribution's size is partly a property of what else is in the set."""
    metrics = attribution().panel()
    market = next(m for m in metrics if m.name == "factor-contribution:market")

    assert NOTE in market.blind_spot


def test_the_panel_reports_the_computed_values() -> None:
    """The rendering path carries the numbers; it does not re-derive them."""
    result = attribution()
    values = {metric.name: metric.value for metric in result.panel()}

    assert values["specific-return"] == result.specific
    assert values["factor-explained"] == result.explained
    assert values["factor-contribution:market"] == dict(result.contributions)["market"]
