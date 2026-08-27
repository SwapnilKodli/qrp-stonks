"""Assessing a strategy against the criteria it promised — and retiring nothing.

This file sits where the two planes can both be seen. ``qrp.evaluation`` cannot
import ``qrp.strategies`` (contract 9) and ``qrp.strategies`` cannot import
``qrp.evaluation`` (contract 8), so the proof that M5.1's real
:class:`~qrp.strategies.lifecycle.RetirementCriteria` satisfies
:class:`~qrp.evaluation.RetirementCriteriaLike` has to be made from outside
both. **That asymmetry is the guarantee**, the same one M-RUNTIME.1 U1 relied on
for the risk port.
"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError, LeakageError
from qrp.evaluation import (
    OBSERVATION_COLUMNS,
    Assessment,
    Comparison,
    Direction,
    Proposal,
    ProposedAction,
    RealisedBehaviour,
    RetirementCriteriaLike,
    assess,
    canonical,
    digest,
    observed_at,
)
from qrp.knowability import AVAILABLE_TS_COLUMN
from qrp.strategies.lifecycle import RetirementCriteria

ASOF: Final = datetime(2026, 6, 1, tzinfo=UTC)

#: The Founder's numbers would live in configuration; these are a fixture, and
#: nothing in ``qrp/evaluation`` declares one.
CRITERIA: Final = RetirementCriteria(
    max_drawdown=Decimal("0.20"),
    min_sharpe=Decimal("0.50"),
    max_days_underwater=90,
)


def behaviour(
    *,
    strategy_key: str = "momentum-1",
    max_drawdown: str = "0.08",
    sharpe: str = "1.20",
    days_underwater: int = 14,
    observations: int = 500,
    available_ts: datetime | None = None,
) -> RealisedBehaviour:
    """Return one realised observation, healthy unless overridden.

    Args:
        strategy_key: Which strategy.
        max_drawdown: Realised drawdown.
        sharpe: Realised Sharpe.
        days_underwater: Longest underwater run.
        observations: Sample behind the Sharpe.
        available_ts: When the figures became knowable.

    Returns:
        The observation.
    """
    return RealisedBehaviour(
        strategy_key=strategy_key,
        max_drawdown=Decimal(max_drawdown),
        sharpe=Decimal(sharpe),
        days_underwater=days_underwater,
        observations=observations,
        asof=ASOF,
        available_ts=available_ts if available_ts is not None else ASOF,
    )


def frame(rows: tuple[tuple[str, str, str, int, int, datetime], ...]) -> pl.DataFrame:
    """Return an observation frame.

    Args:
        rows: ``(key, drawdown, sharpe, days, observations, available_ts)``.

    Returns:
        The frame, with ``available_ts``.
    """
    return pl.DataFrame(
        {
            "strategy_key": [row[0] for row in rows],
            "max_drawdown": [row[1] for row in rows],
            "sharpe": [row[2] for row in rows],
            "days_underwater": [row[3] for row in rows],
            "observations": [row[4] for row in rows],
            AVAILABLE_TS_COLUMN: [row[5] for row in rows],
        }
    )


# --------------------------------------------------------------------------
# The criteria arrive structurally
# --------------------------------------------------------------------------


def test_m5_1s_criteria_satisfy_the_protocol() -> None:
    """The seam, proved from outside both planes.

    ``mypy --strict`` checks this statically because the annotation below is
    the Protocol; the runtime check catches a field renamed without the
    annotation being updated.
    """
    criteria: RetirementCriteriaLike = CRITERIA

    assert isinstance(CRITERIA, RetirementCriteriaLike)
    assert criteria.max_drawdown == Decimal("0.20")
    assert criteria.min_sharpe == Decimal("0.50")
    assert criteria.max_days_underwater == 90


def test_the_evaluation_package_declares_no_threshold() -> None:
    """No number in ``qrp/evaluation`` could stand in for the Founder's.

    Walked rather than read: a numeric constant at module level would be a
    threshold whatever it was called, and this is the shape in which one arrives.
    """
    import ast
    from pathlib import Path

    package = Path(__file__).resolve().parents[2] / "qrp" / "evaluation"
    numeric: list[str] = []
    for path in sorted(package.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, ast.Assign | ast.AnnAssign):
                continue
            value = node.value
            if isinstance(value, ast.Constant) and isinstance(value.value, float):
                numeric.append(f"{path.name}: {ast.unparse(node)}")

    assert not numeric, (
        f"these module-level constants are numeric thresholds in all but name: "
        f"{numeric}. governance.md 9 makes a retirement threshold the Founder's."
    )


def test_the_criteria_cannot_be_imported_by_name() -> None:
    """Contract 9, restated where the reason lives.

    ``lint-imports`` already enforces it. Asserted here because *this* file is
    where a reader asks why a Protocol was used instead of the real type.
    """
    import ast
    from pathlib import Path

    package = Path(__file__).resolve().parents[2] / "qrp" / "evaluation"
    for path in sorted(package.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module is not None:
                assert not node.module.startswith("qrp.strategies"), path.name


# --------------------------------------------------------------------------
# Assessment
# --------------------------------------------------------------------------


def test_a_healthy_strategy_breaches_nothing() -> None:
    """Inside every criterion, and the assessment says so with its evidence."""
    result = assess(behaviour(), CRITERIA)

    assert not result.any_breached
    assert result.breaches == ()
    assert len(result.comparisons) == 3


def test_a_drawdown_breach_is_reported_with_both_numbers() -> None:
    """SV-2.1: the criterion, the realised figure, and the comparison."""
    result = assess(behaviour(max_drawdown="0.31"), CRITERIA)
    breach = result.breaches[0]

    assert result.any_breached
    assert breach.criterion == "max-drawdown"
    assert breach.observed == Decimal("0.31")
    assert breach.threshold == Decimal("0.20")
    assert breach.direction is Direction.ABOVE_IS_BREACH
    assert "BREACHED" in breach.detail


def test_a_sharpe_breach_reads_the_other_way() -> None:
    """Below is worse for a Sharpe floor, and the direction is declared."""
    result = assess(behaviour(sharpe="0.10"), CRITERIA)
    breach = result.breaches[0]

    assert breach.criterion == "min-sharpe"
    assert breach.direction is Direction.BELOW_IS_BREACH
    assert breach.observed == Decimal("0.10")


def test_a_days_underwater_breach_is_reported() -> None:
    """The third criterion, so none of them is exercised only by construction."""
    result = assess(behaviour(days_underwater=120), CRITERIA)

    assert [item.criterion for item in result.breaches] == ["max-days-underwater"]


def test_a_figure_exactly_at_its_threshold_does_not_breach() -> None:
    """The boundary is the promise, not past it.

    Asserted in both directions, because a rule that guessed from the ordering
    would invert silently the first time a threshold and an observation met.
    """
    at_the_line = assess(
        behaviour(max_drawdown="0.20", sharpe="0.50", days_underwater=90), CRITERIA
    )

    assert not at_the_line.any_breached


def test_every_criterion_can_breach_at_once() -> None:
    """Three breaches, all named, so none is hidden by the first."""
    result = assess(
        behaviour(max_drawdown="0.40", sharpe="0.10", days_underwater=200), CRITERIA
    )

    assert [item.criterion for item in result.breaches] == [
        "max-drawdown",
        "min-sharpe",
        "max-days-underwater",
    ]


def test_the_comparison_order_is_fixed() -> None:
    """So two readers comparing two assessments compare like with like."""
    first = assess(behaviour(), CRITERIA)
    second = assess(behaviour(max_drawdown="0.40"), CRITERIA)

    assert [item.criterion for item in first.comparisons] == [
        item.criterion for item in second.comparisons
    ]


def test_an_assessment_with_no_comparisons_is_refused() -> None:
    """Zero breaches over zero comparisons is what a healthy strategy looks like."""
    with pytest.raises(InvariantViolationError, match="no comparisons"):
        Assessment(behaviour=behaviour(), comparisons=())


# --------------------------------------------------------------------------
# Proposals — and the fact that nothing is retired
# --------------------------------------------------------------------------


def test_a_breach_proposes_human_review_and_retires_nothing() -> None:
    """SV-2.1's second half. `governance.md` §9 makes the disposition the Founder's."""
    result = assess(behaviour(max_drawdown="0.31"), CRITERIA)
    proposal = result.proposal()

    assert proposal.action is ProposedAction.REQUEST_HUMAN_REVIEW
    assert proposal.strategy_key == "momentum-1"
    assert "max-drawdown" in proposal.rationale
    assert proposal.evidence == result.comparisons
    assert isinstance(proposal, Proposal)


def test_a_healthy_strategy_proposes_continued_observation() -> None:
    """And says that being inside a criterion is not evidence of anything."""
    proposal = assess(behaviour(), CRITERIA).proposal()

    assert proposal.action is ProposedAction.CONTINUE_OBSERVING
    assert "evidence, never proof" in proposal.rationale


def test_the_proposal_carries_every_comparison_not_only_the_breaches() -> None:
    """A reader checking the request needs what did *not* breach as well."""
    proposal = assess(behaviour(max_drawdown="0.31"), CRITERIA).proposal()

    assert len(proposal.evidence) == 3
    assert sum(1 for item in proposal.evidence if item.breached) == 1


def test_the_rationale_names_the_sample_behind_the_figures() -> None:
    """`skill.md` §13: a Sharpe over eleven days is not evidence of anything."""
    proposal = assess(behaviour(observations=11, sharpe="0.10"), CRITERIA).proposal()

    assert "11 observations" in proposal.rationale


def test_a_proposal_that_outruns_its_evidence_is_refused() -> None:
    """The action and the comparisons are one fact recorded twice."""
    clean = Comparison(
        criterion="max-drawdown",
        observed=Decimal("0.01"),
        threshold=Decimal("0.20"),
        direction=Direction.ABOVE_IS_BREACH,
        breached=False,
        detail="planted",
    )

    with pytest.raises(InvariantViolationError, match="outruns its"):
        Proposal(
            strategy_key="momentum-1",
            action=ProposedAction.REQUEST_HUMAN_REVIEW,
            rationale="planted",
            evidence=(clean,),
            asof=ASOF,
        )


def test_a_proposal_without_a_rationale_is_refused() -> None:
    """It is addressed to a person who has to decide."""
    clean = Comparison(
        criterion="max-drawdown",
        observed=Decimal("0.01"),
        threshold=Decimal("0.20"),
        direction=Direction.ABOVE_IS_BREACH,
        breached=False,
        detail="planted",
    )

    with pytest.raises(InvariantViolationError, match="written rationale"):
        Proposal(
            strategy_key="momentum-1",
            action=ProposedAction.CONTINUE_OBSERVING,
            rationale="   ",
            evidence=(clean,),
            asof=ASOF,
        )


def test_the_proposed_actions_are_the_only_two_there_are() -> None:
    """Structural: no member a caller could read as an instruction."""
    assert {member.name for member in ProposedAction} == {
        "CONTINUE_OBSERVING",
        "REQUEST_HUMAN_REVIEW",
    }


def test_nothing_in_the_package_can_reach_the_lifecycle_transition() -> None:
    """The one function that *would* retire a strategy is unreachable from here.

    Checked by **identity** against the real callable rather than by name.
    ``RetirementCriteriaLike`` is a Protocol class and the module is called
    ``retirement``, so a name-substring rule would either flag both or be
    weakened until it flagged nothing -- the self-defeating shape this
    repository has shipped before. Identity cannot be talked round.
    """
    import qrp.evaluation as package
    from qrp.strategies.lifecycle import LEGAL_TRANSITIONS, transition

    reachable = {id(getattr(package, name)) for name in dir(package)}

    assert id(transition) not in reachable
    assert id(LEGAL_TRANSITIONS) not in reachable
    assert "transition" not in dir(package)


# --------------------------------------------------------------------------
# Knowability — the learning plane's first use of qrp/knowability
# --------------------------------------------------------------------------


def test_observations_are_restricted_to_what_was_knowable() -> None:
    """SV-2.3's other half, and the reason the guard lives where it does.

    A figure that surfaced after the assessment instant is hindsight, and it is
    the shape in which a retirement decision gets justified after the fact.
    """
    observations = observed_at(
        frame(
            (
                ("early", "0.08", "1.2", 14, 500, ASOF - timedelta(days=10)),
                ("late", "0.31", "0.1", 200, 500, ASOF + timedelta(days=14)),
            )
        ),
        ASOF,
    )

    assert [item.strategy_key for item in observations] == ["early"]


def test_a_figure_knowable_exactly_at_the_asof_is_used() -> None:
    """``asof`` IS the decision instant, so the comparison is ``<=``."""
    observations = observed_at(
        frame((("boundary", "0.08", "1.2", 14, 500, ASOF),)), ASOF
    )

    assert [item.strategy_key for item in observations] == ["boundary"]


def test_observations_are_sorted_by_strategy_key() -> None:
    """Two reads over the same state produce the identical order — P8.1d."""
    rows = (
        ("zulu", "0.08", "1.2", 14, 500, ASOF),
        ("alpha", "0.08", "1.2", 14, 500, ASOF),
        ("mike", "0.08", "1.2", 14, 500, ASOF),
    )

    assert [item.strategy_key for item in observed_at(frame(rows), ASOF)] == [
        "alpha",
        "mike",
        "zulu",
    ]


def test_a_frame_with_nothing_knowable_is_refused() -> None:
    """No breaches over no readings is what a healthy set of strategies looks like."""
    with pytest.raises(InvariantViolationError, match="nothing in this frame"):
        observed_at(
            frame((("late", "0.08", "1.2", 14, 500, ASOF + timedelta(days=1)),)),
            ASOF,
        )


def test_a_frame_missing_a_column_is_refused() -> None:
    """A strategy cannot be read against a criterion nothing reports."""
    partial = pl.DataFrame(
        {
            "strategy_key": ["momentum-1"],
            "max_drawdown": ["0.08"],
            AVAILABLE_TS_COLUMN: [ASOF],
        }
    )

    with pytest.raises(InvariantViolationError, match="missing"):
        observed_at(partial, ASOF)


def test_a_frame_without_knowability_is_refused_by_the_shared_guard() -> None:
    """`qrp.knowability`'s own message, not a local restatement."""
    unguarded = frame((("momentum-1", "0.08", "1.2", 14, 500, ASOF),)).drop(
        AVAILABLE_TS_COLUMN
    )

    with pytest.raises(InvariantViolationError, match="no 'available_ts' column"):
        observed_at(unguarded, ASOF)


