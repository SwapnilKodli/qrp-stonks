"""The kill-switch FSM, compared edge by edge against `architecture.md` §9.3.

ADR-0010 exists because the **order** FSM was transcribed from its diagram with
two edges missing, and the gap was found only by comparing the diagram against
the implementation. Defect #20. So the comparison here is mechanical: §9.3's
Mermaid block is parsed out of ``architecture.md`` itself and compared against
:data:`~qrp.risk.kill_switch.TRANSITIONS` **in both directions**, rather than
transcribed a second time into this file where it could drift identically.
"""

from __future__ import annotations

import dataclasses
import inspect
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from textwrap import dedent
from typing import Final

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.risk.engine import Approval, RiskRuling, Veto
from qrp.risk.kill_switch import (
    GENESIS_DIGEST,
    TERMINAL_STATES,
    TRANSITIONS,
    BreakerPolicy,
    KillSwitch,
    KillSwitchState,
    ManualReset,
    TransitionLog,
    TransitionRecord,
    Trigger,
    degross,
    transition_digest,
)
from qrp.risk.limits import (
    ControlStage,
    LimitBook,
    LimitBreach,
    PositionLimit,
)
from tests.architecture.test_no_order_bypasses_risk import references_in_code

KNOWN_AT: Final = datetime(2026, 1, 1, tzinfo=UTC)
REPO_ROOT: Final = Path(__file__).resolve().parents[2]
ARCHITECTURE: Final = REPO_ROOT / "architecture.md"

POLICY: Final = BreakerPolicy(
    soft_controls=frozenset({"Volatility limit", "Correlation limit", "Sector limit"}),
    hard_controls=frozenset(
        {"Drawdown control", "CVaR/ES budget", "Position limit", "Gross exposure limit"}
    ),
    degross_factor=Decimal("0.5"),
    consecutive_vetoes_to_trip=3,
    emergency_controls=frozenset({"Drawdown control"}),
)


def _veto(*controls: str) -> Veto:
    """Build a veto naming the given controls.

    Args:
        controls: Control names that bound.

    Returns:
        The veto.
    """
    return Veto(
        stage=ControlStage.POST_TRADE,
        breaches=tuple(
            LimitBreach(
                control=name,
                stage=ControlStage.POST_TRADE,
                limit=Decimal("0.1"),
                observed=Decimal("0.9"),
                detail=f"{name} breached",
            )
            for name in controls
        ),
        diagnostics=(),
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )


def _approval() -> Approval:
    """Build a clean approval.

    Returns:
        The approval.
    """
    return Approval(
        stage=ControlStage.POST_TRADE,
        controls=("Position limit",),
        diagnostics=(),
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )


def architecture_edges() -> set[tuple[str, str, str]]:
    """Parse §9.3's Mermaid block out of ``architecture.md``.

    Read from the document rather than transcribed here: a second transcription
    can drift in exactly the same way the first one did, and then the comparison
    proves only that two copies agree.

    Returns:
        ``(from_state, trigger, to_state)`` for every real transition. The
        ``[*]`` initial and terminal markers are excluded — they are not
        transitions between states.
    """
    text = ARCHITECTURE.read_text(encoding="utf-8")
    block = re.search(
        r"### 9\.3 Kill-switch state machine\s*```mermaid\n(.*?)```",
        text,
        flags=re.DOTALL,
    )
    assert block is not None, "the 9.3 Mermaid block is no longer findable"
    edges: set[tuple[str, str, str]] = set()
    for line in block.group(1).splitlines():
        match = re.match(r"\s*(\S+)\s*-->\s*(\S+)\s*:\s*(.+?)\s*$", line)
        if match is None:
            continue
        source, target, label = match.groups()
        if "[*]" in (source, target):
            continue
        edges.add((source, target, label))
    return edges


def implemented_edges() -> set[tuple[str, str, str]]:
    """Return the implemented transition table in the same shape.

    Returns:
        ``(from_state, to_state, trigger_label)`` for every implemented edge.
    """
    return {
        (source.value, target.value, trigger.value)
        for (source, trigger), target in TRANSITIONS.items()
    }


