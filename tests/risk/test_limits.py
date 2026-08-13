"""The control table: applicability declared on the type, and no widening path."""

from __future__ import annotations

import dataclasses
import inspect
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final, cast

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.core.sizing import VolatilityForecast
from qrp.risk.limits import (
    BookState,
    ControlStage,
    CorrelationLimit,
    CVaRBudget,
    DrawdownLimit,
    GrossExposureLimit,
    Limit,
    LimitBook,
    NetExposureLimit,
    PositionLimit,
    SectorLimit,
    VolatilityLimit,
)
from qrp.risk.measures import (
    CoherentRiskMeasure,
    ConditionalValueAtRisk,
    ConfidenceLevel,
    LossSample,
    ValueAtRisk,
)

KNOWN_AT: Final = datetime(2026, 1, 1, tzinfo=UTC)
LEVEL: Final = ConfidenceLevel(Decimal("0.975"))

#: Every scalar limit type, i.e. all but the CVaR budget, which carries a measure.
SCALAR_LIMITS: Final = (
    PositionLimit,
    GrossExposureLimit,
    NetExposureLimit,
    SectorLimit,
    CorrelationLimit,
    VolatilityLimit,
    DrawdownLimit,
)

#: The §9.2 table, transcribed. Compared against the types so the table and the
#: code cannot drift apart silently.
ARCHITECTURE_9_2: Final = {
    "Position limit": {"PRE_TRADE", "IN_TRADE", "POST_TRADE"},
    "Gross exposure limit": {"PRE_TRADE", "IN_TRADE", "POST_TRADE"},
    "Net exposure limit": {"PRE_TRADE", "IN_TRADE", "POST_TRADE"},
    "Sector limit": {"PRE_TRADE", "POST_TRADE"},
    "Correlation limit": {"PRE_TRADE", "POST_TRADE"},
    "Volatility limit": {"PRE_TRADE", "IN_TRADE", "POST_TRADE"},
    "Drawdown control": {"IN_TRADE", "POST_TRADE"},
    "CVaR/ES budget": {"PRE_TRADE", "IN_TRADE", "POST_TRADE"},
}


def test_every_control_declares_the_stages_architecture_9_2_gives_it(
    limit_book: LimitBook,
) -> None:
    """The §9.2 columns are read off the types, not off the call sites.

    Args:
        limit_book: The configured control table.
    """
    declared = {
        limit.control: {stage.value for stage in limit.stages} for limit in limit_book
    }
    assert declared == ARCHITECTURE_9_2


@pytest.mark.parametrize("limit_type", SCALAR_LIMITS)
def test_no_limit_exposes_any_widening_affordance(limit_type: type[Limit]) -> None:
    """There is no relax method to guard, because none exists.

    Inspecting the surface rather than the module's own source text: an assertion
    string containing the token it asserts absent cannot fail (`CLAUDE.md`
    gotchas).

    Args:
        limit_type: The limit class under inspection.
    """
    surface = {name for name in dir(limit_type) if not name.startswith("_")}
    forbidden = {"relax", "widen", "loosen", "raise_limit", "set_maximum", "override"}

    assert not surface & forbidden
    assert "tighten" in surface


@pytest.mark.parametrize("limit_type", SCALAR_LIMITS)
def test_tighten_refuses_to_widen(limit_type: type[Limit]) -> None:
    """A looser argument is refused, verbatim.

    Args:
        limit_type: The limit class under test.
    """
    limit = limit_type(Decimal("0.10"))

    with pytest.raises(InvariantViolationError, match="tighten only tightens"):
        limit.tighten(Decimal("0.20"))


@pytest.mark.parametrize("limit_type", SCALAR_LIMITS)
def test_tighten_refuses_an_unchanged_bound(limit_type: type[Limit]) -> None:
    """Equality is refused too: a no-op tighten reads as a successful one.

    Args:
        limit_type: The limit class under test.
    """
    limit = limit_type(Decimal("0.10"))

    with pytest.raises(InvariantViolationError, match="tighten only tightens"):
        limit.tighten(Decimal("0.10"))