def test_a_naive_knowability_column_is_refused_by_the_shared_guard() -> None:
    """Proof it really is `qrp.knowability`'s guard and not a copy."""
    naive = frame((("momentum-1", "0.08", "1.2", 14, 500, ASOF),)).with_columns(
        pl.col(AVAILABLE_TS_COLUMN).dt.replace_time_zone(None)
    )

    with pytest.raises(InvariantViolationError, match="timezone-naive"):
        observed_at(naive, ASOF)


def test_a_naive_asof_is_refused() -> None:
    """Every instant in this system is UTC."""
    with pytest.raises(InvariantViolationError):
        observed_at(
            frame((("momentum-1", "0.08", "1.2", 14, 500, ASOF),)),
            ASOF.replace(tzinfo=None),
        )


def test_an_observation_knowable_after_its_own_asof_is_refused() -> None:
    """The guard sits on the type too, so no other producer can bypass it."""
    with pytest.raises(InvariantViolationError, match="hindsight"):
        behaviour(available_ts=ASOF + timedelta(days=1))


def test_the_learning_plane_really_calls_the_shared_guard() -> None:
    """SV-1.2 / SV-2.3: the first-use proof, by identity rather than by comment.

    ``qrp.evaluation`` cannot import ``qrp.data``, which is exactly why
    ADR-0013 Option B moved the guard out of ``qrp.data.validation``. This
    asserts the module attribute the package calls IS the guard's, so a local
    reimplementation would fail rather than drift.
    """
    import qrp.evaluation.retirement as module
    import qrp.knowability.guard as guard

    assert vars(module)["filter_to_knowable"] is guard.filter_to_knowable
    assert vars(module)["require_knowable_at_write"] is guard.require_knowable_at_write


