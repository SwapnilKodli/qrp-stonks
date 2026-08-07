"""Gate invocation parity, and proof the checks fire on known-bad input.

A gate invoked one way locally and another way in CI enforces two different
things, and the weaker one is the one that will pass. That is the project's
most-repeated defect class at its sixth instance:

    M-GATE.1 pinned a coverage floor measured with a bare ``--cov``. CI ran
    ``--cov=qrp``, which does not measure ``scripts/``. The floor could not pass
    in CI, and nothing noticed for two milestones — because queue 2's drift check
    compares *presence*, not commands, and nothing recorded which invocation the
    number came from.

Both halves are closed here: floors carry their invocation and fail on mismatch,
and the parity check compares commands token by token.
"""

from __future__ import annotations

import pytest
from check_critical_coverage import (
    COVERAGE_INVOCATION,
    CRITICAL_PATHS,
    CriticalPath,
    ci_coverage_invocation,
)
from check_gate_parity import (
    DECLARED_DIFFERENCES,
    ci_run_commands,
    claude_md_commands,
    documentation_differences,
    gate_name,
    harness_differences,
    harness_stages,
    undeclared,
)

# --- floors record the invocation that produced them ------------------------


def test_every_floor_records_its_invocation() -> None:
    """A percentage without its command is not a measurement of what is enforced."""
    for critical in CRITICAL_PATHS:
        assert critical.measured_under.strip(), (
            f"{critical.prefix} has no recorded invocation"
        )


def test_a_floor_without_an_invocation_is_not_constructible() -> None:
    """PROBE 1 (`governance.md` §8.1). Observed failing, not assumed.

    The field is required and blank is refused — not defaulted, because a default
    is exactly how the original defect went unrecorded.
    """
    with pytest.raises(ValueError, match="must record the invocation"):
        CriticalPath("qrp/core/", 100.0, "a reason", measured_under="   ")


def test_the_invocation_field_is_required_at_all() -> None:
    """Omitting it entirely must be a TypeError, not a silent default."""
    with pytest.raises(TypeError):
        CriticalPath("qrp/core/", 100.0, "a reason")  # type: ignore[call-arg]


def test_every_floor_was_measured_under_the_same_invocation() -> None:
    """One table, one measuring run, one command.

    A floor carrying a different invocation from its neighbours would mean the
    table was assembled from two runs, and the two numbers would not be
    comparable.
    """
    recorded = {critical.measured_under for critical in CRITICAL_PATHS}

    assert recorded == {COVERAGE_INVOCATION}


def test_the_recorded_invocation_matches_the_one_ci_runs() -> None:
    """PROBE 2. The check that would have caught the original defect on day one.

    The live value is READ from the workflow rather than restated, so a constant
    claiming to match CI cannot silently drift from it.
    """
    live = ci_coverage_invocation()

    assert live, "CI has no pytest coverage step; the floors enforce nothing"
    assert live == COVERAGE_INVOCATION, (
        f"CI runs {live!r} but the floors were measured under "
        f"{COVERAGE_INVOCATION!r}. Every floor describes something else and must "
        f"be re-measured."
    )


def test_ci_coverage_invocation_includes_scripts() -> None:
    """The specific regression. `--cov=qrp` alone leaves five gate scripts unmeasured.

    Three floors are pinned on `scripts/`; without this flag they report
    CRITICAL PATH NO LONGER MEASURED and the job fails.
    """
    assert "--cov=scripts" in ci_coverage_invocation()


# --- the parity check compares commands, not presence -----------------------


def test_no_undeclared_invocation_difference_exists() -> None:
    """The milestone's standing invariant.

    A difference is permitted only with a recorded reason — the UNPROBED_GATES
    idiom, so a new divergence has to be argued for rather than merely arriving.
    """
    unexplained = undeclared(harness_differences() + documentation_differences())

    assert unexplained == [], "\n".join(d.rendered() for d in unexplained)


def test_the_parity_check_has_sites_to_compare() -> None:
    """Guard the guard: empty inputs would make every assertion vacuous."""
    assert len(ci_run_commands()) > 10
    assert len(harness_stages()) > 10
    assert len(claude_md_commands()) > 5


