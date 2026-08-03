"""Ports for the risk veto, execution, and broker adapters.

``ExecutionPort`` is the single most load-bearing interface in the platform. It is
the **one** execution abstraction shared byte-identically by backtest, paper and
live (skill.md 16; ARCHITECTURE.md 5.2, 5.3). Only the adapter behind it differs.
There is deliberately no ``submit_live``, no ``submit_backtest``, and no flag that
changes its behaviour by environment: a path-specific fork is precisely the
research-to-production skew this design exists to prevent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol, runtime_checkable

from qrp.core.exceptions import InvariantViolationError
from qrp.core.order import Order
from qrp.core.ports._payloads import PortfolioState


class RiskVerdict(StrEnum):
    """The two outcomes the Risk Engine may return."""

    APPROVED = "APPROVED"
    VETOED = "VETOED"


@dataclass(frozen=True, slots=True, kw_only=True)
class RiskDecision:
    """The Risk Engine's ruling on a set of proposed orders.

    There is no "no opinion" outcome. A port that could return ``None`` would let
    an ambiguous result be read as approval by a careless caller, and the veto
    must always be able to say no (ARCHITECTURE.md 9.1; skill.md 10).

    Attributes:
        verdict: Approval or veto.
        reasons: Human-readable rationale. Required for a veto so that the audit
            trail records *why* capital was not deployed.
    """

    verdict: RiskVerdict
    reasons: tuple[str, ...] = field(default=())

    def __post_init__(self) -> None:
        """Require a stated reason for every veto.

        Raises:
            InvariantViolationError: If a veto carries no reason.
        """
        if self.verdict is RiskVerdict.VETOED and not self.reasons:
            raise InvariantViolationError(
                "a risk veto must state at least one reason; an unexplained veto "
                "cannot be reviewed, appealed, or audited"
            )

    @property
    def is_approved(self) -> bool:
        """Whether the proposed orders may proceed."""
        return self.verdict is RiskVerdict.APPROVED


class RiskPort(Protocol):
    """The independent risk veto, invoked around every order.

    Strategies and portfolio construction never import this port; the runtime
    routes orders through it (ARCHITECTURE.md 4.10, 9.1). Import-linter contracts
    3, 4 and 6 make the alternative unreachable.

    Implemented by ``qrp.risk`` at ROADMAP.md P7.1.
    """

    def evaluate(
        self, proposed: tuple[Order, ...], portfolio: PortfolioState
    ) -> RiskDecision:
        """Rule on a set of proposed orders.

        Args:
            proposed: The orders awaiting approval.
            portfolio: Current holdings and exposures.

        Returns:
            An approval or a veto. Never ``None``.
        """
        ...


@runtime_checkable
class OrderAck(Protocol):
    """A venue's acknowledgement of a submitted order.

    Two members, declared at ROADMAP.md P2.3 as an **additive** refinement of the
    empty marker M1.1 shipped. Both are the minimum required to make
    :class:`ExecutionPort`'s own stated guarantees *observable*, and an
    unobservable guarantee cannot be conformance-tested:

    - Without ``client_order_id`` a caller cannot correlate an acknowledgement
      back to the order it acknowledges, so the ack carries no usable information.
    - Without ``is_duplicate`` the idempotency contract in
      :class:`ExecutionPort` — "re-submitting an order already accepted is a
      no-op, not a duplicate" — has no observable consequence, and a backtest
      broker that silently double-books would pass every test a live adapter
      passes. That divergence is precisely the research-to-production skew the
      shared abstraction exists to prevent (`skill.md` §16).

    Nothing venue-specific is added: no venue order id, no timestamp, no status
    enum. Those belong to the concrete acknowledgement at ROADMAP.md P9.1, which
    may carry whatever a venue returns provided it still satisfies this Protocol.

    ``runtime_checkable`` so the conformance suite in ``tests/execution_contract``
    can assert that what crosses the port satisfies the declared shape rather than
    an adapter's concrete class.
    """

    @property
    def client_order_id(self) -> str:
        """The deterministic id of the order being acknowledged."""
        ...

    @property
    def is_duplicate(self) -> bool:
        """Whether this acknowledged an order the venue had already accepted.

        ``True`` means the submission was recognised as a repeat of an order
        already working and was therefore a no-op. It is not an error: idempotent
        re-submission is the designed recovery path (ARCHITECTURE.md 10.2).
        """
        ...


class ExecutionPort(Protocol):
    """The single execution abstraction, identical across backtest, paper and live.

    Implemented by the simulated broker in ``qrp.backtesting`` (ROADMAP.md P8.1)
    and by live broker adapters in ``qrp.execution`` (ROADMAP.md P9.2). Both
    satisfy this same contract, and the domain cannot tell them apart — that
    substitutability is the guarantee (ARCHITECTURE.md 5.2, 5.3).

    Submission is idempotent on ``Order.client_order_id``: re-submitting an order
    already accepted is a no-op, not a duplicate (ARCHITECTURE.md 10.2).
    """

    def submit(self, order: Order) -> OrderAck:
        """Submit an order for execution.

        Args:
            order: The order to submit. Must already be in
                :attr:`~qrp.core.order.OrderState.RISK_APPROVED`; submitting an
                order that has not passed the Risk Engine is a contract violation.

        Returns:
            The venue's acknowledgement.
        """
        ...

    def cancel(self, client_order_id: str) -> OrderAck:
        """Request cancellation of a working order.

        Args:
            client_order_id: The deterministic id of the order to cancel.

        Returns:
            The venue's acknowledgement.
        """
        ...


class BrokerPort(Protocol):
    """Account-level broker operations behind a Hexagonal adapter.

    Kept separate from :class:`ExecutionPort` so that adding a venue means writing
    an adapter, never editing the domain (ARCHITECTURE.md 4.12). Implemented by
    ``qrp.execution`` adapters for IBKR, Alpaca and CCXT at ROADMAP.md P9.2.
    """

    def positions(self) -> PortfolioState:
        """Read current positions as the broker reports them.

        Returns:
            The broker's view of holdings, for reconciliation against ours.
        """
        ...

    def open_orders(self) -> tuple[Order, ...]:
        """Read orders the broker considers working.

        Used by the reconciliation loop to detect orphans after a disconnect
        (ARCHITECTURE.md 10.2).

        Returns:
            The broker's view of working orders.
        """
        ...