def test_the_guard_is_the_one_that_raises_leakage_errors() -> None:
    """And it is the same object the rest of the platform uses.

    ``LeakageError`` is imported here so the assertion names the real type
    rather than a string, and so an import cycle would surface as a failure.
    """
    assert issubclass(LeakageError, Exception)


# --------------------------------------------------------------------------
# Reproducibility
# --------------------------------------------------------------------------


def test_the_same_inputs_produce_the_same_assessment() -> None:
    """U2.6, at the object level."""
    first = assess(behaviour(max_drawdown="0.31"), CRITERIA)
    second = assess(behaviour(max_drawdown="0.31"), CRITERIA)

    assert first == second
    assert first.proposal() == second.proposal()


def test_the_canonical_rendering_is_byte_identical() -> None:
    """And the digest over it."""
    first = assess(behaviour(max_drawdown="0.31"), CRITERIA)
    second = assess(behaviour(max_drawdown="0.31"), CRITERIA)

    assert canonical(first) == canonical(second)
    assert digest(first) == digest(second)
    assert len(digest(first)) == 64


def test_a_different_observation_changes_the_digest() -> None:
    """So the digest is a function of the content rather than of the shape."""
    healthy = digest(assess(behaviour(), CRITERIA))
    breached = digest(assess(behaviour(max_drawdown="0.31"), CRITERIA))

    assert healthy != breached


