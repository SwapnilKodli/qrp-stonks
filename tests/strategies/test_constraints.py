"""The registration constraints — this milestone's reason for existing.

Two constitutional rules are made structural here, and both prevent a failure
that is silent at the time it happens:

**No edge, no registration** (`skill.md` Axiom 2). The failure prevented is a
strategy that backtests beautifully, ships, and decays on schedule with nobody
able to say which inefficiency it was harvesting.

**No relaxing retirement criteria** (`skill.md` §14, `GOVERNANCE.md` §9). The
failure prevented is a threshold quietly widened during the drawdown it was
written to catch.
"""

from __future__ import annotations

import inspect
from decimal import Decimal
from typing import cast

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.strategies import lifecycle, registry
from qrp.strategies.lifecycle import (
    LEGAL_TRANSITIONS,
    RetirementCriteria,
    StrategyState,
    is_terminal,
    transition,
)
from qrp.strategies.registry import (
    PLACEHOLDER_RATIONALES,
    StrategyDefinition,
    StrategyRegistry,
)
from tests.core.conftest import IMMUTABILITY_ERRORS, set_attribute
from tests.strategies.conftest import GOOD_RATIONALE, criteria, definition

ALL_STATES = list(StrategyState)


# --- edge_rationale is a registration-time constraint -----------------------


@pytest.mark.parametrize(
    ("rationale", "expected"),
    [
        ("", "is empty"),
        ("   ", "is empty"),
        ("\n\t  \n", "is empty"),
    ],
)
def test_an_absent_rationale_is_refused(rationale: str, expected: str) -> None:
    """Empty and whitespace-only rationales are refused at construction.

    Args:
        rationale: The offered rationale.
        expected: Substring the message must contain.
    """
    with pytest.raises(InvariantViolationError, match=expected):
        definition(edge_rationale=rationale)


@pytest.mark.parametrize("placeholder", sorted(PLACEHOLDER_RATIONALES))
def test_every_placeholder_form_is_refused(placeholder: str) -> None:
    """Each known placeholder is rejected, in any case, with or without a stop.

    Args:
        placeholder: The placeholder under test.
    """
    for variant in (placeholder, placeholder.upper(), f"{placeholder}."):
        with pytest.raises(InvariantViolationError, match="is a placeholder"):
            definition(edge_rationale=variant)


def test_a_rationale_too_short_to_be_a_reason_is_refused() -> None:
    """A label is not a rationale."""
    with pytest.raises(InvariantViolationError, match="characters, below the"):
        definition(edge_rationale="Momentum works.")


def test_a_rationale_merely_mentioning_a_placeholder_is_accepted() -> None:
    """The placeholder check matches the whole value, not a substring.

    A genuine rationale discussing what is still TBD about an edge must not be
    rejected for containing the word. Over-rejection would teach contributors to
    write around the check rather than to it.
    """
    accepted = definition(
        edge_rationale=(
            "Dealers hedge their gamma exposure into the close, and the size of "
            "that flow is TBD pending an options-volume feed, but its direction "
            "is determined by dealer positioning and does not arbitrage away."
        )
    )
    assert accepted.edge_rationale


def test_a_real_rationale_registers() -> None:
    """The positive case, so the constraint is not merely rejecting everything."""
    assert StrategyRegistry().register(definition()).edge_rationale == GOOD_RATIONALE


def test_the_check_cannot_verify_truth_and_says_so() -> None:
    """The docstring states the limit rather than overclaiming.

    `GOVERNANCE.md` §8.8's precedent: enforcing form is not enforcing truth, and
    a validator that implied otherwise would be the same overclaim the discipline
    audit found in §8.2 and §8.4.
    """
    source = inspect.getdoc(registry.validate_edge_rationale) or ""
    module_doc = inspect.getdoc(registry) or ""
    assert "true" in (source + module_doc).lower(), (
        "neither the validator nor its module states that truth cannot be "
        "checked; a reader could reasonably conclude the rationale was verified"
    )


# --- retirement criteria are required, and can only be tightened ------------


