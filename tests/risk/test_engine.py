"""The verdict: total, never ``None``, and a veto that names what bound it.

Includes the correlation shock `skill.md` §4 warns about — the scenario where the
diversification you counted on disappears exactly when you need it. The
requirement there is that the engine still produces a **verdict**, not an
exception: a risk system that crashes in a crisis has failed in the one regime it
exists for.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final, cast

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency
from qrp.core.order import (
    ClientOrderId,
    Order,
    OrderSide,
    OrderState,
    OrderType,
    TimeInForce,
)
from qrp.core.sizing import VolatilityForecast
from qrp.risk.engine import Approval, RiskEngine, RiskRuling, Veto, veto_rate
from qrp.risk.limits import (
    BookState,
    ControlStage,
    CVaRBudget,
    LimitBook,
    LimitBreach,
    PositionLimit,
)
from qrp.risk.measures import (
    ConditionalValueAtRisk,
    ConfidenceLevel,
    LossSample,
    ValueAtRisk,
)
from qrp.risk.port import RiskEngineGate
from qrp.risk.sizing import SizedAllocation

KNOWN_AT: Final = datetime(2026, 1, 1, tzinfo=UTC)
LEVEL: Final = ConfidenceLevel(Decimal("0.975"))


def _with_exposures(state: BookState, exposures: dict[str, Decimal]) -> BookState:
    """Return the state with different exposures and matching sectors.

    Args:
        state: The state to vary.
        exposures: The new exposures.

    Returns:
        The varied state.
    """
    return dataclasses.replace(
        state,
        exposures=exposures,
        sectors=dict.fromkeys(exposures, "TECH"),
    )


def test_a_benign_book_is_approved_and_says_what_it_examined(
    engine: RiskEngine, benign_state: BookState, proposal: SizedAllocation
) -> None:
    """An approval names the controls it checked.

    Args:
        engine: The configured engine.
        benign_state: A book inside every bound.
        proposal: M6.1b's sized allocation.
    """
    ruling = engine.evaluate(proposal, benign_state, ControlStage.PRE_TRADE)

    assert isinstance(ruling, Approval)
    assert len(ruling.controls) == 7
    assert "CVaR/ES budget" in ruling.controls


def test_a_breached_book_is_vetoed_with_its_reason_and_bound_limit(
    engine: RiskEngine, benign_state: BookState, proposal: SizedAllocation
) -> None:
    """The veto carries which control, what bound, what was observed.

    Args:
        engine: The configured engine.
        benign_state: The base state.
        proposal: M6.1b's sized allocation.
    """
    concentrated = _with_exposures(benign_state, {"AAA": Decimal("0.50")})
    ruling = engine.evaluate(proposal, concentrated, ControlStage.PRE_TRADE)

    assert isinstance(ruling, Veto)
    assert "Position limit" in ruling.binding_controls
    assert ruling.breaches[0].limit == Decimal("0.15")
    assert ruling.breaches[0].observed == Decimal("0.50")


def test_every_breach_is_recorded_not_just_the_first(
    engine: RiskEngine, benign_state: BookState, proposal: SizedAllocation
) -> None:
    """A veto naming one bound limit while three bound understates the fix.

    Args:
        engine: The configured engine.
        benign_state: The base state.
        proposal: M6.1b's sized allocation.
    """
    stressed = dataclasses.replace(
        _with_exposures(benign_state, {"AAA": Decimal("0.90"), "BBB": Decimal("0.90")}),
        max_pairwise_correlation=Decimal("0.99"),
        volatility=VolatilityForecast(Decimal("0.90"), KNOWN_AT),
    )
    ruling = engine.evaluate(proposal, stressed, ControlStage.PRE_TRADE)

    assert isinstance(ruling, Veto)
    assert len(ruling.breaches) >= 4


def test_the_correlation_shock_produces_a_verdict_not_an_exception(
    engine: RiskEngine, benign_state: BookState, proposal: SizedAllocation
) -> None:
    """`skill.md` §4: correlations rise toward one exactly when you need them not to.

    Every position moves together, every scenario loses at once, and the loss
    sample becomes comonotone. The engine must still rule.

    Args:
        engine: The configured engine.
        benign_state: The base state.
        proposal: M6.1b's sized allocation.
    """
    comonotone = LossSample(
        losses=tuple(Decimal(index) / Decimal(100) for index in range(200)),
        available_ts=KNOWN_AT,
    )
    crisis = dataclasses.replace(
        _with_exposures(benign_state, {"AAA": Decimal("0.14"), "BBB": Decimal("0.14")}),
        max_pairwise_correlation=Decimal("1.0"),
        losses=comonotone,
        equity=Decimal("700000"),
        peak_equity=Decimal("1000000"),
        volatility=VolatilityForecast(Decimal("0.85"), KNOWN_AT),
    )

    ruling = engine.evaluate(proposal, crisis, ControlStage.POST_TRADE)

    assert isinstance(ruling, Veto)
    assert "Correlation limit" in ruling.binding_controls
    assert "Drawdown control" in ruling.binding_controls
    assert "CVaR/ES budget" in ruling.binding_controls


@settings(
    max_examples=200,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
@given(
    exposure=st.decimals(min_value=Decimal("0"), max_value=Decimal("3"), places=3),
    correlation=st.decimals(min_value=Decimal("0"), max_value=Decimal("1"), places=3),
    volatility=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("3"), places=3),
    stage=st.sampled_from(list(ControlStage)),
)
def test_the_verdict_is_total_over_its_input_space(
    engine: RiskEngine,
    benign_state: BookState,
    proposal: SizedAllocation,
    exposure: Decimal,
    correlation: Decimal,
    volatility: Decimal,
    stage: ControlStage,
) -> None:
    """Every reachable book yields an Approval or a Veto. Never ``None``, never a raise.

    Args:
        engine: The configured engine.
        benign_state: The base state.
        proposal: M6.1b's sized allocation.
        exposure: A generated position size.
        correlation: A generated correlation summary.
        volatility: A generated forecast.
        stage: The stage evaluated.
    """
    state = dataclasses.replace(
        _with_exposures(benign_state, {"AAA": exposure}),
        max_pairwise_correlation=correlation,
        volatility=VolatilityForecast(volatility, KNOWN_AT),
    )

    ruling = engine.evaluate(proposal, state, stage)

    assert isinstance(ruling, Approval | Veto)


def test_an_approval_that_examined_nothing_is_unconstructible() -> None:
    """The one shape that would let an unevaluated allocation read as approved."""
    with pytest.raises(InvariantViolationError, match="examined none"):
        Approval(
            stage=ControlStage.PRE_TRADE,
            controls=(),
            diagnostics=(),
            asof=KNOWN_AT,
            available_ts=KNOWN_AT,
        )


def test_a_veto_without_a_breach_is_unconstructible() -> None:
    """An unexplained veto cannot be reviewed, appealed, or audited."""
    with pytest.raises(InvariantViolationError, match="at least one breach"):
        Veto(
            stage=ControlStage.PRE_TRADE,
            breaches=(),
            diagnostics=(),
            asof=KNOWN_AT,
            available_ts=KNOWN_AT,
        )


def test_the_ruling_type_has_exactly_two_members() -> None:
    """No third state, no ``None``, no default.

    Read off the alias so a member added later fails here rather than silently
    widening the verdict.
    """
    from qrp.risk import engine as engine_module

    alias = engine_module.RiskRuling.__value__
    assert set(alias.__args__) == {Approval, Veto}


def test_the_engine_refuses_a_proposal_and_a_book_from_different_instants(
    engine: RiskEngine, benign_state: BookState, proposal: SizedAllocation
) -> None:
    """Ruling across two moments produces a decision about neither.

    Args:
        engine: The configured engine.
        benign_state: The base state.
        proposal: M6.1b's sized allocation.
    """
    later = dataclasses.replace(benign_state, asof=datetime(2026, 6, 1, tzinfo=UTC))

    with pytest.raises(InvariantViolationError, match="must rule on one instant"):
        engine.evaluate(proposal, later, ControlStage.PRE_TRADE)


def test_the_ruling_carries_the_maximum_availability_of_its_inputs(
    engine: RiskEngine, benign_state: BookState, proposal: SizedAllocation
) -> None:
    """The knowability chain continues: feature -> signal -> weight -> size -> risk.

    Args:
        engine: The configured engine.
        benign_state: The base state.
        proposal: M6.1b's sized allocation.
    """
    late = datetime(2026, 6, 1, tzinfo=UTC)
    state = dataclasses.replace(benign_state, available_ts=late)

    ruling = engine.evaluate(proposal, state, ControlStage.PRE_TRADE)

    assert ruling.available_ts == late


def test_var_is_published_as_an_inert_diagnostic_on_every_ruling(
    engine: RiskEngine, benign_state: BookState, proposal: SizedAllocation
) -> None:
    """`architecture.md` §9.2: VaR is reported, and never binding.

    Args:
        engine: The configured engine.
        benign_state: The base state.
        proposal: M6.1b's sized allocation.
    """
    ruling = engine.evaluate(proposal, benign_state, ControlStage.PRE_TRADE)

    assert len(ruling.diagnostics) == 1
    assert ruling.diagnostics[0].label.startswith("VaR@")
    assert "not coherent" in ruling.diagnostics[0].rationale


def test_the_engine_evaluates_only_the_stage_it_is_asked_for(
    engine: RiskEngine, benign_state: BookState, proposal: SizedAllocation
) -> None:
    """Sector and correlation are absent from the in-trade column of §9.2.

    Args:
        engine: The configured engine.
        benign_state: The base state.
        proposal: M6.1b's sized allocation.
    """
    ruling = engine.evaluate(proposal, benign_state, ControlStage.IN_TRADE)

    assert isinstance(ruling, Approval)
    assert "Sector limit" not in ruling.controls
    assert "Drawdown control" in ruling.controls


def test_veto_rate_is_answerable_from_the_rulings_alone() -> None:
    """ADR-0010's requirement: a query over state, not a join."""
    approval = Approval(
        stage=ControlStage.PRE_TRADE,
        controls=("Position limit",),
        diagnostics=(),
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )
    veto = Veto(
        stage=ControlStage.PRE_TRADE,
        breaches=(
            LimitBreach(
                control="Position limit",
                stage=ControlStage.PRE_TRADE,
                limit=Decimal("0.1"),
                observed=Decimal("0.5"),
                detail="breached",
            ),
        ),
        diagnostics=(),
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )

    assert veto_rate((approval, veto, veto, approval)) == Decimal("0.5")