def test_the_fsm_matches_architecture_9_3_edge_for_edge() -> None:
    """Both directions, so neither a missing nor an extra edge can hide.

    A one-directional check catches only the defect ADR-0010 found. An extra
    edge — a path the diagram does not authorise — is the more dangerous one
    here, because it is a way out of a halt that nobody approved.
    """
    documented = architecture_edges()
    implemented = implemented_edges()

    assert documented - implemented == set(), "edges in 9.3 that are NOT implemented"
    assert implemented - documented == set(), "edges implemented that 9.3 does NOT draw"
    assert len(documented) == 6


def test_shutdown_has_no_outgoing_edge() -> None:
    """``SHUTDOWN --> [*]`` is the terminal marker, not a transition."""
    assert KillSwitchState.SHUTDOWN in TERMINAL_STATES
    assert not [state for state, _ in TRANSITIONS if state is KillSwitchState.SHUTDOWN]


@pytest.mark.parametrize(
    ("state", "trigger"),
    [
        (KillSwitchState.NORMAL, Trigger.HARD_LIMIT_BREACH),
        (KillSwitchState.NORMAL, Trigger.MANUAL_RESET),
        (KillSwitchState.DEGRADED, Trigger.CIRCUIT_BREAKER),
        (KillSwitchState.DEGRADED, Trigger.MANUAL_RESET),
        (KillSwitchState.FLATTEN, Trigger.RECOVERED),
        (KillSwitchState.FLATTEN, Trigger.MANUAL_RESET),
        (KillSwitchState.SHUTDOWN, Trigger.RECOVERED),
        (KillSwitchState.SHUTDOWN, Trigger.MANUAL_RESET),
        (KillSwitchState.SHUTDOWN, Trigger.EMERGENCY),
    ],
)
def test_an_edge_the_diagram_does_not_draw_is_refused(
    state: KillSwitchState, trigger: Trigger
) -> None:
    """Every non-edge raises, naming the legal alternatives.

    Args:
        state: The state to attempt from.
        trigger: The trigger the diagram does not authorise there.
    """
    machine = KillSwitch(state=state, log=TransitionLog())

    with pytest.raises(InvariantViolationError, match="draws no edge"):
        machine._advance(trigger, KNOWN_AT)


def test_the_manual_reset_is_the_only_way_out_of_halt_new() -> None:
    """No automatic path returns to ``NORMAL`` from ``HALT_NEW``."""
    outgoing = {
        trigger for (state, trigger) in TRANSITIONS if state is KillSwitchState.HALT_NEW
    }

    assert outgoing == {Trigger.CIRCUIT_BREAKER, Trigger.MANUAL_RESET}
    assert TRANSITIONS[KillSwitchState.HALT_NEW, Trigger.MANUAL_RESET] is (
        KillSwitchState.NORMAL
    )


def test_no_public_method_could_become_an_automatic_recovery() -> None:
    """Its absence is the guarantee, so the absence is inspected.

    Reflection over the public surface rather than a search of the module's own
    source text: an assertion string containing the token it asserts absent
    cannot fail (`CLAUDE.md` gotchas).
    """
    surface = {name for name in dir(KillSwitch) if not name.startswith("_")}
    forbidden = {
        "auto_reset",
        "recover",
        "resume",
        "clear",
        "timeout",
        "expire",
        "retry",
        "force_state",
        "set_state",
    }

    assert not surface & forbidden
    assert "reset" in surface
    assert "observe" in surface


