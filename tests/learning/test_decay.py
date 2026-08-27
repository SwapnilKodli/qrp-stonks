"""A decay threshold committed in advance, a crossing noticed, and nothing done.

`architecture.md` §21.2 launches research on a crossing and never deploys. This
package does not launch either — enqueuing is P12.6's ``ResearchSchedulerPort``
and needs the ``research_queue`` schema, which is an unratified record. What it
produces is a proposal a person acts on.
"""

from __future__ import annotations

import dataclasses
import inspect
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.evaluation.attribution import DirectionVerdict, attribute
from qrp.evaluation.records import resolved_at
from qrp.evaluation.retirement import Comparison, Direction, Proposal, ProposedAction
from qrp.knowability import AVAILABLE_TS_COLUMN
from qrp.learning.decay import (
    MINIMUM_SAMPLE_FLOOR,
    DecayAssessment,
    DecayThreshold,
    DecayVerdict,
    assess_decay,
    canonical,
    digest,
    longest_miss_run,
)
from qrp.ml.labelling import BarrierTouched, LabelSpan, TripleBarrierLabel

MADE_AT: Final = datetime(2026, 1, 1, tzinfo=UTC)
ASOF: Final = datetime(2026, 6, 1, tzinfo=UTC)

COMMITTED: Final = DecayThreshold(
    minimum_hit_rate=Decimal("0.55"),
    maximum_consecutive_misses=3,
    minimum_observations=6,
    basis=(
        "a fixture only. A real level is the Founder's: governance.md 9 makes "
        "the disposition of a live signal non-delegable."
    ),
)


def label(touched: BarrierTouched, value: str, bars: int = 3) -> TripleBarrierLabel:
    """Return a real M12.A triple-barrier label.

    Args:
        touched: Which barrier closed it.
        value: The realised return.
        bars: How many bars until the touch.

    Returns:
        The label.
    """
    signs = {
        BarrierTouched.PROFIT_TAKING: 1,
        BarrierTouched.STOP_LOSS: -1,
        BarrierTouched.VERTICAL: 0,
    }
    touch = MADE_AT + timedelta(days=bars)
    return TripleBarrierLabel(
        span=LabelSpan(start=0, end=bars),
        touched=touched,
        label=signs[touched],
        realised_return=Decimal(value),
        touch_ts=touch,
        available_ts=touch,
    )


def frame(
    rows: tuple[tuple[str, str, bool, datetime], ...], strategy: str = "momentum-1"
) -> pl.DataFrame:
    """Return a resolved-prediction frame.

    Args:
        rows: ``(key, probability, realised, available_ts)``.
        strategy: Which strategy emitted them.

    Returns:
        The frame, carrying ``available_ts``.
    """
    return pl.DataFrame(
        {
            "prediction_key": [row[0] for row in rows],
            "strategy_key": [strategy] * len(rows),
            "probability": [row[1] for row in rows],
            "realised": [row[2] for row in rows],
            "asof": [MADE_AT] * len(rows),
            AVAILABLE_TS_COLUMN: [row[3] for row in rows],
        }
    )


def calls(pattern: str, *, knowable: bool = True) -> pl.DataFrame:
    """Build a frame from a compact pattern of outcomes.

    Args:
        pattern: One character per prediction — ``c`` correct, ``x`` incorrect,
            ``v`` a vertical close.
        knowable: Whether the outcomes were knowable before the assessment.

    Returns:
        The frame, keys ordered so the sorted order matches the pattern.
    """
    surfaced = ASOF - timedelta(days=1) if knowable else ASOF + timedelta(days=14)
    rows: list[tuple[str, str, bool, datetime]] = []
    for index, mark in enumerate(pattern):
        key = f"p-{index:03d}"
        if mark == "c":
            rows.append((key, "0.9", True, surfaced))
        elif mark == "x":
            rows.append((key, "0.1", True, surfaced))
        else:
            rows.append((key, "0.9", True, surfaced))
    return frame(tuple(rows))


def outcomes(pattern: str) -> dict[str, TripleBarrierLabel]:
    """Return the labelled outcomes matching a pattern.

    Args:
        pattern: As :func:`calls`.

    Returns:
        The labels, by prediction key.
    """
    built: dict[str, TripleBarrierLabel] = {}
    for index, mark in enumerate(pattern):
        key = f"p-{index:03d}"
        if mark == "v":
            built[key] = label(BarrierTouched.VERTICAL, "0.001")
        else:
            built[key] = label(BarrierTouched.PROFIT_TAKING, "0.04")
    return built


