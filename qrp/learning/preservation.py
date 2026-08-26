"""Where computed-and-discarded becomes recorded.

Since M12.A the evaluation plane has produced a retirement
:class:`~qrp.evaluation.retirement.Proposal` every session and **dropped it**.
Since M12.B the decay detector has produced a
:class:`~qrp.learning.decay.detector.DecayAssessment` and dropped that too. Both
were correct at the time: there was nowhere to put them. ADR-0037 was ratified on
2026-08-27, so now there is.

This module is the join, and it lives in ``qrp.learning`` because that is the
only package that can see both sides. Contract 5 orders the plane
``learning -> evaluation -> research_memory``, so ``learning`` may import both of
the others and neither may import it. The wiring has exactly one possible home.

It proposes. It does not dispose.
---------------------------------

Every function here records a finding. None promotes, retires, sizes, vetoes or
deploys, and the absence is structural rather than guarded: the one collaborator
it holds -- :class:`~qrp.research_memory.store.postgres.PostgresResearchMemory`
-- exposes ``record`` and ``recall`` and nothing else, so there is no method to
call even by mistake.

``skill.md`` Core Axiom 6, ``governance.md`` 9.2, and the anti-deployment guard
active since M12.A.

The queue half of P12.C U2 is NOT here, and that is a stop
-----------------------------------------------------------

``ROADMAP.md`` P12.6 T1 and ADR-0038 put the ``research_queue`` write in this
plane, and ``qrp/core/ports/learning.py`` declares ``ResearchSchedulerPort`` as
*"Implemented by qrp.learning.scheduler"*. But
``tests/architecture/test_evaluation_proposes_never_disposes.py`` forbids the
identifiers ``enqueue``, ``launch`` and ``schedule`` anywhere in this plane, and
its own docstring gives the reason it added them:

    Enqueuing is P12.6's ``ResearchSchedulerPort``, it needs the
    ``research_queue`` schema, and **that schema is an unratified record**.

That precondition changed on 2026-08-27. Narrowing the verb list is nevertheless
a **Tier 4** act under ``governance.md`` 8.10 and ruling G1 clause 2, which calls
it *"not negotiable"*, and ``CLAUDE.md`` forbids weakening a standing gate at any
tier. So the queue adapter is written and withheld rather than landed, and this
module records findings only. See ``docs/research_memory.md``.

Dedup keys are content-derived
-------------------------------

:func:`dedup_key_for` exists now because the key is a property of a *finding*,
not of the queue that will one day consume it. A detector firing on every bar for
a week must produce **one** key, not five hundred -- ``qrp/core/ports/learning.py``
states the reason: repeated jobs multiply the trial count, which deflates the
Deflated Sharpe of every candidate downstream.

So the key is a digest over what the finding says, never over a clock or a
counter.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Final

from qrp.core.ports._payloads import DedupKey, MemoryId
from qrp.evaluation.retirement import Proposal
from qrp.learning.decay.detector import DecayAssessment, DecayVerdict
from qrp.research_memory.records import MemoryKind, ResearchFinding
from qrp.research_memory.store.postgres import PostgresResearchMemory

#: The pre-committed trial budget research into a finding will be given. A
#: CONSTANT, not a function of the finding: ADR-0038 makes the budget
#: *pre-committed*, and a budget derived from the observation that motivated the
#: search would let that observation set the size of the search -- the
#: multiple-testing inflation skill.md 11 describes, through the back door.
DEFAULT_TRIAL_BUDGET: Final = 20


@dataclass(frozen=True, slots=True)
class Preserved:
    """What a preservation actually wrote.

    Returned rather than logged so a caller can assert on it.

    Attributes:
        memory_id: The finding's row.
        dedup_key: The key research into this finding would carry. Computed and
            returned even though nothing consumes it yet, because it is a
            property of the finding rather than of the consumer.
    """

    memory_id: MemoryId
    dedup_key: DedupKey


def dedup_key_for(finding: ResearchFinding) -> DedupKey:
    """Derive a stable key from what a finding says.

    Deliberately not a clock reading, a counter or a row id. A key that moved
    between two identical findings would let the same falsified hypothesis be
    investigated twice, which is the anti-forgetting invariant ADR-0038's UNIQUE
    constraint exists to hold.

    Args:
        finding: The finding.

    Returns:
        A hex digest over kind, subject and statement.
    """
    canonical = "\n".join(
        (
            f"kind={finding.kind}",
            f"subject={finding.subject}",
            *(f"{key}={finding.statement[key]}" for key in sorted(finding.statement)),
        )
    )
    return DedupKey(hashlib.sha256(canonical.encode("utf-8")).hexdigest())


def finding_from_proposal(proposal: Proposal) -> ResearchFinding:
    """Turn an evaluation-plane proposal into a preservable finding.

    The proposal's rationale becomes ``retired_reason``, which is mandatory for
    this kind in both :class:`~qrp.research_memory.records.ResearchFinding` and
    the database. That is the whole point: ``skill.md`` 22 asks for the reason,
    and M12.A already computes one -- it simply had nowhere to go.

    Named for what it does. It builds a record *about* a proposal; it changes no
    strategy's disposition, and ``architecture.md`` 18.1 gives this plane no
    right to.

    No rationale check here, and that is deliberate rather than an omission.
    :class:`~qrp.evaluation.retirement.Proposal` already refuses a blank one at
    construction, so a guard here could never fire -- and an unfailable guard is
    worse than none: it reads as protection while proving nothing, which is the
    class ``tests/architecture/test_unfailable_probes.py`` exists to catch.
    ``retired_reason`` is therefore mandatory at both ends that CAN refuse: the
    ``Proposal`` type and the database CHECK.

    Args:
        proposal: What the evaluation plane proposed.

    Returns:
        The finding.
    """
    return ResearchFinding(
        kind=MemoryKind.RETIRED_STRATEGY,
        subject=proposal.strategy_key,
        statement={
            "action": str(proposal.action),
            "breached": [
                comparison.criterion
                for comparison in proposal.evidence
                if comparison.breached
            ],
            "evidence": [
                f"{c.criterion}: observed {c.observed} against {c.threshold}"
                for c in proposal.evidence
            ],
        },
        valid_from=proposal.asof,
        tx_from=proposal.asof,
        retired_reason=proposal.rationale,
    )


def finding_from_decay(assessment: DecayAssessment) -> ResearchFinding:
    """Turn a decay assessment into a preservable finding.

    A crossed criterion is a **negative result**: the strategy stopped doing what
    it was committed to. An assessment still within criteria is a **pattern** --
    recorded too, because *"we looked and it was fine"* is evidence, and the
    absence of it is what makes a later reader re-run the check.

    Args:
        assessment: What the decay detector concluded.

    Returns:
        The finding.
    """
    crossed = assessment.verdict is DecayVerdict.CRITERION_CROSSED
    breached = [c.criterion for c in assessment.comparisons if c.breached]
    return ResearchFinding(
        kind=MemoryKind.NEGATIVE_RESULT if crossed else MemoryKind.PATTERN,
        subject=assessment.strategy_key,
        statement={
            "verdict": str(assessment.verdict),
            "breached": breached,
            "decided_events": assessment.decided_events,
            "observations": assessment.observations,
            "absent_events": assessment.absent_events,
        },
        valid_from=assessment.asof,
        tx_from=assessment.asof,
        retired_reason=(
            f"decay: {', '.join(breached)} crossed the committed threshold over "
            f"{assessment.decided_events} decided event(s)"
            if crossed
            else None
        ),
    )


class Preservation:
    """Records findings. Actions nothing.

    Attributes:
        memory: Where findings are preserved.
    """

    def __init__(self, memory: PostgresResearchMemory) -> None:
        """Bind to the research memory.

        Args:
            memory: The store.
        """
        self.memory = memory

    def preserve(self, finding: ResearchFinding) -> Preserved:
        """Record a finding, and return the key research into it would carry.

        Args:
            finding: What was learned.

        Returns:
            What was written.
        """
        return Preserved(
            memory_id=self.memory.record(finding),
            dedup_key=dedup_key_for(finding),
        )

    def preserve_evaluation_proposal(self, proposal: Proposal) -> Preserved:
        """Preserve a proposal from the evaluation plane.

        Args:
            proposal: What M12.A's evaluation produced.

        Returns:
            What was written.
        """
        return self.preserve(finding_from_proposal(proposal))

    def preserve_decay(self, assessment: DecayAssessment) -> Preserved:
        """Preserve a decay assessment from the learning plane.

        Args:
            assessment: What M12.B's detector concluded.

        Returns:
            What was written.
        """
        return self.preserve(finding_from_decay(assessment))
