"""The independent Risk Engine and its total ``Approval | Veto`` verdict.

`skill.md` §10: *"Risk management is not a module; it is a veto power that
overrides every other module."* `architecture.md` §9.1 gives it veto authority
invoked by the runtime around every order, and §4.10 states the interface as
``evaluate(...) -> Approval | Veto``. `governance.md` §9 makes the veto
non-delegable: no limit here is chosen by this code.

Totality
--------

The verdict is a **two-member sum type**. There is no third state, no ``None``,
no "no opinion", and no default. An unevaluated allocation therefore has no
representation as approved — the only way to hold an :class:`Approval` is to have
been handed one by :meth:`RiskEngine.evaluate`, which constructs it only after
every applicable control has been examined.

:class:`Veto` carries **its reasons and the limits that bound**. ADR-0010 made
veto rate answerable as a query over state rather than as a join against another
table, and M6.1b's ``SizedPosition.cap_bound`` continued the pattern; a veto that
recorded only "refused" would put the audit back to re-running the engine.

What this is not
----------------

* **Not the kill switch.** The NORMAL/DEGRADED/HALT_NEW/FLATTEN/SHUTDOWN machine
  of `architecture.md` §9.3, its circuit breakers and its documented manual reset
  are roadmap.md **P7.1b** and are absent here. A veto refuses *this* proposal; it
  does not change the platform's state.
* **Not the order path.** ``qrp.core.ports.trading.RiskPort`` is declared over
  ``tuple[Order, ...]``, and orders are roadmap.md P9. This engine rules on
  M6.1b's :class:`~qrp.risk.sizing.SizedAllocation`, which is what exists to be
  ruled on; ``docs/risk.md`` records the relationship rather than amending the
  port.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.risk.limits import BookState, ControlStage, LimitBook, LimitBreach
from qrp.risk.measures import Diagnostic, ValueAtRisk
from qrp.risk.sizing import SizedAllocation


@dataclass(frozen=True, slots=True)
class Approval:
    """The proposal may proceed. Every applicable control was examined.

    Attributes:
        stage: The stage evaluated.
        controls: The controls that were checked, in order. Recorded because an
            approval that did not say what it examined is indistinguishable from
            one produced by an empty limit book.
        diagnostics: Readings that are reported and never bind — VaR among them,
            per `architecture.md` §9.2.
        asof: The decision instant.
        available_ts: The maximum over the inputs' knowability.

    Raises:
        InvariantViolationError: If no control was examined.
    """

    stage: ControlStage
    controls: tuple[str, ...]
    diagnostics: tuple[Diagnostic, ...]
    asof: Timestamp
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Refuse an approval that examined nothing.

        Raises:
            InvariantViolationError: If the control list is empty.
        """
        if not self.controls:
            raise InvariantViolationError(
                "an approval must name the controls it examined; one that "
                "examined none is not an approval, it is an unevaluated "
                "allocation wearing the word."
            )
        require_utc(self.asof, "asof")
        require_utc(self.available_ts, "available_ts")


