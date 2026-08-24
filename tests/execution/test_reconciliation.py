"""Reconciliation reports and does not repair. Both directions of divergence."""

from __future__ import annotations

import dataclasses
import inspect
from decimal import Decimal

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.core.order import Order, OrderState
from qrp.execution import (
    WORKING_STATES,
    Divergence,
    DivergenceKind,
    ManagedOrder,
    OrderManager,
    ReconciliationReport,
    read_broker_orders,
    reconcile,
    working_orders,
)
from qrp.risk.limits import BookState
from tests.execution.conftest import CountingPort, intent, order_from, risk_gate


def working(state: OrderState, quantity: int = 100, sequence: int = 0) -> Order:
    """Return an order in a chosen state, constructed directly.

    Args:
        state: The state.
        quantity: The size.
        sequence: The disambiguating counter.

    Returns:
        The order.
    """
    return dataclasses.replace(
        order_from(intent(quantity=quantity, sequence=sequence)), state=state
    )


def book(*orders: Order) -> dict[str, ManagedOrder]:
    """Return an order book from orders.

    Args:
        orders: The orders.

    Returns:
        The book, by client order id.
    """
    return {order.client_order_id: ManagedOrder(order=order) for order in orders}


def test_agreement_produces_a_clean_report() -> None:
    """The positive control, without which every divergence below proves nothing."""
    order = working(OrderState.ACKED)

    report = reconcile(book(order), (order,))

    assert report.is_clean
    assert report.alert == ""
    assert report.ours_checked == 1
    assert report.theirs_checked == 1


def test_an_order_only_the_broker_knows_is_the_most_dangerous_divergence() -> None:
    """Capital is committed and nothing here is sizing against it."""
    theirs = working(OrderState.ACKED)

    report = reconcile(book(working(OrderState.ACKED, sequence=1)), (theirs,))

    kinds = [divergence.kind for divergence in report.divergences]
    assert DivergenceKind.UNKNOWN_AT_VENUE in kinds
    unknown = next(
        item
        for item in report.divergences
        if item.kind is DivergenceKind.UNKNOWN_AT_VENUE
    )
    assert "never risk-approved" in unknown.why_neither_wins
    assert unknown.operator_action


def test_an_order_only_we_believe_in_is_reported_both_ways() -> None:
    """It may have filled with the report lost, or it may never have arrived."""
    mine = working(OrderState.SUBMITTED)

    report = reconcile(book(mine), ())

    assert not report.is_clean
    missing = report.divergences[0]
    assert missing.kind is DivergenceKind.MISSING_AT_VENUE
    assert "opposite actions" in missing.why_neither_wins


def test_a_quantity_mismatch_is_reported_as_an_id_problem() -> None:
    """The id derives from quantity, so two of them cannot both be ours."""
    mine = working(OrderState.ACKED, quantity=100)
    theirs = dataclasses.replace(mine, quantity=Decimal(90))

    report = reconcile(book(mine), (theirs,))

    kinds = {divergence.kind for divergence in report.divergences}
    assert DivergenceKind.QUANTITY_MISMATCH in kinds


def test_a_state_mismatch_is_reported_as_possibly_a_race() -> None:
    """One of the two readings is benign and the log cannot say which."""
    mine = working(OrderState.ACKED)
    theirs = dataclasses.replace(mine, state=OrderState.PARTIALLY_FILLED)

    report = reconcile(book(mine), (theirs,))

    mismatch = next(
        item
        for item in report.divergences
        if item.kind is DivergenceKind.STATE_MISMATCH
    )
    assert "race" in mismatch.operator_action


def test_nothing_is_changed_by_a_reconciliation_pass() -> None:
    """**The policy.** Neither side wins, so neither side is written to."""
    mine = working(OrderState.SUBMITTED)
    ours = book(mine)
    snapshot = dict(ours)

    reconcile(ours, ())

    assert ours == snapshot
    assert ours[mine.client_order_id].state is OrderState.SUBMITTED


def test_the_module_offers_no_resolution_function() -> None:
    """The absence is the guarantee, and it is asserted rather than trusted."""
    import qrp.execution.reconciliation as module

    offered = {
        name
        for name in dir(module)
        if not name.startswith("_") and callable(getattr(module, name))
    }
    forbidden = {
        "resolve",
        "repair",
        "apply",
        "adopt",
        "trust_broker",
        "trust_internal",
        "auto_reconcile",
        "fix",
    }

    assert not offered & forbidden, sorted(offered & forbidden)


