"""Fill simulation: partial fills, queue position, latency.

`skill.md` §12 states the requirement and the anti-pattern in one breath: *assume
you will **not** get full size at the top of book; model fill probability and
queue position*, and it names *assuming mid-price fills* an anti-pattern. So a
full fill here is something a caller **earns from the depth supplied**, never
something the model hands out.

Determinism, which fills are the easiest place to lose
------------------------------------------------------

P8.1a proved the event engine deterministic under arbitrary arrival
permutations. Fill probability invites a random draw, and a draw is exactly how
that guarantee dies.

**Every stochastic element here derives its seed from the content of the order
and the instant it concerns** — never from a global RNG, never from a call
counter, never from a clock. The reasoning is the event engine's tie-break
restated: a seed drawn from call order makes the result depend on the order calls
happened to arrive in, which is M6.1a's HRP defect wearing different clothes.

:func:`content_draw` is that seed, a pure function of a canonical preimage — the
``derive_client_order_id`` idiom from ``qrp.core.order``, reused not reinvented.

Exact arithmetic
----------------

Everything is ``Decimal``, as the cost model is. The draw is a SHA-256 digest
read as an integer over an exact power-of-two denominator, so it is exact and
platform-independent: no ``float``, no ``random``, and nothing whose value
depends on which libm the interpreter was built against.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from qrp.core.exceptions import InvariantViolationError
from qrp.core.money import Money
from qrp.core.order import Order, OrderSide, OrderType

#: Separator for a draw's preimage. A character that cannot occur in an
#: identifier or a decimal, so two different inputs cannot collapse to one.
_FIELD_SEPARATOR: Final = "\x1f"

#: Bits of the digest used for the draw. Sixty-four gives granularity far finer
#: than any fill probability anyone can justify, and keeps the denominator an
#: exact power of two.
_DRAW_BITS: Final = 64

#: The draw's denominator. Exact, so the quotient rounds only by the context.
_DRAW_DENOMINATOR: Final = Decimal(2**_DRAW_BITS)


def content_draw(*parts: str) -> Decimal:
    """Return a deterministic pseudo-random draw in ``[0, 1)`` from content.

    A pure function of its arguments: no clock, no global state, no call counter,
    and **not** the built-in ``hash``, whose string seed is randomised per
    process and would give a different answer on every restart.

    Args:
        parts: The content the draw is derived from. Every part that
            distinguishes one decision from another must appear, or two distinct
            decisions will share a draw.

    Returns:
        A draw in ``[0, 1)``, exact.

    Raises:
        InvariantViolationError: If no parts are supplied. A draw from nothing is
            a constant, and a constant fill probability is not a model.
    """
    if not parts:
        raise InvariantViolationError(
            "a content draw needs the content it is drawn from; with no parts "
            "every decision would share one constant draw, which is not a model "
            "of anything."
        )
    digest = hashlib.sha256(_FIELD_SEPARATOR.join(parts).encode("utf-8")).digest()
    return Decimal(int.from_bytes(digest[:8], "big")) / _DRAW_DENOMINATOR


@dataclass(frozen=True, slots=True)
class Latency:
    """Signal-to-fill latency, configured with no default.

    `skill.md` §12: *budget and measure every hop*. A default would be a budget
    nobody set, and latency matters more the higher the frequency — for HFT it
    *is* the edge.

    Attributes:
        nanoseconds: Delay from decision to the instant a fill can occur.
            Non-negative; zero is a legitimate configured choice for a
            daily-frequency study and is not the same as unset.

    Raises:
        InvariantViolationError: If negative.
    """

    nanoseconds: int

    def __post_init__(self) -> None:
        """Refuse a negative delay.

        Raises:
            InvariantViolationError: If the delay is negative.
        """
        if self.nanoseconds < 0:
            raise InvariantViolationError(
                f"latency must be non-negative; got {self.nanoseconds} ns. A "
                f"negative delay is a fill arriving before the decision that "
                f"caused it, which is look-ahead expressed as a parameter."
            )

    def shift(self, decision_ts: int) -> int:
        """Return the earliest instant a fill may occur.

        **Forward only.** `architecture.md` §8.3's clock is monotonic and the
        event engine refuses a submission into the past, so a latency that could
        move a fill backward is refused here, where the message can say why.

        Args:
            decision_ts: When the decision was made, nanoseconds since epoch.

        Returns:
            ``decision_ts + nanoseconds``, never less than ``decision_ts``.
        """
        return decision_ts + self.nanoseconds


@dataclass(frozen=True, slots=True)
class BookDepth:
    """What is actually available at the touch, and at what price.

    Attributes:
        price: The price available. **Not the mid** — `skill.md` §12 names
            assuming mid-price fills an anti-pattern, so the caller supplies the
            side of the book being crossed.
        available: Quantity available at that price. May be zero: an empty book
            is a real state and produces no fill rather than an error.

    Raises:
        InvariantViolationError: If the quantity is negative or the price is not
            strictly positive.
    """

    price: Money
    available: Decimal

    def __post_init__(self) -> None:
        """Validate the depth snapshot.

        Raises:
            InvariantViolationError: If any figure is out of range.
        """
        if self.price.amount <= 0:
            raise InvariantViolationError(
                f"a book price must be strictly positive; got {self.price.amount}."
            )
        if self.available < 0:
            raise InvariantViolationError(
                f"available depth is negative ({self.available}). Depth is a "
                f"quantity; direction is the side of the book being read."
            )


@dataclass(frozen=True, slots=True)
class QueuePosition:
    """Position in a price level's queue, under **price-time priority**.

    `skill.md` §2: an order joins behind everything already resting at its price
    and advances only as that volume trades or cancels.

    Assumptions, and where they break
    ---------------------------------

    `skill.md` Core Axiom 5 requires the conditions under which a model stops
    working, not only its behaviour when it holds. For this one:

    * **Trades ahead consume the queue in order.** True on a price-time venue.
      **False on pro-rata and size-priority venues** — many futures and options
      markets — where a large resting order receives an allocation regardless of
      arrival time. This model understates fills there.
    * **Cancellations ahead are indistinguishable from trades ahead.** Both
      arrive as ``consumed``. In reality a cancel ahead advances the queue
      *without* the adverse-selection signal a trade carries, and the two have
      opposite information content. The model cannot tell them apart, so a caller
      reading fill rate as a signal will be misled.
    * **Queue position is not observable live.** Venues publish aggregate depth,
      not your place in it, so a live comparison can only ever be statistical. A
      backtest that reproduces its own queue model exactly has proved nothing
      about the venue.
    * **Icebergs and hidden liquidity are invisible.** Displayed size understates
      the true queue, so this model is **optimistic** wherever hidden orders rest
      ahead. `skill.md` §2 names iceberg mechanics for exactly this reason.

    Attributes:
        ahead: Quantity resting ahead. Non-negative.

    Raises:
        InvariantViolationError: If negative.
    """

    ahead: Decimal

    def __post_init__(self) -> None:
        """Refuse a negative queue.

        Raises:
            InvariantViolationError: If the queue is negative.
        """
        if self.ahead < 0:
            raise InvariantViolationError(
                f"queue position must be non-negative; got {self.ahead}. A "
                f"negative queue would mean trading before liquidity that has "
                f"not arrived."
            )

    def advance(self, consumed: Decimal) -> QueuePosition:
        """Return the position after ``consumed`` trades or cancels ahead.

        **Monotone.** The queue only ever shrinks: an order cannot lose priority
        to something that arrives after it, which is what price-*time* priority
        means.

        Args:
            consumed: Quantity that traded or cancelled ahead. Non-negative.

        Returns:
            The new position, floored at zero.

        Raises:
            InvariantViolationError: If ``consumed`` is negative — that would
                move the order backward in the queue.
        """
        if consumed < 0:
            raise InvariantViolationError(
                f"cannot advance a queue by {consumed}: a negative advance moves "
                f"the order BACKWARD, which price-time priority does not permit. "
                f"New volume joins behind, never ahead."
            )
        return QueuePosition(max(Decimal(0), self.ahead - consumed))

    @property
    def is_at_front(self) -> bool:
        """Whether nothing rests ahead.

        Returns:
            True when the queue is empty ahead of this order.
        """
        return self.ahead == 0


@dataclass(frozen=True, slots=True)
class FillPolicy:
    """How fills are simulated, with every field required.

    Attributes:
        latency: Signal-to-fill delay.
        marketable_fill_probability: Probability a marketable order fills at all,
            given available depth. In ``(0, 1]``. One means *always fills what
            depth allows*, which is **not** the same as assuming full size.
        participation_cap: The most of the available depth one order may take, as
            a fraction. In ``(0, 1]``. `skill.md` §12: you will not get full size
            at the top of book.

    Raises:
        InvariantViolationError: If either fraction is outside ``(0, 1]``.
    """

    latency: Latency
    marketable_fill_probability: Decimal
    participation_cap: Decimal

    def __post_init__(self) -> None:
        """Validate the two fractions.

        Raises:
            InvariantViolationError: If either is outside ``(0, 1]``.
        """
        for name in ("marketable_fill_probability", "participation_cap"):
            value = getattr(self, name)
            if not (Decimal(0) < value <= Decimal(1)):
                raise InvariantViolationError(
                    f"{name} must lie in (0, 1]; got {value}. At zero no order "
                    f"ever fills, which is a halted venue rather than a fill "
                    f"model; above one it would take more depth than exists."
                )


@dataclass(frozen=True, slots=True)
class SimulatedFill:
    """One fill, carrying the residual it did not fill.

    Carrying the residual is the point. `skill.md` §12's anti-pattern is
    *assuming* full size, and a record reporting only what filled would let a
    caller infer completion from silence.

    Attributes:
        client_order_id: The order filled.
        quantity: Quantity filled. May be zero — a no-fill is a result.
        price: Fill price.
        residual: Quantity left unfilled. ``quantity + residual`` is the order.
        filled_at: The instant of the fill, already latency-shifted.
        queue_ahead: What still rested ahead when the fill was evaluated.

    Raises:
        InvariantViolationError: If a quantity is negative.
    """

    client_order_id: str
    quantity: Decimal
    price: Money
    residual: Decimal
    filled_at: int
    queue_ahead: Decimal

    def __post_init__(self) -> None:
        """Validate the fill.

        Raises:
            InvariantViolationError: If a quantity is negative.
        """
        negative = sorted(
            name
            for name in ("quantity", "residual", "queue_ahead")
            if getattr(self, name) < 0
        )
        if negative:
            raise InvariantViolationError(
                f"these fill quantities are negative: {negative}."
            )

    @property
    def is_complete(self) -> bool:
        """Whether nothing is left unfilled.

        Returns:
            True when the residual is zero.
        """
        return self.residual == 0


def is_marketable(order: Order, depth: BookDepth) -> bool:
    """Report whether an order would cross the supplied depth.

    A market order always is. A limit order is marketable when its limit is at
    least the offer for a buy, or at most the bid for a sell.

    Args:
        order: The order.
        depth: The touch being crossed.

    Returns:
        Whether the order crosses.

    Raises:
        InvariantViolationError: If a limit order carries no limit price.
            ``Order`` already refuses that pairing at construction -- *"LIMIT
            orders require a limit_price"* -- so this is a **type narrowing of an
            invariant the kernel holds**, not a second enforcement of it. It is
            kept because ``limit_price`` is ``Money | None`` on the type and
            reading it unguarded would be the mid-price assumption `skill.md` §12
            names an anti-pattern; the branch is exercised by forcing the state
            the kernel prevents.
    """
    if order.order_type is OrderType.MARKET:
        return True
    if order.limit_price is None:
        raise InvariantViolationError(
            f"order {order.client_order_id} is a {order.order_type.value} with no "
            f"limit price. Treating a missing limit as marketable would fill it "
            f"at whatever the book offers, which is the mid-price assumption "
            f"skill.md 12 names an anti-pattern."
        )
    if order.side is OrderSide.BUY:
        return order.limit_price.amount >= depth.price.amount
    return order.limit_price.amount <= depth.price.amount


def simulate_fill(
    order: Order,
    depth: BookDepth,
    queue: QueuePosition,
    policy: FillPolicy,
    decision_ts: int,
) -> SimulatedFill:
    """Simulate one fill attempt against the supplied depth.

    The size filled is the **minimum** of what the order wants, what the policy
    permits of the depth, and what is left after the queue ahead. A full fill is
    therefore something the depth grants, never something assumed.

    The draw is derived from the order and the instant, so replaying the same
    stream gives the same fills whatever order the events were submitted in.

    Args:
        order: The order to fill.
        depth: What the book offers.
        queue: What rests ahead at that price.
        policy: The configured fill policy.
        decision_ts: When the decision was made, nanoseconds since epoch.

    Returns:
        The fill, possibly of zero quantity, always with its residual.

    Raises:
        InvariantViolationError: If the order does not cross the supplied depth.
            A non-marketable order filling at the touch would be a fill at a
            price it never offered.

            **There is deliberately no quantity guard here.** ``Order`` already
            refuses a non-positive quantity at construction, so a guard would be
            a branch no real order can reach -- dead code claiming to protect
            something. The invariant is held once, in the kernel.
    """
    if not is_marketable(order, depth):
        raise InvariantViolationError(
            f"order {order.client_order_id} does not cross depth at "
            f"{depth.price.amount}. Filling it there would be a fill at a price "
            f"the order never offered."
        )
    filled_at = policy.latency.shift(decision_ts)
    reachable = max(Decimal(0), depth.available - queue.ahead)
    permitted = depth.available * policy.participation_cap
    draw = content_draw(
        order.client_order_id,
        order.side.value,
        order.order_type.value,
        str(order.quantity),
        str(depth.price.amount),
        str(depth.available),
        str(queue.ahead),
        str(filled_at),
    )
    fills = draw < policy.marketable_fill_probability
    quantity = min(order.quantity, permitted, reachable) if fills else Decimal(0)
    return SimulatedFill(
        client_order_id=order.client_order_id,
        quantity=quantity,
        price=depth.price,
        residual=order.quantity - quantity,
        filled_at=filled_at,
        queue_ahead=queue.ahead,
    )
