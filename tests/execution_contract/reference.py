"""A trivial in-memory ``ExecutionPort``, existing only to exercise the suite.

It records submissions and cancellations. It **routes nothing, fills nothing, and
prices nothing** — no matching, no slippage, no partial fills, no venue model.
All of that is ROADMAP.md P8.1 (simulated broker) and P9 (broker adapters), and
building any of it here would be implementing execution logic under a milestone
whose job is to define the contract.

What it does have to be is *conforming*, because a conformance suite that has
never been shown to pass anything is as untrustworthy as one that has never been
shown to fail anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from qrp.core.exceptions import InvariantViolationError
from qrp.core.order import ClientOrderId, Order, OrderState
from qrp.core.ports.trading import OrderAck


@dataclass(frozen=True, slots=True, kw_only=True)
class RecordedAck:
    """An acknowledgement from the in-memory recorder.

    Satisfies :class:`~qrp.core.ports.trading.OrderAck` structurally and adds
    nothing. A concrete venue ack at P9.1 may carry more — a venue order id, a
    status — provided it still satisfies the Protocol.

    Attributes:
        client_order_id: The order acknowledged.
        is_duplicate: Whether this repeated an order already accepted.
    """

    client_order_id: str
    is_duplicate: bool


@dataclass(eq=False)
class InMemoryExecutionRecorder:
    """Records what was submitted and cancelled, and does nothing else.

    Attributes:
        accepted: Orders accepted, keyed by client order id, in submission order.
        cancelled: Client order ids for which cancellation was requested.
    """

    accepted: dict[ClientOrderId, Order] = field(default_factory=dict)
    cancelled: list[str] = field(default_factory=list)

    def submit(self, order: Order) -> OrderAck:
        """Record an order.

        Args:
            order: The order to submit. Must be in
                :attr:`~qrp.core.order.OrderState.RISK_APPROVED`.

        Returns:
            An acknowledgement. ``is_duplicate`` is ``True`` when the id has
            already been accepted, and the earlier order is left untouched:
            idempotent re-submission is the designed recovery path, not an error
            (ARCHITECTURE.md 10.2).

        Raises:
            InvariantViolationError: If the order has not passed the Risk Engine.
                A ``qrp.core`` exception, never an adapter-native one — the domain
                must be able to handle a rejection without importing an adapter.
        """
        if order.state is not OrderState.RISK_APPROVED:
            raise InvariantViolationError(
                f"order {order.client_order_id} is {order.state.value}, not "
                f"RISK_APPROVED. Every order reaching a venue has passed the Risk "
                f"Engine; the veto must always be able to say no "
                f"(ARCHITECTURE.md 9.1)."
            )
        if order.client_order_id in self.accepted:
            return RecordedAck(client_order_id=order.client_order_id, is_duplicate=True)
        self.accepted[order.client_order_id] = order
        return RecordedAck(client_order_id=order.client_order_id, is_duplicate=False)

    def cancel(self, client_order_id: str) -> OrderAck:
        """Record a cancellation request.

        Args:
            client_order_id: The order to cancel.

        Returns:
            An acknowledgement. ``is_duplicate`` reports a repeated cancellation
            of the same id.
        """
        duplicate = client_order_id in self.cancelled
        self.cancelled.append(client_order_id)
        return RecordedAck(client_order_id=client_order_id, is_duplicate=duplicate)
