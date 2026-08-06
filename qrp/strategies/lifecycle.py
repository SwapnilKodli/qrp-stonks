"""Strategy lifecycle and retirement criteria that cannot be relaxed.

`skill.md` §14: retirement criteria are fixed **before** deployment and cannot be
relaxed while a strategy is losing. `GOVERNANCE.md` §9 makes limit-widening
non-delegable.

**The structural consequence, which is this module's reason for existing:
:class:`RetirementCriteria` is frozen, and the only operation that returns a
modified copy is :meth:`RetirementCriteria.tighten`, which refuses any value that
would make retirement less likely.** There is no ``relax``, no ``widen``, no
``with_``, and no setter. A caller holding a criteria object cannot loosen it,
because the method that would do so does not exist.

Why that matters more than a policy would: the moment a human wants to move a
retirement threshold is precisely the moment it is about to trigger. A rule that
depends on nobody editing a number during a drawdown is not a rule. `skill.md`
§14's phrasing — *cannot be relaxed while a strategy is losing* — describes a
temptation, and the answer to a temptation is to remove the affordance.

The lifecycle itself follows the ``qrp.core.order`` precedent: one explicit
transition mapping, read off in a single place, rather than conditionals
scattered across the module.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final

from qrp.core.exceptions import InvariantViolationError


class StrategyState(StrEnum):
    """Where a strategy sits in its deployment lifecycle.

    ``PROPOSED`` — registered, rationale stated, nothing running.
    ``PAPER`` — trading simulated capital.
    ``LIVE`` — trading real capital.
    ``RETIRED`` — terminal. A retired strategy is never revived; a new attempt is
    a new strategy with its own rationale, because the evidence that retired the
    old one is part of the record (`skill.md` §22).
    """

    PROPOSED = "PROPOSED"
    PAPER = "PAPER"
    LIVE = "LIVE"
    RETIRED = "RETIRED"


#: The only terminal state. Retirement is one-way.
TERMINAL_STATES: Final[frozenset[StrategyState]] = frozenset({StrategyState.RETIRED})

#: The complete legal-transition relation, as one explicit mapping — the
#: ``qrp.core.order`` precedent (CONTRIBUTING.md 7.2).
#:
#: **Every non-terminal state can reach RETIRED.** Retiring is always available,
#: from anywhere, without ceremony: the asymmetry between how easy it is to stop
#: and how deliberate it is to promote is the point. `skill.md` §14 fixes the
#: criteria; this makes acting on them frictionless.
#:
#: **LIVE cannot return to PAPER.** Demoting a live strategy is retirement — the
#: capital came off the table either way, and a PAPER state reached from LIVE
#: would be a place to park a failing strategy while its criteria were
#: reconsidered, which is the exact manoeuvre 14 forbids.
LEGAL_TRANSITIONS: Final[dict[StrategyState, frozenset[StrategyState]]] = {
    StrategyState.PROPOSED: frozenset({StrategyState.PAPER, StrategyState.RETIRED}),
    StrategyState.PAPER: frozenset({StrategyState.LIVE, StrategyState.RETIRED}),
    StrategyState.LIVE: frozenset({StrategyState.RETIRED}),
    StrategyState.RETIRED: frozenset(),
}


@dataclass(frozen=True, slots=True)
class RetirementCriteria:
    """What would end this strategy, fixed before any capital is at risk.

    Frozen, and modifiable only through :meth:`tighten`. See the module
    docstring for why there is no counterpart.

    Attributes:
        max_drawdown: Retire if drawdown exceeds this fraction. **Tightening
            lowers it** — a smaller tolerated loss retires sooner.
        min_sharpe: Retire if realised Sharpe falls below this. **Tightening
            raises it** — a higher bar retires sooner.
        max_days_underwater: Retire after this many consecutive days below the
            prior high-water mark. **Tightening lowers it.**
    """

    max_drawdown: Decimal
    min_sharpe: Decimal
    max_days_underwater: int

    def __post_init__(self) -> None:
        """Validate the criteria are usable as a retirement rule.

        Raises:
            InvariantViolationError: If a threshold could never trigger.
        """
        if not isinstance(self.max_drawdown, Decimal) or not isinstance(
            self.min_sharpe, Decimal
        ):
            raise InvariantViolationError(
                "retirement thresholds must be Decimal, not float: a criterion "
                "compared with binary floating point can straddle its own "
                "boundary, and this one decides whether capital keeps trading"
            )
        if not Decimal(0) < self.max_drawdown <= Decimal(1):
            raise InvariantViolationError(
                f"max_drawdown must lie in (0, 1]; got {self.max_drawdown}. Zero "
                f"retires immediately and above one can never trigger, so "
                f"neither is a criterion."
            )
        if self.max_days_underwater < 1:
            raise InvariantViolationError(
                f"max_days_underwater must be >= 1; got "
                f"{self.max_days_underwater}. Zero retires before the first "
                f"observation."
            )

    def tighten(
        self,
        *,
        max_drawdown: Decimal | None = None,
        min_sharpe: Decimal | None = None,
        max_days_underwater: int | None = None,
    ) -> RetirementCriteria:
        """Return a copy with one or more criteria made **stricter**.

        The only mutator on this class, and it refuses every loosening move.
        Omitted arguments are left unchanged.

        Args:
            max_drawdown: New drawdown limit. Must be **lower** than the current.
            min_sharpe: New Sharpe floor. Must be **higher** than the current.
            max_days_underwater: New underwater limit. Must be **lower**.

        Returns:
            A new, stricter :class:`RetirementCriteria`.

        Raises:
            InvariantViolationError: If any argument would loosen a criterion, or
                if nothing was supplied.
        """
        if max_drawdown is None and min_sharpe is None and max_days_underwater is None:
            raise InvariantViolationError(
                "tighten() was called with nothing to tighten. Passing no "
                "arguments is more likely a mistake than an intent, so it is "
                "refused rather than silently returning an identical object."
            )

        if max_drawdown is not None and max_drawdown >= self.max_drawdown:
            raise _refusal("max_drawdown", self.max_drawdown, max_drawdown, "lower")
        if min_sharpe is not None and min_sharpe <= self.min_sharpe:
            raise _refusal("min_sharpe", self.min_sharpe, min_sharpe, "higher")
        if (
            max_days_underwater is not None
            and max_days_underwater >= self.max_days_underwater
        ):
            raise _refusal(
                "max_days_underwater",
                self.max_days_underwater,
                max_days_underwater,
                "lower",
            )

        return dataclasses.replace(
            self,
            max_drawdown=self.max_drawdown if max_drawdown is None else max_drawdown,
            min_sharpe=self.min_sharpe if min_sharpe is None else min_sharpe,
            max_days_underwater=(
                self.max_days_underwater
                if max_days_underwater is None
                else max_days_underwater
            ),
        )

    def fingerprint_part(self) -> str:
        """Return a canonical string for content hashing.

        Returns:
            The criteria rendered stably.
        """
        return (
            f"dd={self.max_drawdown.normalize()}"
            f"|sharpe={self.min_sharpe.normalize()}"
            f"|days={self.max_days_underwater}"
        )


def _refusal(
    field_name: str, current: object, offered: object, direction: str
) -> InvariantViolationError:
    """Build the error raised when a tighten would loosen.

    Args:
        field_name: Which criterion.
        current: Its present value.
        offered: The value offered.
        direction: The direction a tightening must move.

    Returns:
        The error to raise.
    """
    return InvariantViolationError(
        f"refusing to relax {field_name}: {offered} is not {direction} than the "
        f"current {current}. Retirement criteria are fixed before deployment "
        f"(skill.md 14) and may be tightened or trigger retirement, never "
        f"relaxed. The moment somebody wants to move a threshold is the moment "
        f"it is about to trigger, and widening a limit is non-delegable in any "
        f"case (GOVERNANCE.md 9). If the criterion is genuinely wrong, that is a "
        f"NEW STRATEGY VERSION with its own rationale — not an edit to this one."
    )


def transition(state: StrategyState, to_state: StrategyState) -> StrategyState:
    """Advance a strategy's lifecycle state.

    Pure: takes and returns a state, holding no strategy identity, so it can be
    reasoned about and tested exhaustively like the order FSM.

    Args:
        state: Current state.
        to_state: State to move to.

    Returns:
        ``to_state``.

    Raises:
        InvariantViolationError: If the transition is not legal.
    """
    allowed = LEGAL_TRANSITIONS[state]
    if to_state not in allowed:
        permitted = sorted(s.value for s in allowed) or ["<terminal: none>"]
        raise InvariantViolationError(
            f"strategy cannot move {state.value} -> {to_state.value}; only "
            f"{permitted} are legal from {state.value}. Note in particular that "
            f"LIVE does not return to PAPER: demoting a live strategy is "
            f"retirement, and a PAPER state reached from LIVE would be somewhere "
            f"to park a failing strategy while its criteria were reconsidered."
        )
    return to_state


def is_terminal(state: StrategyState) -> bool:
    """Report whether a state admits no further transition.

    Args:
        state: The state to check.

    Returns:
        True if the strategy is retired.
    """
    return state in TERMINAL_STATES
