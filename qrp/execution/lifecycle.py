"""The managed order: the FSM from ``qrp.core`` plus the quantity it accumulates.

`architecture.md` §10.1's state machine already exists, complete and transcribed
edge for edge, in :mod:`qrp.core.order`. **This module does not re-implement it**
and does not own a second copy of the transition table; it imports
:func:`~qrp.core.order.transition` and lets that one refuse what the diagram
refuses.

Accumulated quantity is data, not state — ADR-0010
----------------------------------------------------

ADR-0010 was ratified on 2026-08-04 with Gap 2 decided as **Option 2B**: no
``PARTIALLY_FILLED → PARTIALLY_FILLED`` self-loop is added, because

    *"A self-loop is a transition that changes no state. What actually changes
    across successive partial fills is the accumulated filled quantity — data,
    not state — and encoding it as a transition invites the FSM to be treated as
    an event log, which it is not. The event log is the event log."*

:meth:`ManagedOrder.apply_fill` implements that literally. The **first** fill
that does not complete the order transitions ``ACKED → PARTIALLY_FILLED``; every
subsequent partial fill adds to :attr:`ManagedOrder.filled_quantity` and performs
**no transition at all**. The fill that completes the order transitions to
``FILLED`` from whichever of the two states it is in.

ADR-0010 left P9.1 an explicit escape hatch — *"if the execution runtime
naturally reaches for ``transition(order, PARTIALLY_FILLED)`` on each fill event,
Option 2A is a one-line change and should be taken then"*. **It does not.** The
accumulation is one addition against a running total and the state question is
answered once, by comparing the total to the order quantity. Nothing here was
contorted around a purity argument, so the ratified default stands.

Where the quantity lives, and why not on ``Order``
---------------------------------------------------

ADR-0010 anticipated ``qrp/core/order.py`` gaining a ``filled_quantity`` field at
this milestone. It has not, and the reason is mechanical rather than a change of
mind: ``qrp/core/`` is a ``BOUNDARY_PREFIXES`` entry in
``scripts/check_tier_gating.py``, so editing it demands a ratified Tier 3+ record
that does not exist. `roadmap.md` M9.1's prompt is explicit that a boundary edit
tripping the tier gate is to be **reported, not made**.

The field therefore lives here, which is where M1.1's own reasoning put it:
ADR-0010 records that M1.1 *"deliberately omitted it as P9 execution state"*.
``qrp.execution`` is P9. The gap between the ADR's wording and its rationale is
reported in ``docs/execution.md`` rather than resolved by an unauthorised edit.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal

from qrp.core.exceptions import InvariantViolationError
from qrp.core.order import Order, OrderState, transition


@dataclass(frozen=True, slots=True)
class ManagedOrder:
    """An order under the runtime's management, with its accumulated fills.

    Attributes:
        order: The order itself, carrying the lifecycle state. The FSM belongs to
            :mod:`qrp.core.order`; this type never bypasses it.
        filled_quantity: How much has been filled so far. Data, not state
            (ADR-0010 Gap 2, Option 2B).

    Raises:
        InvariantViolationError: If the filled quantity is negative or exceeds the
            order quantity. An over-fill is not a rounding artefact; it means the
            runtime double-counted a fill, and a book built on it is wrong in the
            direction that looks profitable.
    """

    order: Order
    filled_quantity: Decimal = Decimal(0)

    def __post_init__(self) -> None:
        """Validate the accumulated quantity against the order.

        Raises:
            InvariantViolationError: If negative or above the order quantity.
        """
        if self.filled_quantity < 0:
            raise InvariantViolationError(
                f"order {self.order.client_order_id} has a negative filled "
                f"quantity {self.filled_quantity}. A fill reduces what remains; "
                f"it never reduces what was filled."
            )
        if self.filled_quantity > self.order.quantity:
            raise InvariantViolationError(
                f"order {self.order.client_order_id} is filled for "
                f"{self.filled_quantity} against a quantity of "
                f"{self.order.quantity}. An over-fill means a fill was counted "
                f"twice -- most likely a duplicate execution report replayed "
                f"through the journal -- and the position it implies does not "
                f"exist."
            )

    @property
    def client_order_id(self) -> str:
        """Return the order's deterministic identifier.

        Returns:
            The client order id.
        """
        return self.order.client_order_id

    @property
    def state(self) -> OrderState:
        """Return the lifecycle state.

        Returns:
            The state, owned by :mod:`qrp.core.order`.
        """
        return self.order.state

    @property
    def remaining_quantity(self) -> Decimal:
        """Return how much of the order is still working.

        Returns:
            Order quantity less accumulated fills.
        """
        return self.order.quantity - self.filled_quantity

    @property
    def is_terminal(self) -> bool:
        """Return whether the order has reached a terminal state.

        Returns:
            Whether no further transition is legal.
        """
        return self.order.is_terminal

    def advance(self, to_state: OrderState) -> ManagedOrder:
        """Return this order advanced to a new lifecycle state.

        Delegates to :func:`~qrp.core.order.transition`, so an illegal edge is
        refused by the one table transcribed from `architecture.md` §10.1 rather
        than by a second copy of it living here.

        Args:
            to_state: The state to move to.

        Returns:
            A new managed order in that state, carrying the same fills.

        Raises:
            InvalidOrderStateTransitionError: If the diagram does not connect the
                two states.
        """
        return replace(self, order=transition(self.order, to_state))

    def apply_fill(self, quantity: Decimal) -> ManagedOrder:
        """Add a fill, transitioning **only** when the state actually changes.

        This is ADR-0010 Gap 2 Option 2B in code:

        * the first incomplete fill moves ``ACKED → PARTIALLY_FILLED``;
        * every later incomplete fill adds to the total and **transitions
          nothing**, because nothing about the lifecycle changed;
        * the fill that completes the order moves to ``FILLED``, from either
          ``ACKED`` or ``PARTIALLY_FILLED``.

        Args:
            quantity: The executed quantity. Strictly positive.

        Returns:
            The order with the fill applied.

        Raises:
            InvariantViolationError: If the quantity is not strictly positive, if
                the order is terminal, if the order has not been acknowledged, or
                if the fill would exceed the order quantity.
        """
        if quantity <= 0:
            raise InvariantViolationError(
                f"a fill quantity must be strictly positive; got {quantity} for "
                f"order {self.client_order_id}. A zero fill is not an event, and "
                f"a negative one is a correction the venue must send as its own "
                f"record rather than as a fill."
            )
        if self.is_terminal:
            raise InvariantViolationError(
                f"order {self.client_order_id} is {self.state.value} and cannot "
                f"take a fill. ARCHITECTURE.md 10.1 makes that state terminal, so "
                f"a fill arriving now is a late report about an order that is "
                f"already closed -- it must be reconciled, not applied."
            )
        if self.state not in {OrderState.ACKED, OrderState.PARTIALLY_FILLED}:
            raise InvariantViolationError(
                f"order {self.client_order_id} is {self.state.value} and has not "
                f"been acknowledged, so it cannot have been filled. "
                f"ARCHITECTURE.md 10.1 reaches every fill state through ACKED."
            )
        total = self.filled_quantity + quantity
        if total > self.order.quantity:
            raise InvariantViolationError(
                f"a fill of {quantity} would take order {self.client_order_id} to "
                f"{total} against a quantity of {self.order.quantity}. The venue "
                f"cannot fill more than was ordered; this is a duplicate "
                f"execution report, and applying it would book a position that "
                f"does not exist."
            )
        filled = replace(self, filled_quantity=total)
        if total == self.order.quantity:
            return filled.advance(OrderState.FILLED)
        if self.state is OrderState.ACKED:
            return filled.advance(OrderState.PARTIALLY_FILLED)
        # Already PARTIALLY_FILLED and still incomplete: the accumulated quantity
        # moved and the lifecycle did not. ADR-0010 Gap 2, Option 2B -- this is
        # the branch that would be a self-loop under Option 2A, and it is
        # deliberately not one.
        return filled
