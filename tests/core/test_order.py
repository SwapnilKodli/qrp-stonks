"""Property and unit tests for the order lifecycle FSM and idempotency keys.

The FSM is not bookkeeping. The path to a venue runs
``CREATED -> VALIDATED -> RISK_APPROVED -> SUBMITTED``, so an order that could skip
a state could reach a broker without having passed the Risk Engine
(architecture.md 9.1, 10.1).
"""

from __future__ import annotations

import contextlib
import dataclasses
from datetime import datetime
from decimal import Decimal
from typing import cast

import pytest
from hypothesis import given
from hypothesis import strategies as st

from qrp.core.exceptions import (
    FloatPrecisionError,
    InvalidOrderStateTransitionError,
    InvariantViolationError,
)
from qrp.core.instrument import Instrument, InstrumentId
from qrp.core.money import Currency, Money
from qrp.core.order import (
    LEGAL_TRANSITIONS,
    TERMINAL_STATES,
    ClientOrderId,
    Order,
    OrderIdentity,
    OrderSide,
    OrderState,
    OrderType,
    TimeInForce,
    derive_client_order_id,
    transition,
)
from tests.core.conftest import (
    FIXED_TS,
    IMMUTABILITY_ERRORS,
    build_instrument,
    set_attribute,
)

ALL_STATES = list(OrderState)


def _order(instrument: Instrument, state: OrderState = OrderState.CREATED) -> Order:
    """Build a market order in a given state.

    Args:
        instrument: The instrument to trade.
        state: Lifecycle state to place the order in.

    Returns:
        The constructed order.
    """
    return Order(
        client_order_id=ClientOrderId("test-coid"),
        instrument=instrument,
        side=OrderSide.BUY,
        quantity=Decimal("100"),
        order_type=OrderType.MARKET,
        time_in_force=TimeInForce.DAY,
        state=state,
    )


def _identity() -> OrderIdentity:
    """Build a representative order identity."""
    return OrderIdentity(
        strategy_id="momentum-v1",
        instrument_figi=InstrumentId("BBG000B9XRY4"),
        side=OrderSide.BUY,
        quantity=Decimal("100"),
        order_type=OrderType.LIMIT,
        limit_price=Money.of("187.25", Currency.USD),
        decision_ts=FIXED_TS,
        sequence=1,
    )


# --- The transition relation ------------------------------------------------


def test_states_match_the_architecture_diagram() -> None:
    """The state set is exactly the one drawn in architecture.md 10.1."""
    assert {s.value for s in OrderState} == {
        "CREATED",
        "VALIDATED",
        "RISK_APPROVED",
        "SUBMITTED",
        "ACKED",
        "PARTIALLY_FILLED",
        "FILLED",
        "REJECTED",
        "CANCELLED",
        "VETOED",
    }


def test_every_state_has_a_transition_entry() -> None:
    """No state may be missing from the relation, or its behaviour is undefined."""
    assert set(LEGAL_TRANSITIONS) == set(OrderState)


@pytest.mark.parametrize("state", sorted(TERMINAL_STATES))
def test_terminal_states_admit_no_outgoing_transition(state: OrderState) -> None:
    """A filled, rejected, cancelled or vetoed order is final."""
    assert LEGAL_TRANSITIONS[state] == frozenset()


@pytest.mark.parametrize(
    ("source", "target"),
    sorted(
        (source, target)
        for source, targets in LEGAL_TRANSITIONS.items()
        for target in targets
    ),
)
def test_every_legal_transition_is_accepted(
    instrument: Instrument, source: OrderState, target: OrderState
) -> None:
    """Each edge in the diagram is traversable."""
    assert transition(_order(instrument, source), target).state is target


@pytest.mark.parametrize(
    ("source", "target"),
    sorted(
        (source, target)
        for source in ALL_STATES
        for target in ALL_STATES
        if target not in LEGAL_TRANSITIONS[source]
    ),
)
def test_every_illegal_transition_raises(
    instrument: Instrument, source: OrderState, target: OrderState
) -> None:
    """Every pair the diagram does not connect is rejected.

    Exhaustive over all **100** ordered pairs (nine states became ten when
    ADR-0010 added ``VETOED``), so a transition added to the code without being
    added to the diagram fails here.
    """
    with pytest.raises(InvalidOrderStateTransitionError):
        transition(_order(instrument, source), target)


