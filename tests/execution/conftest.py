"""Shared fixtures for the order-runtime suite.

**The real execution port is P8.1c's**
:class:`~qrp.backtesting.execution.SimulatedBroker`, and this suite uses it for
every path where the port's own contract matters. No second implementation is
added to the library, and M2.3's conformance suite in ``tests/execution_contract``
is reused unmodified.

The fault-injecting doubles below exist only to make chaos observable —
disconnects, duplicate acks, late acks. They live in the test tree, are never
imported by ``qrp``, and each one states the fault it injects. A double that
could be mistaken for a venue is the thing ADR-0030's "no broker stub" reasoning
is about; these cannot be, because nothing in the library can reach them.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

import pytest

from qrp.backtesting.execution import MarketSnapshot, SimulatedBroker
from qrp.backtesting.fills import BookDepth, FillPolicy, Latency, QueuePosition
from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency, Money
from qrp.core.order import (
    ClientOrderId,
    Order,
    OrderIdentity,
    OrderSide,
    OrderType,
    TimeInForce,
    derive_client_order_id,
)
from qrp.core.ports._payloads import PortfolioState
from qrp.core.ports.trading import OrderAck, RiskDecision, RiskVerdict
from qrp.core.sizing import (
    KellyFraction,
    PositionCap,
    RelativeAllocation,
    VolatilityForecast,
)
from qrp.execution.manager import ManagedAck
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

USD: Final = Currency("USD")
KNOWN_AT: Final = datetime(2026, 1, 1, tzinfo=UTC)
LEVEL: Final = ConfidenceLevel(Decimal("0.975"))

POLICY: Final = FillPolicy(
    latency=Latency(nanoseconds=250_000),
    marketable_fill_probability=Decimal(1),
    participation_cap=Decimal("0.5"),
)

INSTRUMENT: Final = Instrument(
    figi=InstrumentId("BBG000B9XRY4"),
    symbol="AAA",
    asset_class=AssetClass.EQUITY,
    currency=USD,
    tick_size=Decimal("0.01"),
    lot_size=Decimal(1),
)


def limit_book(position: str = "0.15") -> LimitBook:
    """Return a control table with a settable position ceiling.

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


def book_state(exposure: str = "0.10") -> BookState:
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


