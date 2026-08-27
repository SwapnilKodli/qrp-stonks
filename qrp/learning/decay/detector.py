"""Noticing a crossing, and saying so — `architecture.md` §21.2.

§21.2 is explicit about the shape: when a pre-committed threshold is crossed,
**launch research**; it *never deploys*. §18.1's plane-rights matrix denies the
Learning plane every write that touches production.

So this module compares an outcome summary to a
:class:`~qrp.learning.decay.threshold.DecayThreshold` and returns an assessment
carrying its evidence. **It launches nothing.** Enqueuing a research experiment
is P12.6's ``ResearchSchedulerPort``, it needs the ``research_queue`` schema, and
that schema is an unratified record. A function here that enqueued would be the
first half of the loop `skill.md` Axiom 6 exists to keep open.

Reuse rather than a second vocabulary
----------------------------------------

:class:`~qrp.evaluation.retirement.Comparison`,
:class:`~qrp.evaluation.retirement.Direction`,
:class:`~qrp.evaluation.retirement.Proposal` and
:class:`~qrp.evaluation.retirement.ProposedAction` are M12.A U2's, imported
rather than restated. Contract 9 permits it — the learning-plane packages may
import one another — and the two assessments answer the same question about
different subjects: *did this thing do what it promised, and should a person
look?* A parallel set of types would be two vocabularies for one act, which is
how a reader comes to believe they mean different things.

``ProposedAction`` still has exactly two members and neither of them acts.

Where it stops being valid — `skill.md` Core Axiom 5
------------------------------------------------------

* **A crossing is not proof the edge is gone.** `skill.md` §19.5 is the whole
  difficulty: *"is this drawdown evidence that the edge is gone, or a run of bad
  luck a healthy strategy should expect?"* This detector answers neither. It
  reports that a level somebody committed to in advance was crossed, which is a
  reason to look and nothing more.
* **The sample floor is the honest part.** Below
  :attr:`~qrp.learning.decay.threshold.DecayThreshold.minimum_observations` no
  verdict is issued at all — the assessment says *undecided*, not *healthy*.
  §19.5: answering too early kills good strategies and burns trials.
* **Consecutive misses are counted over decided events in prediction-key
  order**, which is the order the summary fixed. It is not a time series unless
  the caller's keys are ordered like one, and this module cannot check that.
* **Two criteria, not a model.** ADWIN, DDM, Page-Hinkley, CUSUM and BOCPD are
  §21.2's detector suite and P12.5's; every one of them needs the streaming
  state a stored schema would hold.

No LLM. `skill.md` Axiom 6.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.evaluation.attribution.outcomes import DirectionVerdict, OutcomeSummary
from qrp.evaluation.retirement import (
    Comparison,
    Direction,
    Proposal,
    ProposedAction,
)
from qrp.learning.decay.threshold import DecayThreshold

#: Version of the canonical rendering :func:`digest` hashes, so a digest taken
#: under an older shape cannot compare equal to one taken under a newer.
ASSESSMENT_VERSION: Final = 1


class DecayVerdict(StrEnum):
    """What the detector is willing to say about a signal.

    Three members, and the third is the one that keeps the other two honest: a
    sample too small to decide is **not** a healthy signal, and reporting it as
    one is how a detector comes to be trusted for a claim it never made.
    """

    #: Every committed criterion held.
    WITHIN_CRITERIA = "WITHIN_CRITERIA"

    #: A committed criterion was crossed. A reason to look.
    CRITERION_CROSSED = "CRITERION_CROSSED"

    #: Too few decided events to say either way. `skill.md` §19.5.
    UNDECIDED = "UNDECIDED"


@dataclass(frozen=True, slots=True)
class DecayAssessment:
    """One signal, read against the threshold it was given before deployment.

    Attributes:
        strategy_key: Which signal.
        verdict: What the detector is willing to say.
        comparisons: One per criterion, in a fixed order. **Empty when
            undecided** — a comparison made over too small a sample would read
            like one that meant something.
        decided_events: How many events the verdict rests on.
        observations: How many predictions were attributed in total.
        absent_events: How many labels closed on the vertical barrier, carried
            because a hit rate over a shrinking subsample is a different claim.
        threshold: What was committed, carried so the verdict can be checked.
        asof: The assessment instant.

    Raises:
        InvariantViolationError: If the verdict and the comparisons disagree.
    """

    strategy_key: str
    verdict: DecayVerdict
    comparisons: tuple[Comparison, ...]
    decided_events: int
    observations: int
    absent_events: int
    threshold: DecayThreshold
    asof: Timestamp

    def __post_init__(self) -> None:
        """Refuse a verdict its own comparisons do not support.

        Raises:
            InvariantViolationError: If the two disagree, or the instant is not
                UTC.
        """
        require_utc(self.asof, "asof")
        if self.verdict is DecayVerdict.UNDECIDED:
            if self.comparisons:
                raise InvariantViolationError(
                    "an UNDECIDED assessment carries comparisons. Below the "
                    "committed sample floor no comparison was made, and one "
                    "reported anyway would read like a measurement."
                )
            return
        crossed = any(item.breached for item in self.comparisons)
        if not self.comparisons:
            raise InvariantViolationError(
                f"a {self.verdict.value} assessment carries no comparisons, so "
                f"nothing was actually compared. That is the vacuous pass this "
                f"repository keeps finding, wearing a verdict."
            )
        if crossed != (self.verdict is DecayVerdict.CRITERION_CROSSED):
            raise InvariantViolationError(
                f"this assessment reports {self.verdict.value} while its "
                f"comparisons show crossed={crossed}. The verdict and the "
                f"comparisons are one fact recorded twice."
            )

    @property
    def crossings(self) -> tuple[Comparison, ...]:
        """Return the criteria that were crossed.

        Returns:
            The breached comparisons, in comparison order. Empty when the signal
            is inside every criterion, and empty when undecided — which
            :attr:`verdict` is what distinguishes.
        """
        return tuple(item for item in self.comparisons if item.breached)

    def proposal(self) -> Proposal:
        """Return what this assessment is willing to ask for.

        **It asks. Nothing here acts, and nothing here launches.** §21.2's
        automatic research launch is P12.6's ``ResearchSchedulerPort`` and needs
        the ``research_queue`` schema, which is an unratified record.

        Returns:
            A proposal carrying every comparison as its evidence.
        """
        if self.verdict is DecayVerdict.UNDECIDED:
            rationale = (
                f"{self.strategy_key} has {self.decided_events} decided event(s) "
                f"against a committed floor of "
                f"{self.threshold.minimum_observations}, so no criterion was "
                f"evaluated. UNDECIDED is not healthy: skill.md 19.5 makes "
                f"answering too early the failure that kills good strategies, "
                f"and this says only that there is not yet enough to answer."
            )
            return self._proposal(ProposedAction.CONTINUE_OBSERVING, rationale)
        crossed = self.crossings
        if crossed:
            named = ", ".join(item.criterion for item in crossed)
            rationale = (
                f"{self.strategy_key} crossed {len(crossed)} pre-committed decay "
                f"criterion/criteria ({named}) over {self.decided_events} decided "
                f"event(s) of {self.observations} attributed, with "
                f"{self.absent_events} closing on the vertical barrier. "
                f"architecture.md 21.2 launches research on a crossing and never "
                f"deploys; this is a request that a person look, and nothing "
                f"else. A crossing is not proof the edge has gone -- skill.md "
                f"19.5 is the open question it does not answer."
            )
            return self._proposal(ProposedAction.REQUEST_HUMAN_REVIEW, rationale)
        rationale = (
            f"{self.strategy_key} is inside every pre-committed decay criterion "
            f"over {self.decided_events} decided event(s) of "
            f"{self.observations} attributed. Inside a criterion is not evidence "
            f"the edge persists -- skill.md 18 makes live performance evidence, "
            f"never proof."
        )
        return self._proposal(ProposedAction.CONTINUE_OBSERVING, rationale)

    def _proposal(self, action: ProposedAction, rationale: str) -> Proposal:
        """Build the proposal, with the evidence attached.

        Args:
            action: What is being asked for.
            rationale: Why.

        Returns:
            The proposal.
        """
        return Proposal(
            strategy_key=self.strategy_key,
            action=action,
            rationale=rationale,
            evidence=self.comparisons,
            asof=self.asof,
        )


def longest_miss_run(summary: OutcomeSummary) -> int:
    """Return the longest run of consecutive incorrect calls.

    Counted over **decided** events only, in the order the summary fixed.
    Abstentions and absent events neither break a run nor extend it: a forecast
    that claimed nothing cannot be a miss, and neither can an event that did not
    happen.

    Args:
        summary: The attributed outcomes.

    Returns:
        The longest run. Zero when nothing was decided or nothing was missed.
    """
    longest = 0
    current = 0
    for item in summary.decided:
        if item.verdict is DirectionVerdict.INCORRECT:
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return longest


def assess_decay(
    summary: OutcomeSummary, threshold: DecayThreshold, asof: Timestamp
) -> DecayAssessment:
    """Read a signal's realised calls against the threshold it was given.

    Args:
        summary: The attributed outcomes, already restricted to what was
            knowable — see
            :func:`~qrp.evaluation.records.prediction.resolved_at`.
        threshold: What was committed before deployment.
        asof: The assessment instant.

    Returns:
        The assessment. Below the committed sample floor the verdict is
        ``UNDECIDED`` and no comparison is made.

    Raises:
        InvariantViolationError: If the summary spans more than one strategy, or
            the instant is not UTC.
    """
    require_utc(asof, "asof")
    strategies = sorted({item.strategy_key for item in summary.attributions})
    if len(strategies) != 1:
        raise InvariantViolationError(
            f"this summary spans {strategies}. A decay verdict is about one "
            f"signal's edge; pooling several averages a decayed one against a "
            f"healthy one and reports that neither crossed."
        )
    decided = len(summary.decided)
    if decided < threshold.minimum_observations:
        return DecayAssessment(
            strategy_key=strategies[0],
            verdict=DecayVerdict.UNDECIDED,
            comparisons=(),
            decided_events=decided,
            observations=summary.observations,
            absent_events=summary.absent_events,
            threshold=threshold,
            asof=asof,
        )
    misses = longest_miss_run(summary)
    comparisons = (
        _compare(
            "minimum-hit-rate",
            summary.hit_rate,
            threshold.minimum_hit_rate,
            Direction.BELOW_IS_BREACH,
            "of decided events",
        ),
        _compare(
            "maximum-consecutive-misses",
            Decimal(misses),
            Decimal(threshold.maximum_consecutive_misses),
            Direction.ABOVE_IS_BREACH,
            "consecutive misses",
        ),
    )
    crossed = any(item.breached for item in comparisons)
    return DecayAssessment(
        strategy_key=strategies[0],
        verdict=(
            DecayVerdict.CRITERION_CROSSED if crossed else DecayVerdict.WITHIN_CRITERIA
        ),
        comparisons=comparisons,
        decided_events=decided,
        observations=summary.observations,
        absent_events=summary.absent_events,
        threshold=threshold,
        asof=asof,
    )


def _compare(
    criterion: str,
    observed: Decimal,
    committed: Decimal,
    direction: Direction,
    unit: str,
) -> Comparison:
    """Build one comparison against a committed level.

    Args:
        criterion: Which promise.
        observed: What was realised.
        committed: What was committed before deployment.
        direction: Which way crosses.
        unit: What the figures are measured in, for the detail line.

    Returns:
        The comparison, in M12.A U2's shape rather than a parallel one.
    """
    breached = (
        observed > committed
        if direction is Direction.ABOVE_IS_BREACH
        else observed < committed
    )
    relation = "above" if direction is Direction.ABOVE_IS_BREACH else "below"
    verdict = "CROSSED" if breached else "within"
    return Comparison(
        criterion=criterion,
        observed=observed,
        threshold=committed,
        direction=direction,
        breached=breached,
        detail=(
            f"{criterion}: realised {observed} {unit} against a committed "
            f"{committed} {unit} -- {verdict} (a crossing is {relation} the "
            f"threshold)."
        ),
    )


def canonical(assessment: DecayAssessment) -> str:
    """Render an assessment as a stable, reproducible string.

    Every ordering comes from the comparison order the assessment already fixed,
    never from iteration over a set or a dict — P8.1d's rule, because CPython
    randomises ``str`` hashing per process.

    Args:
        assessment: The assessment.

    Returns:
        The canonical rendering.
    """
    lines = [
        f"version={ASSESSMENT_VERSION}",
        f"strategy={assessment.strategy_key}",
        f"asof={assessment.asof.isoformat()}",
        f"verdict={assessment.verdict.value}",
        f"decided={assessment.decided_events}",
        f"observations={assessment.observations}",
        f"absent={assessment.absent_events}",
        f"committed_hit_rate={assessment.threshold.minimum_hit_rate}",
        f"committed_misses={assessment.threshold.maximum_consecutive_misses}",
        f"committed_floor={assessment.threshold.minimum_observations}",
    ]
    lines.extend(
        f"comparison={item.criterion}|{item.observed}|{item.threshold}"
        f"|{item.direction.value}|{item.breached}"
        for item in assessment.comparisons
    )
    return "\n".join(lines)


def digest(assessment: DecayAssessment) -> str:
    """Return a content digest of an assessment.

    SHA-256 over :func:`canonical`, never :func:`hash` — the builtin is salted
    per process and would make a digest a property of the run.

    Args:
        assessment: The assessment.

    Returns:
        The hexadecimal digest.
    """
    return hashlib.sha256(canonical(assessment).encode("utf-8")).hexdigest()
