"""The paper ``ExecutionPort``: Alpaca's paper venue, routed through Risk.

The second implementation of the platform's single execution abstraction, after
P8.1c's :class:`~qrp.backtesting.execution.SimulatedBroker`. The port is
**reused, not forked** — a path-specific variant is exactly the
research-to-production skew `skill.md` §16 names as the most costly failure in a
quant platform — and M2.3's conformance suite in ``tests/execution_contract`` is
inherited unmodified, so backtest and paper are held to one contract by one set
of assertions.

Risk is not optional here
--------------------------

:attr:`AlpacaPaperBroker.risk` is a required constructor field. There is no
overload that omits it, so an instance that could reach the venue without a veto
cannot be built. That is what keeps the standing no-order-bypasses-Risk gate
green with this module in scope: it reaches ``ExecutionPort`` and it reaches
``RiskPort``, and it does so in code rather than in a docstring.

``VETOED`` is ours and ``REJECTED`` is theirs
---------------------------------------------

ADR-0010 made the two distinct terminals so that veto rate is answerable from
state alone rather than by a join. Conflating them would destroy that, and the
temptation is real: an Alpaca 4xx and a risk refusal both end with no fill. They
are kept apart structurally — :data:`VENUE_STATE` maps what the venue says, and
:attr:`~qrp.core.order.OrderState.VETOED` is **not in its range**, asserted in
``tests/paper/test_broker.py`` rather than left to review.

An unmapped venue status is refused, never defaulted. A status this platform has
not deliberately placed on the FSM is a status whose meaning it does not know,
and guessing one would put an order into a state the venue did not report.

What a venue rejection does here
---------------------------------

It is **returned**, not raised. :class:`~qrp.core.ports.trading.OrderAck` has two
members and adding a third would fork the port for every implementation, so the
rejection is recorded on :attr:`AlpacaPaperBroker.rejections` — a non-callable
property, because the conformance suite requires the public *callable* surface to
be exactly ``submit`` and ``cancel``. The caller then drives
``SUBMITTED -> REJECTED`` through
:meth:`~qrp.execution.manager.OrderManager.reject`, which is the FSM edge
`architecture.md` §10.1 draws for a venue's refusal. Raising instead would abort
before ``SUBMITTED`` and leave no order for reconciliation to find — while the
venue might well be holding one.

Idempotency
-----------

P9.1's :func:`~qrp.core.order.derive_client_order_id` is a pure function of the
order's identity, and it is sent to Alpaca as its own ``client_order_id`` field.
Deduplication therefore happens **at the venue**, not in a dictionary here: a
process that crashes after submitting and re-submits on restart cannot double
the position, which an in-memory guard would permit. The local ``_accepted`` set
short-circuits a repeat within one process; the venue is what makes the
guarantee hold across processes. See ``docs/paper_trading.md`` for the observed
duplicate response, which was measured rather than assumed.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

from qrp.core.exceptions import InvariantViolationError
from qrp.core.order import Order, OrderState
from qrp.core.ports._payloads import PortfolioState
from qrp.core.ports.trading import ExecutionPort, OrderAck, RiskPort, RiskVerdict
from qrp.paper.transport import PaperVenueError, Transport, decode_json

#: Path of the venue's order collection.
ORDERS_PATH: Final = "/v2/orders"

#: Alpaca order statuses this platform has deliberately placed on
#: `architecture.md` §10.1's FSM, and **only** those.
#:
#: ``VETOED`` is absent by construction: a veto is this platform's refusal and
#: the venue has no way to express it (ADR-0010). ``REJECTED`` is reachable from
#: exactly one venue status, so "the venue refused it" and "we refused it" remain
#: two different answers to two different questions.
#:
#: Statuses deliberately **left out** rather than guessed: ``done_for_day``,
#: ``pending_cancel``, ``pending_replace``, ``replaced``, ``held``, ``stopped``,
#: ``suspended``, ``calculated``. Each has a plausible mapping and none has an
#: obvious one, and an order placed in a state the venue did not report is a
#: silent lie about where capital is. :func:`venue_state` refuses them by name.
VENUE_STATE: Final[Mapping[str, OrderState]] = {
    "new": OrderState.ACKED,
    "accepted": OrderState.ACKED,
    "pending_new": OrderState.ACKED,
    "accepted_for_bidding": OrderState.ACKED,
    "partially_filled": OrderState.PARTIALLY_FILLED,
    "filled": OrderState.FILLED,
    "canceled": OrderState.CANCELLED,
    "expired": OrderState.CANCELLED,
    "rejected": OrderState.REJECTED,
}

#: Alpaca's side values, keyed by the platform's own.
VENUE_SIDE: Final[Mapping[str, str]] = {"BUY": "buy", "SELL": "sell"}

#: Alpaca's order-type values, keyed by the platform's own.
VENUE_ORDER_TYPE: Final[Mapping[str, str]] = {
    "MARKET": "market",
    "LIMIT": "limit",
    "STOP": "stop",
    "STOP_LIMIT": "stop_limit",
}


def venue_state(status: str) -> OrderState:
    """Map one Alpaca order status onto the platform's FSM.

    Args:
        status: The venue's status string.

    Returns:
        The corresponding :class:`~qrp.core.order.OrderState`.

    Raises:
        PaperVenueError: If the status is not one this platform has deliberately
            mapped. Refused rather than defaulted — see :data:`VENUE_STATE`.
    """
    mapped = VENUE_STATE.get(status)
    if mapped is None:
        raise PaperVenueError(
            f"the paper venue reported order status {status!r}, which this "
            f"platform has not mapped onto architecture.md 10.1's state machine. "
            f"Mapped statuses are {sorted(VENUE_STATE)}. Refused rather than "
            f"defaulted: putting an order into a state the venue did not report "
            f"is a silent misstatement of where capital is. Map it deliberately, "
            f"with the venue's own definition cited."
        )
    return mapped


def is_duplicate_rejection(status: int, body: bytes) -> bool:
    """Report whether a non-2xx response means "you already sent this order".

    Alpaca deduplicates on the ``client_order_id`` the submission carries, and
    reports a repeat with a 4xx rather than a second order. That response — not
    a local dictionary — is what makes idempotency survive a process restart.

    The match is on the venue's own wording, recorded from a **measured**
    response in ``docs/paper_trading.md`` rather than assumed from documentation.

    Args:
        status: The HTTP status.
        body: The raw response body.

    Returns:
        Whether this is the venue reporting a duplicate submission.
    """
    if status not in (400, 409, 422):
        return False
    text = body.decode("utf-8", errors="replace").lower()
    return "client_order_id" in text and (
        "unique" in text or "already exist" in text or "duplicate" in text
    )


@dataclass(frozen=True, slots=True)
class AlpacaAck:
    """The paper venue's acknowledgement.

    Satisfies :class:`~qrp.core.ports.trading.OrderAck` and adds nothing. A field
    the simulated ack does not have is a fact the domain could read in paper and
    not in a backtest, and a strategy validated on one would behave differently
    on the other.

    Attributes:
        client_order_id: The order acknowledged.
        is_duplicate: Whether the venue recognised this as a repeat.
    """

    client_order_id: str
    is_duplicate: bool


@dataclass(eq=False)
class AlpacaPaperBroker:
    """An ``ExecutionPort`` over Alpaca's paper venue, routed through Risk.

    **The public callable surface is exactly the port's** — ``submit`` and
    ``cancel``. Everything a runtime needs to inspect is a non-callable property,
    so M2.3's "no method the port does not declare" assertion holds while a
    caller can still read what the venue said.

    Attributes:
        risk: The independent veto. **Required**: there is no constructor that
            omits it, which is what makes the standing gate's claim about this
            module structural.
        transport: How requests reach the venue. Injected, so the default suite
            runs on committed fixtures and makes no network call.
        book: The observed portfolio state handed to the veto.
    """

    risk: RiskPort
    transport: Transport
    book: PortfolioState
    _accepted: dict[str, str] = field(default_factory=dict, init=False, repr=False)
    _rejections: dict[str, str] = field(default_factory=dict, init=False, repr=False)
    _vetoed: dict[str, tuple[str, ...]] = field(
        default_factory=dict, init=False, repr=False
    )
    _states: dict[str, OrderState] = field(default_factory=dict, init=False, repr=False)

    @property
    def accepted(self) -> dict[str, str]:
        """Client order ids the venue accepted, mapped to its own order id.

        Returns:
            A copy, so a caller holding it cannot mutate this broker's view.
        """
        return dict(self._accepted)

    @property
    def rejections(self) -> dict[str, str]:
        """Orders the **venue** refused, mapped to what it said, verbatim.

        Distinct from :attr:`vetoed` on purpose (ADR-0010). A caller drives
        ``SUBMITTED -> REJECTED`` from this; nothing here transitions an order to
        ``VETOED`` on a venue's say-so.

        Returns:
            Client order id to the venue's message.
        """
        return dict(self._rejections)

    @property
    def vetoed(self) -> dict[str, tuple[str, ...]]:
        """Orders the **Risk Engine** refused, mapped to the reasons it gave.

        Returns:
            Client order id to the veto's reasons.
        """
        return dict(self._vetoed)

    @property
    def venue_states(self) -> dict[str, OrderState]:
        """What the venue last reported for each order, on the platform's FSM.

        Returns:
            Client order id to state.
        """
        return dict(self._states)

    def submit(self, order: Order) -> OrderAck:
        """Submit an order, **after** the Risk Engine has had its say.

        Args:
            order: The order to submit. Must be
                :attr:`~qrp.core.order.OrderState.RISK_APPROVED`; the port's
                contract says so and this is where it is enforced.

        Returns:
            The acknowledgement. ``is_duplicate`` reports the **venue's** answer,
            so idempotency holds across a process restart rather than only within
            one process.

        Raises:
            InvariantViolationError: If the order is not ``RISK_APPROVED``, or if
                the Risk Engine vetoed it. A veto is a refusal, not a warning the
                caller may proceed past (`skill.md` §10).
            PaperVenueError: If the venue's answer is not readable as an order.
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
            return AlpacaAck(client_order_id=order.client_order_id, is_duplicate=True)

        decision = self.risk.evaluate((_as_validated(order),), self.book)
        if decision.verdict is RiskVerdict.VETOED:
            self._vetoed[order.client_order_id] = decision.reasons
            raise InvariantViolationError(
                f"the Risk Engine VETOED order {order.client_order_id}: "
                f"{list(decision.reasons)}. Nothing was sent to the venue. "
                f"skill.md 10: the veto overrides every other module, so this is "
                f"a refusal rather than a warning the caller may proceed past."
            )

        response = self.transport.request("POST", ORDERS_PATH, _order_payload(order))
        if is_duplicate_rejection(response.status, response.body):
            self._accepted.setdefault(order.client_order_id, "")
            return AlpacaAck(client_order_id=order.client_order_id, is_duplicate=True)
        if response.status >= 400:
            message = response.body.decode("utf-8", errors="replace").strip()
            self._rejections[order.client_order_id] = message
            self._states[order.client_order_id] = OrderState.REJECTED
            return AlpacaAck(client_order_id=order.client_order_id, is_duplicate=False)

        accepted = decode_json(response, "the submitted order")
        self._accepted[order.client_order_id] = str(accepted.get("id", ""))
        self._states[order.client_order_id] = venue_state(
            str(accepted.get("status", ""))
        )
        return AlpacaAck(client_order_id=order.client_order_id, is_duplicate=False)

    def cancel(self, client_order_id: str) -> OrderAck:
        """Request cancellation of a working order.

        Args:
            client_order_id: The order to cancel.

        Returns:
            The acknowledgement. ``is_duplicate`` reports whether the order was
            unknown to the venue — cancelling an unknown id is a no-op rather
            than an error, which is what a venue does and what P8.1c's simulated
            broker does, so the two runtimes answer alike.
        """
        venue_id = self._accepted.get(client_order_id, "")
        if not venue_id:
            return AlpacaAck(client_order_id=client_order_id, is_duplicate=True)
        response = self.transport.request("DELETE", f"{ORDERS_PATH}/{venue_id}")
        return AlpacaAck(
            client_order_id=client_order_id, is_duplicate=response.status == 404
        )


