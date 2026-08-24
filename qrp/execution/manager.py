"""The order runtime: journal, Risk, submit — in that order, and idempotently.

`architecture.md` §9.1: *"The Risk Engine is a separate module with veto
authority, **invoked by the runtime around every order**."* This is that runtime.
Every order it places goes ``CREATED → VALIDATED``, is presented to
:class:`~qrp.core.ports.trading.RiskPort`, and reaches
:class:`~qrp.core.ports.trading.ExecutionPort` only through ``RISK_APPROVED``.
There is no second path, and the standing no-order-bypasses-Risk gate reads this
module to say so.

Journal first, then act
-----------------------

Every step is written to the :class:`~qrp.execution.journal.Journal` **before** it
is attempted. The asymmetry is deliberate: a crash between the write and the act
leaves an entry describing something that may not have happened, which
reconciliation can detect and resolve against the venue; a crash between the act
and the write leaves an order at a venue that nothing in this process knows
about, which it cannot. One of those is recoverable and the other is an orphan.

Idempotency is the id, not a lock
----------------------------------

`architecture.md` §10.2: *"deterministic ``client_order_id``; duplicate submits
are no-ops."* The id comes from
:func:`~qrp.core.order.derive_client_order_id`, a pure function of order content,
so the same intent yields the same id in any process on any machine. A second
:meth:`OrderManager.place` of an order already placed **returns the original
acknowledgement and submits nothing** — the port is never called a second time.

A lock is present, and it is not what provides the guarantee. It closes the
window in which two threads both observe the id as absent; the guarantee itself
is that a submission which does slip through is recognised by the venue as a
duplicate, because :attr:`~qrp.core.ports.trading.OrderAck.is_duplicate` exists
for exactly that. Belt and braces, with the braces named.

**A duplicate is not journalled.** A no-op that appends to the log is not a
no-op, and a replay that saw duplicate submissions would have to decide whether
each one meant anything. The count is available on
:attr:`OrderManager.duplicate_submissions` for operational reporting; it is
deliberately not durable, and that trade-off is recorded in ``docs/execution.md``
rather than left to be discovered.

The veto rate needs no join
----------------------------

`architecture.md` §10.1, quoting ADR-0010: conflating ``VETOED`` with
``REJECTED`` would *"permanently destroy the ability to measure veto rate as a
query over order state rather than a join against ``risk_events``"*.
:meth:`OrderManager.veto_rate` reads :attr:`~qrp.core.order.Order.state` and
nothing else — no risk-event table, no correlation, no second source.
"""

from __future__ import annotations

import threading
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from qrp.core.exceptions import InvariantViolationError
from qrp.core.order import Order, OrderState
from qrp.core.ports._payloads import PortfolioState
from qrp.core.ports.trading import ExecutionPort, OrderAck, RiskPort, RiskVerdict
from qrp.execution.journal import EventKind, InMemoryJournal, Journal
from qrp.execution.lifecycle import ManagedOrder


@dataclass(frozen=True, slots=True)
class ManagedAck:
    """This runtime's acknowledgement, satisfying the port's shape and no more.

    :class:`~qrp.core.ports.trading.OrderAck`'s docstring reserves the concrete
    acknowledgement to P9.1 and permits it to *"carry whatever a venue returns
    provided it still satisfies this Protocol"*. This one carries nothing extra:
    a field the simulated ack does not have is a fact the domain could read in
    one runtime and not another, which is the research-to-production skew the
    shared abstraction exists to prevent.

    It is minted in two places only — when a duplicate submission is short-
    circuited, and when a recovered order is re-placed after a crash. Both are
    genuinely duplicates, so both set the flag truthfully.

    Attributes:
        client_order_id: The order acknowledged.
        is_duplicate: Whether the submission repeated one already accepted.
    """

    client_order_id: str
    is_duplicate: bool


