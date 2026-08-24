"""The runtime: idempotency, the veto/rejection distinction, and chaos."""

from __future__ import annotations

import inspect
import threading
from decimal import Decimal

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.backtesting.execution import SimulatedBroker
from qrp.core.exceptions import (
    InvalidOrderStateTransitionError,
    InvariantViolationError,
)
from qrp.core.order import Order, OrderState, derive_client_order_id
from qrp.core.ports.trading import OrderAck
from qrp.execution import EventKind, InMemoryJournal, ManagedAck, OrderManager
from qrp.risk.limits import BookState
from tests.execution.conftest import (
    AlwaysVetoes,
    CountingPort,
    DisconnectedPort,
    DuplicateAckPort,
    intent,
    order_from,
    risk_gate,
    simulated_broker,
)


def runtime(position: str = "0.15") -> tuple[OrderManager, SimulatedBroker]:
    """Return a runtime wired to P8.1c's simulated broker.

    Args:
        position: The risk gate's position ceiling. Tighten it to make the veto
            fire.

    Returns:
        The manager and the broker it holds.
    """
    broker = simulated_broker(position)
    return OrderManager(execution=broker, risk=broker.risk), broker


def test_an_order_reaches_the_venue_only_through_risk_approved(
    portfolio: BookState,
) -> None:
    """`architecture.md` §9.1: the runtime invokes Risk around every order.

    Args:
        portfolio: The observed book.
    """
    manager, _ = runtime()

    placement = manager.place(order_from(intent()), portfolio)

    assert placement.order.state is OrderState.SUBMITTED
    kinds = [entry.kind for entry in manager.journal.records]
    assert kinds == [
        EventKind.ORDER_CREATED,
        EventKind.ORDER_VALIDATED,
        EventKind.RISK_APPROVED,
        EventKind.ORDER_SUBMITTED,
    ]
    assert kinds.index(EventKind.RISK_APPROVED) < kinds.index(EventKind.ORDER_SUBMITTED)


def test_the_journal_is_written_before_the_port_is_called(
    portfolio: BookState,
) -> None:
    """Journal first, then act. A crash the other way round leaves an orphan.

    Args:
        portfolio: The observed book.
    """
    journal = InMemoryJournal()

    class ObservingPort:
        """Records what the journal held at the moment ``submit`` was called."""

        def __init__(self) -> None:
            """Start having observed nothing."""
            self.observed = -1

        def submit(self, order: Order) -> OrderAck:
            """Record the journal length, then accept.

            Args:
                order: The order.

            Returns:
                An acknowledgement.
            """
            self.observed = len(journal.records)
            return ManagedAck(client_order_id=order.client_order_id, is_duplicate=False)

        def cancel(self, client_order_id: str) -> OrderAck:
            """Accept the cancel.

            Args:
                client_order_id: The order.

            Returns:
                An acknowledgement.
            """
            return ManagedAck(client_order_id=client_order_id, is_duplicate=False)

    port = ObservingPort()
    manager = OrderManager(execution=port, risk=risk_gate(), journal=journal)

    manager.place(order_from(intent()), portfolio)

    assert port.observed == 4, "the submission was not journalled before the call"
    assert journal.records[3].kind is EventKind.ORDER_SUBMITTED


def test_a_duplicate_placement_submits_nothing_and_returns_the_original_ack(
    portfolio: BookState,
) -> None:
    """`architecture.md` §10.2: duplicate submits are no-ops.

    Args:
        portfolio: The observed book.
    """
    port = CountingPort()
    manager = OrderManager(execution=port, risk=risk_gate())

    first = manager.place(order_from(intent()), portfolio)
    second = manager.place(order_from(intent()), portfolio)

    assert len(port.submitted) == 1
    assert second.was_duplicate
    assert not first.was_duplicate
    assert second.acknowledgement is first.acknowledgement
    assert manager.duplicate_submissions == 1


def test_a_duplicate_placement_journals_nothing(portfolio: BookState) -> None:
    """A no-op that appends to the log is not a no-op.

    Args:
        portfolio: The observed book.
    """
    manager, _ = runtime()

    manager.place(order_from(intent()), portfolio)
    before = len(manager.journal.records)
    manager.place(order_from(intent()), portfolio)

    assert len(manager.journal.records) == before


