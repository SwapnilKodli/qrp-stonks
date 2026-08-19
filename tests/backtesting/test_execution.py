"""The backtest broker: conformance, and a veto that actually stops a fill.

M2.3's ``ExecutionPortConformance`` is **reused unmodified** — subclassed and
handed an implementation, exactly as its docstring prescribes. A second
conformance suite would be two definitions of one contract, which is the failure
the shared abstraction exists to prevent.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

import pytest

from qrp.backtesting.execution import (
    MarketSnapshot,
    SimulatedAck,
    SimulatedBroker,
    as_execution_port,
    total_filled,
)
from qrp.backtesting.fills import BookDepth, FillPolicy, Latency, QueuePosition
from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency, Money
from qrp.core.order import (
    ClientOrderId,
    Order,
    OrderSide,
    OrderState,
    OrderType,
    TimeInForce,
)
from qrp.core.ports.trading import ExecutionPort, OrderAck, RiskDecision, RiskVerdict
from qrp.core.sizing import (
    KellyFraction,
    PositionCap,
    RelativeAllocation,
    VolatilityForecast,
)
from qrp.risk.engine import RiskEngine
from qrp.risk.limits import (
    BookState,
    ControlStage,
    CorrelationLimit,
    CVaRBudget,
    DrawdownLimit,
    GrossExposureLimit,
    LimitBook,
    NetExposureLimit,
    PositionLimit,
    SectorLimit,
    VolatilityLimit,
)
from qrp.risk.measures import (
    ConditionalValueAtRisk,
    ConfidenceLevel,
    LossSample,
    ValueAtRisk,
)
from qrp.risk.port import RiskEngineGate
from qrp.risk.sizing import SizingPolicy, size
from tests.execution_contract.conformance import ExecutionPortConformance

USD: Final = Currency("USD")
KNOWN_AT: Final = datetime(2026, 1, 1, tzinfo=UTC)
LEVEL: Final = ConfidenceLevel(Decimal("0.975"))

POLICY: Final = FillPolicy(
    latency=Latency(nanoseconds=250_000),
    marketable_fill_probability=Decimal(1),
    participation_cap=Decimal("0.5"),
)


def _limit_book(position: str = "0.15") -> LimitBook:
    """Return a control table with a settable position limit.

    Args:
        position: The single-position ceiling.

    Returns:
        The control table.
    """
    return LimitBook(
        position=PositionLimit(Decimal(position)),
        gross_exposure=GrossExposureLimit(Decimal("2.0")),
        net_exposure=NetExposureLimit(Decimal("1.0")),
        sector=SectorLimit(Decimal("0.30")),
        correlation=CorrelationLimit(Decimal("0.80")),
        volatility=VolatilityLimit(Decimal("0.35")),
        drawdown=DrawdownLimit(Decimal("0.20")),
        cvar=CVaRBudget(Decimal("0.05"), ConditionalValueAtRisk(LEVEL)),
    )


def _book_state(exposure: str = "0.10") -> BookState:
    """Return an observed book with a settable single exposure.

    Args:
        exposure: The AAA position, as a share of equity.

    Returns:
        The observed book.
    """
    return BookState(
        exposures={"AAA": Decimal(exposure)},
        sectors={"AAA": "TECH"},
        equity=Decimal(1_000_000),
        peak_equity=Decimal(1_000_000),
        max_pairwise_correlation=Decimal("0.30"),
        volatility=VolatilityForecast(Decimal("0.18"), KNOWN_AT),
        losses=LossSample(
            losses=tuple(Decimal(index) / Decimal(10_000) for index in range(200)),
            available_ts=KNOWN_AT,
        ),
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )


def _gate(position: str = "0.15") -> RiskEngineGate:
    """Return the canonical risk gate over a control table.

    Args:
        position: The single-position ceiling.

    Returns:
        The gate.
    """
    allocation = RelativeAllocation(
        weights={"AAA": Decimal(1)}, asof=KNOWN_AT, available_ts=KNOWN_AT
    )
    proposal = size(
        allocation,
        {"AAA": Decimal("0.08")},
        VolatilityForecast(Decimal("0.18"), KNOWN_AT),
        SizingPolicy(
            kelly=KellyFraction.quarter(),
            cap=PositionCap(Decimal("0.10")),
            volatility_target=Decimal("0.15"),
            max_leverage=Decimal("2.0"),
        ),
    )
    return RiskEngineGate(
        engine=RiskEngine(
            limits=_limit_book(position), diagnostic_var=ValueAtRisk(LEVEL)
        ),
        proposal=proposal,
        stage=ControlStage.PRE_TRADE,
    )


def _market(available: int = 10_000) -> MarketSnapshot:
    """Return a market snapshot.

    Args:
        available: Depth at the touch.

    Returns:
        The snapshot.
    """
    return MarketSnapshot(
        depth=BookDepth(price=Money.of("100", USD), available=Decimal(available)),
        queue=QueuePosition(Decimal(0)),
        decision_ts=1_000,
    )


def broker(position: str = "0.15", *, exposure: str = "0.10") -> SimulatedBroker:
    """Return a broker whose veto is configurable through its limits.

    Args:
        position: The single-position ceiling.
        exposure: The observed AAA exposure.

    Returns:
        The broker.
    """
    return SimulatedBroker(
        risk=_gate(position),
        policy=POLICY,
        market=_market(),
        book=_book_state(exposure),
    )


def approved(identifier: str = "a" * 64, quantity: int = 100) -> Order:
    """Return a risk-approved order.

    Args:
        identifier: The idempotency key.
        quantity: Order size.

    Returns:
        The order.
    """
    return Order(
        client_order_id=ClientOrderId(identifier),
        instrument=Instrument(
            figi=InstrumentId("BBG000B9XRY4"),
            symbol="AAPL",
            asset_class=AssetClass.EQUITY,
            currency=USD,
            tick_size=Decimal("0.01"),
            lot_size=Decimal(1),
        ),
        side=OrderSide.BUY,
        quantity=Decimal(quantity),
        order_type=OrderType.MARKET,
        time_in_force=TimeInForce.DAY,
        state=OrderState.RISK_APPROVED,
    )


class TestSimulatedBrokerConformance(ExecutionPortConformance):
    """M2.3's suite, **reused unmodified** against the backtest broker.

    Subclassed and given an implementation, which is the pattern that suite's
    own docstring prescribes for P8, P10 and P11. Nothing is overridden but the
    fixture: a conformance suite a runtime edits to suit itself is not a
    conformance suite.
    """

    @pytest.fixture
    def execution_port(self) -> ExecutionPort:
        """Return the backtest broker under test.

        Returns:
            The broker, typed as the shared port.
        """
        return as_execution_port(broker())


def test_a_benign_order_is_approved_and_fills() -> None:
    """The happy path: Risk approves, and a fill follows."""
    simulator = broker()

    ack = simulator.submit(approved())

    assert isinstance(ack, SimulatedAck)
    assert not ack.is_duplicate
    assert len(simulator.fills) == 1
    assert simulator.fills[0].quantity == Decimal(100)
    assert simulator.vetoed == {}


def test_a_vetoed_order_produces_no_fill() -> None:
    """The load-bearing assertion of this milestone.

    The observed book holds a 0.50 position against a 0.15 limit, so the veto
    binds. `skill.md` §10: the veto overrides every other module — so this is a
    refusal the caller cannot proceed past, not a warning.
    """
    simulator = broker(position="0.15", exposure="0.50")

    with pytest.raises(InvariantViolationError, match="VETOED"):
        simulator.submit(approved())

    assert len(simulator.fills) == 0
    assert total_filled(simulator.fills) == Decimal(0)
    assert "Position limit" in " ".join(simulator.vetoed["a" * 64])


def test_the_veto_reason_names_the_control_that_bound() -> None:
    """ADR-0010: veto rate is answerable from state, not by a join."""
    simulator = broker(position="0.15", exposure="0.50")

    with pytest.raises(InvariantViolationError):
        simulator.submit(approved())

    reasons = simulator.vetoed["a" * 64]

    assert reasons
    assert any("Position limit" in reason for reason in reasons)
    assert any("observed 0.50" in reason for reason in reasons)


def test_submission_is_idempotent_on_the_client_order_id() -> None:
    """`architecture.md` §10.2: a re-submit is a no-op, not a duplicate booking."""
    simulator = broker()

    first = simulator.submit(approved())
    second = simulator.submit(approved())

    assert not first.is_duplicate
    assert second.is_duplicate
    assert len(simulator.fills) == 1


def test_an_unapproved_order_is_refused_before_risk_is_consulted() -> None:
    """The port's contract: ``RISK_APPROVED`` or nothing."""
    simulator = broker()
    unapproved = Order(
        client_order_id=ClientOrderId("b" * 64),
        instrument=approved().instrument,
        side=OrderSide.BUY,
        quantity=Decimal(100),
        order_type=OrderType.MARKET,
        time_in_force=TimeInForce.DAY,
        state=OrderState.CREATED,
    )

    with pytest.raises(InvariantViolationError, match="is CREATED, not RISK_APPROVED"):
        simulator.submit(unapproved)

    assert len(simulator.fills) == 0


