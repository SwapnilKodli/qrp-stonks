"""Crash recovery: rebuild the book from the journal, and name the orphans.

`architecture.md` §10.2: *"crash recovery from the event log; orphaned-order
detection; broker-disconnect handling with safe re-sync before resuming."*

:func:`recover` is a **pure fold** over the journal. It reads no clock, mints no
identifier, calls no port and re-submits nothing — replaying a journal twice
yields the identical book, which is what makes it safe to run on every start
rather than only after a crash. A recovery routine that could act is a recovery
routine nobody dares run.

What an orphan is
-----------------

An **orphan** is an order the journal shows us starting and never shows us
finishing. The runtime writes before it acts (see
:mod:`qrp.execution.manager`), so the log distinguishes two shapes:

* ``ORDER_SUBMITTED`` with nothing after it — the order was handed to the venue
  and we crashed before learning the outcome. **It may be working right now.**
  This is the dangerous one: the position may exist and the book does not know.
* ``ORDER_CREATED`` or ``ORDER_VALIDATED`` with nothing after — we crashed before
  Risk ruled, or between ruling and submitting. Nothing reached a venue, so
  nothing is at risk; the order is simply abandoned.

Both are reported, and **neither is resolved here.** Resolving the first means
asking the venue what it holds, which is
:func:`~qrp.execution.reconciliation.reconcile`'s job and needs a broker. This
module says what it found and stops, because the alternative — assuming an
un-acked order died — is the assumption that loses money quietly.

Journalled and not done, versus done and not journalled
--------------------------------------------------------

The asymmetry is the design. A crash **between the write and the act** leaves an
entry describing something that may not have happened: recovery flags it, the
venue is asked, and the truth is recoverable. A crash **between the act and the
write** would leave an order at a venue that nothing in the log mentions — an
orphan nothing can even name. Writing first is what makes the first case the only
case.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal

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
from qrp.execution.journal import EventKind, JournalEntry
from qrp.execution.lifecycle import ManagedOrder

#: Events after which an order's fate is known, so silence following one is not
#: an orphan. A terminal state and an acknowledgement both mean the venue has
#: told us something; everything else means we are still waiting.
_SETTLED_EVENTS: frozenset[EventKind] = frozenset(
    {
        EventKind.ORDER_ACKED,
        EventKind.FILL_APPLIED,
        EventKind.ORDER_REJECTED,
        EventKind.ORDER_CANCELLED,
        EventKind.RISK_VETOED,
    }
)


@dataclass(frozen=True, slots=True)
class Orphan:
    """An order the journal starts and never finishes.

    Attributes:
        client_order_id: Which order.
        state: Where the rebuilt order stopped.
        last_event: The last thing the journal recorded about it.
        reached_the_venue: Whether it was submitted before the crash. **This is
            the field an operator reads first**: an orphan that reached a venue
            may be working, and one that did not cannot be.
        guidance: What to do, in words, because an alert nobody can act on is an
            alert somebody silences.
    """

    client_order_id: str
    state: OrderState
    last_event: EventKind
    reached_the_venue: bool
    guidance: str


@dataclass(frozen=True, slots=True)
class RecoveredBook:
    """Everything a restarted runtime knows before it talks to anyone.

    Attributes:
        orders: The rebuilt book, by client order id.
        orphans: Orders whose fate the journal does not record.
        entries_replayed: How many journal entries were folded. Reported so a
            recovery over an empty or truncated log is visible rather than
            reported as a clean start.
    """

    orders: Mapping[str, ManagedOrder]
    orphans: tuple[Orphan, ...]
    entries_replayed: int

    @property
    def is_safe_to_resume(self) -> bool:
        """Return whether trading may resume without asking the venue anything.

        `architecture.md` §10.2 requires *"safe re-sync before resuming"*. The
        only safe case is the one where nothing was left in flight.

        Returns:
            ``True`` only when no orphan reached a venue.
        """
        return not any(orphan.reached_the_venue for orphan in self.orphans)


def recover(entries: Iterable[JournalEntry]) -> RecoveredBook:
    """Rebuild the order book from the journal and report what is unfinished.

    Args:
        entries: The journal, oldest first. Already chain-verified by
            :func:`~qrp.execution.journal.read_journal`; this function trusts the
            content and re-derives only the book.

    Returns:
        The rebuilt book and its orphans.

    Raises:
        InvariantViolationError: If an entry refers to an order the journal never
            created. A log that describes a fill for an order it never opened is
            not a log this runtime wrote, and folding it would invent an order.
    """
    orders: dict[str, ManagedOrder] = {}
    last_event: dict[str, EventKind] = {}
    submitted: set[str] = set()
    replayed = 0
    for entry in entries:
        replayed += 1
        if entry.kind is EventKind.ORDER_CREATED:
            orders[entry.client_order_id] = ManagedOrder(order=_rebuild_order(entry))
            last_event[entry.client_order_id] = entry.kind
            continue
        managed = orders.get(entry.client_order_id)
        if managed is None:
            raise InvariantViolationError(
                f"the journal records {entry.kind.value} at position "
                f"{entry.sequence} for order {entry.client_order_id}, which it "
                f"never created. Recovery folds the log in order, so an event "
                f"before its order means the log is truncated at the front or is "
                f"not this runtime's. Inventing the order would rebuild a book "
                f"from a shape nobody wrote."
            )
        orders[entry.client_order_id] = _apply(managed, entry)
        last_event[entry.client_order_id] = entry.kind
        if entry.kind is EventKind.ORDER_SUBMITTED:
            submitted.add(entry.client_order_id)
    return RecoveredBook(
        orders=orders,
        orphans=_orphans(orders, last_event, submitted),
        entries_replayed=replayed,
    )


def _apply(managed: ManagedOrder, entry: JournalEntry) -> ManagedOrder:
    """Fold one entry onto an order.

    Args:
        managed: The order so far.
        entry: What happened next.

    Returns:
        The order after the event.
    """
    if entry.kind is EventKind.ORDER_VALIDATED:
        return managed.advance(OrderState.VALIDATED)
    if entry.kind is EventKind.RISK_APPROVED:
        return managed.advance(OrderState.RISK_APPROVED)
    if entry.kind is EventKind.RISK_VETOED:
        return managed.advance(OrderState.VETOED)
    if entry.kind is EventKind.ORDER_SUBMITTED:
        return managed.advance(OrderState.SUBMITTED)
    if entry.kind is EventKind.ORDER_ACKED:
        return managed.advance(OrderState.ACKED)
    if entry.kind is EventKind.FILL_APPLIED:
        return managed.apply_fill(Decimal(entry.payload["quantity"]))
    if entry.kind is EventKind.ORDER_REJECTED:
        return managed.advance(OrderState.REJECTED)
    if entry.kind is EventKind.ORDER_CANCELLED:
        return managed.advance(OrderState.CANCELLED)
    # ORDER_CREATED is handled by the caller, which is the only kind that has no
    # predecessor to fold onto. Reaching here means a member was added to
    # EventKind without a fold rule, and guessing at one would silently drop the
    # event from every recovered book.
    raise InvariantViolationError(
        f"recovery has no fold rule for {entry.kind.value}. A journal event this "
        f"function does not understand cannot be skipped: the book it rebuilds "
        f"would be missing whatever the event recorded, and would look complete."
    )


def _orphans(
    orders: Mapping[str, ManagedOrder],
    last_event: Mapping[str, EventKind],
    submitted: frozenset[str] | set[str],
) -> tuple[Orphan, ...]:
    """Return the orders whose fate the journal does not record.

    Args:
        orders: The rebuilt book.
        last_event: The last event recorded per order.
        submitted: Which orders reached the venue before the log ended.

    Returns:
        The orphans, sorted by client order id so the report is stable across
        processes — the ordering lesson P8.1d recorded.
    """
    found: list[Orphan] = []
    for client_order_id in sorted(orders):
        managed = orders[client_order_id]
        if managed.is_terminal:
            continue
        kind = last_event[client_order_id]
        if kind in _SETTLED_EVENTS:
            continue
        reached = client_order_id in submitted
        found.append(
            Orphan(
                client_order_id=client_order_id,
                state=managed.state,
                last_event=kind,
                reached_the_venue=reached,
                guidance=(
                    "SUBMITTED with no acknowledgement in the journal. This order "
                    "MAY BE WORKING AT THE VENUE RIGHT NOW. Do not resume trading "
                    "until the broker's open orders have been read and reconciled "
                    "against this book; do not assume it died."
                    if reached
                    else (
                        "abandoned before submission -- nothing reached a venue, "
                        "so no position can exist. Safe to leave; re-place the "
                        "intent if it is still wanted, which will mint the same "
                        "client order id."
                    )
                ),
            )
        )
    return tuple(found)


def _rebuild_order(entry: JournalEntry) -> Order:
    """Rebuild an order from its ``ORDER_CREATED`` payload.

    Args:
        entry: The creation entry.

    Returns:
        The order, in ``CREATED``.
    """
    payload = entry.payload
    price = payload["limit_price"]
    currency = Currency(payload["currency"])
    return Order(
        client_order_id=ClientOrderId(entry.client_order_id),
        instrument=Instrument(
            figi=InstrumentId(payload["figi"]),
            symbol=payload["symbol"],
            asset_class=AssetClass(payload["asset_class"]),
            currency=currency,
            tick_size=Decimal(payload["tick_size"]),
            lot_size=Decimal(payload["lot_size"]),
        ),
        side=OrderSide(payload["side"]),
        quantity=Decimal(payload["quantity"]),
        order_type=OrderType(payload["order_type"]),
        time_in_force=TimeInForce(payload["time_in_force"]),
        limit_price=None if price == "" else Money.of(Decimal(price), currency),
    )
