"""Continuous reconciliation, which reports and does not resolve.

`architecture.md` §10.2: *"continuous reconciliation of internal vs broker
state"*.

**The policy, stated once and implemented literally: neither side wins.**

The tempting designs are both wrong in the same direction. *Trust the broker* and
a dropped execution report silently deletes an order this platform believes it
placed. *Trust ourselves* and a fill that happened is discarded, leaving a
position the book does not carry and the risk engine cannot size against. Either
choice converts a **detected** inconsistency into an **undetected** one, which is
strictly worse than the inconsistency: a divergence you know about is a phone
call, and a divergence you resolved wrongly is a loss discovered later.

So :func:`reconcile` returns a :class:`ReconciliationReport` and changes nothing.
Every divergence carries what each side believes, why neither belief is
automatically correct, and what a human should do. `skill.md` §14 — *"the
system's rules are law; discretionary overrides are forbidden except via the
pre-defined kill switch"* — cuts the same way here: the operator resolves the
divergence, and the code does not pretend to.

There is one exception, and it is not a resolution
---------------------------------------------------

:attr:`ReconciliationReport.is_clean` being ``False`` is a **halt condition**, not
an advisory. `architecture.md` §10.2 requires *"safe re-sync before resuming"*,
and a runtime that resumes over an unexplained divergence has not re-synced; it
has decided the divergence did not matter. The report exists so that decision is
made by someone who can be asked why.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from qrp.core.exceptions import InvariantViolationError
from qrp.core.order import Order, OrderState
from qrp.core.ports.trading import BrokerPort
from qrp.execution.lifecycle import ManagedOrder

#: The states in which this platform believes an order is working at a venue.
#: ``SUBMITTED`` is included: we handed it over and have not been told otherwise,
#: so the venue may well have it.
WORKING_STATES: frozenset[OrderState] = frozenset(
    {
        OrderState.SUBMITTED,
        OrderState.ACKED,
        OrderState.PARTIALLY_FILLED,
    }
)


class DivergenceKind(StrEnum):
    """The ways the two views of the world can disagree."""

    #: The broker is working an order this platform has no record of. The most
    #: dangerous kind: capital is committed and nothing here is sizing against it.
    UNKNOWN_AT_VENUE = "UNKNOWN_AT_VENUE"

    #: This platform believes an order is working; the broker does not list it.
    #: Either it filled or was cancelled and the report was lost, or it never
    #: arrived.
    MISSING_AT_VENUE = "MISSING_AT_VENUE"

    #: Both sides hold the order and disagree about how much of it is done.
    QUANTITY_MISMATCH = "QUANTITY_MISMATCH"

    #: Both sides hold the order and disagree about its lifecycle state.
    STATE_MISMATCH = "STATE_MISMATCH"


@dataclass(frozen=True, slots=True)
class Divergence:
    """One disagreement, with both beliefs and no verdict between them.

    Attributes:
        kind: How the two views differ.
        client_order_id: Which order.
        ours: What this platform believes, in words.
        theirs: What the broker reports, in words.
        why_neither_wins: The reason this is not auto-resolved. Required and
            non-blank — a divergence reported without it invites the next reader
            to add the resolution this module deliberately omits.
        operator_action: What a human should do next.

    Raises:
        InvariantViolationError: If the rationale or the action is blank.
    """

    kind: DivergenceKind
    client_order_id: str
    ours: str
    theirs: str
    why_neither_wins: str
    operator_action: str

    def __post_init__(self) -> None:
        """Refuse a divergence nobody can act on.

        Raises:
            InvariantViolationError: If the rationale or the action is blank.
        """
        for name, value in (
            ("why_neither_wins", self.why_neither_wins),
            ("operator_action", self.operator_action),
        ):
            if not value.strip():
                raise InvariantViolationError(
                    f"a divergence must state {name}. An alert with no stated "
                    f"reason and no stated action is an alert that gets silenced, "
                    f"and a silenced reconciliation alarm is how a position "
                    f"nobody is sizing against survives to the next session."
                )


@dataclass(frozen=True, slots=True)
class ReconciliationReport:
    """What one reconciliation pass found -- **a report, never a repair**.

    Attributes:
        divergences: Every disagreement, sorted by client order id so two passes
            over the same state read identically.
        ours_checked: How many working orders this platform believed in.
        theirs_checked: How many the broker reported.

    Raises:
        InvariantViolationError: If both sides were empty. A pass that compared
            nothing reports no divergences, and "no divergences" is exactly what
            a healthy pass looks like -- the vacuous pass this repository has
            shipped before.
    """

    divergences: tuple[Divergence, ...]
    ours_checked: int
    theirs_checked: int

    def __post_init__(self) -> None:
        """Refuse a pass that compared nothing.

        Raises:
            InvariantViolationError: If neither side held anything.
        """
        if self.ours_checked == 0 and self.theirs_checked == 0:
            raise InvariantViolationError(
                "reconciliation compared zero orders on both sides, so it found "
                "zero divergences -- which is indistinguishable from a clean "
                "book. A runtime with no working orders has nothing to "
                "reconcile and should not be reporting that it did."
            )

    @property
    def is_clean(self) -> bool:
        """Return whether the two views agree.

        Returns:
            ``True`` only when nothing diverged.
        """
        return not self.divergences

    @property
    def alert(self) -> str:
        """Return the operator-facing alert. Loud by construction.

        Returns:
            A multi-line report naming every divergence, both beliefs, and what
            to do. Empty string when clean, so a caller printing it
            unconditionally says nothing when there is nothing to say.
        """
        if self.is_clean:
            return ""
        lines = [
            f"RECONCILIATION DIVERGENCE: {len(self.divergences)} disagreement(s) "
            f"between this platform ({self.ours_checked} working orders) and the "
            f"broker ({self.theirs_checked}).",
            "NEITHER SIDE IS AUTHORITATIVE AND NOTHING HAS BEEN CHANGED.",
            "architecture.md 10.2 requires safe re-sync before resuming; this is "
            "not that. A human resolves each item below.",
        ]
        for divergence in self.divergences:
            lines.extend(
                (
                    f"  [{divergence.kind.value}] {divergence.client_order_id}",
                    f"    ours   : {divergence.ours}",
                    f"    theirs : {divergence.theirs}",
                    f"    why    : {divergence.why_neither_wins}",
                    f"    action : {divergence.operator_action}",
                )
            )
        return "\n".join(lines)


def working_orders(book: Mapping[str, ManagedOrder]) -> dict[str, ManagedOrder]:
    """Return only the orders this platform believes are live at a venue.

    Args:
        book: The runtime's order book.

    Returns:
        The working subset, by client order id.
    """
    return {
        client_order_id: managed
        for client_order_id, managed in book.items()
        if managed.state in WORKING_STATES
    }


def reconcile(
    book: Mapping[str, ManagedOrder], broker_orders: Sequence[Order]
) -> ReconciliationReport:
    """Compare our working orders against the broker's, and report.

    **Changes nothing.** See this module's docstring for why the two obvious
    auto-resolutions are both worse than the divergence they would hide.

    Args:
        book: The runtime's order book, from
            :attr:`~qrp.execution.manager.OrderManager.orders`.
        broker_orders: What the broker considers working, from
            :meth:`~qrp.core.ports.trading.BrokerPort.open_orders`.

    Returns:
        The report.

    Raises:
        InvariantViolationError: If both sides are empty — see
            :class:`ReconciliationReport`.
    """
    ours = working_orders(book)
    theirs: dict[str, Order] = {
        str(order.client_order_id): order for order in broker_orders
    }
    # The three cases are walked over three key sets rather than over the union
    # with a branch per case. Both formulations are correct; this one has no arm
    # that cannot be reached, and the sort at the end makes the "sorted by client
    # order id" claim on ReconciliationReport literally true rather than a
    # consequence of the iteration order.
    divergences: list[Divergence] = [
        _unknown_at_venue(theirs[name]) for name in set(theirs) - set(ours)
    ]
    divergences.extend(
        _missing_at_venue(ours[name]) for name in set(ours) - set(theirs)
    )
    for name in set(ours) & set(theirs):
        divergences.extend(_compare(ours[name], theirs[name]))
    return ReconciliationReport(
        divergences=tuple(
            sorted(divergences, key=lambda item: (item.client_order_id, item.kind))
        ),
        ours_checked=len(ours),
        theirs_checked=len(theirs),
    )


def read_broker_orders(broker: BrokerPort) -> tuple[Order, ...]:
    """Read the broker's working orders.

    A one-line seam, and it earns its place: it is the only call in this package
    that reaches a venue, so the module that reports divergences never also
    reaches out to fix one. :func:`reconcile` takes data, not a port.

    Args:
        broker: The account-level adapter.

    Returns:
        What the broker considers working.
    """
    return broker.open_orders()


def _unknown_at_venue(order: Order) -> Divergence:
    """Build the divergence for an order only the broker knows about.

    Args:
        order: The broker's order.

    Returns:
        The divergence.
    """
    return Divergence(
        kind=DivergenceKind.UNKNOWN_AT_VENUE,
        client_order_id=order.client_order_id,
        ours="no record of this order at all",
        theirs=(
            f"working: {order.side.value} {order.quantity} {order.instrument.symbol}"
        ),
        why_neither_wins=(
            "Cancelling it assumes our book is right, and our book has just "
            "demonstrated it is missing something. Adopting it assumes the "
            "broker's is right, and adopting an order we never risk-approved "
            "would put a position through no veto at all -- architecture.md 9.1."
        ),
        operator_action=(
            "Check whether a previous process placed it: recover from that "
            "process's journal first. If no journal claims it, it is not ours "
            "and the account may be shared or compromised."
        ),
    )


def _missing_at_venue(managed: ManagedOrder) -> Divergence:
    """Build the divergence for an order only we believe in.

    Args:
        managed: Our order.

    Returns:
        The divergence.
    """
    return Divergence(
        kind=DivergenceKind.MISSING_AT_VENUE,
        client_order_id=managed.client_order_id,
        ours=(
            f"{managed.state.value}, filled {managed.filled_quantity} of "
            f"{managed.order.quantity}"
        ),
        theirs="not among the broker's working orders",
        why_neither_wins=(
            "It may have filled or been cancelled with the report lost, in which "
            "case marking it CANCELLED loses a real position. It may never have "
            "arrived, in which case leaving it working blocks the same intent "
            "from being re-placed. The two call for opposite actions and the "
            "difference is not visible from here."
        ),
        operator_action=(
            "Read the broker's execution history for this client order id. It "
            "is deterministic, so the venue can be asked about it directly."
        ),
    )


def _compare(managed: ManagedOrder, order: Order) -> list[Divergence]:
    """Compare two views of the same order.

    Args:
        managed: Ours.
        order: Theirs.

    Returns:
        Zero, one or two divergences.
    """
    found: list[Divergence] = []
    if managed.order.quantity != order.quantity:
        found.append(
            Divergence(
                kind=DivergenceKind.QUANTITY_MISMATCH,
                client_order_id=managed.client_order_id,
                ours=f"quantity {managed.order.quantity}",
                theirs=f"quantity {order.quantity}",
                why_neither_wins=(
                    "The client order id is derived from order content including "
                    "quantity, so two orders with the same id and different "
                    "quantities cannot both be ours. Either the venue amended it "
                    "or the id collided, and those have nothing in common."
                ),
                operator_action=(
                    "Do not trade this instrument until the id derivation is "
                    "checked against the order the venue holds."
                ),
            )
        )
    if managed.state is not order.state:
        found.append(
            Divergence(
                kind=DivergenceKind.STATE_MISMATCH,
                client_order_id=managed.client_order_id,
                ours=f"{managed.state.value}",
                theirs=f"{order.state.value}",
                why_neither_wins=(
                    "A state we have not caught up to means a report is in "
                    "flight; a state they have not caught up to means our "
                    "transition ran before their acknowledgement. Only one is "
                    "benign and the log cannot say which without their sequence."
                ),
                operator_action=(
                    "Re-read the broker's view once more. A divergence that "
                    "clears on the next pass was a race; one that persists is "
                    "not."
                ),
            )
        )
    return found