def test_the_matrix_covers_every_ordered_pair() -> None:
    """The exhaustive matrix is exhaustive: |states|² pairs, no more, no fewer.

    Asserted rather than assumed. The parametrisation derives from
    ``LEGAL_TRANSITIONS``, so a state added to ``OrderState`` and forgotten in the
    relation would silently shrink the matrix instead of failing.
    """
    legal = sum(len(targets) for targets in LEGAL_TRANSITIONS.values())
    illegal = sum(
        1
        for source in ALL_STATES
        for target in ALL_STATES
        if target not in LEGAL_TRANSITIONS[source]
    )
    assert len(ALL_STATES) == 10
    assert legal + illegal == 100, (
        f"the matrix covers {legal + illegal} pairs, not 100; a state is missing "
        f"from LEGAL_TRANSITIONS or ALL_STATES"
    )


# --- ADR-0010 Gap 1: the risk veto ------------------------------------------


@pytest.mark.parametrize("source", [OrderState.VALIDATED, OrderState.RISK_APPROVED])
def test_a_risk_veto_has_a_legal_transition(
    instrument: Instrument, source: OrderState
) -> None:
    """The gap ADR-0010 was filed for: a veto used to strand the order.

    architecture.md 9 gives the Risk Engine veto authority *before* submission,
    and 10.1 places RISK_APPROVED between VALIDATED and SUBMITTED. Before this
    edge existed, an order presented to Risk and refused had nowhere legal to go.

    Args:
        instrument: Instrument fixture.
        source: The state the veto arrives in.
    """
    vetoed = transition(_order(instrument, source), OrderState.VETOED)
    assert vetoed.state is OrderState.VETOED
    assert vetoed.is_terminal


def test_a_veto_is_distinguishable_from_a_venue_rejection() -> None:
    """``VETOED`` and ``REJECTED`` have disjoint predecessors, by design.

    This is the whole reason ADR-0010 chose Option 1B over routing vetoes to the
    existing REJECTED. Conflating them would make "how often did Risk veto?" a
    join against ``risk_events`` rather than a query over order state, on a
    platform whose central claim is that the veto is independent and auditable.
    A REJECTED order says the venue declined; a VETOED order says we did.
    """
    veto_predecessors = {
        source
        for source, targets in LEGAL_TRANSITIONS.items()
        if OrderState.VETOED in targets
    }
    rejection_predecessors = {
        source
        for source, targets in LEGAL_TRANSITIONS.items()
        if OrderState.REJECTED in targets
    }

    assert veto_predecessors == {OrderState.VALIDATED, OrderState.RISK_APPROVED}
    assert rejection_predecessors == {OrderState.SUBMITTED}
    assert not (veto_predecessors & rejection_predecessors), (
        "a state can reach both terminals, so the two refusals are no longer "
        "distinguishable from the order's history alone"
    )


def test_a_submitted_order_cannot_be_vetoed(instrument: Instrument) -> None:
    """Once an order is at the venue, our refusal is no longer the operative fact.

    That path is a cancel, not a veto. Asserted explicitly because it is the
    edge someone would add next without thinking about it.
    """
    with pytest.raises(InvalidOrderStateTransitionError, match="SUBMITTED -> VETOED"):
        transition(_order(instrument, OrderState.SUBMITTED), OrderState.VETOED)


def test_partially_filled_still_has_no_self_loop(instrument: Instrument) -> None:
    """ADR-0010 Gap 2 was deliberately NOT resolved.

    Successive partial fills change the accumulated *quantity*, which is data,
    not state. Encoding that as a transition would invite the FSM to be treated
    as an event log, which it is not. P9.1 adds filled-quantity tracking; if the
    execution runtime then naturally reaches for this transition, the self-loop
    is a one-line change and should be taken at that point.
    """
    with pytest.raises(InvalidOrderStateTransitionError):
        transition(
            _order(instrument, OrderState.PARTIALLY_FILLED),
            OrderState.PARTIALLY_FILLED,
        )


def test_created_cannot_jump_to_filled(instrument: Instrument) -> None:
    """The headline bypass: an order may not skip validation and risk approval."""
    with pytest.raises(InvalidOrderStateTransitionError, match="CREATED -> FILLED"):
        transition(_order(instrument), OrderState.FILLED)