def test_a_veto_rate_over_no_rulings_is_undefined_not_zero() -> None:
    """Reporting zero would read as 'the veto never fired'."""
    with pytest.raises(InvariantViolationError, match="undefined, not zero"):
        veto_rate(())


def test_an_engine_cannot_hold_a_partially_configured_book(
    limit_book: LimitBook,
) -> None:
    """Every control is a required field, so there is no half-configured engine.

    Args:
        limit_book: The configured control table.
    """
    parameters = dataclasses.fields(LimitBook)

    assert len(parameters) == 8
    assert all(field.default is dataclasses.MISSING for field in parameters)
    assert isinstance(limit_book.cvar, CVaRBudget)


def test_tightening_a_limit_changes_the_ruling(
    engine: RiskEngine, benign_state: BookState, proposal: SizedAllocation
) -> None:
    """The control actually binds: same book, tighter limit, opposite verdict.

    Args:
        engine: The configured engine.
        benign_state: A book with a 0.10 largest position.
        proposal: M6.1b's sized allocation.
    """
    assert isinstance(
        engine.evaluate(proposal, benign_state, ControlStage.PRE_TRADE), Approval
    )

    tighter = RiskEngine(
        limits=dataclasses.replace(
            engine.limits, position=PositionLimit(Decimal("0.05"))
        ),
        diagnostic_var=engine.diagnostic_var,
    )

    assert isinstance(
        tighter.evaluate(proposal, benign_state, ControlStage.PRE_TRADE), Veto
    )