def test_reset_is_the_only_producer_of_the_manual_reset_trigger() -> None:
    """``observe`` cannot emit ``MANUAL_RESET``, by construction.

    ``reset`` is the only callable that references the trigger **in code**,
    which is what makes "no automatic path out of ``HALT_NEW``" structural
    rather than checked.

    Discovery is ``references_in_code`` — the AST rule ADR-0028 installed on the
    no-order guard — rather than a substring search. A substring search reports
    ``observe`` and ``_advance``, because both *mention* the trigger in their
    docstrings while neither constructs it. That is defect #7's shape exactly: a
    check keyed on a token's appearance rather than on the thing the token names.
    """
    # Dunders are excluded: `dataclass` synthesises `__init__`, `__eq__` and
    # friends with no retrievable source, and none is part of this question.
    methods = {
        name: inspect.getsource(member)
        for name, member in inspect.getmembers(KillSwitch, inspect.isfunction)
        if not name.startswith("__")
    }
    referencing = {
        name
        for name, source in methods.items()
        if references_in_code(dedent(source), "MANUAL_RESET")
    }
    mentioning = {name for name, source in methods.items() if "MANUAL_RESET" in source}

    assert referencing == {"reset"}
    # The negative control for the rule itself: the substring answer differs, so
    # this test would pass vacuously if `references_in_code` were a substring
    # match. It is not.
    assert mentioning > referencing


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    rulings=st.lists(
        st.sampled_from(
            [
                "approval",
                "soft",
                "hard",
                "emergency",
            ]
        ),
        min_size=1,
        max_size=25,
    )
)
def test_no_observation_sequence_escapes_halt_new(rulings: list[str]) -> None:
    """Over arbitrary sequences, ``observe`` never returns ``HALT_NEW`` to ``NORMAL``.

    Args:
        rulings: A sequence of ruling kinds to feed the machine.
    """
    machine = KillSwitch(state=KillSwitchState.HALT_NEW, log=TransitionLog())
    kinds: dict[str, RiskRuling] = {
        "approval": _approval(),
        "soft": _veto("Volatility limit"),
        "hard": _veto("Drawdown control"),
        "emergency": _veto("Drawdown control", "CVaR/ES budget"),
    }

    for index, kind in enumerate(rulings):
        machine = machine.observe(
            kinds[kind], POLICY, KNOWN_AT + timedelta(seconds=index)
        )
        assert machine.state is not KillSwitchState.NORMAL

    assert all(
        record.trigger is not Trigger.MANUAL_RESET for record in machine.log.entries
    )


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    rulings=st.lists(
        st.sampled_from(["approval", "soft", "hard", "emergency"]),
        min_size=1,
        max_size=25,
    )
)
def test_no_observation_sequence_escapes_shutdown(rulings: list[str]) -> None:
    """``SHUTDOWN`` is terminal for every input.

    Args:
        rulings: A sequence of ruling kinds to feed the machine.
    """
    machine = KillSwitch(state=KillSwitchState.SHUTDOWN, log=TransitionLog())
    kinds: dict[str, RiskRuling] = {
        "approval": _approval(),
        "soft": _veto("Volatility limit"),
        "hard": _veto("Drawdown control"),
        "emergency": _veto("Drawdown control", "CVaR/ES budget"),
    }

    for index, kind in enumerate(rulings):
        machine = machine.observe(
            kinds[kind], POLICY, KNOWN_AT + timedelta(seconds=index)
        )

    assert machine.state is KillSwitchState.SHUTDOWN
    assert machine.is_terminal
    assert len(machine.log) == 0


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    rulings=st.lists(
        st.sampled_from(["approval", "soft", "hard", "emergency"]),
        min_size=0,
        max_size=30,
    )
)
def test_every_reachable_state_is_reached_by_a_drawn_edge(rulings: list[str]) -> None:
    """No sequence produces a state the diagram does not authorise.

    Args:
        rulings: A sequence of ruling kinds to feed the machine.
    """
    machine = KillSwitch()
    kinds: dict[str, RiskRuling] = {
        "approval": _approval(),
        "soft": _veto("Volatility limit"),
        "hard": _veto("Drawdown control"),
        "emergency": _veto("Drawdown control", "CVaR/ES budget"),
    }

    for index, kind in enumerate(rulings):
        machine = machine.observe(
            kinds[kind], POLICY, KNOWN_AT + timedelta(seconds=index)
        )

    assert machine.state in set(KillSwitchState)
    for record in machine.log.entries:
        assert TRANSITIONS[record.from_state, record.trigger] is record.to_state
    machine.log.verify()


def test_a_hard_breach_from_normal_escalates_in_two_steps() -> None:
    """§9.3 draws no ``NORMAL -> HALT_NEW``, so the escalation goes via ``DEGRADED``.

    This is the diagram's shape, not a design choice made here. It costs one
    observation of latency and is reported as **ADR-0031, Proposed**.
    """
    machine = KillSwitch()
    hard = _veto("Drawdown control")

    first = machine.observe(hard, POLICY, KNOWN_AT)
    second = first.observe(hard, POLICY, KNOWN_AT + timedelta(seconds=1))

    assert first.state is KillSwitchState.DEGRADED
    assert second.state is KillSwitchState.HALT_NEW