def test_the_broker_cannot_be_constructed_without_a_risk_port() -> None:
    """There is no constructor that omits the veto.

    Asserted by inspecting the fields rather than by omitting one at a call
    site, which would be a static error needing a suppression.
    """
    import dataclasses

    required = {
        field.name
        for field in dataclasses.fields(SimulatedBroker)
        if field.init and field.default is dataclasses.MISSING
    }

    assert "risk" in required
    assert required == {"risk", "policy", "market", "book"}


def test_cancelling_an_unknown_order_is_a_no_op() -> None:
    """A venue acknowledges an unknown cancel rather than erroring."""
    simulator = broker()

    ack = simulator.cancel("never-submitted")

    assert isinstance(ack, OrderAck)
    assert ack.is_duplicate


def test_cancelling_a_known_order_acknowledges_it() -> None:
    """The negative control for the flag above."""
    simulator = broker()
    simulator.submit(approved())

    assert not simulator.cancel("a" * 64).is_duplicate


def test_the_broker_exposes_no_method_beyond_the_port() -> None:
    """A ``fill_immediately`` here is skew with a friendly name."""
    callables = {
        name
        for name in dir(SimulatedBroker)
        if not name.startswith("_") and callable(getattr(SimulatedBroker, name, None))
    }

    assert callables == {"submit", "cancel"}