@dataclass(frozen=True, slots=True)
class Placement:
    """The result of placing one order.

    Attributes:
        order: The order after placement, in ``SUBMITTED`` if it reached the
            venue and ``VETOED`` if Risk refused it.
        acknowledgement: The venue's ack, or ``None`` when Risk vetoed and
            nothing was ever submitted. ``None`` here is not an ambiguous result:
            it means no venue was asked.
        was_duplicate: Whether this repeated an order already placed, in which
            case nothing was submitted and the original ack is returned.
        veto_reasons: Why Risk refused, empty when it did not. Required for a
            veto by :class:`~qrp.core.ports.trading.RiskDecision` itself.
    """

    order: ManagedOrder
    acknowledgement: OrderAck | None
    was_duplicate: bool
    veto_reasons: tuple[str, ...]

    @property
    def reached_the_venue(self) -> bool:
        """Return whether the order was actually submitted.

        Returns:
            ``True`` only for a first placement that Risk approved.
        """
        return self.acknowledgement is not None and not self.was_duplicate


class OrderManager:
    """Places orders through Risk, records what it did, and never double-books.

    Attributes:
        journal: Where every step is written before it is attempted.
    """

    __slots__ = (
        "_acks",
        "_duplicates",
        "_execution",
        "_lock",
        "_orders",
        "_risk",
        "journal",
    )

    def __init__(
        self,
        execution: ExecutionPort,
        risk: RiskPort,
        journal: Journal | None = None,
    ) -> None:
        """Build a runtime around one execution port and one risk port.

        Args:
            execution: The single execution abstraction. Identical in backtest,
                paper and live (`architecture.md` §5.2); this runtime cannot tell
                which it holds, and that is the guarantee.
            risk: The independent veto. Not optional, and not defaulted: an
                order path with no risk port is the thing the standing gate
                exists to make impossible.
            journal: Where to record. Defaults to an in-memory journal, which is
                correct for a backtest and **wrong for anything that must
                survive a crash** — pass a
                :class:`~qrp.execution.journal.FileJournal` there.
        """
        self._execution = execution
        self._risk = risk
        self.journal: Journal = journal if journal is not None else InMemoryJournal()
        self._orders: dict[str, ManagedOrder] = {}
        self._acks: dict[str, OrderAck] = {}
        self._duplicates = 0
        self._lock = threading.Lock()

    @property
    def orders(self) -> Mapping[str, ManagedOrder]:
        """Return every order this runtime knows, by client order id.

        Returns:
            A plain ``dict`` copy: a caller holding it cannot mutate the book.
        """
        with self._lock:
            return dict(self._orders)

    @property
    def duplicate_submissions(self) -> int:
        """Return how many placements were recognised as repeats and short-circuited.

        **Not durable.** A duplicate changes nothing, so nothing is journalled
        and this counter resets with the process. See this module's docstring.

        Returns:
            The count since construction.
        """
        return self._duplicates

    def place(self, order: Order, portfolio: PortfolioState) -> Placement:
        """Validate, present to Risk, and submit — or refuse, or short-circuit.

        Args:
            order: The order to place. Must be in
                :attr:`~qrp.core.order.OrderState.CREATED`; an order already
                advanced arrived from somewhere this runtime did not put it.
            portfolio: The book Risk rules against.

        Returns:
            The placement, including whether the venue was reached at all.

        Raises:
            InvariantViolationError: If the order is not ``CREATED``.
        """
        if order.state is not OrderState.CREATED:
            raise InvariantViolationError(
                f"order {order.client_order_id} arrived at the runtime already "
                f"{order.state.value}. ARCHITECTURE.md 10.1 starts every order at "
                f"CREATED, and an order that has advanced elsewhere has taken a "
                f"path this runtime did not journal -- so its history is not in "
                f"the log recovery would rebuild from."
            )
        with self._lock:
            existing = self._orders.get(order.client_order_id)
            if existing is not None:
                self._duplicates += 1
                return Placement(
                    order=existing,
                    acknowledgement=self._acks.get(
                        order.client_order_id,
                        ManagedAck(
                            client_order_id=order.client_order_id, is_duplicate=True
                        ),
                    ),
                    was_duplicate=True,
                    veto_reasons=(),
                )
            managed = ManagedOrder(order=order)
            self._orders[order.client_order_id] = managed
            self.journal.append(
                EventKind.ORDER_CREATED,
                order.client_order_id,
                _order_payload(order),
            )
            managed = self._advance(managed, OrderState.VALIDATED)
            self.journal.append(EventKind.ORDER_VALIDATED, order.client_order_id, {})

            decision = self._risk.evaluate((managed.order,), portfolio)
            if decision.verdict is RiskVerdict.VETOED:
                self.journal.append(
                    EventKind.RISK_VETOED,
                    order.client_order_id,
                    {"reasons": " | ".join(decision.reasons)},
                )
                vetoed = self._advance(managed, OrderState.VETOED)
                return Placement(
                    order=vetoed,
                    acknowledgement=None,
                    was_duplicate=False,
                    veto_reasons=decision.reasons,
                )

            self.journal.append(EventKind.RISK_APPROVED, order.client_order_id, {})
            approved = self._advance(managed, OrderState.RISK_APPROVED)
            # Journalled BEFORE the call, so a crash inside the venue's handling
            # leaves a record reconciliation can act on rather than an orphan.
            self.journal.append(EventKind.ORDER_SUBMITTED, order.client_order_id, {})
            acknowledgement = self._execution.submit(approved.order)
            self._acks[order.client_order_id] = acknowledgement
            submitted = self._advance(approved, OrderState.SUBMITTED)
            return Placement(
                order=submitted,
                acknowledgement=acknowledgement,
                was_duplicate=acknowledgement.is_duplicate,
                veto_reasons=(),
            )

    def acknowledge(self, client_order_id: str) -> ManagedOrder:
        """Record that the venue acknowledged a submitted order.

        Args:
            client_order_id: Which order.

        Returns:
            The order in ``ACKED``.

        Raises:
            InvariantViolationError: If the order is unknown.
            InvalidOrderStateTransitionError: If it is not ``SUBMITTED``.
        """
        with self._lock:
            managed = self._require(client_order_id)
            self.journal.append(EventKind.ORDER_ACKED, client_order_id, {})
            return self._advance(managed, OrderState.ACKED)

    def record_fill(self, client_order_id: str, quantity: Decimal) -> ManagedOrder:
        """Apply one execution report.

        Every fill is journalled, including the many that change no state.
        ADR-0010: the FSM is not an event log, and this is the log.

        Args:
            client_order_id: Which order.
            quantity: The executed quantity.

        Returns:
            The order after the fill.

        Raises:
            InvariantViolationError: If the order is unknown, or if the fill is
                invalid for its state or would over-fill it.
        """
        with self._lock:
            managed = self._require(client_order_id)
            self.journal.append(
                EventKind.FILL_APPLIED, client_order_id, {"quantity": str(quantity)}
            )
            filled = managed.apply_fill(quantity)
            self._orders[client_order_id] = filled
            return filled

    def reject(self, client_order_id: str, reason: str) -> ManagedOrder:
        """Record that the **venue** declined the order.

        Not a veto. `architecture.md` §10.1: a ``REJECTED`` order says the venue
        declined; a ``VETOED`` order says we did.

        Args:
            client_order_id: Which order.
            reason: What the venue said. Required and non-blank — a rejection
                nobody can explain cannot be acted on.

        Returns:
            The order in ``REJECTED``.

        Raises:
            InvariantViolationError: If the order is unknown or the reason blank.
        """
        if not reason.strip():
            raise InvariantViolationError(
                f"the venue's rejection of {client_order_id} carries no reason. A "
                f"rejection with no stated cause cannot be distinguished from a "
                f"connectivity failure, and the two call for opposite responses."
            )
        with self._lock:
            managed = self._require(client_order_id)
            self.journal.append(
                EventKind.ORDER_REJECTED, client_order_id, {"reason": reason}
            )
            return self._advance(managed, OrderState.REJECTED)

    def cancel(self, client_order_id: str) -> ManagedOrder:
        """Cancel a working order at the venue.

        Args:
            client_order_id: Which order.

        Returns:
            The order in ``CANCELLED``.

        Raises:
            InvariantViolationError: If the order is unknown.
            InvalidOrderStateTransitionError: If it is not cancellable.
        """
        with self._lock:
            managed = self._require(client_order_id)
            self.journal.append(EventKind.ORDER_CANCELLED, client_order_id, {})
            self._execution.cancel(client_order_id)
            return self._advance(managed, OrderState.CANCELLED)

    def veto_rate(self) -> Decimal:
        """Return the share of orders **we** refused, from order state alone.

        No join. No ``risk_events`` table, no correlation against a second
        source: the query is a count over
        :attr:`~qrp.core.order.Order.state`, which is precisely the capability
        ADR-0010 refused to trade away by routing vetoes to ``REJECTED``.

        Returns:
            Vetoed orders over all orders placed, or zero when none were.
        """
        with self._lock:
            if not self._orders:
                return Decimal(0)
            vetoed = sum(
                1
                for managed in self._orders.values()
                if managed.state is OrderState.VETOED
            )
            return Decimal(vetoed) / Decimal(len(self._orders))

    def rejection_rate(self) -> Decimal:
        """Return the share the **venue** declined, from order state alone.

        The other half of the distinction, and the reason it is worth keeping:
        a rising veto rate and a rising rejection rate call for entirely
        different responses, and a system that conflated them would show one
        number moving.

        Returns:
            Rejected orders over all orders placed, or zero when none were.
        """
        with self._lock:
            if not self._orders:
                return Decimal(0)
            rejected = sum(
                1
                for managed in self._orders.values()
                if managed.state is OrderState.REJECTED
            )
            return Decimal(rejected) / Decimal(len(self._orders))

    def _require(self, client_order_id: str) -> ManagedOrder:
        """Return a known order or refuse.

        Args:
            client_order_id: Which order.

        Returns:
            The managed order.

        Raises:
            InvariantViolationError: If this runtime never placed it.
        """
        managed = self._orders.get(client_order_id)
        if managed is None:
            raise InvariantViolationError(
                f"this runtime has no record of order {client_order_id}. An "
                f"execution report for an unknown order is either an orphan from "
                f"a previous process -- recover from the journal before resuming "
                f"-- or a message for somebody else's book. It is never something "
                f"to apply on the assumption that it belongs here."
            )
        return managed

    def _advance(self, managed: ManagedOrder, to_state: OrderState) -> ManagedOrder:
        """Advance an order and store the result.

        Args:
            managed: The order.
            to_state: Where to move it.

        Returns:
            The advanced order.
        """
        advanced = managed.advance(to_state)
        self._orders[advanced.client_order_id] = advanced
        return advanced


def _order_payload(order: Order) -> dict[str, str]:
    """Render the fields recovery needs to rebuild an order.

    Every value is an exact string. `architecture.md` §12 and P8.1b's arithmetic
    rule both apply: a quantity that round-trips through a float is not the
    quantity that was ordered.

    Args:
        order: The order to render.

    Returns:
        The payload.
    """
    return {
        "figi": order.instrument.figi,
        "symbol": order.instrument.symbol,
        "asset_class": order.instrument.asset_class.value,
        "currency": order.instrument.currency.value,
        "tick_size": str(order.instrument.tick_size),
        "lot_size": str(order.instrument.lot_size),
        "side": order.side.value,
        "quantity": str(order.quantity),
        "order_type": order.order_type.value,
        "time_in_force": order.time_in_force.value,
        "limit_price": ""
        if order.limit_price is None
        else str(order.limit_price.amount),
    }
