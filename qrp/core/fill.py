"""The fill: an execution against an order.

A ``Fill`` is an :class:`~qrp.core.event.Event` — it arrives on the bus and
carries the bitemporal timestamp pair (architecture.md 5.2). It references its
order by ``client_order_id`` rather than by object, because a fill may be received
after a crash and reconciled against an order reconstructed from the event log
(architecture.md 10.2).

The ubiquitous language calls this a ``Fill``, never a "trade" (contributing.md
7.1): a trade is the market-level event, whereas a fill is our side of it.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from qrp.core.event import Event
from qrp.core.exceptions import (
    CurrencyMismatchError,
    FloatPrecisionError,
    InvariantViolationError,
)
from qrp.core.instrument import Instrument
from qrp.core.money import Money
from qrp.core.order import ClientOrderId


@dataclass(frozen=True, slots=True, kw_only=True)
class Fill(Event):
    """A single execution against an order.

    Attributes:
        client_order_id: The deterministic id of the order this fill belongs to.
        instrument: The instrument traded.
        price: Execution price.
        quantity: Executed quantity, exact and strictly positive.
        fee: Commission and fees charged, in the instrument's currency. Never
            netted into ``price``: cost transparency is a first-class requirement
            (skill.md 12), and a fee folded into a price is invisible to
            transaction-cost analysis.
        venue: Identifier of the execution venue.
        event_ts: When the execution occurred.
        available_ts: When the platform could first have known of it.

    Raises:
        InvariantViolationError: If quantity or fee is invalid, or venue is empty.
        CurrencyMismatchError: If the fee currency differs from the price currency.
        FloatPrecisionError: If quantity is supplied as a float.
        LeakageError: If ``available_ts`` precedes ``event_ts``.
    """

    client_order_id: ClientOrderId
    instrument: Instrument
    price: Money
    quantity: Decimal
    fee: Money
    venue: str

    def __post_init__(self) -> None:
        """Validate timestamps, quantity, fee currency and venue."""
        # Explicit base dispatch; see the note in qrp.core.bar. `slots=True`
        # rebuilds the class, so zero-argument `super()` would raise TypeError.
        Event.__post_init__(self)
        if isinstance(self.quantity, float):
            raise FloatPrecisionError(
                f"Fill quantity must be exact; got float {self.quantity!r}"
            )
        if not isinstance(self.quantity, Decimal):
            raise InvariantViolationError(
                f"Fill quantity must be a Decimal; got {type(self.quantity).__name__}"
            )
        if not self.quantity.is_finite() or self.quantity <= 0:
            raise InvariantViolationError(
                f"Fill quantity must be finite and strictly positive; got "
                f"{self.quantity}"
            )
        if self.fee.currency is not self.price.currency:
            raise CurrencyMismatchError(
                f"Fill fee currency {self.fee.currency} differs from price currency "
                f"{self.price.currency}"
            )
        if not self.venue.strip():
            raise InvariantViolationError("Fill venue must be a non-empty string")
