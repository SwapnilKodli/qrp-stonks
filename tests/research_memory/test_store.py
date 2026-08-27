"""The research memory against a live database, and the wiring that fills it.

The point of P12.C U2, stated as a test: a retirement reason computed by the
evaluation plane is **stored and readable at an asof**, instead of being dropped
at the end of the session that computed it.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import psycopg
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.evaluation.retirement import (
    Comparison,
    Direction,
    Proposal,
    ProposedAction,
)
from qrp.learning.decay.detector import DecayAssessment, DecayVerdict
from qrp.learning.decay.threshold import DecayThreshold
from qrp.learning.preservation import (
    Preservation,
    dedup_key_for,
    finding_from_decay,
    finding_from_proposal,
)
from qrp.research_memory.records import MemoryKind, ResearchFinding
from qrp.research_memory.store.postgres import PostgresResearchMemory

DSN_ENVIRONMENT: Final = "QRP_POSTGRES_DSN"

LIVE_REASON: Final = (
    f"{DSN_ENVIRONMENT} is not set; a local Postgres is required. Run "
    f"`docker compose up -d postgres` and export the DSN. Skipped rather than "
    f"retried: a container-dependent test that flakes is a defect, not something "
    f"to paper over (contributing.md 17)."
)

live = pytest.mark.skipif(not os.environ.get(DSN_ENVIRONMENT), reason=LIVE_REASON)

EARLY: Final = datetime(2026, 3, 1, tzinfo=UTC)
LATE: Final = datetime(2026, 6, 1, tzinfo=UTC)


@pytest.fixture
def memory() -> Iterator[PostgresResearchMemory]:
    """Bind a store to the live database and clean up its rows afterwards.

    ``research_memory`` is not append-only at the database level -- its
    corrections close ``tx_to``, which is an UPDATE -- so a test may remove what
    it wrote.

    Yields:
        The store.
    """
    dsn = os.environ[DSN_ENVIRONMENT]
    yield PostgresResearchMemory(dsn)
    with psycopg.connect(dsn) as connection, connection.cursor() as cursor:
        cursor.execute("DELETE FROM research_queue")
        cursor.execute("DELETE FROM research_memory")
        connection.commit()


def subject() -> str:
    """Return a subject unique to one test.

    Returns:
        The subject.
    """
    return f"strategy-{uuid.uuid4().hex}"


def proposal(key: str, *, rationale: str = "drawdown breached its limit") -> Proposal:
    """Build an evaluation-plane proposal.

    Args:
        key: The strategy key.
        rationale: Why the proposal was made.

    Returns:
        The proposal.
    """
    return Proposal(
        strategy_key=key,
        action=ProposedAction.REQUEST_HUMAN_REVIEW,
        rationale=rationale,
        evidence=(
            Comparison(
                criterion="max_drawdown",
                observed=Decimal("0.31"),
                threshold=Decimal("0.20"),
                direction=Direction.ABOVE_IS_BREACH,
                breached=True,
                detail="31% against a 20% limit",
            ),
        ),
        asof=EARLY,
    )


# --- U2.1: findings persist, and every read takes an asof --------------------


@live
def test_a_finding_is_recorded_and_recalled_at_an_asof(
    memory: PostgresResearchMemory,
) -> None:
    """SV-2.1's first half."""
    key = subject()
    finding = ResearchFinding(
        kind=MemoryKind.PATTERN,
        subject=key,
        statement={"claim": "mean reversion after gaps"},
        confidence=Decimal("0.7"),
        valid_from=EARLY,
        tx_from=EARLY,
    )

    memory.record(finding)
    recalled = memory.recall(key, asof=LATE)

    assert len(recalled) == 1
    assert recalled[0].subject == key
    assert recalled[0].statement == {"claim": "mean reversion after gaps"}
    assert recalled[0].confidence == Decimal("0.7")