def test_a_soft_breach_degrades_and_recovery_returns() -> None:
    """``NORMAL -> DEGRADED -> NORMAL`` on the two edges that draw it."""
    machine = KillSwitch()

    degraded = machine.observe(_veto("Volatility limit"), POLICY, KNOWN_AT)
    recovered = degraded.observe(_approval(), POLICY, KNOWN_AT + timedelta(seconds=1))

    assert degraded.state is KillSwitchState.DEGRADED
    assert recovered.state is KillSwitchState.NORMAL
    assert [record.trigger for record in recovered.log.entries] == [
        Trigger.SOFT_LIMIT_BREACH,
        Trigger.RECOVERED,
    ]


def test_the_circuit_breaker_trips_on_the_configured_streak() -> None:
    """``HALT_NEW -> FLATTEN`` after the configured consecutive vetoes."""
    machine = KillSwitch(
        state=KillSwitchState.HALT_NEW, log=TransitionLog(), consecutive_vetoes=0
    )
    hard = _veto("Drawdown control")

    for index in range(POLICY.consecutive_vetoes_to_trip - 1):
        machine = machine.observe(hard, POLICY, KNOWN_AT + timedelta(seconds=index))
        assert machine.state is KillSwitchState.HALT_NEW

    tripped = machine.observe(hard, POLICY, KNOWN_AT + timedelta(seconds=99))

    assert tripped.state is KillSwitchState.FLATTEN


def test_an_approval_breaks_the_breaker_streak() -> None:
    """A clean ruling resets the counter; the breaker needs *consecutive* vetoes."""
    machine = KillSwitch(state=KillSwitchState.HALT_NEW, log=TransitionLog())
    hard = _veto("Drawdown control")

    machine = machine.observe(hard, POLICY, KNOWN_AT)
    machine = machine.observe(hard, POLICY, KNOWN_AT + timedelta(seconds=1))
    machine = machine.observe(_approval(), POLICY, KNOWN_AT + timedelta(seconds=2))
    machine = machine.observe(hard, POLICY, KNOWN_AT + timedelta(seconds=3))

    assert machine.consecutive_vetoes == 1
    assert machine.state is KillSwitchState.HALT_NEW


def test_the_emergency_edge_reaches_shutdown() -> None:
    """``FLATTEN -> SHUTDOWN`` on a breach of a configured emergency control."""
    machine = KillSwitch(state=KillSwitchState.FLATTEN, log=TransitionLog())

    shut = machine.observe(_veto("Drawdown control"), POLICY, KNOWN_AT)

    assert shut.state is KillSwitchState.SHUTDOWN


def test_flatten_does_not_recover_on_an_approval() -> None:
    """§9.3 draws no way back from ``FLATTEN``; an approval leaves it there."""
    machine = KillSwitch(state=KillSwitchState.FLATTEN, log=TransitionLog())

    assert machine.observe(_approval(), POLICY, KNOWN_AT).state is (
        KillSwitchState.FLATTEN
    )


def test_the_reset_returns_to_normal_and_records_who_and_why() -> None:
    """The manual documented reset, with both fields on the record."""
    machine = KillSwitch(state=KillSwitchState.HALT_NEW, log=TransitionLog())
    reset = ManualReset(
        operator="s.kodli", rationale="post-mortem complete; cause fixed"
    )

    resumed = machine.reset(reset, KNOWN_AT)
    record = resumed.log.entries[-1]

    assert resumed.state is KillSwitchState.NORMAL
    assert record.trigger is Trigger.MANUAL_RESET
    assert record.operator == "s.kodli"
    assert record.rationale == "post-mortem complete; cause fixed"


@pytest.mark.parametrize(
    "state",
    [
        KillSwitchState.NORMAL,
        KillSwitchState.DEGRADED,
        KillSwitchState.FLATTEN,
        KillSwitchState.SHUTDOWN,
    ],
)
def test_the_reset_is_refused_from_every_state_but_halt_new(
    state: KillSwitchState,
) -> None:
    """§9.3 draws the reset from ``HALT_NEW`` and nowhere else.

    Args:
        state: A state the reset is not drawn from.
    """
    machine = KillSwitch(state=state, log=TransitionLog())

    with pytest.raises(InvariantViolationError, match="draws no edge"):
        machine.reset(ManualReset(operator="s.kodli", rationale="because"), KNOWN_AT)


