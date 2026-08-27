"""The managed order: ADR-0010's Option 2B, and terminals that stay terminal."""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from qrp.core.exceptions import (
    InvalidOrderStateTransitionError,
    InvariantViolationError,
)
from qrp.core.order import LEGAL_TRANSITIONS, TERMINAL_STATES, Order, OrderState
from qrp.execution import ManagedOrder
from tests.execution.conftest import intent, order_from


def acked(quantity: int = 100) -> ManagedOrder:
    """Return an order walked to ``ACKED`` through every legal edge.

    Args:
        quantity: The order size.

    Returns:
        The managed order.
    """
    managed = ManagedOrder(order=order_from(intent(quantity=quantity)))
    for state in (
        OrderState.VALIDATED,
        OrderState.RISK_APPROVED,
        OrderState.SUBMITTED,
        OrderState.ACKED,
    ):
        managed = managed.advance(state)
    return managed


def test_the_fsm_is_imported_not_reimplemented() -> None:
    """A second transition table is a second thing to drift from the diagram.

    ADR-0010 exists because one transcription of §10.1 lost two edges. A copy of
    the relation living here would be a second one to keep in step, and the
    parsed comparison in ``tests/architecture`` only checks ``qrp.core.order``.
    """
    import importlib

    lifecycle = importlib.import_module("qrp.execution.lifecycle")
    tables = [
        name
        for name in dir(lifecycle)
        if isinstance(getattr(lifecycle, name), dict | frozenset | set)
        and not name.startswith("__")
    ]

    assert tables == [], (
        f"qrp.execution.lifecycle binds these collections: {tables}. A second "
        f"copy of the transition relation is a second thing that can drift from "
        f"architecture.md 10.1, and only the one in qrp.core.order is compared "
        f"against the diagram."
    )
    assert lifecycle.transition.__module__ == "qrp.core.order"


def test_a_first_partial_fill_transitions_once() -> None:
    """``ACKED -> PARTIALLY_FILLED`` happens exactly once, on the first fill."""
    managed = acked()

    partial = managed.apply_fill(Decimal(30))

    assert partial.state is OrderState.PARTIALLY_FILLED
    assert partial.filled_quantity == Decimal(30)
    assert partial.remaining_quantity == Decimal(70)


def test_successive_partial_fills_transition_nothing() -> None:
    """**ADR-0010 Gap 2, Option 2B.** Data moves; state does not.

    Four incomplete fills after the first, and the state is the same object's
    state throughout. Under Option 2A each of these would have been a self-loop.
    """
    managed = acked(quantity=100).apply_fill(Decimal(20))
    states = [managed.state]

    for _ in range(4):
        managed = managed.apply_fill(Decimal(10))
        states.append(managed.state)

    assert states == [OrderState.PARTIALLY_FILLED] * 5
    assert managed.filled_quantity == Decimal(60)
    assert managed.remaining_quantity == Decimal(40)


def test_the_completing_fill_reaches_filled_from_partially_filled() -> None:
    """The one transition a fill sequence does make at the end."""
    managed = acked().apply_fill(Decimal(60)).apply_fill(Decimal(40))

    assert managed.state is OrderState.FILLED
    assert managed.filled_quantity == Decimal(100)
    assert managed.remaining_quantity == Decimal(0)


def test_a_single_complete_fill_reaches_filled_from_acked() -> None:
    """§10.1 draws ``ACKED --> FILLED`` directly, and this is that edge."""
    managed = acked().apply_fill(Decimal(100))

    assert managed.state is OrderState.FILLED


def test_an_over_fill_is_refused() -> None:
    """A duplicate execution report books a position that does not exist."""
    managed = acked().apply_fill(Decimal(90))

    with pytest.raises(InvariantViolationError, match="duplicate execution report"):
        managed.apply_fill(Decimal(20))