@live
def test_a_finding_is_invisible_before_the_platform_recorded_it(
    memory: PostgresResearchMemory,
) -> None:
    """The as-of read is against TRANSACTION time, and this is why it matters.

    A March decision must not see a belief the platform did not hold until June.
    Reading valid-time instead would return it, and the backtest would be
    overfit to information it could not have had (``skill.md`` 17).
    """
    key = subject()
    memory.record(
        ResearchFinding(
            kind=MemoryKind.PATTERN,
            subject=key,
            statement={"claim": "learned in June"},
            valid_from=EARLY,
            tx_from=LATE,
        )
    )

    assert memory.recall(key, asof=EARLY) == ()
    assert len(memory.recall(key, asof=LATE + timedelta(days=1))) == 1


@live
def test_recall_refuses_a_blank_subject(memory: PostgresResearchMemory) -> None:
    """An empty result would read as 'nothing was ever believed about this'."""
    with pytest.raises(InvariantViolationError, match="blank subject"):
        memory.recall("   ", asof=LATE)


def test_the_store_offers_no_read_without_an_asof() -> None:
    """Structural, not tested-for: there is no method to call.

    ``recall`` is the only read on this class, and ``asof`` has no default. A
    caller wanting the current state must pass the current instant and say so,
    which makes the look-ahead question visible at every call site.
    """
    reads = [
        name
        for name in vars(PostgresResearchMemory)
        if not name.startswith("_") and name != "record"
    ]

    assert reads == ["recall"]


def test_a_blank_dsn_is_refused() -> None:
    """A store that connected to a default would record findings nobody reads."""
    with pytest.raises(InvariantViolationError, match="blank DSN"):
        PostgresResearchMemory("  ")


# --- U2.4: negative results are first-class ----------------------------------


def test_a_negative_result_without_a_reason_is_refused() -> None:
    """Refused in the type, before the database is even reached."""
    with pytest.raises(InvariantViolationError, match="retired_reason"):
        ResearchFinding(
            kind=MemoryKind.NEGATIVE_RESULT,
            subject="s",
            statement={},
            valid_from=EARLY,
            tx_from=EARLY,
        )


def test_a_pattern_needs_no_reason() -> None:
    """The negative control: the rule applies to the two kinds 22 names."""
    finding = ResearchFinding(
        kind=MemoryKind.PATTERN,
        subject="s",
        statement={},
        valid_from=EARLY,
        tx_from=EARLY,
    )

    assert not finding.requires_a_reason


def test_an_interval_that_closes_before_it_opens_is_refused() -> None:
    """Every as-of read after it would be wrong, and silently."""
    with pytest.raises(InvariantViolationError, match="closes at"):
        ResearchFinding(
            kind=MemoryKind.PATTERN,
            subject="s",
            statement={},
            valid_from=LATE,
            valid_to=EARLY,
            tx_from=EARLY,
        )


# --- U2.3: the wiring, which is the point of the unit ------------------------


def test_a_retirement_reason_survives_the_conversion() -> None:
    """M12.A computes this every session and has dropped it every session."""
    finding = finding_from_proposal(proposal("alpha-7"))

    assert finding.kind is MemoryKind.RETIRED_STRATEGY
    assert finding.subject == "alpha-7"
    assert finding.retired_reason == "drawdown breached its limit"
    assert finding.statement["breached"] == ["max_drawdown"]


def test_a_proposal_with_no_rationale_cannot_be_constructed() -> None:
    """The guarantee holds at its real location, one layer earlier.

    ``finding_from_proposal`` carries no rationale check because it could never
    fire: ``Proposal`` refuses a blank one at construction. Asserting it here
    rather than there would test a guard that cannot fail, which is the shape
    ``tests/architecture/test_unfailable_probes.py`` was built to catch.
    """
    with pytest.raises(InvariantViolationError, match="written rationale"):
        proposal("alpha-7", rationale="   ")


