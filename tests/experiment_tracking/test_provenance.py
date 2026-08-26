"""Lineage that cannot be omitted, and an identity that does not move.

``skill.md`` 15 requires four things of every tracked run. These tests prove each
is refused when absent or malformed, and that the run's identity is derived from
content rather than from a clock.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.experiment_tracking.provenance import (
    MINIMUM_TRIAL_COUNT,
    RunProvenance,
    run_identity,
)

DIGEST_A = "a" * 64
DIGEST_B = "b" * 64
DIGEST_C = "c" * 64
COMMIT = "7a58c3e"


def provenance(
    *,
    config_hash: str = DIGEST_A,
    data_hash: str = DIGEST_B,
    code_commit: str = COMMIT,
    trial_count: int = 42,
    trial_digest: str = DIGEST_C,
) -> RunProvenance:
    """Build valid provenance with any field replaced.

    Spelled out rather than taking ``**overrides: object`` so the call sites stay
    type-checked: a keyword helper typed loosely enough to accept anything would
    have needed a ``type: ignore`` at the constructor, which CLAUDE.md forbids.

    Args:
        config_hash: SHA-256 of the configuration.
        data_hash: SHA-256 of the data snapshot.
        code_commit: The git commit.
        trial_count: How many configurations were evaluated.
        trial_digest: The sealed ledger's head digest.

    Returns:
        The provenance.
    """
    return RunProvenance(
        config_hash=config_hash,
        data_hash=data_hash,
        code_commit=code_commit,
        trial_count=trial_count,
        trial_digest=trial_digest,
    )


def test_complete_provenance_is_accepted() -> None:
    """The control."""
    assert provenance().trial_count == 42


def test_a_run_without_a_trial_count_is_refused() -> None:
    """P8.3a's defect arriving through a different door.

    A Deflated Sharpe deflated against a count nobody kept is the failure the
    trial ledger was built to prevent. Recording a run without one puts it back.
    """
    with pytest.raises(InvariantViolationError, match="trial ledger"):
        provenance(trial_count=MINIMUM_TRIAL_COUNT - 1)


@pytest.mark.parametrize(
    "build",
    [
        lambda: provenance(config_hash="not-a-digest"),
        lambda: provenance(data_hash="not-a-digest"),
        lambda: provenance(trial_digest="not-a-digest"),
    ],
    ids=["config_hash", "data_hash", "trial_digest"],
)
def test_a_malformed_digest_is_refused(build: Callable[[], RunProvenance]) -> None:
    """A malformed identifier resolves to nothing while still reading as a record."""
    with pytest.raises(InvariantViolationError, match="not a SHA-256 hexdigest"):
        build()


@pytest.mark.parametrize("commit", ["main", "v1.0.0", "abc"])
def test_a_moving_reference_is_not_a_commit(commit: str) -> None:
    """A branch or a tag moves, and a moving identifier reproduces nothing."""
    with pytest.raises(InvariantViolationError, match="not a git object name"):
        provenance(code_commit=commit)


def test_identity_is_derived_from_content_not_from_a_clock() -> None:
    """The same run computed twice is the same run.

    An identity that moved between two identical runs would report a repeat as
    new, which is the one question a tracking store exists to answer.
    """
    first = run_identity("study", provenance(), "lookback=20")
    second = run_identity("study", provenance(), "lookback=20")

    assert first == second


def test_identity_moves_when_the_trial_count_does() -> None:
    """The control for the test above: it is not constant."""
    assert run_identity("study", provenance(), "lookback=20") != run_identity(
        "study", provenance(trial_count=43), "lookback=20"
    )