def test_no_path_reaches_submitted_without_risk_approval() -> None:
    """``SUBMITTED`` is reachable only from ``RISK_APPROVED``.

    This is the structural half of the guarantee that no order bypasses the Risk
    Engine (architecture.md 9.1); the runtime half is the standing gate in
    ``tests/architecture/test_no_order_bypasses_risk.py``.
    """
    predecessors = {
        source
        for source, targets in LEGAL_TRANSITIONS.items()
        if OrderState.SUBMITTED in targets
    }
    assert predecessors == {OrderState.RISK_APPROVED}


@given(target=st.sampled_from(ALL_STATES))
def test_transition_never_mutates_its_input(target: OrderState) -> None:
    """The transition function is pure: the input order is unchanged."""
    order = _order(build_instrument(), OrderState.ACKED)
    before = (order.state, order.client_order_id, order.quantity)
    with contextlib.suppress(InvalidOrderStateTransitionError):
        transition(order, target)
    assert (order.state, order.client_order_id, order.quantity) == before


def test_transition_is_deterministic(instrument: Instrument) -> None:
    """Equal inputs produce equal outputs."""
    order = _order(instrument, OrderState.ACKED)
    assert transition(order, OrderState.FILLED) == transition(order, OrderState.FILLED)


def test_every_state_reaches_a_terminal_state() -> None:
    """No state is a dead end short of termination.

    Walks the relation from every state; an unreachable terminal would mean an
    order could become permanently stuck, neither working nor closed.
    """
    for start in ALL_STATES:
        seen: set[OrderState] = set()
        frontier = [start]
        reached_terminal = False
        while frontier:
            current = frontier.pop()
            if current in seen:
                continue
            seen.add(current)
            if current in TERMINAL_STATES:
                reached_terminal = True
            frontier.extend(LEGAL_TRANSITIONS[current])
        assert reached_terminal, f"{start} cannot reach a terminal state"


# --- Order invariants -------------------------------------------------------


def test_limit_order_requires_a_price(instrument: Instrument) -> None:
    """A limit order without a limit price is meaningless."""
    with pytest.raises(InvariantViolationError, match="limit_price"):
        Order(
            client_order_id=ClientOrderId("c"),
            instrument=instrument,
            side=OrderSide.BUY,
            quantity=Decimal("1"),
            order_type=OrderType.LIMIT,
            time_in_force=TimeInForce.DAY,
        )


def test_market_order_rejects_a_price(instrument: Instrument) -> None:
    """A priced market order is ambiguous about whether the price binds."""
    with pytest.raises(InvariantViolationError, match="MARKET"):
        Order(
            client_order_id=ClientOrderId("c"),
            instrument=instrument,
            side=OrderSide.BUY,
            quantity=Decimal("1"),
            order_type=OrderType.MARKET,
            time_in_force=TimeInForce.DAY,
            limit_price=Money.of("10", Currency.USD),
        )


@pytest.mark.parametrize("quantity", [Decimal(0), Decimal(-1)])
def test_non_positive_quantity_is_rejected(
    instrument: Instrument, quantity: Decimal
) -> None:
    """Direction is carried by ``side``, so quantity is strictly positive."""
    with pytest.raises(InvariantViolationError):
        _replace_quantity(instrument, quantity)


def test_float_quantity_is_rejected(instrument: Instrument) -> None:
    """Quantities are checked against lot-size divisibility, which floats break."""
    with pytest.raises(FloatPrecisionError):
        _replace_quantity(instrument, cast("Decimal", 100.0))


def _replace_quantity(instrument: Instrument, quantity: Decimal) -> Order:
    """Build an order with a given quantity, for invariant tests.

    Args:
        instrument: The instrument to trade.
        quantity: The quantity to attempt.

    Returns:
        The constructed order, if the quantity is valid.
    """
    return Order(
        client_order_id=ClientOrderId("c"),
        instrument=instrument,
        side=OrderSide.BUY,
        quantity=quantity,
        order_type=OrderType.MARKET,
        time_in_force=TimeInForce.DAY,
    )