@pytest.mark.parametrize("limit_type", SCALAR_LIMITS)
def test_a_limit_is_frozen(limit_type: type[Limit]) -> None:
    """Assignment to a limit's bound raises.

    Args:
        limit_type: The limit class under test.
    """
    limit = limit_type(Decimal("0.10"))

    # `setattr` rather than `limit.maximum = ...`: the inline spelling is a
    # static error mypy reports on a frozen dataclass, and silencing it would
    # need a `type: ignore` that CONTRIBUTING.md 13 forbids. The runtime refusal
    # is what this test is about.
    bound_field = "maximum"
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(limit, bound_field, Decimal("0.99"))


@settings(max_examples=200, deadline=None)
@given(
    start=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("10"), places=4),
    target=st.decimals(min_value=Decimal("0"), max_value=Decimal("20"), places=4),
)
def test_tighten_never_widens_for_any_pair(start: Decimal, target: Decimal) -> None:
    """Over the whole input space, ``tighten`` either strictly lowers or raises.

    Args:
        start: The starting bound.
        target: The proposed new bound.
    """
    limit = PositionLimit(start)
    if target >= start:
        with pytest.raises(InvariantViolationError):
            limit.tighten(target)
    else:
        assert limit.tighten(target).maximum < limit.maximum


def test_replace_cannot_widen_a_live_limit() -> None:
    """``dataclasses.replace`` is measured, not assumed.

    `governance.md` §8.7 — verify, do not assume. The tighten-only guarantee is
    about a *live* limit, and the honest question is whether the stdlib offers a
    back door around it. It does not: ``replace`` re-runs ``__init__``, which is
    construction, and construction from configuration is the sanctioned path
    `skill.md` §14 governs. What it emphatically is **not** is an in-place
    widening — the original object is unchanged, which is what the intraday
    prohibition is about.
    """
    limit = PositionLimit(Decimal("0.10"))
    widened = dataclasses.replace(limit, maximum=Decimal("0.50"))

    assert limit.maximum == Decimal("0.10")
    assert widened is not limit
    assert widened.maximum == Decimal("0.50")


def test_a_negative_bound_is_refused() -> None:
    """An unsatisfiable ceiling is a kill switch, and that is P7.1b."""
    with pytest.raises(InvariantViolationError, match="negative maximum"):
        PositionLimit(Decimal("-0.01"))


def test_a_control_refuses_a_stage_it_does_not_cover(benign_state: BookState) -> None:
    """A vacuous pass is refused: no control reports green on an unexamined stage.

    Args:
        benign_state: A book inside every bound.
    """
    with pytest.raises(InvariantViolationError, match="does not apply at"):
        DrawdownLimit(Decimal("0.20")).check(benign_state, ControlStage.PRE_TRADE)

    with pytest.raises(InvariantViolationError, match="does not apply at"):
        SectorLimit(Decimal("0.30")).check(benign_state, ControlStage.IN_TRADE)


def test_a_breach_records_the_bound_and_the_observation(
    benign_state: BookState,
) -> None:
    """ADR-0010's pattern: the breach is answerable from state.

    Args:
        benign_state: A book with a 0.10 largest position.
    """
    breach = PositionLimit(Decimal("0.05")).check(benign_state, ControlStage.PRE_TRADE)

    assert breach is not None
    assert breach.control == "Position limit"
    assert breach.limit == Decimal("0.05")
    assert breach.observed == Decimal("0.10")
    assert breach.stage is ControlStage.PRE_TRADE


def test_a_control_inside_its_bound_reports_no_breach(benign_state: BookState) -> None:
    """The negative control.

    Args:
        benign_state: A book with a 0.10 largest position.
    """
    assert (
        PositionLimit(Decimal("0.15")).check(benign_state, ControlStage.PRE_TRADE)
        is None
    )


def test_the_bound_is_inclusive(benign_state: BookState) -> None:
    """Observing exactly the limit is not a breach.

    Args:
        benign_state: A book with a 0.10 largest position.
    """
    assert (
        PositionLimit(Decimal("0.10")).check(benign_state, ControlStage.PRE_TRADE)
        is None
    )


def test_a_cvar_budget_refuses_an_incoherent_measure() -> None:
    """VaR cannot bind a budget, and the refusal says why.

    The `cast` is the subject of the test rather than a workaround: the typed
    path is already closed, so the only way to reach this constructor with a VaR
    is to lie to the type checker. The runtime refuses anyway.
    """
    untyped = cast("CoherentRiskMeasure", ValueAtRisk(LEVEL))

    with pytest.raises(InvariantViolationError, match="COHERENT risk measure"):
        CVaRBudget(Decimal("0.05"), untyped)