def test_the_cvar_budget_binds_on_a_fat_tailed_book(
    engine: RiskEngine, benign_state: BookState, proposal: SizedAllocation
) -> None:
    """The budget is not decorative: a heavy tail vetoes.

    Args:
        engine: The configured engine.
        benign_state: The base state.
        proposal: M6.1b's sized allocation.
    """
    fat = LossSample(
        losses=tuple(Decimal(index) / Decimal(100) for index in range(200)),
        available_ts=KNOWN_AT,
    )
    state = dataclasses.replace(benign_state, losses=fat)

    ruling = engine.evaluate(proposal, state, ControlStage.PRE_TRADE)

    assert isinstance(ruling, Veto)
    assert "CVaR/ES budget" in ruling.binding_controls
    # The budget bound on the coherent measure's own reading, not on some other
    # number the engine computed.
    assert ruling.breaches[0].observed == ConditionalValueAtRisk(LEVEL).evaluate(fat)


def test_a_veto_states_one_reason_per_breach() -> None:
    """The reasons a caller reads are exactly the breaches recorded."""
    breaches = tuple(
        LimitBreach(
            control=name,
            stage=ControlStage.PRE_TRADE,
            limit=Decimal("0.1"),
            observed=Decimal("0.5"),
            detail=f"{name} breached",
        )
        for name in ("Position limit", "Gross exposure limit")
    )
    veto = Veto(
        stage=ControlStage.PRE_TRADE,
        breaches=breaches,
        diagnostics=(),
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )

    assert veto.reasons == ("Position limit breached", "Gross exposure limit breached")
    assert veto.binding_controls == ("Position limit", "Gross exposure limit")


