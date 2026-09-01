"""Reconciliation against a real counterparty's view -- it reports, never repairs.

U2.6. P9.1 built :func:`~qrp.execution.reconciliation.reconcile` and proved it
against fault-injecting doubles this repository wrote. Alpaca is the first
counterparty it compares against that this repository did not write, and nothing
about the comparison changes: neither side is authoritative, every divergence
carries both beliefs and an operator action, and no state is altered.

The policy was decided before there was a counterparty to be tempted by, which
is the only time such a policy is decidable. `architecture.md` §10.2 requires
safe re-sync before resuming, and a runtime that resumed over a divergence would
have decided the divergence did not matter.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from qrp.core.order import (
    ClientOrderId,
    Order,
    OrderSide,
    OrderState,
    OrderType,
    TimeInForce,
)
from qrp.execution.lifecycle import ManagedOrder
from qrp.execution.reconciliation import (
    DivergenceKind,
    read_broker_orders,
    reconcile,
)
from qrp.paper.account import AlpacaPaperAccount, VenueBook
from qrp.paper.transport import ContentShapeError, PaperVenueError, VenueResponse
from tests.paper.conftest import AAPL, FixtureTransport, accepting_transport, fixture

#: The client order id the recorded open-order carries. A real one, minted by
#: this platform on 2026-09-01 and echoed back by the venue.
FIXTURE_ORDER_ID = "8f77a52468a2da01fddfae97c98b57b80c77eed82880f61e3e6b62e40f277fc0"


def account(transport: FixtureTransport | None = None) -> AlpacaPaperAccount:
    """Build the account adapter over a fixture-backed transport.

    Args:
        transport: The transport. Defaults to one answering from recordings.

    Returns:
        The adapter.
    """
    return AlpacaPaperAccount(
        transport=accepting_transport() if transport is None else transport,
        instruments={"AAPL": AAPL},
    )


def ours(
    client_order_id: str = FIXTURE_ORDER_ID,
    quantity: str = "1",
    state: OrderState = OrderState.ACKED,
) -> ManagedOrder:
    """Build this platform's view of one working order.

    Args:
        client_order_id: The deterministic id.
        quantity: The order quantity.
        state: Our belief about its lifecycle state.

    Returns:
        The managed order.
    """
    return ManagedOrder(
        order=Order(
            client_order_id=ClientOrderId(client_order_id),
            instrument=AAPL,
            side=OrderSide.BUY,
            quantity=Decimal(quantity),
            order_type=OrderType.MARKET,
            time_in_force=TimeInForce.DAY,
            state=state,
        )
    )


# --- the venue's view, read as domain values ---------------------------------


def test_the_venues_open_orders_arrive_as_platform_orders() -> None:
    """Read through ``BrokerPort``, so reconciliation compares like with like."""
    working = account().open_orders()

    assert len(working) == 1
    assert working[0].client_order_id == FIXTURE_ORDER_ID
    assert working[0].instrument is AAPL
    assert working[0].side is OrderSide.BUY
    assert working[0].state is OrderState.ACKED


def test_the_account_adapter_is_read_through_the_broker_port() -> None:
    """P9.1's own seam accepts it: no paper-specific reader was added."""
    assert read_broker_orders(account())[0].client_order_id == FIXTURE_ORDER_ID


def test_positions_carry_the_venues_own_valuation_unparsed() -> None:
    """A quoted valuation is not a domain price, and U3 owns that conversion."""
    book = account().positions()

    assert isinstance(book, VenueBook)
    assert book.positions[0].symbol == "AAPL"
    assert book.positions[0].quantity == Decimal(4)
    assert book.equity


def test_an_unknown_symbol_at_the_venue_is_loud_not_skipped() -> None:
    """The most dangerous divergence there is, and it must not be droppable.

    An order working at the venue that nothing here can identify means capital
    is committed and no risk control is sizing against it. Skipping the row
    would report a clean book over exactly that.
    """
    transport = accepting_transport()
    rows = json.loads(fixture("open_orders.fixture.json"))
    rows[0]["symbol"] = "TSLA"
    transport.responses[("GET", "/v2/orders")] = VenueResponse(
        status=200, body=json.dumps(rows).encode("utf-8")
    )

    with pytest.raises(PaperVenueError, match="NOT skipped"):
        account(transport).open_orders()


# --- U2.6: the comparison, and what it does when the two disagree ------------


