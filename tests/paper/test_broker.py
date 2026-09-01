"""The paper ``ExecutionPort``: one contract, two runtimes, no forked suite.

M2.3's :class:`~tests.execution_contract.ExecutionPortConformance` is subclassed
**unmodified**. Nothing is overridden but the fixture naming the implementation,
which is the whole point of the arrangement: if paper and backtest ever diverge,
the divergence is a failure in a suite neither of them owns.

`skill.md` §16 names research-to-production skew as the most costly engineering
failure in a quant platform because it invalidates validated results without
announcing itself. This file is where the announcement happens.
"""

from __future__ import annotations

import inspect
from decimal import Decimal

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.core.order import (
    ClientOrderId,
    Order,
    OrderSide,
    OrderState,
    OrderType,
    TimeInForce,
)
from qrp.core.ports.trading import ExecutionPort, OrderAck
from qrp.paper.broker import (
    VENUE_STATE,
    AlpacaPaperBroker,
    as_execution_port,
    is_duplicate_rejection,
    venue_state,
)
from qrp.paper.transport import PaperVenueError, VenueResponse
from tests.execution.conftest import book_state, risk_gate
from tests.execution_contract import ExecutionPortConformance, build_order
from tests.paper.conftest import (
    AAPL,
    FixtureTransport,
    accepting_transport,
    fixture,
)


def paper_broker(
    transport: FixtureTransport | None = None, position: str = "0.15"
) -> AlpacaPaperBroker:
    """Build the adapter over a fixture-backed transport.

    Args:
        transport: The transport. Defaults to one answering every path from a
            committed recording.
        position: The risk gate's single-position ceiling. Tighten it below the
            observed exposure to make the veto fire.

    Returns:
        The broker.
    """
    return AlpacaPaperBroker(
        risk=risk_gate(position),
        transport=accepting_transport() if transport is None else transport,
        book=book_state(),
    )


# --- M2.3's suite, inherited unmodified --------------------------------------


class TestAlpacaPaperBrokerConformance(ExecutionPortConformance):
    """Every assertion in M2.3's suite, against the paper adapter.

    The class body is one fixture. Anything else here would be a second
    conformance suite wearing the first one's name.
    """

    @pytest.fixture
    def execution_port(self) -> ExecutionPort:
        """Return the paper adapter, typed as the shared port."""
        return as_execution_port(paper_broker())


# --- U2.4: VETOED is ours, REJECTED is theirs --------------------------------


def test_the_venue_mapping_can_never_produce_a_veto() -> None:
    """ADR-0010's distinction, made structural rather than reviewed.

    A veto is this platform's refusal. If the venue's vocabulary could reach
    ``VETOED``, veto rate would stop being answerable from state alone — which
    is the single property ADR-0010 added the two terminals for.
    """
    assert OrderState.VETOED not in set(VENUE_STATE.values())


def test_a_venue_rejection_maps_to_rejected() -> None:
    """An Alpaca rejection is the venue's refusal, and lands on ``REJECTED``."""
    assert venue_state("rejected") is OrderState.REJECTED


def test_every_mapped_status_is_a_state_the_fsm_admits() -> None:
    """A mapping onto a state the FSM does not hold is a mapping onto nothing."""
    assert set(VENUE_STATE.values()) <= set(OrderState)


def test_an_unmapped_status_is_refused_rather_than_defaulted() -> None:
    """Guessing would put an order into a state the venue did not report."""
    with pytest.raises(PaperVenueError, match="has not mapped"):
        venue_state("pending_replace")


def test_the_refusal_names_what_is_mapped() -> None:
    """A refusal that does not say what IS accepted sends the reader hunting."""
    with pytest.raises(PaperVenueError) as caught:
        venue_state("held")

    assert "filled" in str(caught.value)


def test_a_rejected_order_is_recorded_as_the_venues_refusal_not_ours() -> None:
    """The two dictionaries are separate, and the rejection lands in the right one.

    Routing a venue rejection to ``vetoed`` would inflate veto rate with
    refusals this platform never made — and veto rate is what tells an operator
    whether their own controls are binding.
    """
    transport = accepting_transport()
    transport.responses[("POST", "/v2/orders")] = VenueResponse(
        status=422, body=fixture("order_rejected.fixture.json")
    )
    broker = paper_broker(transport)
    order = build_order()

    ack = broker.submit(order)

    assert ack.is_duplicate is False
    assert broker.vetoed == {}
    assert "qty must be a positive number" in broker.rejections[order.client_order_id]
    assert broker.venue_states[order.client_order_id] is OrderState.REJECTED


def test_a_risk_veto_is_recorded_as_ours_and_nothing_is_sent() -> None:
    """The veto short-circuits before the transport, not after it.

    Asserted on the transport's own call log: a veto that still sent the order
    and discarded the answer would look identical from the outside.
    """
    transport = accepting_transport()
    broker = paper_broker(transport, position="0.01")
    order = build_order()

    with pytest.raises(InvariantViolationError, match="VETOED"):
        broker.submit(order)

    assert transport.calls == [], "a vetoed order reached the venue"
    assert broker.vetoed[order.client_order_id]
    assert broker.rejections == {}