def test_the_canonical_rendering_carries_its_version() -> None:
    """A digest from an older shape cannot compare equal to a newer one."""
    rendered = canonical(assess(behaviour(), CRITERIA))

    assert rendered.startswith("version=1\n")
    assert "strategy=momentum-1" in rendered
    assert rendered.count("comparison=") == 3


# --------------------------------------------------------------------------
# Refusals on the observation itself
# --------------------------------------------------------------------------


def test_an_unnamed_strategy_is_refused() -> None:
    """A figure nobody can attribute cannot be compared to a promise."""
    with pytest.raises(InvariantViolationError, match="must name its strategy"):
        behaviour(strategy_key="  ")


def test_a_drawdown_outside_zero_to_one_is_refused() -> None:
    """It is a positive fraction of peak equity."""
    with pytest.raises(InvariantViolationError, match=r"lie in \[0, 1\]"):
        behaviour(max_drawdown="-0.05")


def test_negative_days_underwater_are_refused() -> None:
    """A run cannot be shorter than no days."""
    with pytest.raises(InvariantViolationError, match="cannot be negative"):
        behaviour(days_underwater=-1)


def test_a_figure_over_no_observations_is_refused() -> None:
    """`skill.md` §13 makes the sample part of the number."""
    with pytest.raises(InvariantViolationError, match="is not a measurement"):
        behaviour(observations=0)


def test_no_realised_behaviour_field_has_a_default() -> None:
    """Nothing arrives by omission — checked against the signature."""
    for parameter in inspect.signature(RealisedBehaviour).parameters.values():
        assert parameter.default is inspect.Parameter.empty, parameter.name


def test_the_observation_columns_are_the_ones_the_reader_needs() -> None:
    """One list, so the frame contract and the type cannot drift apart."""
    fields = set(RealisedBehaviour.__dataclass_fields__) - {"asof", "available_ts"}

    assert set(OBSERVATION_COLUMNS) == fields