def test_two_agreeing_views_reconcile_clean() -> None:
    """The positive case, so a divergence below is not the only outcome seen."""
    report = reconcile({FIXTURE_ORDER_ID: ours()}, account().open_orders())

    assert report.is_clean
    assert report.alert == ""
    assert (report.ours_checked, report.theirs_checked) == (1, 1)


def test_an_order_only_the_venue_holds_is_reported_and_not_adopted() -> None:
    """Adopting it would put a position through no veto at all."""
    report = reconcile({"a" * 64: ours("a" * 64)}, account().open_orders())

    kinds = {divergence.kind for divergence in report.divergences}
    assert DivergenceKind.UNKNOWN_AT_VENUE in kinds
    assert DivergenceKind.MISSING_AT_VENUE in kinds
    assert not report.is_clean


def test_a_quantity_disagreement_is_reported_with_both_beliefs() -> None:
    """Neither number wins, and both are in the alert a human reads."""
    report = reconcile({FIXTURE_ORDER_ID: ours(quantity="7")}, account().open_orders())

    assert not report.is_clean
    assert "quantity 7" in report.alert
    assert "quantity 1" in report.alert
    assert "NEITHER SIDE IS AUTHORITATIVE AND NOTHING HAS BEEN CHANGED" in report.alert


def test_reconciliation_changes_nothing_on_either_side() -> None:
    """No repair, and no request made in the course of reporting one.

    Asserted on the transport's call log: an auto-repair would have to reach the
    venue, and reaching it is visible here whatever the code claims.
    """
    transport = accepting_transport()
    reader = account(transport)
    working = reader.open_orders()
    before = list(transport.calls)
    book = {FIXTURE_ORDER_ID: ours(quantity="7")}

    report = reconcile(book, working)

    assert not report.is_clean
    assert transport.calls == before, "reconciliation reached the venue"
    assert book[FIXTURE_ORDER_ID].order.quantity == Decimal(7), "our book was edited"
    assert working[0].quantity == Decimal(1), "their view was edited"


def test_every_divergence_states_why_neither_side_wins() -> None:
    """A divergence with no stated reason invites the next reader to resolve it."""
    report = reconcile({"a" * 64: ours("a" * 64)}, account().open_orders())

    for divergence in report.divergences:
        assert divergence.why_neither_wins.strip()
        assert divergence.operator_action.strip()


# --- reading one order back by the id this platform minted -------------------


def test_an_order_is_readable_by_the_id_this_platform_minted() -> None:
    """The only identifier both sides hold without a lookup table."""
    read = account().order_by_client_id(FIXTURE_ORDER_ID)

    assert read["symbol"] == "AAPL"


def test_an_order_the_venue_does_not_hold_is_refused_not_defaulted() -> None:
    """The id is deterministic, so absence is a finding rather than a miss."""
    transport = accepting_transport()
    transport.responses[("GET", "/v2/orders:by_client_order_id")] = VenueResponse(
        status=404, body=b'{"message":"order not found"}'
    )

    with pytest.raises(PaperVenueError, match="not a lookup failure"):
        account(transport).order_by_client_id(FIXTURE_ORDER_ID)


# --- a status code is not evidence of content --------------------------------


def test_an_html_page_behind_a_200_is_refused() -> None:
    """The shape the M-DATA.1 survey found BSE returning."""
    transport = accepting_transport()
    transport.responses[("GET", "/v2/orders")] = VenueResponse(
        status=200, body=b"<!DOCTYPE html><html><body>Gateway</body></html>"
    )

    with pytest.raises(ContentShapeError) as caught:
        account(transport).open_orders()

    assert caught.value.kind == "html"


def test_an_empty_body_behind_a_200_is_refused() -> None:
    """A 200 with no bytes is a failed transfer, not an empty order book."""
    transport = accepting_transport()
    transport.responses[("GET", "/v2/orders")] = VenueResponse(status=200, body=b"")

    with pytest.raises(ContentShapeError) as caught:
        account(transport).open_orders()

    assert caught.value.kind == "empty"


def test_a_truncated_body_is_refused() -> None:
    """Half an order book parses, which is why the shape is checked first."""
    transport = accepting_transport()
    transport.responses[("GET", "/v2/orders")] = VenueResponse(
        status=200, body=b'[{"symbol": "AAPL", "qty"'
    )

    with pytest.raises(ContentShapeError) as caught:
        account(transport).open_orders()

    assert caught.value.kind == "malformed"