def test_non_decimal_quantity_is_rejected(instrument: Instrument) -> None:
    """A string quantity is rejected rather than parsed on the caller's behalf."""
    with pytest.raises(InvariantViolationError, match="Decimal"):
        _replace_quantity(instrument, cast("Decimal", "100"))


@pytest.mark.parametrize("state", sorted(TERMINAL_STATES))
def test_is_terminal_is_true_for_terminal_states(
    instrument: Instrument, state: OrderState
) -> None:
    """``is_terminal`` agrees with the transition relation."""
    assert _order(instrument, state).is_terminal


@pytest.mark.parametrize("state", sorted(set(OrderState) - TERMINAL_STATES))
def test_is_terminal_is_false_for_working_states(
    instrument: Instrument, state: OrderState
) -> None:
    """A working order is not terminal."""
    assert not _order(instrument, state).is_terminal


def test_order_rejects_attribute_assignment(instrument: Instrument) -> None:
    """Frozen: state changes go through ``transition``, never assignment."""
    order = _order(instrument)
    with pytest.raises(AttributeError):
        set_attribute(order, "state", OrderState.FILLED)


def test_order_rejects_attribute_injection(instrument: Instrument) -> None:
    """Slotted: no new attribute can be attached."""
    order = _order(instrument)
    with pytest.raises(IMMUTABILITY_ERRORS):
        set_attribute(order, "sneaky", "value")
    assert not hasattr(order, "sneaky")


# --- Deterministic client order ids -----------------------------------------


def test_client_order_id_is_deterministic() -> None:
    """Identical identities produce identical ids."""
    assert derive_client_order_id(_identity()) == derive_client_order_id(_identity())


def test_client_order_id_is_stable_across_processes() -> None:
    """A golden digest pins the derivation.

    This value was computed in a different process. It guards two things at once:
    that the derivation uses no process-local state such as the randomised
    ``hash`` seed, and that a future refactor cannot silently change ids — which
    would break idempotent retries against a live venue (architecture.md 10.2).
    """
    assert derive_client_order_id(_identity()) == (
        "d6a39d8e0b8e8e2b3bce432403524af056cffd5a8efd56691712fe5e436c82f4"
    )


def _altered_identities() -> list[tuple[str, OrderIdentity]]:
    """Build one variant per identifying field.

    Constructed with explicit keyword arguments rather than a name-to-value
    mapping so that every variant stays type-checked.

    Returns:
        Pairs of field name and the identity differing only in that field.
    """
    base = _identity()
    return [
        ("strategy_id", dataclasses.replace(base, strategy_id="momentum-v2")),
        ("side", dataclasses.replace(base, side=OrderSide.SELL)),
        ("quantity", dataclasses.replace(base, quantity=Decimal("101"))),
        ("order_type", dataclasses.replace(base, order_type=OrderType.STOP_LIMIT)),
        ("sequence", dataclasses.replace(base, sequence=2)),
        ("limit_price", dataclasses.replace(base, limit_price=None)),
    ]


_ALTERATIONS = _altered_identities()


@pytest.mark.parametrize(
    ("field_name", "altered"), _ALTERATIONS, ids=[name for name, _ in _ALTERATIONS]
)
def test_differing_identities_produce_differing_ids(
    field_name: str, altered: OrderIdentity
) -> None:
    """Any change to an identifying field yields a different id."""
    assert derive_client_order_id(altered) != derive_client_order_id(_identity()), (
        f"changing {field_name} did not change the client_order_id, so two "
        f"different orders would collide at the venue"
    )


def test_trailing_zeros_do_not_change_the_id() -> None:
    """``100`` and ``100.00`` are the same quantity and must share an id.

    Otherwise a retry written with different trailing zeros would mint a second
    order at the venue rather than being deduplicated.
    """
    baseline = _identity()
    padded = dataclasses.replace(baseline, quantity=Decimal("100.00"))
    assert derive_client_order_id(padded) == derive_client_order_id(baseline)


def test_client_order_id_requires_utc_decision_ts() -> None:
    """A naive decision timestamp has no defined instant and is rejected."""
    naive_ts = datetime(2026, 1, 15, 14, 30)
    naive = dataclasses.replace(_identity(), decision_ts=naive_ts)
    with pytest.raises(InvariantViolationError):
        derive_client_order_id(naive)