def test_a_flag_difference_in_a_harness_stage_is_detected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PROBE 3. Inject the exact original defect and observe it caught.

    A stage running `pytest --cov=qrp` where CI runs
    `pytest --cov=qrp --cov=scripts --cov-branch` is the M-GATE.1 defect. Queue
    2's presence-based drift check reports green on it; this one does not.

    Args:
        monkeypatch: Restores the stage table after the injection.
    """
    import verify_cold_clone

    broken = tuple(
        verify_cold_clone.Stage(
            stage.stage_id,
            stage.name,
            ("uv", "run", "pytest", "--cov=qrp"),
            stage.ci_job,
        )
        if stage.stage_id == "5"
        else stage
        for stage in verify_cold_clone.STAGES
    )
    monkeypatch.setattr(verify_cold_clone, "STAGES", broken)

    found = harness_differences()
    offending = [d for d in found if d.gate == "5"]

    assert offending, "a stage running a weaker coverage command was not detected"
    assert "--cov=scripts" in " ".join(offending[0].left)
    assert "--cov=scripts" not in " ".join(offending[0].right)
    assert undeclared(found), "the injected difference must be undeclared"


def test_removing_the_injection_returns_the_check_to_green() -> None:
    """The negative control. A check that fails on everything proves nothing."""
    assert undeclared(harness_differences() + documentation_differences()) == []


# --- the declarations stay honest -------------------------------------------


def test_every_declared_difference_carries_a_substantive_reason() -> None:
    """'Deliberate' is not a reason; the declaration must say why."""
    thin = sorted(key for key, why in DECLARED_DIFFERENCES.items() if len(why) < 60)

    assert not thin, f"declared differences with no substantive reason: {thin}"


def test_every_declared_difference_still_exists() -> None:
    """A declaration for a difference that is gone is stale permission.

    It would silently authorise a *future* divergence at the same key.
    """
    live = {d.key for d in harness_differences() + documentation_differences()}
    # The maturin stage has no CI `run:` counterpart to compare against, so it is
    # declared but never derived. Recorded here rather than left as a mystery.
    exempt = {("7", "harness")}
    stale = sorted(set(DECLARED_DIFFERENCES) - live - exempt)

    assert not stale, f"declared differences that no longer occur: {stale}"


def test_gate_names_are_derived_from_shape_not_truncation() -> None:
    """The naming bug that made a declared difference report as undeclared.

    Truncating a joined string turned `cargo clippy --all-targets -- -D warnings`
    into `cargo clippy warning`, which then failed to match its own declaration.
    """
    assert gate_name(("cargo", "clippy", "--all-targets", "--", "-D", "warnings")) == (
        "cargo clippy"
    )
    assert gate_name(("uv", "run", "pytest", "--cov=qrp")) == "pytest"
    assert gate_name(("uv", "run", "ruff", "check", ".")) == "ruff check"
    assert gate_name(("uv", "sync", "--locked")) == "uv sync"


# --- the emptiness guard, and main() ----------------------------------------
#
# M-DOC.1 added a prose paragraph between CLAUDE.md's `## Commands` heading and
# its code fence. The extractor's pattern required the fence to follow the
# heading immediately, so it silently returned NOTHING -- and check_gate_parity
# reported "0 undeclared" having compared an empty list. The defect this script
# exists to catch, inside the script itself.


def test_main_runs_to_completion_against_the_real_sites() -> None:
    """The whole flow: extract, compare, classify, report."""
    from check_gate_parity import main

    assert main() == 0


def test_main_refuses_when_an_extractor_returns_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guard the guard, observed firing.

    A parity check comparing an empty list reports OK having checked nothing.
    That must be a refusal, not a pass.

    Args:
        monkeypatch: Restores the extractor.
    """
    import check_gate_parity

    monkeypatch.setattr(check_gate_parity, "claude_md_commands", list)

    assert check_gate_parity.main() == 2


def test_the_extractor_tolerates_prose_before_the_code_fence() -> None:
    """The exact regression. CLAUDE.md now carries a paragraph there."""
    from check_gate_parity import claude_md_commands

    commands = claude_md_commands()

    assert len(commands) > 15, (
        "the CLAUDE.md extractor returned almost nothing. A prose paragraph "
        "between the heading and the fence silently emptied it once already."
    )
    assert any("--cov=scripts" in " ".join(c) for c in commands), (
        "the documented pytest command lost its coverage flags"
    )


def test_a_missing_site_is_reported_rather_than_skipped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A parity check that silently skips a site reports parity it never established.

    Args:
        monkeypatch: Redirects one site to a path that does not exist.
    """
    from pathlib import Path

    import check_gate_parity

    monkeypatch.setattr(
        check_gate_parity, "CLAUDE_MD", Path("does_not_exist_9f3a2b.md")
    )

    assert check_gate_parity.main() == 2