def test_a_reset_without_an_operator_is_unconstructible() -> None:
    """An anonymous reset cannot be reviewed, so it cannot be built."""
    with pytest.raises(InvariantViolationError, match="must name the operator"):
        ManualReset(operator="   ", rationale="because")


def test_a_reset_without_a_rationale_is_unconstructible() -> None:
    """A reset with no reason leaves nothing to post-mortem."""
    with pytest.raises(InvariantViolationError, match="must state its rationale"):
        ManualReset(operator="s.kodli", rationale="")


def test_the_str_enum_reachability_trap_is_checked_explicitly() -> None:
    """`CLAUDE.md` defect #13: ``StrEnum`` members ARE ``str``.

    A branch on ``isinstance(x, str)` placed before a branch on the enum makes
    the enum branch unreachable. The membership below is the trap, stated so a
    reader does not have to rediscover it; ``tests/architecture`` carries the
    AST rule that no such ordering exists in ``qrp/risk``.
    """
    assert isinstance(KillSwitchState.NORMAL, str)
    assert isinstance(Trigger.RECOVERED, str)
    assert KillSwitchState.NORMAL == "NORMAL"


def test_the_state_type_is_total_and_has_no_default_member() -> None:
    """Five states, no ``UNKNOWN``, no ``_missing_`` fallback."""
    assert [state.value for state in KillSwitchState] == [
        "NORMAL",
        "DEGRADED",
        "HALT_NEW",
        "FLATTEN",
        "SHUTDOWN",
    ]
    with pytest.raises(ValueError, match="is not a valid"):
        KillSwitchState("PROBABLY_FINE")


def test_the_log_is_written_before_the_transition_takes_effect() -> None:
    """The ordering, proved rather than asserted about content.

    A log whose append raises must leave the machine where it was. If the state
    changed first there would be a window in which the system has moved and the
    record has not, which is exactly what `architecture.md` §9.3's "logged
    immutably" exists to prevent.
    """

    class RefusingLog(TransitionLog):
        """A log whose sink is unavailable."""

        def append(self, **kwargs: object) -> TransitionRecord:
            """Refuse every append.

            Args:
                kwargs: Ignored.

            Returns:
                Never returns.

            Raises:
                RuntimeError: Always.
            """
            raise RuntimeError("the sink is unavailable")

    machine = KillSwitch(state=KillSwitchState.NORMAL, log=RefusingLog())

    with pytest.raises(RuntimeError, match="sink is unavailable"):
        machine.observe(_veto("Volatility limit"), POLICY, KNOWN_AT)

    assert machine.state is KillSwitchState.NORMAL
    assert len(machine.log) == 0


def test_the_log_exposes_no_amend_or_delete() -> None:
    """Append is the only mutator, and the absence is inspected."""
    surface = {name for name in dir(TransitionLog) if not name.startswith("_")}
    forbidden = {
        "amend",
        "delete",
        "remove",
        "pop",
        "clear",
        "truncate",
        "update",
        "insert",
        "extend",
        "__setitem__",
        "__delitem__",
    }

    assert not surface & forbidden
    assert not {"__setitem__", "__delitem__"} & set(dir(TransitionLog))
    assert "append" in surface


def test_the_entries_view_cannot_be_written_through() -> None:
    """A caller holding :attr:`entries` cannot append to the real chain."""
    log = TransitionLog()
    log.append(
        occurred_at=KNOWN_AT,
        from_state=KillSwitchState.NORMAL,
        to_state=KillSwitchState.DEGRADED,
        trigger=Trigger.SOFT_LIMIT_BREACH,
    )
    view = log.entries

    assert isinstance(view, tuple)
    assert len(log) == 1


def test_the_chain_detects_an_amended_entry() -> None:
    """Reaching past the API and rewriting an entry breaks the chain, verbatim."""
    log = TransitionLog()
    log.append(
        occurred_at=KNOWN_AT,
        from_state=KillSwitchState.NORMAL,
        to_state=KillSwitchState.DEGRADED,
        trigger=Trigger.SOFT_LIMIT_BREACH,
    )
    log.append(
        occurred_at=KNOWN_AT + timedelta(seconds=1),
        from_state=KillSwitchState.DEGRADED,
        to_state=KillSwitchState.HALT_NEW,
        trigger=Trigger.HARD_LIMIT_BREACH,
    )
    log.verify()

    log._records[0] = dataclasses.replace(
        log._records[0], to_state=KillSwitchState.NORMAL
    )

    with pytest.raises(InvariantViolationError, match="hashes to"):
        log.verify()


