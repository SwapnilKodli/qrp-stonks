"""The canonical :class:`~qrp.core.ports.trading.RiskPort` implementation.

`architecture.md` §9.1: *the Risk Engine is a separate module with veto
authority, **invoked by the runtime around every order***. That sentence needs a
port-shaped seam to be true of anything, and this is it.

**Not a backtest adapter.** It lives in ``qrp.risk`` because there is exactly one
risk veto and every runtime — backtest, paper, live — routes through the same
one. A ``BacktestRiskGate`` would be the research-to-production skew `skill.md`
§16 names as the thing the shared abstraction exists to prevent, and
``tests/architecture/test_shared_execution_objects.py`` fails if one appears.

What it bridges
---------------

``RiskPort.evaluate(proposed: tuple[Order, ...], portfolio: PortfolioState) ->
RiskDecision`` speaks in orders. :class:`~qrp.risk.engine.RiskEngine` speaks in
M6.1b's :class:`~qrp.risk.sizing.SizedAllocation` and P7.1a's
:class:`~qrp.risk.limits.BookState`. **Both are right for their own layer**, and
the mismatch is the P6.1b-reported port-ordering divergence surfacing where it
was always going to: at the first real order path.

This gate does not resolve that divergence — `governance.md` §8.6, and it is with
the Founder. It **composes** the two: the runtime constructs a gate for the
decision cycle it is in, carrying the proposal and stage the engine needs, and
the gate then answers order-shaped questions for that cycle. Nothing is
recomputed and no second veto exists.

The refusal is total
--------------------

Every order in a batch shares the batch's ruling. A per-order verdict would need
a per-order proposal, which is exactly the sizing the engine already did — and
splitting a book-level control like gross exposure or the CVaR budget across
individual orders would let a batch pass that the book fails.
"""

from __future__ import annotations

from dataclasses import dataclass

from qrp.core.exceptions import InvariantViolationError
from qrp.core.order import Order, OrderState
from qrp.core.ports._payloads import PortfolioState
from qrp.core.ports.trading import RiskDecision, RiskVerdict
from qrp.risk.engine import Approval, RiskEngine, Veto
from qrp.risk.limits import BookState, ControlStage
from qrp.risk.sizing import SizedAllocation


@dataclass(frozen=True, slots=True)
class RiskEngineGate:
    """Answers order-shaped risk questions for one decision cycle.

    Attributes:
        engine: The one Risk Engine. Imported, never subclassed or mirrored.
        proposal: The sized allocation this cycle's orders implement.
        stage: Which `architecture.md` §9.2 column to evaluate. Orders are ruled
            on **pre-trade** by the runtime; the field is explicit rather than
            defaulted because a control's applicability is declared per stage and
            a silent default would pick one.
    """

    engine: RiskEngine
    proposal: SizedAllocation
    stage: ControlStage

    def evaluate(
        self, proposed: tuple[Order, ...], portfolio: PortfolioState
    ) -> RiskDecision:
        """Rule on a batch of proposed orders.

        Args:
            proposed: The orders awaiting approval. At least one.
            portfolio: The observed book. Must be a
                :class:`~qrp.risk.limits.BookState` — ``PortfolioState`` is still
                the empty placeholder Protocol ``qrp.core.ports._payloads``
                declares, which everything satisfies structurally, so the check
                is made here rather than trusted to the type.

        Returns:
            An approval or a veto carrying every breached control.

        Raises:
            InvariantViolationError: If the batch is empty, if an order has not
                been validated, or if the portfolio state is not a
                :class:`~qrp.risk.limits.BookState`.
        """
        if not proposed:
            raise InvariantViolationError(
                "an empty order batch is not an approval. Returning APPROVED for "
                "zero orders would let a caller read 'nothing was refused' as "
                "'everything was checked', which is the vacuous pass this "
                "repository has found nine times."
            )
        if not isinstance(portfolio, BookState):
            raise InvariantViolationError(
                f"the risk gate needs the observed book, not "
                f"{type(portfolio).__name__}. PortfolioState is still the empty "
                f"placeholder Protocol from roadmap.md P1.1, so it constrains "
                f"nothing and this check cannot be delegated to the type."
            )
        unready = sorted(
            order.client_order_id
            for order in proposed
            if order.state is not OrderState.VALIDATED
        )
        if unready:
            raise InvariantViolationError(
                f"these orders are not VALIDATED and cannot be presented to Risk: "
                f"{unready}. architecture.md 10.1 places RISK_APPROVED between "
                f"VALIDATED and SUBMITTED; presenting an order in any other state "
                f"would let the veto rule on something the FSM has not admitted."
            )

        ruling = self.engine.evaluate(self.proposal, portfolio, self.stage)
        if isinstance(ruling, Veto):
            return RiskDecision(verdict=RiskVerdict.VETOED, reasons=ruling.reasons)
        # `RiskRuling` is a two-member sum type, so the remaining case is an
        # approval. Narrowing it explicitly rather than falling through means a
        # third member added later fails here instead of being read as approved.
        if isinstance(ruling, Approval):
            return RiskDecision(verdict=RiskVerdict.APPROVED)
        raise InvariantViolationError(
            f"the Risk Engine returned {type(ruling).__name__}, which is neither "
            f"an Approval nor a Veto. RiskRuling is total by design; an "
            f"unrecognised ruling must never be read as approval."
        )
