"""The order entity, its lifecycle FSM, and deterministic idempotency keys.

The state machine is transcribed from architecture.md 10.1 exactly. It is encoded
as a single explicit mapping rather than scattered conditionals so that the legal
transitions can be read off in one place and diffed against the diagram.

Why the FSM matters beyond bookkeeping: the path to a venue runs
``CREATED -> VALIDATED -> RISK_APPROVED -> SUBMITTED``. An order that could skip a
state could reach a broker without ``RISK_APPROVED``, which is exactly the bypass
the Risk Engine exists to make impossible (architecture.md 9.1). The guard here is
structural; the runtime check that every order path invokes the Risk Engine is the
standing gate in ``tests/architecture/test_no_order_bypasses_risk.py``.
"""

from __future__ import annotations

import dataclasses
import hashlib
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final, NewType

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import (
    FloatPrecisionError,
    InvalidOrderStateTransitionError,
    InvariantViolationError,
)
from qrp.core.instrument import Instrument, InstrumentId
from qrp.core.money import Money

# Deterministic, venue-facing order identifier used for idempotent retries
# (architecture.md 10.2): a duplicate submit carrying the same id is a no-op.
ClientOrderId = NewType("ClientOrderId", str)


class OrderSide(StrEnum):
    """Direction of an order."""

    BUY = "BUY"
    SELL = "SELL"


class OrderType(StrEnum):
    """Execution instruction type."""

    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"
    STOP_LIMIT = "STOP_LIMIT"


class TimeInForce(StrEnum):
    """How long an order remains active."""

    DAY = "DAY"
    GTC = "GTC"
    IOC = "IOC"
    FOK = "FOK"


class OrderState(StrEnum):
    """Order lifecycle states, exactly as drawn in architecture.md 10.1.

    ``VETOED`` and ``REJECTED`` are deliberately distinct terminals: a veto is
    *our* refusal, a rejection is the *venue's*. See :data:`LEGAL_TRANSITIONS`.
    """

    CREATED = "CREATED"
    VALIDATED = "VALIDATED"
    RISK_APPROVED = "RISK_APPROVED"
    SUBMITTED = "SUBMITTED"
    ACKED = "ACKED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    VETOED = "VETOED"


#: States from which no further transition is legal (architecture.md 10.1).
TERMINAL_STATES: Final[frozenset[OrderState]] = frozenset(
    {
        OrderState.FILLED,
        OrderState.REJECTED,
        OrderState.CANCELLED,
        OrderState.VETOED,
    }
)

#: The complete legal-transition relation, transcribed edge for edge from the
#: architecture.md 10.1 state diagram. Note that ACKED reaches FILLED both
#: directly and via PARTIALLY_FILLED, and that REJECTED is reachable only from
#: SUBMITTED.
#:
#: **VETOED is reachable only from VALIDATED and RISK_APPROVED** — the two states
#: in which an order exists and is awaiting or holding a risk decision. It is not
#: reachable from SUBMITTED, because once an order is at the venue our refusal is
#: no longer the operative fact; that path is a cancel.
#:
#: Kept as one explicit mapping rather than scattered conditionals so the relation
#: can be read off in a single place and diffed against the diagram
#: (contributing.md 7.2). Adding VETOED as a branch inside ``transition`` would
#: have been smaller and would have put the veto rule somewhere a reader of this
#: table could not see it.
LEGAL_TRANSITIONS: Final[dict[OrderState, frozenset[OrderState]]] = {
    OrderState.CREATED: frozenset({OrderState.VALIDATED}),
    OrderState.VALIDATED: frozenset({OrderState.RISK_APPROVED, OrderState.VETOED}),
    OrderState.RISK_APPROVED: frozenset({OrderState.SUBMITTED, OrderState.VETOED}),
    OrderState.SUBMITTED: frozenset({OrderState.ACKED, OrderState.REJECTED}),
    OrderState.ACKED: frozenset(
        {OrderState.PARTIALLY_FILLED, OrderState.FILLED, OrderState.CANCELLED}
    ),
    OrderState.PARTIALLY_FILLED: frozenset({OrderState.FILLED, OrderState.CANCELLED}),
    OrderState.FILLED: frozenset(),
    OrderState.REJECTED: frozenset(),
    OrderState.CANCELLED: frozenset(),
    OrderState.VETOED: frozenset(),
}

# Field separator for the canonical pre-image of a client order id. ASCII unit
# separator, chosen because it cannot occur in any of the rendered fields, so two
# different field tuples cannot render to the same pre-image.
_FIELD_SEPARATOR: Final = "\x1f"

# Versioned so the derivation can change without silently colliding with ids
# minted under the previous scheme.
_CLIENT_ORDER_ID_SCHEME: Final = "qrp-coid-v1"


def _canonical_decimal(value: Decimal) -> str:
    """Render a decimal canonically so equal quantities render identically.

    ``Decimal("1.50")`` and ``Decimal("1.5")`` denote the same quantity and must
    therefore produce the same order id, or a retry written with different
    trailing zeros would mint a second order.

    Args:
        value: The decimal to render.

    Returns:
        A fixed-point string with no exponent and no trailing-zero ambiguity.
    """
    return format(value.normalize(), "f")