def test_the_chain_detects_a_deleted_entry() -> None:
    """Removing an entry breaks both the sequence and the predecessor link."""
    log = TransitionLog()
    for index, (source, target, trigger) in enumerate(
        [
            (
                KillSwitchState.NORMAL,
                KillSwitchState.DEGRADED,
                Trigger.SOFT_LIMIT_BREACH,
            ),
            (
                KillSwitchState.DEGRADED,
                KillSwitchState.HALT_NEW,
                Trigger.HARD_LIMIT_BREACH,
            ),
            (
                KillSwitchState.HALT_NEW,
                KillSwitchState.FLATTEN,
                Trigger.CIRCUIT_BREAKER,
            ),
        ]
    ):
        log.append(
            occurred_at=KNOWN_AT + timedelta(seconds=index),
            from_state=source,
            to_state=target,
            trigger=trigger,
        )
    log.verify()

    del log._records[1]

    with pytest.raises(InvariantViolationError, match="claims sequence"):
        log.verify()


def test_the_chain_anchors_at_genesis() -> None:
    """Position zero is verifiable on the same rule as every other position."""
    log = TransitionLog()

    assert log.head_digest == GENESIS_DIGEST

    record = log.append(
        occurred_at=KNOWN_AT,
        from_state=KillSwitchState.NORMAL,
        to_state=KillSwitchState.DEGRADED,
        trigger=Trigger.SOFT_LIMIT_BREACH,
    )

    assert record.previous_digest == GENESIS_DIGEST
    assert log.head_digest == record.digest


def test_the_digest_is_a_pure_function_of_its_inputs() -> None:
    """No clock, no randomness, no process-local state, not the builtin ``hash``."""

    def digest(sequence: int) -> str:
        """Compute one digest, varying only the sequence.

        Args:
            sequence: Position in the chain.

        Returns:
            The digest.
        """
        return transition_digest(
            sequence=sequence,
            occurred_at=KNOWN_AT,
            from_state=KillSwitchState.NORMAL,
            to_state=KillSwitchState.DEGRADED,
            trigger=Trigger.SOFT_LIMIT_BREACH,
            operator=None,
            rationale=None,
            previous_digest=GENESIS_DIGEST,
        )

    assert digest(0) == digest(0)
    assert digest(0) != digest(1)


def test_a_record_cannot_claim_an_automatic_edge_was_authorised() -> None:
    """Operator and rationale must agree with the trigger about who decided."""
    log = TransitionLog()

    with pytest.raises(InvariantViolationError, match="disagree"):
        log.append(
            occurred_at=KNOWN_AT,
            from_state=KillSwitchState.NORMAL,
            to_state=KillSwitchState.DEGRADED,
            trigger=Trigger.SOFT_LIMIT_BREACH,
            reset=ManualReset(operator="s.kodli", rationale="because"),
        )


def test_no_entry_is_written_when_no_edge_is_taken() -> None:
    """The log records transitions, not observations."""
    machine = KillSwitch()

    quiet = machine.observe(_approval(), POLICY, KNOWN_AT)

    assert quiet.state is KillSwitchState.NORMAL
    assert len(quiet.log) == 0


def test_degross_tightens_every_limit_and_never_loosens_one(
    limit_book: LimitBook,
) -> None:
    """A breaker de-grosses through ``tighten()``; it cannot build a looser book.

    Args:
        limit_book: The P7.1a control table.
    """
    tightened = degross(limit_book, POLICY)

    for before, after in zip(limit_book, tightened, strict=True):
        assert after.maximum < before.maximum
        assert after.maximum == before.maximum * POLICY.degross_factor
        assert type(after) is type(before)
    assert tightened.cvar.measure is limit_book.cvar.measure