# --- U2.5: idempotency reaches the venue's own mechanism ----------------------


def test_the_deterministic_client_order_id_is_what_is_sent() -> None:
    """P9.1's id reaches Alpaca's own field, so the VENUE deduplicates.

    An in-memory guard deduplicates within one process. A process that crashes
    after submitting and re-derives the same id on restart is the case that
    compounds under repeated operation, and only the venue can answer it.
    """
    transport = accepting_transport()
    order = build_order()

    paper_broker(transport).submit(order)

    method, path, payload = transport.calls[0]
    assert (method, path) == ("POST", "/v2/orders")
    assert payload is not None
    assert payload["client_order_id"] == str(order.client_order_id)


def test_the_venues_duplicate_answer_is_reported_as_a_duplicate() -> None:
    """A fresh broker — no local memory — still reports the repeat.

    This is the cross-process case with the process boundary removed: the broker
    has never seen the order, so ``is_duplicate`` can only have come from the
    venue's answer.
    """
    transport = accepting_transport()
    transport.responses[("POST", "/v2/orders")] = VenueResponse(
        status=422, body=fixture("order_duplicate.fixture.json")
    )
    broker = paper_broker(transport)

    ack = broker.submit(build_order())

    assert ack.is_duplicate is True
    assert broker.rejections == {}, "a duplicate is not a rejection"


def test_a_duplicate_is_not_read_as_a_rejection() -> None:
    """The two are both 4xx, and conflating them would hide a working order."""
    assert is_duplicate_rejection(422, fixture("order_duplicate.fixture.json"))
    assert not is_duplicate_rejection(422, fixture("order_rejected.fixture.json"))


def test_a_success_is_never_read_as_a_duplicate() -> None:
    """The check is keyed on the status too, not on wording alone."""
    assert not is_duplicate_rejection(
        200, b'{"client_order_id": "x", "status": "accepted"}'
    )


# --- the order the venue is asked for is the order that was approved ---------


def test_the_submitted_body_carries_the_order_verbatim() -> None:
    """Nothing is substituted, rounded or defaulted on the way out."""
    transport = accepting_transport()
    order = Order(
        client_order_id=ClientOrderId("d" * 64),
        instrument=AAPL,
        side=OrderSide.BUY,
        quantity=Decimal("1.00"),
        order_type=OrderType.MARKET,
        time_in_force=TimeInForce.DAY,
        state=OrderState.RISK_APPROVED,
    )

    paper_broker(transport).submit(order)

    _, _, payload = transport.calls[0]
    assert payload == {
        "symbol": "AAPL",
        "qty": "1",
        "side": "buy",
        "type": "market",
        "time_in_force": "day",
        "client_order_id": "d" * 64,
    }


def test_an_exponent_quantity_is_rendered_plainly() -> None:
    """``str(Decimal("1E+2"))`` is ``"1E+2"``, which a venue reads as nonsense."""
    transport = accepting_transport()
    order = Order(
        client_order_id=ClientOrderId("e" * 64),
        instrument=AAPL,
        side=OrderSide.BUY,
        quantity=Decimal("1E+2"),
        order_type=OrderType.MARKET,
        time_in_force=TimeInForce.DAY,
        state=OrderState.RISK_APPROVED,
    )

    paper_broker(transport).submit(order)

    _, _, payload = transport.calls[0]
    assert payload is not None
    assert payload["qty"] == "100"


def test_a_cancel_of_an_unknown_order_reaches_no_venue() -> None:
    """Cancelling something never accepted is a no-op, as in the backtest.

    P8.1c's simulated broker answers the same way, which is what makes the two
    substitutable rather than merely similar.
    """
    transport = accepting_transport()
    broker = paper_broker(transport)

    ack: OrderAck = broker.cancel("never-submitted")

    assert ack.is_duplicate is True
    assert transport.calls == []


def test_a_cancel_of_a_known_order_reaches_the_venue() -> None:
    """The positive case, so the no-op above is not the only evidence."""
    transport = accepting_transport()
    broker = paper_broker(transport)
    order = build_order()
    broker.submit(order)

    broker.cancel(order.client_order_id)

    assert transport.calls[-1][0] == "DELETE"
    assert transport.calls[-1][1].startswith("/v2/orders/")


# --- the surface is the port's, and nothing more ------------------------------


def test_the_broker_holds_no_way_to_reach_the_venue_without_risk() -> None:
    """``risk`` is a REQUIRED constructor field: no instance omits the veto.

    Asserted against the signature rather than by calling the constructor
    wrongly, which would need a ``type: ignore`` to type-check and would then be
    testing the type checker instead of the class.
    """
    parameter = inspect.signature(AlpacaPaperBroker).parameters["risk"]

    assert parameter.default is inspect.Parameter.empty, (
        "risk acquired a default, so a broker that reaches the venue with no "
        "veto is now constructible"
    )