def test_the_report_carries_no_writable_surface() -> None:
    """A report that could be edited into cleanliness is not a report."""
    report = reconcile(book(working(OrderState.SUBMITTED)), ())
    assign = setattr

    with pytest.raises(dataclasses.FrozenInstanceError):
        assign(report, "divergences", ())
    assert isinstance(ReconciliationReport.is_clean, property)
    assert ReconciliationReport.is_clean.fset is None


def test_the_alert_names_every_divergence_and_says_nothing_is_authoritative() -> None:
    """An alert nobody can act on is an alert somebody silences."""
    mine = working(OrderState.SUBMITTED)
    theirs = working(OrderState.ACKED, sequence=2)

    alert = reconcile(book(mine), (theirs,)).alert

    assert "NEITHER SIDE IS AUTHORITATIVE" in alert
    assert "NOTHING HAS BEEN CHANGED" in alert
    assert mine.client_order_id in alert
    assert theirs.client_order_id in alert
    assert "action :" in alert


def test_a_divergence_without_a_rationale_cannot_be_constructed() -> None:
    """Otherwise the next reader adds the resolution this module omits."""
    with pytest.raises(InvariantViolationError, match="why_neither_wins"):
        Divergence(
            kind=DivergenceKind.MISSING_AT_VENUE,
            client_order_id="a" * 64,
            ours="working",
            theirs="absent",
            why_neither_wins="  ",
            operator_action="check the venue",
        )


def test_a_divergence_without_an_action_cannot_be_constructed() -> None:
    """The other half of the same requirement."""
    with pytest.raises(InvariantViolationError, match="operator_action"):
        Divergence(
            kind=DivergenceKind.MISSING_AT_VENUE,
            client_order_id="a" * 64,
            ours="working",
            theirs="absent",
            why_neither_wins="both readings are possible",
            operator_action="",
        )


def test_a_pass_over_two_empty_sides_is_refused() -> None:
    """Zero divergences over zero orders is indistinguishable from a clean book."""
    with pytest.raises(InvariantViolationError, match="compared zero orders"):
        reconcile({}, ())


def test_only_working_states_are_compared() -> None:
    """A filled order is not missing from the venue; it is finished."""
    finished = working(OrderState.FILLED)
    live = working(OrderState.ACKED, sequence=1)

    assert set(working_orders(book(finished, live))) == {live.client_order_id}
    assert OrderState.FILLED not in WORKING_STATES
    assert OrderState.VETOED not in WORKING_STATES
    assert (
        frozenset({OrderState.SUBMITTED, OrderState.ACKED, OrderState.PARTIALLY_FILLED})
        == WORKING_STATES
    )


def test_a_submitted_order_counts_as_working() -> None:
    """We handed it over and have not been told otherwise."""
    submitted = working(OrderState.SUBMITTED)

    assert set(working_orders(book(submitted))) == {submitted.client_order_id}


def test_reconciliation_runs_against_the_runtimes_own_book(
    portfolio: BookState,
) -> None:
    """The integration the loop actually performs, end to end.

    Args:
        portfolio: The observed book.
    """
    manager = OrderManager(execution=CountingPort(), risk=risk_gate())
    placement = manager.place(order_from(intent()), portfolio)

    agreeing = reconcile(manager.orders, (placement.order.order,))
    diverging = reconcile(manager.orders, ())

    assert agreeing.is_clean
    assert not diverging.is_clean


def test_the_comparison_function_takes_data_not_a_port() -> None:
    """So the module that reports a divergence never also reaches out to fix one."""
    parameters = inspect.signature(reconcile).parameters

    assert list(parameters) == ["book", "broker_orders"]
    assert "broker" not in parameters


def test_the_broker_read_is_the_one_call_that_reaches_a_venue() -> None:
    """And it returns data, which is all :func:`reconcile` will accept."""

    class StaticBroker:
        """Reports one working order and no positions."""

        def positions(self) -> object:
            """Return nothing meaningful; the port declares it and this does not use it.

            Returns:
                A placeholder.
            """
            return object()

        def open_orders(self) -> tuple[Order, ...]:
            """Return the venue's working orders.

            Returns:
                One order.
            """
            return (working(OrderState.ACKED),)

    orders = read_broker_orders(StaticBroker())

    assert len(orders) == 1
    assert reconcile(book(orders[0]), orders).is_clean