def risk_gate(position: str = "0.15") -> RiskEngineGate:
    """Return the canonical risk gate over a control table.

    Args:
        position: The single-position ceiling. Tighten it below the observed
            exposure to make the veto fire.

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
            limits=limit_book(position), diagnostic_var=ValueAtRisk(LEVEL)
        ),
        proposal=proposal,
        stage=ControlStage.PRE_TRADE,
    )


def simulated_broker(position: str = "0.15") -> SimulatedBroker:
    """Return P8.1c's execution port -- **the only implementation there is**.

    Args:
        position: The risk gate's position ceiling.

    Returns:
        The broker.
    """
    return SimulatedBroker(
        risk=risk_gate(position),
        policy=POLICY,
        market=MarketSnapshot(
            depth=BookDepth(price=Money.of("100", USD), available=Decimal(10_000)),
            queue=QueuePosition(Decimal(0)),
            decision_ts=1_000,
        ),
        book=book_state(),
    )


def intent(
    strategy: str = "momentum-1",
    quantity: int = 100,
    sequence: int = 0,
    side: OrderSide = OrderSide.BUY,
) -> OrderIdentity:
    """Return an order intent — the thing the deterministic id derives from.

    Args:
        strategy: Which strategy proposed it.
        quantity: How much.
        sequence: The disambiguating counter.
        side: Buy or sell.

    Returns:
        The identity.
    """
    return OrderIdentity(
        strategy_id=strategy,
        instrument_figi=INSTRUMENT.figi,
        side=side,
        quantity=Decimal(quantity),
        order_type=OrderType.MARKET,
        limit_price=None,
        decision_ts=KNOWN_AT,
        sequence=sequence,
    )


def order_from(identity: OrderIdentity) -> Order:
    """Build a ``CREATED`` order from an intent, with the derived id.

    Args:
        identity: The intent.

    Returns:
        The order.
    """
    return Order(
        client_order_id=derive_client_order_id(identity),
        instrument=INSTRUMENT,
        side=identity.side,
        quantity=identity.quantity,
        order_type=identity.order_type,
        time_in_force=TimeInForce.DAY,
    )


class DisconnectedPort:
    """A port that raises on every call, **injecting a broker disconnect**.

    Not a broker adapter and not a stub of one: it implements the port's shape
    in order to fail, which is the opposite of standing in for a venue.
    """

    def __init__(self) -> None:
        """Start with nothing submitted."""
        self.attempts = 0

    def submit(self, order: Order) -> OrderAck:
        """Fail as a disconnected transport does.

        Args:
            order: The order that will not be sent.

        Returns:
            Never returns.

        Raises:
            ConnectionError: Always.
        """
        self.attempts += 1
        raise ConnectionError(
            f"the venue is unreachable; {order.client_order_id} was not sent"
        )

    def cancel(self, client_order_id: str) -> OrderAck:
        """Fail the same way.

        Args:
            client_order_id: The order that will not be cancelled.

        Returns:
            Never returns.

        Raises:
            ConnectionError: Always.
        """
        self.attempts += 1
        raise ConnectionError(f"the venue is unreachable; {client_order_id} stands")


class DuplicateAckPort:
    """A port that reports every submission as already accepted.

    **Injects: a venue that recognises a re-submission we did not know we were
    making** — the state after a crash where our journal lost the ack.
    """

    def __init__(self) -> None:
        """Start with nothing submitted."""
        self.submitted: list[str] = []

    def submit(self, order: Order) -> OrderAck:
        """Acknowledge as a duplicate, always.

        Args:
            order: The order.

        Returns:
            A duplicate acknowledgement.
        """
        self.submitted.append(order.client_order_id)
        return ManagedAck(client_order_id=order.client_order_id, is_duplicate=True)

    def cancel(self, client_order_id: str) -> OrderAck:
        """Acknowledge the cancel.

        Args:
            client_order_id: The order.

        Returns:
            An acknowledgement.
        """
        return ManagedAck(client_order_id=client_order_id, is_duplicate=False)


class CountingPort:
    """A port that accepts everything and counts submissions.

    **Injects nothing.** It exists so a test can assert the port was called
    exactly once across concurrent placements, which is the idempotency claim.
    """

    def __init__(self) -> None:
        """Start with nothing submitted."""
        self.submitted: list[str] = []
        self.cancelled: list[str] = []

    def submit(self, order: Order) -> OrderAck:
        """Accept the order and record that it arrived.

        Args:
            order: The order.

        Returns:
            A first-time acknowledgement.
        """
        self.submitted.append(order.client_order_id)
        return ManagedAck(client_order_id=order.client_order_id, is_duplicate=False)

    def cancel(self, client_order_id: str) -> OrderAck:
        """Accept the cancel and record it.

        Args:
            client_order_id: The order.

        Returns:
            An acknowledgement.
        """
        self.cancelled.append(client_order_id)
        return ManagedAck(client_order_id=client_order_id, is_duplicate=False)


class AlwaysVetoes:
    """A risk port that refuses everything, with a reason.

    Used where the veto must be observable independently of whether a control
    happens to bind; the real :class:`~qrp.risk.port.RiskEngineGate` is used
    everywhere the veto's *content* matters.
    """

    def evaluate(
        self, proposed: tuple[Order, ...], portfolio: PortfolioState
    ) -> RiskDecision:
        """Refuse, and say why.

        Args:
            proposed: The orders.
            portfolio: The book.

        Returns:
            A veto.
        """
        return RiskDecision(
            verdict=RiskVerdict.VETOED,
            reasons=(f"test double refuses all {len(proposed)} order(s)",),
        )


@pytest.fixture
def broker() -> SimulatedBroker:
    """Return P8.1c's simulated broker.

    Returns:
        The broker.
    """
    return simulated_broker()


@pytest.fixture
def portfolio() -> BookState:
    """Return the observed book the risk gate rules against.

    Returns:
        The book.
    """
    return book_state()


@pytest.fixture
def created() -> Order:
    """Return a ``CREATED`` order with a derived id.

    Returns:
        The order.
    """
    return order_from(intent())


__all__ = [
    "INSTRUMENT",
    "KNOWN_AT",
    "POLICY",
    "USD",
    "AlwaysVetoes",
    "ClientOrderId",
    "CountingPort",
    "DisconnectedPort",
    "DuplicateAckPort",
    "book_state",
    "intent",
    "limit_book",
    "order_from",
    "risk_gate",
    "simulated_broker",
]