def as_execution_port(broker: AlpacaPaperBroker) -> ExecutionPort:
    """Return the broker where the shared port is expected.

    Not a conversion — :class:`AlpacaPaperBroker` **is** an ``ExecutionPort``,
    structurally. This function is where ``mypy --strict`` checks that claim, at
    the definition rather than at a call site.

    Args:
        broker: The paper broker.

    Returns:
        The same object, typed as the port.
    """
    return broker


def _as_validated(order: Order) -> Order:
    """Return the order in the state the Risk Engine expects to be presented.

    `architecture.md` §10.1 puts ``RISK_APPROVED`` *after* ``VALIDATED``, so the
    gate rules on a ``VALIDATED`` order. Re-presenting it in that state is a view
    of the same order rather than a transition, and nothing is mutated: ``Order``
    is frozen and this returns a copy. The same shape P8.1c's simulated broker
    uses, so the veto sees the same thing in both runtimes.

    Args:
        order: The risk-approved order.

    Returns:
        A copy in ``VALIDATED``.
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


def _order_payload(order: Order) -> dict[str, object]:
    """Render one order as the venue's submission body.

    ``client_order_id`` is P9.1's deterministic id, sent verbatim. That is what
    makes Alpaca itself the deduplicator: a restarted process re-deriving the
    same id gets the venue's duplicate answer rather than a second position.

    Args:
        order: The order to render.

    Returns:
        The JSON body.

    Raises:
        PaperVenueError: If the order's type or side has no venue equivalent.
    """
    side = VENUE_SIDE.get(order.side.value)
    order_type = VENUE_ORDER_TYPE.get(order.order_type.value)
    if side is None or order_type is None:
        raise PaperVenueError(
            f"order {order.client_order_id} is a {order.side.value} "
            f"{order.order_type.value}, which has no mapping to a venue "
            f"instruction. Refused rather than approximated: a substituted order "
            f"type is a different order."
        )
    payload: dict[str, object] = {
        "symbol": order.instrument.symbol,
        "qty": _plain(order.quantity),
        "side": side,
        "type": order_type,
        "time_in_force": order.time_in_force.value.lower(),
        "client_order_id": str(order.client_order_id),
    }
    if order.limit_price is not None:
        payload["limit_price"] = _plain(order.limit_price.amount)
    return payload


def _plain(value: Decimal) -> str:
    """Render a decimal without an exponent.

    ``str(Decimal("1E+2"))`` is ``"1E+2"``, which a venue reads as a symbol or
    rejects. Quantities cross this boundary as text, so the rendering is pinned.

    Args:
        value: The decimal.

    Returns:
        Its fixed-point rendering.
    """
    return format(value.normalize(), "f")