def assess(pattern: str, threshold: DecayThreshold = COMMITTED) -> DecayAssessment:
    """Run the whole path: knowability filter, attribution, decay assessment.

    Args:
        pattern: As :func:`calls`.
        threshold: What was committed.

    Returns:
        The assessment.
    """
    records = resolved_at(calls(pattern), ASOF)
    return assess_decay(attribute(records, outcomes(pattern)), threshold, ASOF)


# --------------------------------------------------------------------------
# The threshold is committed, and cannot be loosened
# --------------------------------------------------------------------------


def test_no_threshold_field_has_a_default() -> None:
    """Every level is committed; none arrives by omission."""
    for parameter in inspect.signature(DecayThreshold).parameters.values():
        assert parameter.default is inspect.Parameter.empty, parameter.name


def test_a_blank_basis_is_refused() -> None:
    """The level with no recorded reason is the one argued with in a drawdown."""
    with pytest.raises(InvariantViolationError, match="needs a written basis"):
        DecayThreshold(
            minimum_hit_rate=Decimal("0.55"),
            maximum_consecutive_misses=3,
            minimum_observations=6,
            basis="   ",
        )


def test_a_float_hit_rate_floor_is_refused() -> None:
    """A criterion compared in binary floating point can straddle its boundary.

    Constructed through a permissively-typed alias, because the whole point is
    the runtime guard: ``mypy --strict`` already refuses the float statically,
    and a guard that only the type checker enforced would vanish the moment a
    value arrived from configuration.
    """
    construct: Callable[..., DecayThreshold] = DecayThreshold

    with pytest.raises(InvariantViolationError, match="must be Decimal"):
        construct(
            minimum_hit_rate=0.55,
            maximum_consecutive_misses=3,
            minimum_observations=6,
            basis="planted",
        )


@pytest.mark.parametrize("level", ["0", "1"])
def test_a_hit_rate_floor_that_could_never_be_a_criterion_is_refused(
    level: str,
) -> None:
    """Zero can never trigger; one triggers on any miss at all.

    Args:
        level: The degenerate level.
    """
    with pytest.raises(InvariantViolationError, match="strictly inside"):
        DecayThreshold(
            minimum_hit_rate=Decimal(level),
            maximum_consecutive_misses=3,
            minimum_observations=6,
            basis="planted",
        )


def test_a_zero_miss_limit_is_refused() -> None:
    """It proposes review before the signal has been wrong once."""
    with pytest.raises(InvariantViolationError, match="at least 1"):
        DecayThreshold(
            minimum_hit_rate=Decimal("0.55"),
            maximum_consecutive_misses=0,
            minimum_observations=6,
            basis="planted",
        )


def test_a_sample_floor_below_the_hard_floor_is_refused() -> None:
    """`skill.md` §19.5: a hit rate over one event is not evidence of anything."""
    with pytest.raises(
        InvariantViolationError, match=f"at least {MINIMUM_SAMPLE_FLOOR} decided"
    ):
        DecayThreshold(
            minimum_hit_rate=Decimal("0.55"),
            maximum_consecutive_misses=3,
            minimum_observations=1,
            basis="planted",
        )


def test_tightening_raises_the_hit_rate_floor() -> None:
    """A higher bar proposes sooner."""
    tighter = COMMITTED.tighten(minimum_hit_rate=Decimal("0.60"))

    assert tighter.minimum_hit_rate == Decimal("0.60")
    assert tighter.maximum_consecutive_misses == COMMITTED.maximum_consecutive_misses
    assert COMMITTED.minimum_hit_rate == Decimal("0.55")


def test_tightening_lowers_the_miss_limit() -> None:
    """A shorter tolerated run proposes sooner."""
    assert (
        COMMITTED.tighten(maximum_consecutive_misses=2).maximum_consecutive_misses == 2
    )


def test_lowering_the_hit_rate_floor_is_refused() -> None:
    """`skill.md` §14: the moment somebody wants to is the moment it would fire."""
    with pytest.raises(InvariantViolationError, match="tightening RAISES it"):
        COMMITTED.tighten(minimum_hit_rate=Decimal("0.40"))