def test_the_risk_gate_refuses_a_ruling_that_is_neither_approval_nor_veto(
    limit_book: LimitBook, proposal: SizedAllocation, benign_state: BookState
) -> None:
    """The totality guard on the port boundary, exercised.

    ``RiskRuling`` is a two-member sum type, so this branch is unreachable while
    that holds — which is the point of asserting it. A third member added later
    must fail loudly here rather than being read as an approval, and the branch
    is exercised by forcing exactly that shape.

    Args:
        limit_book: The configured control table.
        proposal: M6.1b's sized allocation.
        benign_state: A book inside every bound.
    """

    class ThirdVerdict:
        """A ruling the sum type does not admit."""

    class WideningEngine(RiskEngine):
        """An engine that returns one, standing in for a future third member."""

        def evaluate(
            self,
            proposal: SizedAllocation,
            state: BookState,
            stage: ControlStage,
        ) -> RiskRuling:
            """Return something outside the sum type.

            Args:
                proposal: Ignored.
                state: Ignored.
                stage: Ignored.

            Returns:
                Never returns a legal ruling.
            """
            return cast("RiskRuling", ThirdVerdict())

    gate = RiskEngineGate(
        engine=WideningEngine(
            limits=limit_book, diagnostic_var=ValueAtRisk(ConfidenceLevel(LEVEL.value))
        ),
        proposal=proposal,
        stage=ControlStage.PRE_TRADE,
    )
    order = Order(
        client_order_id=ClientOrderId("z" * 64),
        instrument=Instrument(
            figi=InstrumentId("BBG000B9XRY4"),
            symbol="AAPL",
            asset_class=AssetClass.EQUITY,
            currency=Currency("USD"),
            tick_size=Decimal("0.01"),
            lot_size=Decimal(1),
        ),
        side=OrderSide.BUY,
        quantity=Decimal(100),
        order_type=OrderType.MARKET,
        time_in_force=TimeInForce.DAY,
        state=OrderState.VALIDATED,
    )

    with pytest.raises(InvariantViolationError, match="neither"):
        gate.evaluate((order,), benign_state)