def test_zero_available_depth_produces_an_approved_but_empty_fill() -> None:
    """Chaos: the veto approves and the book has nothing to give."""
    simulator = SimulatedBroker(
        risk=_gate(), policy=POLICY, market=_market(available=0), book=_book_state()
    )

    simulator.submit(approved())

    assert len(simulator.fills) == 1
    assert simulator.fills[0].quantity == Decimal(0)
    assert simulator.fills[0].residual == Decimal(100)


def test_a_veto_arriving_mid_sequence_stops_only_what_follows_it() -> None:
    """Chaos: the first order fills, then the limit tightens and the next is refused."""
    permissive = broker()
    permissive.submit(approved("a" * 64))

    strict = SimulatedBroker(
        risk=_gate(position="0.05"),
        policy=POLICY,
        market=_market(),
        book=_book_state(),
    )
    with pytest.raises(InvariantViolationError, match="VETOED"):
        strict.submit(approved("c" * 64))

    assert len(permissive.fills) == 1
    assert len(strict.fills) == 0


def test_the_gate_refuses_an_empty_order_batch() -> None:
    """Returning APPROVED for zero orders is the vacuous pass."""
    with pytest.raises(InvariantViolationError, match="empty order batch"):
        _gate().evaluate((), _book_state())


def test_the_gate_refuses_a_portfolio_state_that_is_not_a_book() -> None:
    """``PortfolioState`` is the empty placeholder Protocol and constrains nothing."""

    class NotABook:
        """Anything at all satisfies the placeholder Protocol structurally."""

    with pytest.raises(InvariantViolationError, match="needs the observed book"):
        _gate().evaluate((approved(),), NotABook())


def test_the_gate_refuses_an_order_the_fsm_has_not_validated() -> None:
    """§10.1 puts ``RISK_APPROVED`` between ``VALIDATED`` and ``SUBMITTED``."""
    created = Order(
        client_order_id=ClientOrderId("d" * 64),
        instrument=approved().instrument,
        side=OrderSide.BUY,
        quantity=Decimal(100),
        order_type=OrderType.MARKET,
        time_in_force=TimeInForce.DAY,
        state=OrderState.CREATED,
    )

    with pytest.raises(InvariantViolationError, match="not VALIDATED"):
        _gate().evaluate((created,), _book_state())


def test_the_gate_returns_a_core_risk_decision() -> None:
    """The port's declared return type, not a risk-package type."""
    decision = _gate().evaluate(
        (
            Order(
                client_order_id=ClientOrderId("e" * 64),
                instrument=approved().instrument,
                side=OrderSide.BUY,
                quantity=Decimal(100),
                order_type=OrderType.MARKET,
                time_in_force=TimeInForce.DAY,
                state=OrderState.VALIDATED,
            ),
        ),
        _book_state(),
    )

    assert isinstance(decision, RiskDecision)
    assert decision.verdict is RiskVerdict.APPROVED
    assert decision.is_approved


def test_total_filled_sums_the_run() -> None:
    """A run's filled quantity is readable without re-deriving it."""
    simulator = broker()
    simulator.submit(approved("a" * 64))
    simulator.submit(approved("f" * 64))

    assert total_filled(simulator.fills) == Decimal(200)