def test_raising_the_miss_limit_is_refused() -> None:
    """The other direction, so neither is loosenable."""
    with pytest.raises(InvariantViolationError, match="tightening LOWERS it"):
        COMMITTED.tighten(maximum_consecutive_misses=10)


def test_tightening_to_the_same_value_is_refused() -> None:
    """A no-op that returns a fresh object invites a caller to believe otherwise."""
    with pytest.raises(InvariantViolationError, match="tightening RAISES it"):
        COMMITTED.tighten(minimum_hit_rate=COMMITTED.minimum_hit_rate)


def test_tightening_nothing_is_refused() -> None:
    """Same reason."""
    with pytest.raises(InvariantViolationError, match="nothing to tighten"):
        COMMITTED.tighten()


def test_there_is_no_operation_that_loosens_a_threshold() -> None:
    """Structural, not tested-for: the affordance does not exist.

    Checked against the type's own members rather than the module source — a
    test asserting a token's absence from a file whose body contains that token
    cannot pass, and this repository has shipped that defect.
    """
    public = {
        name
        for name, _ in inspect.getmembers(DecayThreshold, inspect.isfunction)
        if not name.startswith("_")
    }

    assert public == {"tighten"}


def test_the_sample_floor_is_not_tightenable_in_either_direction() -> None:
    """A decision, not an omission — `skill.md` §19.5 makes both directions bad."""
    parameters = set(inspect.signature(DecayThreshold.tighten).parameters)

    assert parameters == {"self", "minimum_hit_rate", "maximum_consecutive_misses"}


def test_the_threshold_is_frozen() -> None:
    """No setter, so a caller holding one cannot edit it in place."""
    assert DecayThreshold.__dict__["__dataclass_params__"].frozen

    with pytest.raises(dataclasses.FrozenInstanceError):
        COMMITTED.__setattr__("minimum_hit_rate", Decimal("0.1"))


# --------------------------------------------------------------------------
# The verdict
# --------------------------------------------------------------------------


def test_a_healthy_signal_is_within_criteria() -> None:
    """Eight correct calls against a 0.55 floor and a 3-miss limit."""
    result = assess("cccccccc")

    assert result.verdict is DecayVerdict.WITHIN_CRITERIA
    assert result.crossings == ()
    assert result.decided_events == 8


def test_a_hit_rate_below_the_committed_floor_crosses() -> None:
    """SV-2.1. Three correct of eight against a floor of 0.55."""
    result = assess("cccxxxxx")

    assert result.verdict is DecayVerdict.CRITERION_CROSSED
    crossed = {item.criterion for item in result.crossings}
    assert "minimum-hit-rate" in crossed
    hit = next(
        item for item in result.comparisons if item.criterion == "minimum-hit-rate"
    )
    assert hit.observed == Decimal(3) / 8
    assert hit.threshold == Decimal("0.55")
    assert hit.direction is Direction.BELOW_IS_BREACH


def test_a_run_of_misses_crosses_even_at_an_acceptable_hit_rate() -> None:
    """The second criterion, so neither is exercised only by the first."""
    result = assess("ccccccccccccxxxx")

    hit = next(
        item for item in result.comparisons if item.criterion == "minimum-hit-rate"
    )
    misses = next(
        item
        for item in result.comparisons
        if item.criterion == "maximum-consecutive-misses"
    )

    assert hit.observed == Decimal(12) / 16
    assert not hit.breached
    assert misses.observed == Decimal(4)
    assert misses.breached
    assert result.verdict is DecayVerdict.CRITERION_CROSSED


def test_a_figure_exactly_at_its_committed_level_does_not_cross() -> None:
    """The boundary is the commitment, not past it."""
    result = assess("ccccccccccxxx", COMMITTED)
    misses = next(
        item
        for item in result.comparisons
        if item.criterion == "maximum-consecutive-misses"
    )

    assert misses.observed == Decimal(3)
    assert not misses.breached


def test_too_few_decided_events_is_undecided_and_not_healthy() -> None:
    """`skill.md` §19.5: answering too early kills good strategies.

    Below the committed floor **no comparison is made at all**. A detector that
    reported "within criteria" on four events would be trusted for a claim it
    never made.
    """
    result = assess("xxxx")

    assert result.verdict is DecayVerdict.UNDECIDED
    assert result.comparisons == ()
    assert result.crossings == ()
    assert result.decided_events == 4


