"""A decay threshold committed before the drawdown that would move it.

`architecture.md` §21.2: the Learning & Research Engine detects alpha decay and,
*"when a pre-committed threshold is crossed, launch research automatically. It
never deploys."* `skill.md` §14 explains why the threshold has to be
pre-committed: *the moment a human wants to move it is precisely the moment it
is about to trigger*.

M5.1 built :class:`~qrp.strategies.lifecycle.RetirementCriteria` frozen and
tighten-only for exactly that reason, and M12.A U2 assesses a strategy against
it. **This is the same discipline one level down**: a threshold that says *this
signal is decaying*, committed in advance, and a system whose only job is to
notice and say so.

The affordance is removed, not documented away
------------------------------------------------

:class:`DecayThreshold` is frozen, and the only operation returning a modified
copy is :meth:`DecayThreshold.tighten`, which refuses every loosening move.
There is no ``relax``, no ``widen``, no ``with_`` and no setter — a caller
holding one cannot loosen it because the method that would do so does not exist.

**:attr:`DecayThreshold.minimum_observations` is not tightenable in either
direction**, and that is a decision rather than an omission. `skill.md` §19.5
names the trade: *"Answering too early kills good strategies (and burns trials);
answering too late bleeds capital."* Lowering the floor makes the detector fire
sooner on less evidence; raising it delays a verdict the criteria were written to
produce. Neither direction is unambiguously stricter, so neither is offered. The
sample floor is part of what was committed, and changing it changes what the test
means.

No LLM. `skill.md` Axiom 6.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from qrp.core.exceptions import InvariantViolationError

#: The fewest decided events a decay verdict may rest on. **A floor on the
#: floor**, not the threshold itself: `skill.md` §19.5 makes answering too early
#: the failure that kills good strategies, and a hit rate over one event is not
#: evidence that an edge has gone.
MINIMUM_SAMPLE_FLOOR: Final = 2


@dataclass(frozen=True, slots=True)
class DecayThreshold:
    """What would say this signal's edge has gone, fixed before it might.

    Attributes:
        minimum_hit_rate: Below this share of decided events called correctly,
            the signal is proposed for review. **Tightening raises it** — a
            higher bar proposes sooner.
        maximum_consecutive_misses: A run of wrong calls this long proposes
            review. **Tightening lowers it.**
        minimum_observations: The fewest decided events a verdict may rest on.
            **Not tightenable** — see the module docstring.
        basis: Why these levels, and what evidence they were set from. Required
            and non-blank: `governance.md` §9 makes the disposition of a live
            signal non-delegable, and a level nobody wrote a reason for is a
            placeholder that will be argued with during a drawdown.

    Raises:
        InvariantViolationError: If a level could never trigger, if the sample
            floor is below :data:`MINIMUM_SAMPLE_FLOOR`, or if the basis is
            blank.
    """

    minimum_hit_rate: Decimal
    maximum_consecutive_misses: int
    minimum_observations: int
    basis: str

    def __post_init__(self) -> None:
        """Validate the threshold.

        Raises:
            InvariantViolationError: If it could never trigger or is unexplained.
        """
        if not self.basis.strip():
            raise InvariantViolationError(
                "a decay threshold needs a written basis. GOVERNANCE.md 9 makes "
                "the disposition of a live signal non-delegable, and skill.md 14 "
                "is explicit that the moment a human wants to move a threshold "
                "is the moment it is about to trigger -- a level with no recorded "
                "reason is the one that gets argued with then."
            )
        if not isinstance(self.minimum_hit_rate, Decimal):
            raise InvariantViolationError(
                "the hit-rate floor must be Decimal, not float: a criterion "
                "compared with binary floating point can straddle its own "
                "boundary, and this one decides whether a live signal is "
                "questioned."
            )
        if not Decimal(0) < self.minimum_hit_rate < Decimal(1):
            raise InvariantViolationError(
                f"the hit-rate floor must lie strictly inside (0, 1); got "
                f"{self.minimum_hit_rate}. At zero it can never trigger and at "
                f"one it triggers on any miss at all, so neither is a criterion."
            )
        if self.maximum_consecutive_misses < 1:
            raise InvariantViolationError(
                f"the consecutive-miss limit must be at least 1; got "
                f"{self.maximum_consecutive_misses}. Zero proposes review before "
                f"the signal has been wrong once."
            )
        if self.minimum_observations < MINIMUM_SAMPLE_FLOOR:
            raise InvariantViolationError(
                f"a decay verdict needs at least {MINIMUM_SAMPLE_FLOOR} decided "
                f"events; got {self.minimum_observations}. skill.md 19.5 makes "
                f"answering too early the failure that kills good strategies, "
                f"and a hit rate over one event is not evidence that an edge has "
                f"gone."
            )

    def tighten(
        self,
        *,
        minimum_hit_rate: Decimal | None = None,
        maximum_consecutive_misses: int | None = None,
    ) -> DecayThreshold:
        """Return a copy with one or both criteria made **stricter**.

        The only operation on this class that returns a modified threshold, and
        it refuses every loosening move. Omitted arguments are left unchanged.

        :attr:`minimum_observations` is deliberately absent: neither direction
        is unambiguously stricter, so neither is offered.

        Args:
            minimum_hit_rate: A new floor. Must be **higher** than the current.
            maximum_consecutive_misses: A new run limit. Must be **lower**.

        Returns:
            A new, stricter :class:`DecayThreshold`.

        Raises:
            InvariantViolationError: If either argument would loosen a
                criterion, or if nothing was supplied.
        """
        if minimum_hit_rate is None and maximum_consecutive_misses is None:
            raise InvariantViolationError(
                "tighten() was called with nothing to tighten. A no-op that "
                "returns a fresh object invites a caller to believe something "
                "changed."
            )
        if minimum_hit_rate is not None and minimum_hit_rate <= self.minimum_hit_rate:
            raise InvariantViolationError(
                f"a hit-rate floor of {minimum_hit_rate} is not stricter than "
                f"the committed {self.minimum_hit_rate}; tightening RAISES it. "
                f"There is no operation on this class that lowers one, because "
                f"the moment somebody wants to is the moment it is about to "
                f"trigger (skill.md 14)."
            )
        if (
            maximum_consecutive_misses is not None
            and maximum_consecutive_misses >= self.maximum_consecutive_misses
        ):
            raise InvariantViolationError(
                f"a consecutive-miss limit of {maximum_consecutive_misses} is "
                f"not stricter than the committed "
                f"{self.maximum_consecutive_misses}; tightening LOWERS it."
            )
        changes: dict[str, object] = {}
        if minimum_hit_rate is not None:
            changes["minimum_hit_rate"] = minimum_hit_rate
        if maximum_consecutive_misses is not None:
            changes["maximum_consecutive_misses"] = maximum_consecutive_misses
        replace: Final = dataclasses.replace
        tightened: DecayThreshold = replace(self, **changes)
        return tightened