def test_a_non_positive_fill_is_refused() -> None:
    """A zero fill is not an event; a negative one is the venue's own record."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        acked().apply_fill(Decimal(0))


def test_a_fill_before_acknowledgement_is_refused() -> None:
    """§10.1 reaches every fill state through ``ACKED``."""
    submitted = ManagedOrder(order=order_from(intent())).advance(OrderState.VALIDATED)

    with pytest.raises(InvariantViolationError, match="has not been acknowledged"):
        submitted.apply_fill(Decimal(10))


def test_a_fill_on_a_terminal_order_is_refused() -> None:
    """A late report about a closed order is reconciled, never applied."""
    filled = acked().apply_fill(Decimal(100))

    with pytest.raises(InvariantViolationError, match="already closed"):
        filled.apply_fill(Decimal(1))


def test_a_negative_accumulated_quantity_cannot_be_constructed() -> None:
    """A fill reduces what remains; it never reduces what was filled."""
    with pytest.raises(InvariantViolationError, match="negative filled quantity"):
        ManagedOrder(order=order_from(intent()), filled_quantity=Decimal(-1))


def test_an_over_filled_order_cannot_be_constructed() -> None:
    """The same guard at construction, so a recovered book cannot hold one."""
    with pytest.raises(InvariantViolationError, match="filled for"):
        ManagedOrder(order=order_from(intent(quantity=10)), filled_quantity=Decimal(11))


@pytest.mark.parametrize("terminal", sorted(TERMINAL_STATES, key=str))
def test_a_terminal_managed_order_refuses_every_exit(terminal: OrderState) -> None:
    """Through the managed wrapper too, not only through ``qrp.core``.

    Args:
        terminal: The terminal under test.
    """
    stuck = ManagedOrder(
        order=dataclasses.replace(order_from(intent()), state=terminal)
    )

    assert stuck.is_terminal
    for target in OrderState:
        with pytest.raises(InvalidOrderStateTransitionError):
            stuck.advance(target)


def test_the_managed_order_delegates_rather_than_deciding() -> None:
    """An illegal edge is refused by the one table, with its message."""
    created = ManagedOrder(order=order_from(intent()))

    with pytest.raises(
        InvalidOrderStateTransitionError, match=r"architecture\.md 10\.1 permits"
    ):
        created.advance(OrderState.SUBMITTED)


@given(fills=st.lists(st.integers(min_value=1, max_value=25), min_size=1, max_size=12))
def test_the_state_is_a_function_of_the_accumulated_quantity(
    fills: list[int],
) -> None:
    """Over arbitrary fill sequences: the state answers one question, once.

    ``PARTIALLY_FILLED`` while the total is below the order quantity and
    ``FILLED`` when it reaches it — never anything that depends on *how many*
    fills there were, which is what a self-loop would have encoded.

    Args:
        fills: The fill sequence.
    """
    managed = acked(quantity=100)
    applied = Decimal(0)

    for fill in fills:
        if applied + fill > managed.order.quantity or managed.is_terminal:
            break
        managed = managed.apply_fill(Decimal(fill))
        applied += Decimal(fill)
        expected = (
            OrderState.FILLED
            if applied == managed.order.quantity
            else OrderState.PARTIALLY_FILLED
        )
        assert managed.state is expected
        assert managed.filled_quantity == applied


@given(quantity=st.integers(min_value=2, max_value=500))
def test_every_state_is_reachable_from_created(quantity: int) -> None:
    """No state in the FSM is stranded, over arbitrary order sizes.

    Args:
        quantity: The order size.
    """
    reached: set[OrderState] = {OrderState.CREATED}
    frontier = [OrderState.CREATED]
    while frontier:
        state = frontier.pop()
        for target in LEGAL_TRANSITIONS[state]:
            if target not in reached:
                reached.add(target)
                frontier.append(target)

    assert reached == set(OrderState)
    assert ManagedOrder(order=order_from(intent(quantity=quantity))).state is (
        OrderState.CREATED
    )


def test_no_order_reaches_submitted_without_passing_risk_approved() -> None:
    """The structural half of architecture.md 9.1, read off the table itself."""
    predecessors = {
        source
        for source, targets in LEGAL_TRANSITIONS.items()
        if OrderState.SUBMITTED in targets
    }

    assert predecessors == {OrderState.RISK_APPROVED}


def test_the_managed_order_exposes_no_way_to_set_state_directly() -> None:
    """Frozen, and with no setter: the only mutator is a legal transition."""
    managed: ManagedOrder = acked()
    assign = setattr

    with pytest.raises(dataclasses.FrozenInstanceError):
        assign(managed, "filled_quantity", Decimal(50))
    assert not any(
        name in dir(ManagedOrder) for name in ("set_state", "force", "reset")
    )


def test_the_client_order_id_is_the_orders_own() -> None:
    """The managed wrapper mints nothing."""
    order: Order = order_from(intent())

    assert ManagedOrder(order=order).client_order_id == order.client_order_id