@settings(
    max_examples=200,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(
    factor=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("0.99"), places=2)
)
def test_degross_never_widens_for_any_factor(
    factor: Decimal, limit_book: LimitBook
) -> None:
    """Over every legal factor, every bound moves down.

    Args:
        factor: The de-gross factor.
        limit_book: The P7.1a control table.
    """
    policy = BreakerPolicy(
        soft_controls=POLICY.soft_controls,
        hard_controls=POLICY.hard_controls,
        degross_factor=factor,
        consecutive_vetoes_to_trip=POLICY.consecutive_vetoes_to_trip,
        emergency_controls=POLICY.emergency_controls,
    )

    for before, after in zip(limit_book, degross(limit_book, policy), strict=True):
        assert after.maximum < before.maximum


@pytest.mark.parametrize("factor", ["0", "1", "1.5", "-0.5"])
def test_a_degross_factor_outside_the_unit_interval_is_refused(factor: str) -> None:
    """At or above one it would raise rather than tighten; at zero it is a halt.

    Args:
        factor: The rejected factor.
    """
    with pytest.raises(InvariantViolationError, match="strictly inside"):
        BreakerPolicy(
            soft_controls=frozenset({"Volatility limit"}),
            hard_controls=frozenset({"Drawdown control"}),
            degross_factor=Decimal(factor),
            consecutive_vetoes_to_trip=3,
            emergency_controls=frozenset({"Drawdown control"}),
        )


def test_a_control_cannot_be_both_soft_and_hard() -> None:
    """An ambiguous classification resolves by whichever branch ran first."""
    with pytest.raises(InvariantViolationError, match="BOTH soft and hard"):
        BreakerPolicy(
            soft_controls=frozenset({"Drawdown control"}),
            hard_controls=frozenset({"Drawdown control"}),
            degross_factor=Decimal("0.5"),
            consecutive_vetoes_to_trip=3,
            emergency_controls=frozenset({"Drawdown control"}),
        )


@pytest.mark.parametrize(
    "empty", ["soft_controls", "hard_controls", "emergency_controls"]
)
def test_an_empty_control_class_is_refused(empty: str) -> None:
    """A severity that classifies nothing is a kill switch that cannot be reached.

    Args:
        empty: Which classification to empty.
    """
    fields = {
        "soft_controls": frozenset({"Volatility limit"}),
        "hard_controls": frozenset({"Drawdown control"}),
        "emergency_controls": frozenset({"CVaR/ES budget"}),
    }
    fields[empty] = frozenset()

    with pytest.raises(InvariantViolationError, match="is empty"):
        BreakerPolicy(
            degross_factor=Decimal("0.5"), consecutive_vetoes_to_trip=3, **fields
        )


def test_a_breaker_that_trips_before_observing_anything_is_refused() -> None:
    """A trip count of zero fires before a single veto has arrived."""
    with pytest.raises(InvariantViolationError, match="at least one veto"):
        BreakerPolicy(
            soft_controls=frozenset({"Volatility limit"}),
            hard_controls=frozenset({"Drawdown control"}),
            degross_factor=Decimal("0.5"),
            consecutive_vetoes_to_trip=0,
            emergency_controls=frozenset({"Drawdown control"}),
        )


def test_simultaneous_soft_and_hard_breaches_take_the_hard_edge(
    limit_book: LimitBook,
) -> None:
    """Chaos: both severities at once must not resolve by dictionary order.

    Args:
        limit_book: Unused beyond fixture symmetry with the rest of the suite.
    """
    machine = KillSwitch(state=KillSwitchState.DEGRADED, log=TransitionLog())

    both = machine.observe(
        _veto("Volatility limit", "Drawdown control"), POLICY, KNOWN_AT
    )

    assert both.state is KillSwitchState.HALT_NEW


def test_a_breach_arriving_during_a_reset_cannot_produce_an_illegal_state() -> None:
    """Chaos: the machine is a value, so an interleaving cannot corrupt it.

    Both the reset and the observation are applied to the same starting value.
    Each produces its own successor; neither mutates the other's. What a caller
    must not be able to build is a state the diagram does not draw, and both
    successors are drawn edges.
    """
    start = KillSwitch(state=KillSwitchState.HALT_NEW, log=TransitionLog())

    resumed = start.reset(ManualReset(operator="s.kodli", rationale="fixed"), KNOWN_AT)
    tripped = start.observe(
        _veto("Drawdown control"), POLICY, KNOWN_AT + timedelta(seconds=1)
    )

    assert resumed.state is KillSwitchState.NORMAL
    assert tripped.state is KillSwitchState.HALT_NEW
    assert start.state is KillSwitchState.HALT_NEW
    start.log.verify()