def test_a_cvar_budget_keeps_its_measure_when_tightened() -> None:
    """Tightening a budget must not silently drop the measure it binds on."""
    measure = ConditionalValueAtRisk(LEVEL)
    budget = CVaRBudget(Decimal("0.05"), measure)

    assert budget.tighten(Decimal("0.02")).measure is measure


def test_a_cvar_budget_refuses_to_widen() -> None:
    """The budget is tighten-only like every other limit."""
    budget = CVaRBudget(Decimal("0.05"), ConditionalValueAtRisk(LEVEL))

    with pytest.raises(InvariantViolationError, match="tighten only tightens"):
        budget.tighten(Decimal("0.50"))


def test_the_book_selects_by_the_limits_own_stages(limit_book: LimitBook) -> None:
    """Stage selection reads the types; §9.2 is not restated in the engine.

    Args:
        limit_book: The configured control table.
    """
    in_trade = {limit.control for limit in limit_book.for_stage(ControlStage.IN_TRADE)}

    assert "Sector limit" not in in_trade
    assert "Correlation limit" not in in_trade
    assert "Drawdown control" in in_trade
    assert len(limit_book.for_stage(ControlStage.PRE_TRADE)) == 7


def test_no_control_in_the_book_has_a_default() -> None:
    """Every limit is required, so a missing one fails at construction.

    Asserted by inspecting the fields rather than by omitting one at a call
    site: the omission spelling needs a `type: ignore` CONTRIBUTING.md 13
    forbids, and this is the stronger claim anyway — it holds for every field
    including ones added later, not just the one a test remembered to drop.
    """
    for field in dataclasses.fields(LimitBook):
        assert field.default is dataclasses.MISSING, field.name
        assert field.default_factory is dataclasses.MISSING, field.name

    parameters = inspect.signature(LimitBook).parameters
    assert set(parameters) == {
        "position",
        "gross_exposure",
        "net_exposure",
        "sector",
        "correlation",
        "volatility",
        "drawdown",
        "cvar",
    }
    for parameter in parameters.values():
        assert parameter.default is inspect.Parameter.empty, parameter.name


def test_book_state_refuses_an_unclassified_holding(quiet_losses: LossSample) -> None:
    """An instrument with no sector would escape the sector cap entirely.

    Args:
        quiet_losses: The scenario losses.
    """
    with pytest.raises(InvariantViolationError, match="no sector"):
        BookState(
            exposures={"AAA": Decimal("0.10")},
            sectors={},
            equity=Decimal(1000),
            peak_equity=Decimal(1000),
            max_pairwise_correlation=Decimal("0.30"),
            volatility=VolatilityForecast(Decimal("0.18"), KNOWN_AT),
            losses=quiet_losses,
            asof=KNOWN_AT,
            available_ts=KNOWN_AT,
        )


def test_book_state_refuses_a_high_water_mark_below_current_equity(
    quiet_losses: LossSample,
) -> None:
    """A trailing peak makes every drawdown read as zero.

    Args:
        quiet_losses: The scenario losses.
    """
    with pytest.raises(InvariantViolationError, match="below current equity"):
        BookState(
            exposures={"AAA": Decimal("0.10")},
            sectors={"AAA": "TECH"},
            equity=Decimal(1000),
            peak_equity=Decimal(900),
            max_pairwise_correlation=Decimal("0.30"),
            volatility=VolatilityForecast(Decimal("0.18"), KNOWN_AT),
            losses=quiet_losses,
            asof=KNOWN_AT,
            available_ts=KNOWN_AT,
        )


def test_book_state_refuses_non_positive_equity(quiet_losses: LossSample) -> None:
    """A book at zero equity is a ruin event, not a state to size against.

    Args:
        quiet_losses: The scenario losses.
    """
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        BookState(
            exposures={"AAA": Decimal("0.10")},
            sectors={"AAA": "TECH"},
            equity=Decimal(0),
            peak_equity=Decimal(1000),
            max_pairwise_correlation=Decimal("0.30"),
            volatility=VolatilityForecast(Decimal("0.18"), KNOWN_AT),
            losses=quiet_losses,
            asof=KNOWN_AT,
            available_ts=KNOWN_AT,
        )