def test_absent_events_do_not_count_toward_the_sample_floor() -> None:
    """Six predictions, but four never happened — so four decided, undecided."""
    result = assess("ccvvvvcc")

    assert result.observations == 8
    assert result.absent_events == 4
    assert result.decided_events == 4
    assert result.verdict is DecayVerdict.UNDECIDED


def test_the_absence_count_travels_with_the_verdict() -> None:
    """A hit rate over a shrinking subsample is a different claim."""
    result = assess("ccccccvv")

    assert result.observations == 8
    assert result.absent_events == 2
    assert result.decided_events == 6
    assert result.verdict is DecayVerdict.WITHIN_CRITERIA


def test_a_summary_spanning_two_strategies_is_refused() -> None:
    """Pooling averages a decayed signal against a healthy one."""
    rows = frame((("p-000", "0.9", True, ASOF - timedelta(days=1)),), strategy="alpha")
    other = frame((("p-001", "0.1", True, ASOF - timedelta(days=1)),), strategy="beta")
    records = resolved_at(pl.concat([rows, other]), ASOF)
    labels = {
        "p-000": label(BarrierTouched.PROFIT_TAKING, "0.04"),
        "p-001": label(BarrierTouched.PROFIT_TAKING, "0.04"),
    }

    with pytest.raises(InvariantViolationError, match="spans"):
        assess_decay(attribute(records, labels), COMMITTED, ASOF)


def test_the_longest_miss_run_ignores_undecided_records() -> None:
    """An abstention cannot be a miss, and neither can an absent event."""
    records = resolved_at(calls("xxvxx"), ASOF)
    summary = attribute(records, outcomes("xxvxx"))

    assert summary.absent_events == 1
    assert [item.verdict for item in summary.decided] == [
        DirectionVerdict.INCORRECT
    ] * 4
    assert longest_miss_run(summary) == 4


def test_a_naive_asof_is_refused() -> None:
    """Every instant in this system is UTC."""
    records = resolved_at(calls("cccccc"), ASOF)

    with pytest.raises(InvariantViolationError):
        assess_decay(
            attribute(records, outcomes("cccccc")),
            COMMITTED,
            ASOF.replace(tzinfo=None),
        )


# --------------------------------------------------------------------------
# Knowability
# --------------------------------------------------------------------------


def test_a_late_surfacing_record_is_excluded_end_to_end() -> None:
    """SV-2.3, and the behaviour M12.A U2 established.

    Six correct calls that were knowable, and four wrong ones whose outcomes
    surface a fortnight after the assessment instant. Reading the late ones
    would cross the hit-rate floor; excluding them is what the ``asof`` means.
    """
    # The late keys are prefixed so they sort AFTER the knowable ones -- the
    # miss run is counted in prediction-key order, and interleaving them would
    # break the run into singletons and measure something else.
    knowable = calls("cccccc")
    late = calls("xxxx", knowable=False).with_columns(
        ("z" + pl.col("prediction_key")).alias("prediction_key")
    )
    combined = pl.concat([knowable, late])
    labels = {
        **outcomes("cccccc"),
        **{f"z{key}": value for key, value in outcomes("xxxx").items()},
    }

    # The same data read as though everything had already surfaced.
    hindsight = attribute(
        resolved_at(
            combined.with_columns(pl.lit(ASOF).alias(AVAILABLE_TS_COLUMN)), ASOF
        ),
        labels,
    )
    honest = attribute(resolved_at(combined, ASOF), labels)

    assert hindsight.observations == 10
    assert honest.observations == 6
    assert longest_miss_run(hindsight) == 4
    assert longest_miss_run(honest) == 0

    assert (
        assess_decay(hindsight, COMMITTED, ASOF).verdict
        is DecayVerdict.CRITERION_CROSSED
    )
    assert assess_decay(honest, COMMITTED, ASOF).verdict is DecayVerdict.WITHIN_CRITERIA


# --------------------------------------------------------------------------
# Propose, never dispose
# --------------------------------------------------------------------------


def test_a_crossing_proposes_human_review_and_launches_nothing() -> None:
    """SV-2.1's second half. §21.2 launches research; this asks a person."""
    result = assess("cccxxxxx")
    proposal = result.proposal()

    assert isinstance(proposal, Proposal)
    assert proposal.action is ProposedAction.REQUEST_HUMAN_REVIEW
    assert proposal.strategy_key == "momentum-1"
    assert "minimum-hit-rate" in proposal.rationale
    assert "never deploys" in proposal.rationale
    assert proposal.evidence == result.comparisons


