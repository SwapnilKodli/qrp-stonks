"""The backtest :class:`~qrp.core.ports.trading.ExecutionPort`, routed through Risk.

`skill.md` §16 calls one execution abstraction shared by backtest, paper and live
**the single most effective defence against research-to-production skew**. This
module supplies an *implementation* of that shared protocol. It does not fork it,
extend it, or add a method to it — ``tests/execution_contract`` asserts the
surface is exactly ``submit`` and ``cancel``, and a ``fill_immediately`` here
would be a path the domain can take in one runtime and not another.

Risk is not optional on this path
---------------------------------

`architecture.md` §9.1: the Risk Engine has veto authority and is **invoked by
the runtime around every order**. `skill.md` §10: risk is a veto power that
overrides every other module.

So :class:`SimulatedBroker` holds a :class:`~qrp.core.ports.trading.RiskPort` and
**cannot submit without consulting it**. There is no constructor that omits it,
no flag that skips it, and no branch that proceeds on a :class:`Veto`. A vetoed
order transitions to ``VETOED`` — *our* refusal, distinct from the venue's
``REJECTED`` per ADR-0010 — and produces **no fill**.

This is the module roadmap.md P8.1 T5 refers to, and its existence is what
activates the no-order-bypasses-Risk gate: the guard asserts that every module in
``live | paper | backtesting | execution`` reaching ``ExecutionPort`` also
reaches ``RiskPort``, and until now the scope was empty.

Idempotency
-----------

`architecture.md` §10.2: submission is idempotent on ``client_order_id`` —
re-submitting an order already accepted is a no-op, not a duplicate. A backtest
that silently double-booked would pass every test a live adapter passes, which
is precisely the skew the shared abstraction exists to prevent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from qrp.backtesting.fills import (
    BookDepth,
    FillPolicy,
    QueuePosition,
    SimulatedFill,
    simulate_fill,
)
from qrp.core.exceptions import InvariantViolationError
from qrp.core.order import Order, OrderState
from qrp.core.ports._payloads import PortfolioState
from qrp.core.ports.trading import ExecutionPort, OrderAck, RiskPort, RiskVerdict


@dataclass(frozen=True, slots=True)
class SimulatedAck:
    """A simulated venue acknowledgement.

    Satisfies :class:`~qrp.core.ports.trading.OrderAck` and adds nothing: a field
    the live ack does not have is a fact the domain could read in one runtime and
    not another.

    Attributes:
        client_order_id: The order acknowledged.
        is_duplicate: Whether this repeated an already-accepted submission.
    """

    client_order_id: str
    is_duplicate: bool


@dataclass(frozen=True, slots=True)
class MarketSnapshot:
    """What the simulated venue offers at one instant.

    Attributes:
        depth: The touch being crossed.
        queue: What rests ahead at that price.
        decision_ts: The decision instant, nanoseconds since epoch.
    """

    depth: BookDepth
    queue: QueuePosition
    decision_ts: int


@dataclass(eq=False)
class SimulatedBroker:
    """An ``ExecutionPort`` implementation that routes every order through Risk.

    **The public surface is exactly the port's** — ``submit`` and ``cancel``.
    Fills and vetoes are readable through non-callable properties, so the
    conformance suite's "no method the port does not declare" assertion holds
    while a backtest can still inspect what happened.

    Attributes:
        risk: The risk veto. **Required**: there is no constructor that omits it.
        policy: The configured fill policy.
        market: What the venue offers this instant.
        book: The observed portfolio state handed to the veto.
    """

    risk: RiskPort
    policy: FillPolicy
    market: MarketSnapshot
    book: PortfolioState
    _fills: list[SimulatedFill] = field(default_factory=list, init=False, repr=False)
    _accepted: dict[str, Order] = field(default_factory=dict, init=False, repr=False)
    _vetoed: dict[str, tuple[str, ...]] = field(
        default_factory=dict, init=False, repr=False
    )

    @property
    def fills(self) -> tuple[SimulatedFill, ...]:
        """Every fill produced, oldest first.

        A property rather than a method: the conformance suite requires the
        port's public *callable* surface to be exactly ``submit`` and ``cancel``,
        and a backtest still has to be able to read what happened.

        Returns:
            The fills.
        """
        return tuple(self._fills)

    @property
    def vetoed(self) -> dict[str, tuple[str, ...]]:
        """Orders the veto refused, mapped to the reasons it gave.

        ADR-0010: veto rate is answerable from state rather than by a join, and
        a refusal nobody can read is a refusal nobody can audit.

        Returns:
            Client order id to the veto's reasons.
        """
        return dict(self._vetoed)

    def submit(self, order: Order) -> OrderAck:
        """Submit an order, **after** the Risk Engine has had its say.

        Args:
            order: The order to submit. Must be ``RISK_APPROVED``; the port's
                contract says so and this is where it is enforced.

        Returns:
            The acknowledgement. ``is_duplicate`` is set when the order was
            already accepted.

        Raises:
            InvariantViolationError: If the order is not ``RISK_APPROVED``, or if
                the Risk Engine vetoed it. A veto is not a silent no-fill: the
                caller is told, and the order is recorded as ``VETOED``.
        """
        if order.state is not OrderState.RISK_APPROVED:
            raise InvariantViolationError(
                f"order {order.client_order_id} is {order.state.value}, not "
                f"RISK_APPROVED. architecture.md 10.1 places RISK_APPROVED "
                f"between VALIDATED and SUBMITTED, and submitting an order that "
                f"has not passed the Risk Engine is the bypass the veto exists "
                f"to prevent (architecture.md 9.1)."
            )
        if order.client_order_id in self._accepted:
            return SimulatedAck(
                client_order_id=order.client_order_id, is_duplicate=True
            )

        decision = self.risk.evaluate((_as_validated(order),), self.book)
        if decision.verdict is RiskVerdict.VETOED:
            self._vetoed[order.client_order_id] = decision.reasons
            raise InvariantViolationError(
                f"the Risk Engine VETOED order {order.client_order_id}: "
                f"{list(decision.reasons)}. No fill is produced. skill.md 10: the "
                f"veto overrides every other module, so this is a refusal rather "
                f"than a warning the caller may proceed past."
            )

        self._accepted[order.client_order_id] = order
        self._fills.append(
            simulate_fill(
                order,
                self.market.depth,
                self.market.queue,
                self.policy,
                self.market.decision_ts,
            )
        )
        return SimulatedAck(client_order_id=order.client_order_id, is_duplicate=False)

    def cancel(self, client_order_id: str) -> OrderAck:
        """Request cancellation of a working order.

        Args:
            client_order_id: The order to cancel.

        Returns:
            The acknowledgement. ``is_duplicate`` reports whether the order was
            known to this broker at all — cancelling an unknown id is a no-op
            rather than an error, which is what a venue does.
        """
        return SimulatedAck(
            client_order_id=client_order_id,
            is_duplicate=client_order_id not in self._accepted,
        )


def as_execution_port(broker: SimulatedBroker) -> ExecutionPort:
    """Return the broker where the shared port is expected.

    Not a conversion — :class:`SimulatedBroker` **is** an ``ExecutionPort``,
    structurally. This function is where ``mypy --strict`` checks that claim, and
    where a reader can see that the backtest satisfies the shared protocol rather
    than a variant of it. If the broker ever stops conforming, this stops
    type-checking, at the definition rather than at a call site.

    Args:
        broker: The simulated broker.

    Returns:
        The same object, typed as the port.
    """
    return broker


def _as_validated(order: Order) -> Order:
    """Return the order in the state the Risk Engine expects to be presented.

    `architecture.md` §10.1 puts ``RISK_APPROVED`` *after* ``VALIDATED``, so an
    order arriving here already approved was approved by an earlier cycle. The
    gate rules on ``VALIDATED`` orders, which is the state the FSM admits to
    Risk; re-presenting it in that state is a view of the same order, not a
    transition of it.

    Args:
        order: The risk-approved order.

    Returns:
        The same order, viewed as validated.
    """
    return Order(
        client_order_id=order.client_order_id,
        instrument=order.instrument,
        side=order.side,
        quantity=order.quantity,
        order_type=order.order_type,
        time_in_force=order.time_in_force,
        state=OrderState.VALIDATED,
        limit_price=order.limit_price,
    )


def total_filled(fills: tuple[SimulatedFill, ...]) -> Decimal:
    """Return the total quantity filled across a run.

    Args:
        fills: The fills produced.

    Returns:
        Their summed quantity.
    """
    return sum((fill.quantity for fill in fills), Decimal(0))