def _require_exact_quantity(value: Decimal, field_name: str) -> Decimal:
    """Validate an exact, strictly positive quantity.

    Args:
        value: The quantity to check.
        field_name: Field name, used in the error message.

    Returns:
        The validated quantity.

    Raises:
        FloatPrecisionError: If the quantity is a float.
        InvariantViolationError: If the quantity is not a positive finite Decimal.
    """
    if isinstance(value, float):
        raise FloatPrecisionError(
            f"{field_name} must be exact; got float {value!r}. Order quantities are "
            f"checked against lot-size divisibility, which floats cannot support."
        )
    if not isinstance(value, Decimal):
        raise InvariantViolationError(
            f"{field_name} must be a Decimal; got {type(value).__name__}"
        )
    if not value.is_finite() or value <= 0:
        raise InvariantViolationError(
            f"{field_name} must be finite and strictly positive; got {value}"
        )
    return value


@dataclass(frozen=True, slots=True, kw_only=True)
class OrderIdentity:
    """The tuple of fields that uniquely identifies an intended order.

    This is the documented pre-image of :func:`derive_client_order_id`. Two
    submissions agreeing on every field below are the same order, and must
    therefore carry the same id so the venue can treat the second as a no-op.

    Attributes:
        strategy_id: Identifier of the strategy that proposed the order.
        instrument_figi: FIGI of the instrument to trade.
        side: Buy or sell.
        quantity: Exact order quantity.
        order_type: Execution instruction type.
        limit_price: Limit price where the order type requires one.
        decision_ts: The decision instant, equal to ``asof`` on the decision path
            (architecture.md 6.3).
        sequence: Monotone counter disambiguating two otherwise identical orders
            intended as distinct at the same instant.
    """

    strategy_id: str
    instrument_figi: InstrumentId
    side: OrderSide
    quantity: Decimal
    order_type: OrderType
    limit_price: Money | None
    decision_ts: Timestamp
    sequence: int


def derive_client_order_id(identity: OrderIdentity) -> ClientOrderId:
    """Derive a deterministic client order id from an order's identity.

    The derivation is a pure function of :class:`OrderIdentity`: no wall clock, no
    randomness, no process-local state. In particular it does not use the built-in
    ``hash``, whose string seed is randomised per process and would therefore
    produce a different id on every restart, defeating idempotent retries.

    Args:
        identity: The identifying fields of the intended order.

    Returns:
        A stable hexadecimal identifier, equal across processes and machines for
        equal inputs.
    """
    price = "" if identity.limit_price is None else str(identity.limit_price)
    preimage = _FIELD_SEPARATOR.join(
        (
            _CLIENT_ORDER_ID_SCHEME,
            identity.strategy_id,
            identity.instrument_figi,
            identity.side.value,
            _canonical_decimal(identity.quantity),
            identity.order_type.value,
            price,
            require_utc(identity.decision_ts, "decision_ts").isoformat(),
            str(identity.sequence),
        )
    )
    digest = hashlib.sha256(preimage.encode("utf-8")).hexdigest()
    return ClientOrderId(digest)


@dataclass(frozen=True, slots=True, kw_only=True)
class Order:
    """An instruction to trade an instrument, and its lifecycle state.

    Attributes:
        client_order_id: Deterministic idempotency key from
            :func:`derive_client_order_id`.
        instrument: The instrument to trade.
        side: Buy or sell.
        quantity: Exact, strictly positive order quantity.
        order_type: Execution instruction type.
        time_in_force: How long the order remains active.
        state: Current lifecycle state.
        limit_price: Required for LIMIT and STOP_LIMIT, forbidden for MARKET.

    Raises:
        InvariantViolationError: If the quantity is invalid, or the limit price is
            absent where required or present where forbidden.
        FloatPrecisionError: If the quantity is supplied as a float.
    """

    client_order_id: ClientOrderId
    instrument: Instrument
    side: OrderSide
    quantity: Decimal
    order_type: OrderType
    time_in_force: TimeInForce
    state: OrderState = OrderState.CREATED
    limit_price: Money | None = None

    def __post_init__(self) -> None:
        """Validate the quantity and the order-type/limit-price agreement."""
        _require_exact_quantity(self.quantity, "quantity")
        requires_price = self.order_type in (OrderType.LIMIT, OrderType.STOP_LIMIT)
        if requires_price and self.limit_price is None:
            raise InvariantViolationError(
                f"{self.order_type.value} orders require a limit_price"
            )
        if self.order_type is OrderType.MARKET and self.limit_price is not None:
            raise InvariantViolationError(
                "MARKET orders must not carry a limit_price; a priced market order "
                "is ambiguous about whether the price is a cap or a target"
            )

    @property
    def is_terminal(self) -> bool:
        """Whether the order has reached a state admitting no further transition."""
        return self.state in TERMINAL_STATES


def transition(order: Order, to_state: OrderState) -> Order:
    """Return a copy of ``order`` advanced to ``to_state``.

    Pure: the input order is never mutated, and equal inputs always yield equal
    outputs.

    Args:
        order: The order to advance.
        to_state: The state to move to.

    Returns:
        A new :class:`Order` in ``to_state``.

    Raises:
        InvalidOrderStateTransitionError: If architecture.md 10.1 does not connect the
            current state to ``to_state``.
    """
    allowed = LEGAL_TRANSITIONS[order.state]
    if to_state not in allowed:
        permitted = sorted(s.value for s in allowed) or ["<terminal: none>"]
        raise InvalidOrderStateTransitionError(
            f"order {order.client_order_id} cannot move "
            f"{order.state.value} -> {to_state.value}; architecture.md 10.1 permits "
            f"only {permitted} from {order.state.value}"
        )
    return dataclasses.replace(order, state=to_state)