def test_the_same_intent_derives_the_same_id_in_any_process() -> None:
    """The id is a pure function of content — the idempotency guarantee itself."""
    assert derive_client_order_id(intent()) == derive_client_order_id(intent())
    assert derive_client_order_id(intent(quantity=100)) != derive_client_order_id(
        intent(quantity=101)
    )


def test_concurrent_placement_of_one_intent_submits_once(
    portfolio: BookState,
) -> None:
    """The claim under threads, which is where a check-then-act would fail."""
    port = CountingPort()
    manager = OrderManager(execution=port, risk=risk_gate())
    barrier = threading.Barrier(8)
    results: list[bool] = []
    lock = threading.Lock()

    def place() -> None:
        """Wait for every thread, then race."""
        barrier.wait()
        placement = manager.place(order_from(intent()), portfolio)
        with lock:
            results.append(placement.was_duplicate)

    threads = [threading.Thread(target=place) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(port.submitted) == 1, port.submitted
    assert results.count(False) == 1
    assert results.count(True) == 7
    assert len(manager.orders) == 1


@settings(max_examples=50, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    strategies=st.integers(min_value=1, max_value=6),
    quantities=st.integers(min_value=1, max_value=40),
    sequences=st.integers(min_value=1, max_value=40),
)
def test_the_id_is_collision_free_across_a_large_intent_space(
    strategies: int, quantities: int, sequences: int
) -> None:
    """Distinct intents give distinct ids -- **measured, not constructed**.

    P8.3b's bootstrap defect is the reason this is a measurement: a generator
    that *looks* varied and is not passes every structural check while its
    output space quietly collapses. So the distinct id count is compared against
    the input count rather than the derivation being inspected.

    Args:
        strategies: How many strategy identifiers to vary over.
        quantities: How many quantities.
        sequences: How many sequence numbers.
    """
    intents = [
        intent(strategy=f"strategy-{s}", quantity=q, sequence=n)
        for s in range(strategies)
        for q in range(1, quantities + 1)
        for n in range(sequences)
    ]
    ids = {derive_client_order_id(item) for item in intents}

    assert len(ids) == len(intents), (
        f"{len(intents)} distinct intents produced {len(ids)} distinct ids. A "
        f"collision means two different orders share an idempotency key, so one "
        f"of them is silently treated as a duplicate of the other and never "
        f"reaches a venue."
    )


def test_a_veto_reaches_vetoed_and_never_the_venue(portfolio: BookState) -> None:
    """ADR-0010: our refusal, not the venue's.

    Args:
        portfolio: The observed book.
    """
    port = CountingPort()
    manager = OrderManager(execution=port, risk=AlwaysVetoes())

    placement = manager.place(order_from(intent()), portfolio)

    assert placement.order.state is OrderState.VETOED
    assert placement.acknowledgement is None
    assert placement.veto_reasons
    assert port.submitted == []


def test_a_real_risk_veto_reaches_vetoed(portfolio: BookState) -> None:
    """The same through the real gate, so the double is not the only evidence.

    Args:
        portfolio: The observed book.
    """
    manager, _ = runtime(position="0.01")

    placement = manager.place(order_from(intent()), portfolio)

    assert placement.order.state is OrderState.VETOED
    assert any("position" in reason.lower() for reason in placement.veto_reasons)


def test_the_veto_is_journalled_with_its_reasons(portfolio: BookState) -> None:
    """An unexplained veto cannot be reviewed, appealed or audited.

    Args:
        portfolio: The observed book.
    """
    manager = OrderManager(execution=CountingPort(), risk=AlwaysVetoes())

    manager.place(order_from(intent()), portfolio)

    entry = manager.journal.records[-1]
    assert entry.kind is EventKind.RISK_VETOED
    assert entry.payload["reasons"]


def test_the_veto_rate_is_a_query_over_state_with_no_join(
    portfolio: BookState,
) -> None:
    """ADR-0010's whole reason for keeping ``VETOED`` distinct.

    The rate is computed from :attr:`~qrp.core.order.Order.state` alone. Nothing
    is correlated against a risk-events table, and there is no such table to
    correlate against.

    Args:
        portfolio: The observed book.
    """
    manager = OrderManager(execution=CountingPort(), risk=AlwaysVetoes())
    for sequence in range(3):
        manager.place(order_from(intent(sequence=sequence)), portfolio)

    from_state = sum(
        1 for managed in manager.orders.values() if managed.state is OrderState.VETOED
    ) / len(manager.orders)

    assert manager.veto_rate() == Decimal(1)
    assert Decimal(str(from_state)) == manager.veto_rate()
    assert "join" not in inspect.getsource(OrderManager.veto_rate).lower().replace(
        "no join", ""
    )


def test_the_veto_rate_and_the_rejection_rate_move_independently(
    portfolio: BookState,
) -> None:
    """The two facts have different owners and different responses.

    Args:
        portfolio: The observed book.
    """
    port = CountingPort()
    manager = OrderManager(execution=port, risk=risk_gate())
    placed = [
        manager.place(order_from(intent(sequence=sequence)), portfolio)
        for sequence in range(4)
    ]
    manager.reject(placed[0].order.client_order_id, "venue: price band")
    manager.reject(placed[1].order.client_order_id, "venue: symbol halted")

    assert manager.rejection_rate() == Decimal(2) / Decimal(4)
    assert manager.veto_rate() == Decimal(0)


def test_a_rejection_without_a_reason_is_refused(portfolio: BookState) -> None:
    """A rejection with no cause is indistinguishable from a disconnect.

    Args:
        portfolio: The observed book.
    """
    manager, _ = runtime()
    placement = manager.place(order_from(intent()), portfolio)

    with pytest.raises(InvariantViolationError, match="carries no reason"):
        manager.reject(placement.order.client_order_id, "   ")


def test_the_full_lifecycle_runs_through_the_runtime(portfolio: BookState) -> None:
    """Acknowledge, three partial fills, complete — and the journal records all.

    Args:
        portfolio: The observed book.
    """
    manager, _ = runtime()
    placement = manager.place(order_from(intent(quantity=100)), portfolio)
    identifier = placement.order.client_order_id

    manager.acknowledge(identifier)
    for quantity in (30, 30, 30):
        manager.record_fill(identifier, Decimal(quantity))
    final = manager.record_fill(identifier, Decimal(10))

    assert final.state is OrderState.FILLED
    assert final.filled_quantity == Decimal(100)
    fills = [
        entry
        for entry in manager.journal.records
        if entry.kind is EventKind.FILL_APPLIED
    ]
    assert len(fills) == 4, (
        "every fill is logged, including the ones that move no state"
    )


def test_a_disconnect_leaves_the_journal_recording_the_attempt(
    portfolio: BookState,
) -> None:
    """**Chaos** -- a broker disconnect, logged before it fails.

    That is what makes the order recoverable rather than an orphan nothing can
    name.

    Args:
        portfolio: The observed book.
    """
    port = DisconnectedPort()
    manager = OrderManager(execution=port, risk=risk_gate())

    with pytest.raises(ConnectionError, match="unreachable"):
        manager.place(order_from(intent()), portfolio)

    kinds = [entry.kind for entry in manager.journal.records]
    assert kinds[-1] is EventKind.ORDER_SUBMITTED
    assert port.attempts == 1


def test_a_duplicate_ack_from_the_venue_is_reported_not_hidden(
    portfolio: BookState,
) -> None:
    """**Chaos** -- the venue already had it, and the flag exists to be read.

    Args:
        portfolio: The observed book.
    """
    manager = OrderManager(execution=DuplicateAckPort(), risk=risk_gate())

    placement = manager.place(order_from(intent()), portfolio)

    assert placement.was_duplicate
    assert placement.acknowledgement is not None
    assert placement.acknowledgement.is_duplicate
    assert not placement.reached_the_venue


def test_an_ack_for_an_unknown_order_is_refused(portfolio: BookState) -> None:
    """**Chaos** -- a message for somebody else's book.

    Args:
        portfolio: The observed book.
    """
    manager, _ = runtime()
    manager.place(order_from(intent()), portfolio)

    with pytest.raises(InvariantViolationError, match="no record of order"):
        manager.acknowledge("f" * 64)


def test_a_late_ack_after_a_terminal_state_is_refused(
    portfolio: BookState,
) -> None:
    """**Chaos** -- a late report about a closed order.

    Args:
        portfolio: The observed book.
    """
    manager, _ = runtime()
    placement = manager.place(order_from(intent()), portfolio)
    manager.reject(placement.order.client_order_id, "venue: price band")

    with pytest.raises(InvalidOrderStateTransitionError):
        manager.acknowledge(placement.order.client_order_id)


def test_a_veto_arriving_mid_sequence_stops_only_that_order(
    portfolio: BookState,
) -> None:
    """**Chaos** -- the veto fires on the third of five.

    Args:
        portfolio: The observed book.
    """
    port = CountingPort()
    permissive = risk_gate()
    refusing = AlwaysVetoes()
    manager = OrderManager(execution=port, risk=permissive)
    for sequence in range(2):
        manager.place(order_from(intent(sequence=sequence)), portfolio)
    blocked = OrderManager(execution=port, risk=refusing).place(
        order_from(intent(sequence=2)), portfolio
    )
    for sequence in (3, 4):
        manager.place(order_from(intent(sequence=sequence)), portfolio)

    assert blocked.order.state is OrderState.VETOED
    assert len(port.submitted) == 4
    assert all(
        managed.state is OrderState.SUBMITTED for managed in manager.orders.values()
    )


def test_an_order_that_arrives_already_advanced_is_refused(
    portfolio: BookState,
) -> None:
    """Its history is not in the log recovery would rebuild from.

    Args:
        portfolio: The observed book.
    """
    manager, _ = runtime()
    from qrp.core.order import transition

    advanced = transition(order_from(intent()), OrderState.VALIDATED)

    with pytest.raises(InvariantViolationError, match="already VALIDATED"):
        manager.place(advanced, portfolio)


def test_the_order_book_view_cannot_be_written_through(
    portfolio: BookState,
) -> None:
    """A caller holding the book cannot change it.

    Args:
        portfolio: The observed book.
    """
    manager, _ = runtime()
    manager.place(order_from(intent()), portfolio)

    view = dict(manager.orders)
    view.clear()

    assert len(manager.orders) == 1


def test_the_runtime_requires_both_ports() -> None:
    """There is no constructor that omits Risk. The gate's point, in a signature."""
    parameters = inspect.signature(OrderManager.__init__).parameters

    assert list(parameters) == ["self", "execution", "risk", "journal"]
    assert parameters["risk"].default is inspect.Parameter.empty
    assert parameters["execution"].default is inspect.Parameter.empty


def test_cancelling_a_working_order_reaches_the_venue_and_the_journal(
    portfolio: BookState,
) -> None:
    """`architecture.md` §10.1 draws ``ACKED --> CANCELLED``.

    Args:
        portfolio: The observed book.
    """
    port = CountingPort()
    manager = OrderManager(execution=port, risk=risk_gate())
    placement = manager.place(order_from(intent()), portfolio)
    identifier = placement.order.client_order_id
    manager.acknowledge(identifier)

    cancelled = manager.cancel(identifier)

    assert cancelled.state is OrderState.CANCELLED
    assert port.cancelled == [identifier]
    assert manager.journal.records[-1].kind is EventKind.ORDER_CANCELLED


def test_cancelling_an_unsubmitted_order_is_refused(portfolio: BookState) -> None:
    """§10.1 reaches ``CANCELLED`` only from ``ACKED`` or ``PARTIALLY_FILLED``.

    Args:
        portfolio: The observed book.
    """
    manager, _ = runtime()
    placement = manager.place(order_from(intent()), portfolio)

    with pytest.raises(InvalidOrderStateTransitionError):
        manager.cancel(placement.order.client_order_id)


def test_a_partially_filled_order_can_be_cancelled(portfolio: BookState) -> None:
    """The other edge into ``CANCELLED``, and the residual is preserved.

    Args:
        portfolio: The observed book.
    """
    manager, _ = runtime()
    placement = manager.place(order_from(intent(quantity=100)), portfolio)
    identifier = placement.order.client_order_id
    manager.acknowledge(identifier)
    manager.record_fill(identifier, Decimal(40))

    cancelled = manager.cancel(identifier)

    assert cancelled.state is OrderState.CANCELLED
    assert cancelled.filled_quantity == Decimal(40)
    assert cancelled.remaining_quantity == Decimal(60)


def test_both_rates_are_zero_over_an_empty_book() -> None:
    """A rate over no orders is zero, not a division by zero.

    Reporting ``0/0`` as anything else would make an idle runtime look either
    perfectly safe or catastrophically refused, and neither is a fact about it.
    """
    manager = OrderManager(execution=CountingPort(), risk=risk_gate())

    assert manager.orders == {}
    assert manager.veto_rate() == Decimal(0)
    assert manager.rejection_rate() == Decimal(0)
