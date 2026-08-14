"""The kill-switch state machine, transcribed from `architecture.md` §9.3.

`skill.md` §14 is unusually blunt: even fully automated systems have human
operators, and their discretionary interventions are the most common cause of
failure. Its immutable operator rules are encoded here or nowhere — *no manual
override except the documented kill switch*, *every intervention logged with
timestamp and rationale*.

P7.1a built the thing that can say no. This is the thing that stops the system
when saying no is no longer enough.

The diagram, and only the diagram
---------------------------------

::

    [*]      -> NORMAL
    NORMAL   -> DEGRADED   : soft limit breach
    DEGRADED -> NORMAL     : recovered
    DEGRADED -> HALT_NEW   : hard limit / drawdown
    HALT_NEW -> FLATTEN    : circuit breaker
    FLATTEN  -> SHUTDOWN   : emergency
    HALT_NEW -> NORMAL     : manual documented reset
    SHUTDOWN -> [*]

:data:`TRANSITIONS` is that table and nothing else. ADR-0010 exists because the
*order* FSM was transcribed with two edges missing, found only by comparing the
diagram against the implementation — so the comparison is mechanised in
``tests/risk/test_kill_switch.py`` rather than trusted.

**What the diagram does not contain is as load-bearing as what it does.** There
is no ``NORMAL -> HALT_NEW``, no ``DEGRADED -> FLATTEN``, no ``FLATTEN ->``
anything but ``SHUTDOWN``, and ``SHUTDOWN`` has no outgoing edge at all. A hard
breach arriving in ``NORMAL`` therefore escalates in **two steps**, through
``DEGRADED``, because the one-step edge does not exist. That costs one
observation of latency in a crisis and is **reported as ADR-0031, Proposed**,
not quietly added here (`governance.md` §8.6).

The manual reset is the only way back
-------------------------------------

``HALT_NEW -> NORMAL`` is reachable **only** through :meth:`KillSwitch.reset`,
which demands an operator identity and a rationale and records both. There is no
timeout, no auto-recovery, no retry, and no public method that could become one —
:meth:`KillSwitch.observe` cannot emit ``MANUAL_RESET`` for any input, which a
property test asserts over the whole reachable space.

The log is written first
------------------------

Every transition is appended to the hash-chained :class:`TransitionLog`
**before** the new state exists. If the append fails, no new
:class:`KillSwitch` is constructed and the old one is unchanged — so there is no
window in which the system has moved and the record has not. `architecture.md`
§9.3: *"every transition is logged immutably."*

What this does not do
---------------------

**``FLATTEN`` is a state, not an action.** Reaching it means positions *should*
be flattened; flattening requires order submission, which is ROADMAP.md P9 and
does not exist. The state is reachable and its effect is unimplemented, which is
recorded in ``docs/kill_switch.md`` rather than stubbed out here.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import StrEnum
from typing import Final

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.risk.engine import Approval, RiskRuling, Veto
from qrp.risk.limits import LimitBook

#: Separator for the hash-chain preimage. A character that cannot occur in any
#: field, so two different records cannot produce one preimage — the
#: ``derive_client_order_id`` idiom in ``qrp.core.order``, reused rather than
#: reinvented.
_FIELD_SEPARATOR: Final = "\x1f"

#: Chain anchor. The first record's predecessor, so position zero is verifiable
#: on the same rule as every other position.
GENESIS_DIGEST: Final = "0" * 64


class KillSwitchState(StrEnum):
    """The five states of `architecture.md` §9.3, and no others."""

    #: Trading proceeds under the configured limits.
    NORMAL = "NORMAL"

    #: A soft limit has been breached. Still trading, de-grossed.
    DEGRADED = "DEGRADED"

    #: No new risk. Existing positions stand. **Manual reset only.**
    HALT_NEW = "HALT_NEW"

    #: Positions should be flattened. **The action is ROADMAP.md P9 and does not
    #: exist**; reaching this state records the intent, nothing more.
    FLATTEN = "FLATTEN"

    #: Terminal. No outgoing edge exists in §9.3 and none exists here.
    SHUTDOWN = "SHUTDOWN"


class Trigger(StrEnum):
    """The six edge labels of `architecture.md` §9.3, verbatim."""

    SOFT_LIMIT_BREACH = "soft limit breach"
    RECOVERED = "recovered"
    HARD_LIMIT_BREACH = "hard limit / drawdown"
    CIRCUIT_BREAKER = "circuit breaker"
    EMERGENCY = "emergency"
    MANUAL_RESET = "manual documented reset"


#: The §9.3 diagram as data. Every key is one arrow; a pair absent from this
#: mapping is an arrow the diagram does not draw, and is refused.
TRANSITIONS: Final[Mapping[tuple[KillSwitchState, Trigger], KillSwitchState]] = {
    (KillSwitchState.NORMAL, Trigger.SOFT_LIMIT_BREACH): KillSwitchState.DEGRADED,
    (KillSwitchState.DEGRADED, Trigger.RECOVERED): KillSwitchState.NORMAL,
    (KillSwitchState.DEGRADED, Trigger.HARD_LIMIT_BREACH): KillSwitchState.HALT_NEW,
    (KillSwitchState.HALT_NEW, Trigger.CIRCUIT_BREAKER): KillSwitchState.FLATTEN,
    (KillSwitchState.FLATTEN, Trigger.EMERGENCY): KillSwitchState.SHUTDOWN,
    (KillSwitchState.HALT_NEW, Trigger.MANUAL_RESET): KillSwitchState.NORMAL,
}

#: States from which no edge leaves. ``SHUTDOWN --> [*]`` in the diagram is the
#: terminal marker, not a transition to another state.
TERMINAL_STATES: Final = frozenset({KillSwitchState.SHUTDOWN})


@dataclass(frozen=True, slots=True)
class ManualReset:
    """An operator's documented reset, whose two fields are both mandatory.

    `skill.md` §14: *"Every intervention logged with timestamp and rationale"*,
    and separation of duties means the identity matters as much as the reason.
    An anonymous reset cannot be reviewed and a reset without a stated reason
    cannot be post-mortemed, so neither is expressible.

    Attributes:
        operator: Who performed the reset.
        rationale: Why. Prose, recorded verbatim in the transition log.

    Raises:
        InvariantViolationError: If either field is blank.
    """

    operator: str
    rationale: str

    def __post_init__(self) -> None:
        """Refuse a blank identity or rationale.

        Raises:
            InvariantViolationError: If either is empty or whitespace.
        """
        if not self.operator.strip():
            raise InvariantViolationError(
                "a manual reset must name the operator performing it. skill.md 14 "
                "requires every intervention logged with timestamp and rationale, "
                "and separation of duties means an anonymous reset cannot be "
                "reviewed at all. There is no default operator."
            )
        if not self.rationale.strip():
            raise InvariantViolationError(
                "a manual reset must state its rationale. skill.md 14 requires a "
                "post-mortem after any limit breach, and a reset with no recorded "
                "reason leaves nothing to post-mortem. Resuming trading is a "
                "decision; it has to be an explained one."
            )


@dataclass(frozen=True, slots=True)
class TransitionRecord:
    """One immutable, hash-chained entry in the transition log.

    Attributes:
        sequence: Position in the chain, from zero.
        occurred_at: When the transition was recorded, UTC.
        from_state: State before.
        to_state: State after.
        trigger: The §9.3 edge label taken.
        operator: Who, for a manual reset. ``None`` for every automatic edge.
        rationale: Why, for a manual reset. ``None`` for every automatic edge.
        previous_digest: Digest of the preceding record, or
            :data:`GENESIS_DIGEST` at position zero.
        digest: This record's digest over its own content and
            ``previous_digest``.

    Raises:
        InvariantViolationError: If the sequence is negative, the timestamp is
            not UTC, or the operator and rationale disagree about whether this
            was a manual reset.
    """

    sequence: int
    occurred_at: Timestamp
    from_state: KillSwitchState
    to_state: KillSwitchState
    trigger: Trigger
    operator: str | None
    rationale: str | None
    previous_digest: str
    digest: str

    def __post_init__(self) -> None:
        """Validate the record's internal consistency.

        Raises:
            InvariantViolationError: If the sequence is negative, or the manual
                fields do not match the trigger.
        """
        if self.sequence < 0:
            raise InvariantViolationError(
                f"a transition sequence must be non-negative; got {self.sequence}."
            )
        require_utc(self.occurred_at, "occurred_at")
        manual = self.trigger is Trigger.MANUAL_RESET
        documented = self.operator is not None and self.rationale is not None
        if manual != documented:
            raise InvariantViolationError(
                f"trigger {self.trigger.value!r} and the documentation fields "
                f"disagree: operator={self.operator!r}, "
                f"rationale={self.rationale!r}. A manual reset carries both; an "
                f"automatic edge carries neither. Recording an automatic "
                f"transition as though an operator authorised it, or a reset as "
                f"though nobody did, both corrupt the audit trail."
            )

    def as_fields(self) -> dict[str, object]:
        """Return the record as flat log fields.

        The shape ``qrp.core.logging.LogRecord.fields`` takes, so a transition
        reaches the platform's one logging contract without a second serialiser.

        Returns:
            The record's fields, JSON-friendly.
        """
        return {
            "sequence": self.sequence,
            "occurred_at": self.occurred_at.isoformat(),
            "from_state": self.from_state.value,
            "to_state": self.to_state.value,
            "trigger": self.trigger.value,
            "operator": self.operator,
            "rationale": self.rationale,
            "previous_digest": self.previous_digest,
            "digest": self.digest,
        }


def transition_digest(
    *,
    sequence: int,
    occurred_at: Timestamp,
    from_state: KillSwitchState,
    to_state: KillSwitchState,
    trigger: Trigger,
    operator: str | None,
    rationale: str | None,
    previous_digest: str,
) -> str:
    """Return the chain digest for one transition.

    A pure function of the content and the predecessor's digest: no clock, no
    randomness, no process-local state, and **not** the built-in ``hash``, whose
    string seed is randomised per process. That is the same reasoning
    :func:`qrp.core.order.derive_client_order_id` records, and this reuses its
    idiom rather than inventing a second one.

    Args:
        sequence: Position in the chain.
        occurred_at: When the transition was recorded.
        from_state: State before.
        to_state: State after.
        trigger: The edge taken.
        operator: Who, for a manual reset.
        rationale: Why, for a manual reset.
        previous_digest: The preceding record's digest.

    Returns:
        A hexadecimal SHA-256 digest.
    """
    preimage = _FIELD_SEPARATOR.join(
        (
            str(sequence),
            require_utc(occurred_at, "occurred_at").isoformat(),
            from_state.value,
            to_state.value,
            trigger.value,
            operator or "",
            rationale or "",
            previous_digest,
        )
    )
    return hashlib.sha256(preimage.encode("utf-8")).hexdigest()


class TransitionLog:
    """Append-only, hash-chained record of every kill-switch transition.

    **Append is the only mutator.** There is no ``amend``, no ``delete``, no
    ``truncate``, and no index assignment — :attr:`entries` returns a ``tuple``,
    so a caller holding one cannot write through it. That absence is the
    guarantee; ``tests/risk/test_kill_switch.py`` asserts the public surface
    stays that shape rather than trusting a convention.

    The chain makes tampering *detectable* as well as awkward:
    :meth:`verify` re-derives every digest, so replacing an entry in the
    underlying list — which a determined caller can reach through the private
    attribute — breaks the chain at that position and at every position after.
    """

    __slots__ = ("_records",)

    def __init__(self) -> None:
        """Start an empty chain anchored at :data:`GENESIS_DIGEST`."""
        self._records: list[TransitionRecord] = []

    def __len__(self) -> int:
        """Return the number of records.

        Returns:
            The chain length.
        """
        return len(self._records)

    def __iter__(self) -> Iterator[TransitionRecord]:
        """Iterate the records in append order.

        Yields:
            Each record, oldest first.
        """
        return iter(self._records)

    @property
    def entries(self) -> tuple[TransitionRecord, ...]:
        """Return every record, oldest first.

        A ``tuple``, not the backing list: a caller cannot append, replace or
        delete through the value it is handed.

        Returns:
            The chain.
        """
        return tuple(self._records)

    @property
    def head_digest(self) -> str:
        """Return the digest the next record will chain onto.

        Returns:
            The last record's digest, or :data:`GENESIS_DIGEST` when empty.
        """
        return self._records[-1].digest if self._records else GENESIS_DIGEST

    def append(
        self,
        *,
        occurred_at: Timestamp,
        from_state: KillSwitchState,
        to_state: KillSwitchState,
        trigger: Trigger,
        reset: ManualReset | None = None,
    ) -> TransitionRecord:
        """Append one transition and return the record written.

        Args:
            occurred_at: When the transition was recorded.
            from_state: State before.
            to_state: State after.
            trigger: The edge taken.
            reset: The operator's documented reset, for ``MANUAL_RESET`` only.

        Returns:
            The appended record.
        """
        sequence = len(self._records)
        previous = self.head_digest
        operator = reset.operator if reset else None
        rationale = reset.rationale if reset else None
        record = TransitionRecord(
            sequence=sequence,
            occurred_at=occurred_at,
            from_state=from_state,
            to_state=to_state,
            trigger=trigger,
            operator=operator,
            rationale=rationale,
            previous_digest=previous,
            digest=transition_digest(
                sequence=sequence,
                occurred_at=occurred_at,
                from_state=from_state,
                to_state=to_state,
                trigger=trigger,
                operator=operator,
                rationale=rationale,
                previous_digest=previous,
            ),
        )
        self._records.append(record)
        return record

    def verify(self) -> None:
        """Re-derive the whole chain and refuse a tampered one.

        Raises:
            InvariantViolationError: If any record's sequence, predecessor link
                or digest disagrees with the chain it claims to be part of.
        """
        expected_previous = GENESIS_DIGEST
        for position, record in enumerate(self._records):
            if record.sequence != position:
                raise InvariantViolationError(
                    f"transition log entry at position {position} claims sequence "
                    f"{record.sequence}. The log is append-only and its sequence "
                    f"is its position; a mismatch means an entry was inserted, "
                    f"removed or reordered."
                )
            if record.previous_digest != expected_previous:
                raise InvariantViolationError(
                    f"transition log entry {position} chains onto "
                    f"{record.previous_digest} but its predecessor's digest is "
                    f"{expected_previous}. The chain is broken at this position, "
                    f"which means a prior entry was amended or deleted."
                )
            recomputed = transition_digest(
                sequence=record.sequence,
                occurred_at=record.occurred_at,
                from_state=record.from_state,
                to_state=record.to_state,
                trigger=record.trigger,
                operator=record.operator,
                rationale=record.rationale,
                previous_digest=record.previous_digest,
            )
            if recomputed != record.digest:
                raise InvariantViolationError(
                    f"transition log entry {position} carries digest "
                    f"{record.digest} but its content hashes to {recomputed}. The "
                    f"entry was altered after it was written; ARCHITECTURE.md 9.3 "
                    f"requires every transition logged IMMUTABLY."
                )
            expected_previous = record.digest


@dataclass(frozen=True, slots=True)
class BreakerPolicy:
    """Which controls are soft, which are hard, and when the breaker trips.

    **No field has a default.** Same standing as P7.1a's limits and the same
    reason: `skill.md` §14 fixes these before deployment, when the operator is
    calm, so they cannot be softened while a strategy is losing.

    Attributes:
        soft_controls: `architecture.md` §9.2 control names whose breach is a
            *soft* limit breach.
        hard_controls: Control names whose breach is a *hard* limit breach.
        degross_factor: The fraction every limit is tightened to on entering
            ``DEGRADED``. In ``(0, 1)`` — `skill.md` §14's drawdown protocol,
            *"-X% -> halve size"*, expressed as a configured factor rather than a
            number chosen here.
        consecutive_vetoes_to_trip: How many consecutive vetoes in ``HALT_NEW``
            trip the circuit breaker to ``FLATTEN``.
        emergency_controls: Control names whose breach in ``FLATTEN`` is the
            emergency that reaches ``SHUTDOWN``.

    Raises:
        InvariantViolationError: If a control is both soft and hard, if either
            set is empty, if the factor is outside ``(0, 1)``, or if the trip
            count is not strictly positive.
    """

    soft_controls: frozenset[str]
    hard_controls: frozenset[str]
    degross_factor: Decimal
    consecutive_vetoes_to_trip: int
    emergency_controls: frozenset[str]

    def __post_init__(self) -> None:
        """Validate the policy.

        Raises:
            InvariantViolationError: If the policy is incoherent or incomplete.
        """
        both = sorted(self.soft_controls & self.hard_controls)
        if both:
            raise InvariantViolationError(
                f"these controls are classified BOTH soft and hard: {both}. The "
                f"classification decides whether a breach degrades the system or "
                f"halts it, and an ambiguous control would resolve by whichever "
                f"branch happened to be tested first."
            )
        for name, values in (
            ("soft_controls", self.soft_controls),
            ("hard_controls", self.hard_controls),
            ("emergency_controls", self.emergency_controls),
        ):
            if not values:
                raise InvariantViolationError(
                    f"{name} is empty. A breaker policy that classifies no "
                    f"control never fires on that severity, which is a kill "
                    f"switch that cannot be reached rather than one that is off."
                )
        if not (Decimal(0) < self.degross_factor < Decimal(1)):
            raise InvariantViolationError(
                f"the de-gross factor must lie strictly inside (0, 1); got "
                f"{self.degross_factor}. At or above one it would not tighten "
                f"anything -- and P7.1a's limits refuse to widen, so it would "
                f"raise rather than de-gross. At zero it forbids every position, "
                f"which is HALT_NEW expressed as a limit."
            )
        if self.consecutive_vetoes_to_trip < 1:
            raise InvariantViolationError(
                f"the circuit breaker must trip after at least one veto; got "
                f"{self.consecutive_vetoes_to_trip}. A count of zero trips before "
                f"anything has been observed."
            )

    def severity(self, ruling: RiskRuling) -> frozenset[str]:
        """Return the classified controls a ruling breached.

        Args:
            ruling: The Risk Engine's verdict.

        Returns:
            The breached control names. Empty for an approval.
        """
        if isinstance(ruling, Approval):
            return frozenset()
        return frozenset(ruling.binding_controls)


@dataclass(frozen=True, slots=True)
class KillSwitch:
    """The machine. Frozen: every transition returns a new one.

    Attributes:
        state: The current state.
        log: The append-only transition log. Shared by reference across the
            successive :class:`KillSwitch` values of one run, because the chain
            is the run's history rather than one state's.
        consecutive_vetoes: How many vetoes have arrived without an intervening
            approval. The circuit breaker's counter.
    """

    state: KillSwitchState = KillSwitchState.NORMAL
    log: TransitionLog = field(default_factory=TransitionLog)
    consecutive_vetoes: int = 0

    @property
    def is_terminal(self) -> bool:
        """Report whether the machine can still move.

        Returns:
            True in ``SHUTDOWN``, which has no outgoing edge.
        """
        return self.state in TERMINAL_STATES

    @property
    def halts_new_risk(self) -> bool:
        """Report whether new risk is barred.

        Returns:
            True from ``HALT_NEW`` onward.
        """
        return self.state in {
            KillSwitchState.HALT_NEW,
            KillSwitchState.FLATTEN,
            KillSwitchState.SHUTDOWN,
        }

    def _advance(
        self,
        trigger: Trigger,
        occurred_at: Timestamp,
        *,
        reset: ManualReset | None = None,
        consecutive_vetoes: int = 0,
    ) -> KillSwitch:
        """Take one §9.3 edge, logging it **before** the new state exists.

        The append happens first and the new :class:`KillSwitch` is constructed
        from its result. If the append raises, no new state object is produced
        and the caller still holds the old one — so there is no window in which
        the system has moved and the record has not.

        Args:
            trigger: The edge to take.
            occurred_at: When.
            reset: The operator's documented reset, for ``MANUAL_RESET``.
            consecutive_vetoes: The counter to carry forward.

        Returns:
            The new machine.

        Raises:
            InvariantViolationError: If the diagram does not draw this edge.
        """
        destination = TRANSITIONS.get((self.state, trigger))
        if destination is None:
            raise InvariantViolationError(
                f"ARCHITECTURE.md 9.3 draws no edge {self.state.value} --"
                f"{trigger.value}--> anything. The legal edges from "
                f"{self.state.value} are "
                f"{sorted(t.value for s, t in TRANSITIONS if s is self.state)}. "
                f"An edge the diagram does not draw is not an implementation "
                f"detail: ADR-0010 exists because the ORDER FSM was transcribed "
                f"with two edges missing, and adding one here without amending "
                f"the diagram would be the same defect facing the other way."
            )
        self.log.append(
            occurred_at=occurred_at,
            from_state=self.state,
            to_state=destination,
            trigger=trigger,
            reset=reset,
        )
        return KillSwitch(
            state=destination,
            log=self.log,
            consecutive_vetoes=consecutive_vetoes,
        )

    def observe(
        self, ruling: RiskRuling, policy: BreakerPolicy, occurred_at: Timestamp
    ) -> KillSwitch:
        """Advance the machine on one Risk Engine ruling.

        **This method cannot emit** ``MANUAL_RESET`` **for any input.** That is
        the guarantee behind "no automatic path out of ``HALT_NEW``", and it is
        structural rather than checked: the only place ``MANUAL_RESET`` is
        constructed at all is :meth:`reset`.

        A hard breach arriving in ``NORMAL`` escalates in two steps, through
        ``DEGRADED``, because `architecture.md` §9.3 draws no
        ``NORMAL -> HALT_NEW`` edge. That is the diagram's shape, reported as
        ADR-0031 rather than corrected here.

        Args:
            ruling: The Risk Engine's verdict.
            policy: The configured breaker policy.
            occurred_at: When this observation was made.

        Returns:
            The machine after whatever edge this ruling justifies. Unchanged
            except for its counter when no edge applies.
        """
        breached = policy.severity(ruling)
        vetoed = isinstance(ruling, Veto)
        streak = self.consecutive_vetoes + 1 if vetoed else 0

        if self.state is KillSwitchState.SHUTDOWN:
            return self._with_counter(streak)

        if self.state is KillSwitchState.NORMAL:
            if breached:
                return self._advance(
                    Trigger.SOFT_LIMIT_BREACH, occurred_at, consecutive_vetoes=streak
                )
            return self._with_counter(streak)

        if self.state is KillSwitchState.DEGRADED:
            if breached & policy.hard_controls:
                return self._advance(
                    Trigger.HARD_LIMIT_BREACH, occurred_at, consecutive_vetoes=streak
                )
            if not breached:
                return self._advance(
                    Trigger.RECOVERED, occurred_at, consecutive_vetoes=streak
                )
            return self._with_counter(streak)

        if self.state is KillSwitchState.HALT_NEW:
            if streak >= policy.consecutive_vetoes_to_trip:
                return self._advance(
                    Trigger.CIRCUIT_BREAKER, occurred_at, consecutive_vetoes=streak
                )
            return self._with_counter(streak)

        # FLATTEN. The only edge out is EMERGENCY -> SHUTDOWN; recovery from
        # here is not drawn, so an approval leaves the machine where it is.
        if breached & policy.emergency_controls:
            return self._advance(
                Trigger.EMERGENCY, occurred_at, consecutive_vetoes=streak
            )
        return self._with_counter(streak)

    def reset(self, reset: ManualReset, occurred_at: Timestamp) -> KillSwitch:
        """Take the manual documented reset back to ``NORMAL``.

        The **only** producer of ``MANUAL_RESET``, and the only way out of
        ``HALT_NEW`` toward normal operation. `skill.md` §14: no override except
        the documented kill switch.

        Args:
            reset: The operator's identity and rationale. Both mandatory, and
                :class:`ManualReset` refuses a blank either.
            occurred_at: When the reset was performed.

        Returns:
            The machine in ``NORMAL``, with the reset recorded.

        Raises:
            InvariantViolationError: If the machine is not in ``HALT_NEW``.
                §9.3 draws the reset from there and nowhere else — in particular
                there is no reset out of ``FLATTEN`` or ``SHUTDOWN``.
        """
        return self._advance(
            Trigger.MANUAL_RESET, occurred_at, reset=reset, consecutive_vetoes=0
        )

    def _with_counter(self, consecutive_vetoes: int) -> KillSwitch:
        """Return the same state with an updated veto streak.

        No edge is taken, so **nothing is logged**: the transition log records
        transitions, and an entry for "no transition" would make the chain a
        record of observations instead.

        Args:
            consecutive_vetoes: The new streak.

        Returns:
            The machine, in the same state.
        """
        if consecutive_vetoes == self.consecutive_vetoes:
            return self
        return KillSwitch(
            state=self.state, log=self.log, consecutive_vetoes=consecutive_vetoes
        )


def degross(book: LimitBook, policy: BreakerPolicy) -> LimitBook:
    """Return the control table tightened by the policy's de-gross factor.

    `skill.md` §14's drawdown protocol — *"-X% -> halve size"* — applied to every
    limit at once on entering ``DEGRADED``.

    **This cannot loosen anything, and it cannot build a book.** Every field of
    the result comes from :meth:`~qrp.risk.limits.Limit.tighten` on the
    corresponding field of the input, which refuses any argument that is not
    strictly lower; there is no ``LimitBook(...)`` construction anywhere in
    ``qrp.risk``, so a breaker has no way to assemble a looser table from
    scratch. ``tests/architecture/test_no_limit_is_loosened.py`` asserts both by
    AST walk.

    Args:
        book: The control table in force.
        policy: The configured breaker policy.

    Returns:
        A strictly tighter table.

    Raises:
        InvariantViolationError: If any limit is already at zero, where the
            factor cannot produce a strictly lower bound. A zero limit forbids
            every position and is a kill switch expressed as a limit, so it is
            reported rather than left unchanged.
    """
    zeroed = sorted(limit.control for limit in book if limit.maximum == 0)
    if zeroed:
        raise InvariantViolationError(
            f"these limits are already at zero and cannot be tightened further: "
            f"{zeroed}. A zero limit forbids every position, which is HALT_NEW "
            f"expressed as a limit rather than a bound to de-gross."
        )
    factor = policy.degross_factor
    return replace(
        book,
        position=book.position.tighten(book.position.maximum * factor),
        gross_exposure=book.gross_exposure.tighten(
            book.gross_exposure.maximum * factor
        ),
        net_exposure=book.net_exposure.tighten(book.net_exposure.maximum * factor),
        sector=book.sector.tighten(book.sector.maximum * factor),
        correlation=book.correlation.tighten(book.correlation.maximum * factor),
        volatility=book.volatility.tighten(book.volatility.maximum * factor),
        drawdown=book.drawdown.tighten(book.drawdown.maximum * factor),
        cvar=book.cvar.tighten(book.cvar.maximum * factor),
    )