def decay(key: str, verdict: DecayVerdict) -> DecayAssessment:
    """Build a decay assessment.

    Args:
        key: The strategy key.
        verdict: What the detector concluded.

    Returns:
        The assessment.
    """
    return DecayAssessment(
        strategy_key=key,
        verdict=verdict,
        comparisons=(
            Comparison(
                criterion="hit_rate",
                observed=Decimal("0.41"),
                threshold=Decimal("0.50"),
                direction=Direction.BELOW_IS_BREACH,
                breached=verdict is DecayVerdict.CRITERION_CROSSED,
                detail="41% against a committed 50%",
            ),
        ),
        decided_events=40,
        observations=60,
        absent_events=20,
        threshold=DecayThreshold(
            minimum_hit_rate=Decimal("0.50"),
            maximum_consecutive_misses=5,
            minimum_observations=30,
            basis="committed at M12.B U2",
        ),
        asof=EARLY,
    )


def test_a_crossed_criterion_becomes_a_negative_result() -> None:
    """`skill.md` 22: the failure is the thing worth keeping."""
    finding = finding_from_decay(decay("beta-2", DecayVerdict.CRITERION_CROSSED))

    assert finding.kind is MemoryKind.NEGATIVE_RESULT
    assert finding.retired_reason is not None
    assert "hit_rate" in finding.retired_reason


def test_an_assessment_within_criteria_is_still_recorded() -> None:
    """An observation that nothing was wrong is evidence too.

    Its absence is what makes a later reader re-run the check.
    """
    finding = finding_from_decay(decay("beta-2", DecayVerdict.WITHIN_CRITERIA))

    assert finding.kind is MemoryKind.PATTERN
    assert finding.retired_reason is None


def test_the_dedup_key_is_derived_from_content_not_from_a_clock() -> None:
    """A detector firing all week must produce ONE key, not five hundred."""
    first = finding_from_decay(decay("beta-2", DecayVerdict.CRITERION_CROSSED))
    second = finding_from_decay(decay("beta-2", DecayVerdict.CRITERION_CROSSED))

    assert dedup_key_for(first) == dedup_key_for(second)


def test_a_different_finding_gets_a_different_key() -> None:
    """The control: the key is not constant."""
    crossed = finding_from_decay(decay("beta-2", DecayVerdict.CRITERION_CROSSED))
    other = finding_from_decay(decay("beta-3", DecayVerdict.CRITERION_CROSSED))

    assert dedup_key_for(crossed) != dedup_key_for(other)


@live
def test_an_evaluation_proposal_is_preserved_end_to_end(
    memory: PostgresResearchMemory,
) -> None:
    """SV-2.1 whole: computed by the evaluation plane, stored, read back at asof."""
    key = subject()
    preserved = Preservation(memory).preserve_evaluation_proposal(proposal(key))

    recalled = memory.recall(key, asof=LATE)

    assert preserved.memory_id > 0
    assert len(recalled) == 1
    assert recalled[0].kind is MemoryKind.RETIRED_STRATEGY
    assert recalled[0].retired_reason == "drawdown breached its limit"


@live
def test_a_decay_proposal_is_preserved_end_to_end(
    memory: PostgresResearchMemory,
) -> None:
    """The other half: M12.B's detector output, kept instead of dropped."""
    key = subject()
    preserved = Preservation(memory).preserve_decay(
        decay(key, DecayVerdict.CRITERION_CROSSED)
    )

    recalled = memory.recall(key, asof=LATE)

    assert preserved.dedup_key
    assert len(recalled) == 1
    assert recalled[0].kind is MemoryKind.NEGATIVE_RESULT


def test_preservation_exposes_no_way_to_action_a_proposal() -> None:
    """`governance.md` 9.2: propose but never dispose.

    Asserted over the class's own surface rather than by reading its source, per
    ``CLAUDE.md``'s gotcha: a test whose assertion string contains the token it
    asserts absent cannot pass.
    """
    surface = {name for name in vars(Preservation) if not name.startswith("_")}

    assert surface == {
        "preserve",
        "preserve_evaluation_proposal",
        "preserve_decay",
    }