@dataclass(frozen=True, slots=True)
class Veto:
    """The proposal is refused, with the limits that bound.

    Attributes:
        stage: The stage evaluated.
        breaches: Every breach found. At least one.
        diagnostics: Readings that are reported and never bind.
        asof: The decision instant.
        available_ts: The maximum over the inputs' knowability.

    Raises:
        InvariantViolationError: If no breach is recorded.
    """

    stage: ControlStage
    breaches: tuple[LimitBreach, ...]
    diagnostics: tuple[Diagnostic, ...]
    asof: Timestamp
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Require at least one recorded breach.

        Raises:
            InvariantViolationError: If the breach list is empty.
        """
        if not self.breaches:
            raise InvariantViolationError(
                "a veto must record at least one breach: which control, what "
                "bound, what was observed. ADR-0010 made veto rate answerable "
                "from state rather than by a join, and an unexplained veto "
                "cannot be reviewed, appealed, or audited."
            )
        require_utc(self.asof, "asof")
        require_utc(self.available_ts, "available_ts")

    @property
    def reasons(self) -> tuple[str, ...]:
        """Return the human-readable statement of each breach.

        Returns:
            One line per breach.
        """
        return tuple(breach.detail for breach in self.breaches)

    @property
    def binding_controls(self) -> tuple[str, ...]:
        """Return the names of the controls that bound.

        Returns:
            One control name per breach, in `architecture.md` §9.2 row order.
        """
        return tuple(breach.control for breach in self.breaches)


#: The Risk Engine's ruling. Two members, total, never ``None``.
#:
#: Named ``RiskRuling`` rather than ``RiskVerdict`` because
#: ``qrp.core.ports.trading.RiskVerdict`` is already the ``StrEnum`` on the
#: declared port, and two different things under one name in one system is how a
#: refusal gets read as an enum member.
type RiskRuling = Approval | Veto


@dataclass(frozen=True, slots=True)
class RiskEngine:
    """The independent veto over a sized allocation.

    Holds a fully configured :class:`~qrp.risk.limits.LimitBook`. There is no
    partially configured engine: every control is a required field of the book,
    so an unconfigured limit fails before an engine exists to approve anything.

    Attributes:
        limits: The configured control table.
        diagnostic_var: The VaR reading published alongside every ruling.
            `architecture.md` §9.2 requires VaR to be **reported**; it is inert
            here, and :class:`~qrp.risk.measures.ValueAtRisk` has no path into a
            limit for it to take.
    """

    limits: LimitBook
    diagnostic_var: ValueAtRisk

    def evaluate(
        self, proposal: SizedAllocation, state: BookState, stage: ControlStage
    ) -> RiskRuling:
        """Rule on a proposed allocation. Returns an approval or a veto, never ``None``.

        Every control applicable at ``stage`` is examined — the engine does not
        stop at the first breach, because a veto that named one bound limit while
        two were breached would understate what has to be fixed.

        Args:
            proposal: M6.1b's sized allocation.
            state: The observed book.
            stage: Which of `architecture.md` §9.2's columns to evaluate.

        Returns:
            An :class:`Approval` or a :class:`Veto`.

        Raises:
            InvariantViolationError: If the proposal and the observed book
                disagree about the decision instant. Ruling on a book from one
                moment against a proposal from another compares two different
                states of the world and calls the answer a risk decision.
        """
        if proposal.asof != state.asof:
            raise InvariantViolationError(
                f"the proposal is asof {proposal.asof} and the book is asof "
                f"{state.asof}. A veto must rule on one instant: comparing a "
                f"proposal against a book from a different moment produces a "
                f"decision about neither."
            )
        applicable = self.limits.for_stage(stage)
        breaches = tuple(
            breach
            for breach in (limit.check(state, stage) for limit in applicable)
            if breach is not None
        )
        diagnostics = (self.diagnostic_var.report(state.losses),)
        available_ts = max(proposal.available_ts, state.available_ts)
        if breaches:
            return Veto(
                stage=stage,
                breaches=breaches,
                diagnostics=diagnostics,
                asof=state.asof,
                available_ts=available_ts,
            )
        return Approval(
            stage=stage,
            controls=tuple(limit.control for limit in applicable),
            diagnostics=diagnostics,
            asof=state.asof,
            available_ts=available_ts,
        )


def veto_rate(rulings: tuple[RiskRuling, ...]) -> Decimal:
    """Return the share of rulings that were vetoes.

    ADR-0010's requirement made concrete: veto rate is a property of the recorded
    rulings, computed without joining against any other table.

    Args:
        rulings: The rulings to summarise.

    Returns:
        Vetoes as a fraction of all rulings.

    Raises:
        InvariantViolationError: If no rulings are supplied. A rate over an empty
            set is not zero; it is undefined, and reporting zero would read as
            "the veto never fires".
    """
    if not rulings:
        raise InvariantViolationError(
            "a veto rate over zero rulings is undefined, not zero. Reporting "
            "zero here would read as 'the veto never fired' when in fact nothing "
            "was ever evaluated."
        )
    vetoed = sum(1 for ruling in rulings if isinstance(ruling, Veto))
    return Decimal(vetoed) / Decimal(len(rulings))