def test_a_healthy_signal_proposes_continued_observation() -> None:
    """And says that being inside a criterion is not evidence of anything."""
    proposal = assess("cccccccc").proposal()

    assert proposal.action is ProposedAction.CONTINUE_OBSERVING
    assert "evidence, never proof" in proposal.rationale


def test_an_undecided_assessment_proposes_continued_observation() -> None:
    """And says explicitly that undecided is not healthy."""
    proposal = assess("xxxx").proposal()

    assert proposal.action is ProposedAction.CONTINUE_OBSERVING
    assert "UNDECIDED is not healthy" in proposal.rationale
    assert proposal.evidence == ()


def test_the_proposal_reuses_m12_as_types_rather_than_a_parallel_set() -> None:
    """One vocabulary for one act.

    A parallel set of types would be two names for the same thing, which is how
    a reader comes to believe they mean something different.
    """
    proposal = assess("cccxxxxx").proposal()

    assert isinstance(proposal, Proposal)
    assert all(isinstance(item, Comparison) for item in proposal.evidence)
    assert {member.name for member in ProposedAction} == {
        "CONTINUE_OBSERVING",
        "REQUEST_HUMAN_REVIEW",
    }


def test_a_verdict_its_comparisons_do_not_support_is_refused() -> None:
    """The verdict and the comparisons are one fact recorded twice."""
    clean = Comparison(
        criterion="minimum-hit-rate",
        observed=Decimal("0.9"),
        threshold=Decimal("0.55"),
        direction=Direction.BELOW_IS_BREACH,
        breached=False,
        detail="planted",
    )

    with pytest.raises(InvariantViolationError, match="one fact recorded twice"):
        DecayAssessment(
            strategy_key="momentum-1",
            verdict=DecayVerdict.CRITERION_CROSSED,
            comparisons=(clean,),
            decided_events=8,
            observations=8,
            absent_events=0,
            threshold=COMMITTED,
            asof=ASOF,
        )


def test_a_decided_verdict_with_no_comparisons_is_refused() -> None:
    """The vacuous pass, wearing a verdict."""
    with pytest.raises(InvariantViolationError, match="nothing was actually compared"):
        DecayAssessment(
            strategy_key="momentum-1",
            verdict=DecayVerdict.WITHIN_CRITERIA,
            comparisons=(),
            decided_events=8,
            observations=8,
            absent_events=0,
            threshold=COMMITTED,
            asof=ASOF,
        )


def test_an_undecided_verdict_carrying_comparisons_is_refused() -> None:
    """Below the floor nothing was compared, and a comparison would read like one."""
    clean = Comparison(
        criterion="minimum-hit-rate",
        observed=Decimal("0.9"),
        threshold=Decimal("0.55"),
        direction=Direction.BELOW_IS_BREACH,
        breached=False,
        detail="planted",
    )

    with pytest.raises(InvariantViolationError, match="carries comparisons"):
        DecayAssessment(
            strategy_key="momentum-1",
            verdict=DecayVerdict.UNDECIDED,
            comparisons=(clean,),
            decided_events=2,
            observations=2,
            absent_events=0,
            threshold=COMMITTED,
            asof=ASOF,
        )


# --------------------------------------------------------------------------
# Reproducibility
# --------------------------------------------------------------------------


def test_the_same_inputs_produce_the_same_assessment() -> None:
    """U2.6, at the object level."""
    assert assess("cccxxxxx") == assess("cccxxxxx")


def test_the_canonical_rendering_is_byte_identical() -> None:
    """And the digest over it."""
    first = assess("cccxxxxx")
    second = assess("cccxxxxx")

    assert canonical(first) == canonical(second)
    assert digest(first) == digest(second)
    assert len(digest(first)) == 64


def test_the_rendering_carries_the_committed_levels() -> None:
    """So a digest changes when the commitment does, not only when the data does."""
    rendered = canonical(assess("cccxxxxx"))

    assert "version=1" in rendered
    assert "committed_hit_rate=0.55" in rendered
    assert "committed_misses=3" in rendered
    assert "committed_floor=6" in rendered


def test_a_tightened_threshold_changes_the_digest() -> None:
    """Measured: the commitment is part of the content, not context around it."""
    loose = digest(assess("cccccccc"))
    tight = digest(assess("cccccccc", COMMITTED.tighten(maximum_consecutive_misses=1)))

    assert loose != tight