def test_retirement_criteria_are_required() -> None:
    """A strategy without criteria cannot be registered."""
    # `cast` rather than an inline ignore: the point of the test is that the
    # runtime guard fires, and a type system cannot stop a caller who has None
    # in hand at runtime — which is precisely who this guard is for.
    absent = cast(RetirementCriteria, None)
    with pytest.raises(InvariantViolationError, match="RetirementCriteria"):
        StrategyDefinition(
            name="no_exit",
            version=1,
            edge_rationale=GOOD_RATIONALE,
            retirement_criteria=absent,
        )


def test_no_public_api_relaxes_retirement_criteria() -> None:
    """Reflectively: nothing on the public surface can loosen a criterion.

    Checked over the whole module rather than asserted method by method, because
    the failure this prevents arrives with a helper added later by someone who
    thought an escape hatch was reasonable during an incident.
    """
    forbidden = ("relax", "widen", "loosen", "soften", "extend", "override", "reset")
    offenders = [
        f"{owner}.{name}"
        for owner, obj in (
            ("RetirementCriteria", RetirementCriteria),
            ("lifecycle", lifecycle),
        )
        for name, _ in inspect.getmembers(obj)
        if not name.startswith("_") and any(word in name.lower() for word in forbidden)
    ]
    assert offenders == [], (
        f"these look like paths to weaken a retirement criterion: {offenders}. "
        f"skill.md 14 fixes criteria before deployment; GOVERNANCE.md 9 makes "
        f"limit-widening non-delegable. The moment somebody wants to move a "
        f"threshold is the moment it is about to trigger."
    )


def test_the_only_mutator_is_tighten() -> None:
    """``RetirementCriteria`` exposes exactly one way to produce a new value."""
    public = [
        name
        for name, member in inspect.getmembers(RetirementCriteria, inspect.isfunction)
        if not name.startswith("_")
    ]
    assert set(public) == {"tighten", "fingerprint_part"}, (
        f"RetirementCriteria's public methods are {public}; only `tighten` may "
        f"return a modified copy, and `fingerprint_part` returns a string"
    )


def test_the_criteria_object_is_frozen() -> None:
    """No setter, so no in-place widening either."""
    existing = criteria()
    with pytest.raises(IMMUTABILITY_ERRORS):
        set_attribute(existing, "max_drawdown", Decimal("0.90"))


def test_tighten_refuses_a_wider_drawdown() -> None:
    """Raising the tolerated drawdown would delay retirement."""
    with pytest.raises(InvariantViolationError, match="refusing to relax max_drawdown"):
        criteria().tighten(max_drawdown=Decimal("0.50"))


def test_tighten_refuses_a_lower_sharpe_floor() -> None:
    """Lowering the Sharpe bar would delay retirement."""
    with pytest.raises(InvariantViolationError, match="refusing to relax min_sharpe"):
        criteria().tighten(min_sharpe=Decimal("0.10"))


def test_tighten_refuses_more_underwater_days() -> None:
    """Allowing a longer drawdown would delay retirement."""
    with pytest.raises(
        InvariantViolationError, match="refusing to relax max_days_underwater"
    ):
        criteria().tighten(max_days_underwater=365)


def test_tighten_accepts_a_stricter_drawdown() -> None:
    """The positive case, and the original is left untouched."""
    original = criteria()
    tightened = original.tighten(max_drawdown=Decimal("0.10"))

    assert tightened.max_drawdown == Decimal("0.10")
    assert original == criteria(), "tighten mutated its receiver"


def test_tighten_accepts_a_higher_sharpe_floor_and_fewer_days() -> None:
    """Several criteria may be tightened at once."""
    tightened = criteria().tighten(min_sharpe=Decimal("1.0"), max_days_underwater=30)

    assert tightened.min_sharpe == Decimal("1.0")
    assert tightened.max_days_underwater == 30
    assert tightened.max_drawdown == criteria().max_drawdown, (
        "an omitted criterion must be carried through unchanged"
    )


def test_tighten_refuses_an_equal_value() -> None:
    """Equal is not tighter, and accepting it would blur the direction check."""
    with pytest.raises(InvariantViolationError, match="refusing to relax"):
        criteria().tighten(max_drawdown=Decimal("0.20"))