def test_a_zero_limit_cannot_be_degrossed(limit_book: LimitBook) -> None:
    """A bound already at zero is a halt expressed as a limit, and is reported.

    Args:
        limit_book: The P7.1a control table.
    """
    zeroed = dataclasses.replace(limit_book, position=PositionLimit(Decimal(0)))

    with pytest.raises(InvariantViolationError, match="already at zero"):
        degross(zeroed, POLICY)


def test_the_halt_predicate_covers_every_state_from_halt_new_onward() -> None:
    """What a caller actually asks the machine: may new risk be taken?"""
    halting = {
        state
        for state in KillSwitchState
        if KillSwitch(state=state, log=TransitionLog()).halts_new_risk
    }

    assert halting == {
        KillSwitchState.HALT_NEW,
        KillSwitchState.FLATTEN,
        KillSwitchState.SHUTDOWN,
    }


def test_a_record_renders_flat_log_fields() -> None:
    """The shape ``LogRecord.fields`` takes, without a second serialiser."""
    log = TransitionLog()
    record = log.append(
        occurred_at=KNOWN_AT,
        from_state=KillSwitchState.NORMAL,
        to_state=KillSwitchState.DEGRADED,
        trigger=Trigger.SOFT_LIMIT_BREACH,
    )

    fields = record.as_fields()

    assert fields["from_state"] == "NORMAL"
    assert fields["trigger"] == "soft limit breach"
    assert fields["previous_digest"] == GENESIS_DIGEST
    assert fields["operator"] is None


def test_a_negative_sequence_is_refused() -> None:
    """A record cannot claim a position before the start of the chain."""
    with pytest.raises(InvariantViolationError, match="non-negative"):
        TransitionRecord(
            sequence=-1,
            occurred_at=KNOWN_AT,
            from_state=KillSwitchState.NORMAL,
            to_state=KillSwitchState.DEGRADED,
            trigger=Trigger.SOFT_LIMIT_BREACH,
            operator=None,
            rationale=None,
            previous_digest=GENESIS_DIGEST,
            digest="x",
        )


def test_the_log_iterates_in_append_order() -> None:
    """The chain is readable as a sequence, oldest first."""
    log = TransitionLog()
    log.append(
        occurred_at=KNOWN_AT,
        from_state=KillSwitchState.NORMAL,
        to_state=KillSwitchState.DEGRADED,
        trigger=Trigger.SOFT_LIMIT_BREACH,
    )
    log.append(
        occurred_at=KNOWN_AT + timedelta(seconds=1),
        from_state=KillSwitchState.DEGRADED,
        to_state=KillSwitchState.HALT_NEW,
        trigger=Trigger.HARD_LIMIT_BREACH,
    )

    assert [record.trigger for record in log] == [
        Trigger.SOFT_LIMIT_BREACH,
        Trigger.HARD_LIMIT_BREACH,
    ]


def test_the_chain_detects_a_broken_predecessor_link() -> None:
    """A self-consistent entry that chains onto the wrong parent is still caught.

    The subtler tamper: recompute the digest so the entry hashes correctly to
    its own content, and only the *link* is wrong. Checking content alone would
    pass this; checking the chain does not.
    """
    log = TransitionLog()
    log.append(
        occurred_at=KNOWN_AT,
        from_state=KillSwitchState.NORMAL,
        to_state=KillSwitchState.DEGRADED,
        trigger=Trigger.SOFT_LIMIT_BREACH,
    )
    log.append(
        occurred_at=KNOWN_AT + timedelta(seconds=1),
        from_state=KillSwitchState.DEGRADED,
        to_state=KillSwitchState.HALT_NEW,
        trigger=Trigger.HARD_LIMIT_BREACH,
    )
    log.verify()

    forged_parent = "f" * 64
    original = log._records[1]
    log._records[1] = dataclasses.replace(
        original,
        previous_digest=forged_parent,
        digest=transition_digest(
            sequence=original.sequence,
            occurred_at=original.occurred_at,
            from_state=original.from_state,
            to_state=original.to_state,
            trigger=original.trigger,
            operator=original.operator,
            rationale=original.rationale,
            previous_digest=forged_parent,
        ),
    )

    with pytest.raises(InvariantViolationError, match="chains onto"):
        log.verify()
