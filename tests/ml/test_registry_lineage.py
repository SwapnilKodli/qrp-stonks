"""The evidence a registered version must carry, and the agreement it must show.

``skill.md`` §13: the number never travels alone. These tests are about the
second half of that — a version whose lineage and whose verdict describe
*different studies* is worse than one with no lineage at all, because it reads
as accounted for.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.registry.lineage import RegistrationLineage
from qrp.ml.registry.verdict import GateOutcomeLike, TrialRecordLike

DIGEST = "c" * 64


@dataclass(frozen=True, slots=True)
class FakeTrial:
    """A trial record standing in for a sealed ledger entry."""

    digest: str


@dataclass(frozen=True, slots=True)
class FakeUniverse:
    """A trial universe with a known count and head digest."""

    count: int
    trials: tuple[TrialRecordLike, ...]


@dataclass(frozen=True, slots=True)
class FakeOutcome:
    """One gate result."""

    name: str
    passed: bool
    observed: Decimal
    threshold: Decimal
    basis: str


@dataclass(frozen=True, slots=True)
class FakeVerdict:
    """A Go/No-Go verdict satisfying the seam.

    A double rather than a real ``GoNoGo``: contract 5 makes the real type
    unreachable from ``qrp.ml``, and these tests are about the registry's rules,
    not about the gates'. ``tests/ml/test_registry_verdict.py`` is where the real
    type is checked against the same Protocol.
    """

    advances: bool
    outcomes: tuple[GateOutcomeLike, ...]
    refusals: tuple[GateOutcomeLike, ...]
    universe: FakeUniverse


def verdict(
    *, advances: bool = True, count: int = 42, head: str = DIGEST
) -> FakeVerdict:
    """Build a verdict over a known universe.

    Args:
        advances: Whether every gate passed.
        count: How many trials the study ran.
        head: The sealed ledger's head digest.

    Returns:
        The verdict.
    """
    passing = FakeOutcome(
        name="t-statistic",
        passed=advances,
        observed=Decimal("3.5") if advances else Decimal("1.2"),
        threshold=Decimal("3.0"),
        basis="Harvey, Liu & Zhu (2016)",
    )
    return FakeVerdict(
        advances=advances,
        outcomes=(passing,),
        refusals=() if advances else (passing,),
        universe=FakeUniverse(count=count, trials=(FakeTrial(digest=head),)),
    )


def lineage(
    *, trial_count: int = 42, trial_digest: str = DIGEST
) -> RegistrationLineage:
    """Build valid lineage with one field replaceable.

    Args:
        trial_count: How many trials it records.
        trial_digest: The ledger digest it records.

    Returns:
        The lineage.
    """
    return RegistrationLineage(
        run_identity="a" * 64,
        config_hash="b" * 64,
        trial_count=trial_count,
        trial_digest=trial_digest,
    )


def test_matching_lineage_and_verdict_agree() -> None:
    """The control. A check that refused everything would block every registration."""
    lineage().require_agreement_with(verdict())


@pytest.mark.parametrize(
    "build",
    [
        lambda: RegistrationLineage("   ", "b" * 64, 42, DIGEST),
        lambda: RegistrationLineage("a" * 64, "   ", 42, DIGEST),
        lambda: RegistrationLineage("a" * 64, "b" * 64, 42, "   "),
    ],
    ids=["run_identity", "config_hash", "trial_digest"],
)
def test_blank_evidence_is_refused(build: Callable[[], RegistrationLineage]) -> None:
    """A version missing its evidence reads exactly like one that carried it.

    Spelled out as three constructors rather than one loop over field names: a
    helper loose enough to take a dynamic field would have needed a
    ``type: ignore`` at the call, which CLAUDE.md forbids.
    """
    with pytest.raises(InvariantViolationError, match="never travels alone"):
        build()


def test_a_trial_count_below_one_is_refused() -> None:
    """A study that evaluated nothing has no maximum to deflate against."""
    with pytest.raises(InvariantViolationError, match="evaluated"):
        lineage(trial_count=0)


def test_a_disagreeing_trial_count_is_refused() -> None:
    """The registered version would record a deflation never applied to it."""
    with pytest.raises(InvariantViolationError, match="different study"):
        lineage(trial_count=41).require_agreement_with(verdict(count=42))


def test_agreeing_counts_with_different_ledgers_are_still_refused() -> None:
    """The harder case, and the one a bare integer cannot catch.

    Two searches can evaluate the same NUMBER of configurations and be entirely
    different searches. The count agrees; the ledger does not. This is why the
    trial count travels with its digest rather than alone.
    """
    with pytest.raises(InvariantViolationError, match="searches do not"):
        lineage(trial_digest="d" * 64).require_agreement_with(verdict(head="e" * 64))


def test_the_tags_carry_the_verdict_as_well_as_the_lineage() -> None:
    """A version in a registry with no verdict attached is unaccountable."""
    tags = lineage().tags(verdict())

    assert tags["qrp.trial_count"] == "42"
    assert tags["qrp.trial_digest"] == DIGEST
    assert tags["qrp.verdict.advances"] == "True"
    assert tags["qrp.verdict.t-statistic.passed"] == "True"
    assert tags["qrp.verdict.t-statistic.observed"] == "3.5"
    assert tags["qrp.verdict.t-statistic.threshold"] == "3.0"