def test_tighten_with_nothing_to_tighten_is_refused() -> None:
    """A no-argument call is more likely a mistake than an intent."""
    with pytest.raises(InvariantViolationError, match="nothing to tighten"):
        criteria().tighten()


@pytest.mark.parametrize("drawdown", ["0", "1.5"])
def test_a_drawdown_limit_that_could_never_trigger_is_refused(drawdown: str) -> None:
    """Zero retires immediately; above one can never fire. Neither is a criterion.

    Args:
        drawdown: The unusable limit.
    """
    with pytest.raises(InvariantViolationError, match=r"\(0, 1\]"):
        criteria(max_drawdown=drawdown)


def test_zero_underwater_days_is_refused() -> None:
    """Zero retires before the first observation."""
    with pytest.raises(InvariantViolationError, match="must be >= 1"):
        criteria(max_days_underwater=0)


def test_float_thresholds_are_refused() -> None:
    """A criterion compared in binary floating point can straddle its boundary."""
    # Cast rather than an inline ignore: the guard exists for a runtime caller
    # holding a float, which is who reaches it in practice.
    as_float = cast(Decimal, 0.2)
    with pytest.raises(InvariantViolationError, match="must be Decimal"):
        RetirementCriteria(
            max_drawdown=as_float,
            min_sharpe=Decimal("0.5"),
            max_days_underwater=90,
        )


# --- lifecycle --------------------------------------------------------------


def test_every_state_has_a_transition_entry() -> None:
    """No state may be missing from the relation."""
    assert set(LEGAL_TRANSITIONS) == set(StrategyState)


def test_the_transition_matrix_is_exhaustive() -> None:
    """Four states, sixteen ordered pairs, all classified."""
    legal = sum(len(t) for t in LEGAL_TRANSITIONS.values())
    illegal = sum(
        1
        for source in ALL_STATES
        for target in ALL_STATES
        if target not in LEGAL_TRANSITIONS[source]
    )
    assert legal + illegal == 16


@pytest.mark.parametrize(
    ("source", "target"),
    sorted((s, t) for s, targets in LEGAL_TRANSITIONS.items() for t in targets),
)
def test_every_legal_transition_is_accepted(
    source: StrategyState, target: StrategyState
) -> None:
    """Each declared edge is traversable.

    Args:
        source: Starting state.
        target: Destination state.
    """
    assert transition(source, target) is target


@pytest.mark.parametrize(
    ("source", "target"),
    sorted(
        (s, t) for s in ALL_STATES for t in ALL_STATES if t not in LEGAL_TRANSITIONS[s]
    ),
)
def test_every_illegal_transition_raises(
    source: StrategyState, target: StrategyState
) -> None:
    """Exhaustive over all sixteen ordered pairs.

    Args:
        source: Starting state.
        target: Destination state.
    """
    with pytest.raises(InvariantViolationError):
        transition(source, target)


def test_retirement_is_reachable_from_every_running_state() -> None:
    """Stopping is always available, without ceremony.

    The asymmetry between how easy it is to retire and how deliberate promotion
    is, is the point: `skill.md` §14 fixes the criteria, and acting on them must
    never be the harder path.
    """
    for state in ALL_STATES:
        if state is StrategyState.RETIRED:
            continue
        assert StrategyState.RETIRED in LEGAL_TRANSITIONS[state]


def test_a_live_strategy_cannot_be_demoted_to_paper() -> None:
    """Demotion is retirement.

    A PAPER state reachable from LIVE would be somewhere to park a failing
    strategy while its criteria were reconsidered — the exact manoeuvre
    `skill.md` §14 forbids.
    """
    with pytest.raises(InvariantViolationError, match="LIVE -> PAPER"):
        transition(StrategyState.LIVE, StrategyState.PAPER)


def test_retirement_is_terminal() -> None:
    """A retired strategy is never revived."""
    assert is_terminal(StrategyState.RETIRED)
    assert LEGAL_TRANSITIONS[StrategyState.RETIRED] == frozenset()
    for state in ALL_STATES:
        assert StrategyState.RETIRED not in LEGAL_TRANSITIONS[StrategyState.RETIRED]
        assert not is_terminal(state) or state is StrategyState.RETIRED