def test_the_observed_quantities_are_computed_as_stated(
    benign_state: BookState,
) -> None:
    """Gross, net, largest position, sector and drawdown, each independently.

    Args:
        benign_state: A book long 0.10 and short 0.05 in different sectors.
    """
    assert benign_state.gross_exposure == Decimal("0.15")
    assert benign_state.net_exposure == Decimal("0.05")
    assert benign_state.largest_position == Decimal("0.10")
    assert benign_state.largest_sector == Decimal("0.10")
    assert benign_state.drawdown == Decimal(0)


def test_sector_exposure_aggregates_within_a_sector(quiet_losses: LossSample) -> None:
    """Two holdings in one sector concentrate; the cap must see the total.

    Args:
        quiet_losses: The scenario losses.
    """
    state = BookState(
        exposures={"AAA": Decimal("0.10"), "BBB": Decimal("-0.09")},
        sectors={"AAA": "TECH", "BBB": "TECH"},
        equity=Decimal(1000),
        peak_equity=Decimal(1000),
        max_pairwise_correlation=Decimal("0.30"),
        volatility=VolatilityForecast(Decimal("0.18"), KNOWN_AT),
        losses=quiet_losses,
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )

    assert state.largest_sector == Decimal("0.19")


def test_drawdown_is_measured_from_the_high_water_mark(
    quiet_losses: LossSample,
) -> None:
    """The number that gets funds redeemed, computed as stated.

    Args:
        quiet_losses: The scenario losses.
    """
    state = BookState(
        exposures={"AAA": Decimal("0.10")},
        sectors={"AAA": "TECH"},
        equity=Decimal(800),
        peak_equity=Decimal(1000),
        max_pairwise_correlation=Decimal("0.30"),
        volatility=VolatilityForecast(Decimal("0.18"), KNOWN_AT),
        losses=quiet_losses,
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )

    assert state.drawdown == Decimal("0.2")


def test_a_flat_book_observes_zero_everywhere(quiet_losses: LossSample) -> None:
    """No positions must not raise; it is a state, and a legal one.

    Args:
        quiet_losses: The scenario losses.
    """
    state = BookState(
        exposures={},
        sectors={},
        equity=Decimal(1000),
        peak_equity=Decimal(1000),
        max_pairwise_correlation=Decimal(0),
        volatility=VolatilityForecast(Decimal("0.18"), KNOWN_AT),
        losses=quiet_losses,
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )

    assert state.largest_position == Decimal(0)
    assert state.largest_sector == Decimal(0)
    assert state.gross_exposure == Decimal(0)


def test_the_cvar_budget_observes_the_coherent_measure(benign_state: BookState) -> None:
    """The budget's observation is its measure's reading, not a second estimate.

    Args:
        benign_state: The observed book.
    """
    measure = ConditionalValueAtRisk(LEVEL)
    budget = CVaRBudget(Decimal("0.05"), measure)

    assert budget.observe(benign_state) == measure.evaluate(benign_state.losses)


class _NoControlsBook(LimitBook):
    """A book whose selection comes back empty, for the guard's firing proof.

    The real §9.2 table covers all three columns, so an empty selection is
    unreachable through configuration — which is the point. Overriding the
    iteration is the only way to observe the guard, and a guard nobody has seen
    fire is a guard nobody knows works (`governance.md` §8.1).
    """

    def __iter__(self) -> Iterator[Limit]:
        """Yield no limits at all.

        Returns:
            An empty iterator.
        """
        return iter(())


def test_a_stage_with_no_applicable_control_is_refused(limit_book: LimitBook) -> None:
    """A stage that evaluates nothing would approve everything, so it is refused.

    Args:
        limit_book: The real control table, as the negative control.
    """
    assert limit_book.for_stage(ControlStage.IN_TRADE)

    empty = _NoControlsBook(
        position=limit_book.position,
        gross_exposure=limit_book.gross_exposure,
        net_exposure=limit_book.net_exposure,
        sector=limit_book.sector,
        correlation=limit_book.correlation,
        volatility=limit_book.volatility,
        drawdown=limit_book.drawdown,
        cvar=limit_book.cvar,
    )

    with pytest.raises(InvariantViolationError, match="no control applies at"):
        empty.for_stage(ControlStage.PRE_TRADE)
