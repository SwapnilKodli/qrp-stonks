"""The cold-clone harness's own logic, and proof it reports a failure.

The harness exists to satisfy `governance.md` §8.5. It therefore has the same
obligation as every other gate under §8.1: **it must be observed to report a
failure**, because a harness that could only ever say PASS would satisfy the
discipline in form and defeat it in substance.

Nothing here clones or builds anything. The expensive part is exercised by
running the script; what is tested here is the part that decides *what runs*,
*what counts as a pass*, and *whether the stage list still matches CI* — which
is where a silent omission would hide.
"""

from __future__ import annotations

import pytest
from verify_cold_clone import (
    SKIPPED,
    STAGES,
    Result,
    Run,
    Stage,
    ci_job_names,
    drift,
)


def _stage(stage_id: str = "x", name: str = "gate") -> Stage:
    """Build a throwaway stage.

    Args:
        stage_id: Identifier.
        name: Display name.

    Returns:
        A stage that is never executed.
    """
    return Stage(stage_id, name, ("true",), None)


# --- the stage list is complete and honest ----------------------------------


def test_every_stage_has_a_command_and_a_name() -> None:
    """An empty stage would count toward the total while checking nothing."""
    for stage in STAGES:
        assert stage.command, f"{stage.stage_id} has no command"
        assert stage.name.strip(), f"{stage.stage_id} has no name"


def test_stage_ids_are_unique() -> None:
    """Two stages sharing an id would make the report ambiguous."""
    ids = [stage.stage_id for stage in STAGES]

    assert len(ids) == len(set(ids))


def test_the_gates_run_in_the_roadmap_order() -> None:
    """roadmap.md M0.1 fixes the order: sync -> ruff -> mypy -> imports -> pytest.

    Asserted because a harness that ran mypy before ruff would still be green
    while measuring a different thing from the pipeline it stands in for.
    """
    order = [stage.stage_id for stage in STAGES]

    assert order.index("1a") < order.index("1b") < order.index("2")
    assert order.index("2") < order.index("3") < order.index("4")
    assert order.index("4") < order.index("5")
    assert order.index("5") < order.index("6a")


def test_coverage_floors_run_after_the_coverage_producing_stage() -> None:
    """The floors read coverage.json, so they cannot precede the run that writes it."""
    order = [stage.stage_id for stage in STAGES]

    assert order.index("5") < order.index("4e")


# --- drift against CI --------------------------------------------------------


def test_ci_job_names_are_readable() -> None:
    """Guard the guard: an empty job list would make the drift check vacuous."""
    names = ci_job_names()

    assert len(names) >= 7
    assert "3. mypy --strict" in names


def test_every_ci_job_is_covered_by_a_harness_stage() -> None:
    """A harness that omits a gate proves less than it claims.

    This is `governance.md` §8.1 applied to the harness itself: a cold-run
    harness silently missing a gate is the same defect class as a gate that
    reports green while measuring nothing.
    """
    uncovered, _ = drift()

    assert uncovered == [], (
        f"CI jobs with no harness stage: {uncovered}. Either add a stage or "
        f"record the job in _CI_JOBS_WITHOUT_A_LOCAL_STAGE with a reason."
    )


def test_stages_absent_from_ci_are_reported_not_hidden() -> None:
    """`mkdocs --strict` and the container tests run locally and NOT in CI.

    That asymmetry is real and is reported by the harness on every run. It is
    asserted here so the list cannot grow silently — each addition is a gate the
    developer runs and the pipeline does not.
    """
    _, local_only = drift()

    assert set(local_only) == {
        "container-dependent integration tests",
        "mkdocs --strict",
    }, (
        f"the set of local-only stages changed: {local_only}. A gate that runs "
        f"locally but not in CI is a gate trunk is not actually protected by."
    )


# --- a skip is never a pass --------------------------------------------------


def test_a_skipped_stage_is_not_counted_as_passing() -> None:
    """The distinction the whole harness rests on.

    Reporting a skipped container stage as a pass would claim the integration
    path was verified on a machine where Docker was down.
    """
    run = Run()
    run.results = [
        Result(_stage("a"), "PASS", 1.0),
        Result(_stage("b"), SKIPPED, 0.0, "Docker daemon is not answering"),
    ]

    assert run.failed == []
    ran = [r for r in run.results if r.status != SKIPPED]
    assert len(ran) == 1, "a skipped stage must not be counted among those that ran"


def test_a_failing_stage_is_collected_rather_than_aborting() -> None:
    """The run continues past a failure so the picture is complete.

    Aborting on the first failure gives the developer one problem at a time from
    a run that costs minutes — and hides whether the rest of the chain is sound.
    """
    run = Run()
    run.results = [
        Result(_stage("a"), "PASS", 1.0),
        Result(_stage("b"), "FAIL", 2.0, "exit 1"),
        Result(_stage("c"), "PASS", 3.0),
    ]

    assert len(run.failed) == 1
    assert run.total_seconds == pytest.approx(6.0)


def test_the_total_includes_every_stage_that_ran() -> None:
    """A total that quietly excluded a slow stage would flatter the M0.1 figure."""
    run = Run()
    run.results = [Result(_stage(str(n)), "PASS", float(n)) for n in range(1, 5)]

    assert run.total_seconds == pytest.approx(10.0)


# --- container stages are declared, not discovered ---------------------------


def test_exactly_the_container_stages_declare_a_docker_dependency() -> None:
    """A stage needing Docker must say so, or it fails confusingly when it is down.

    Pinned as a set rather than a count: a stage that quietly acquires a Docker
    dependency without declaring one skips for the wrong reason, and a skip that
    reads as a pass is the failure this harness exists to prevent.
    """
    needing = {stage.stage_id for stage in STAGES if stage.needs_docker}

    assert needing == {"containers", "10a", "10b"}, (
        f"the Docker-dependent stage set changed to {sorted(needing)}. Each entry "
        f"skips loudly when the daemon is down; an undeclared one fails instead."
    )


def test_the_maturin_stage_records_that_it_is_weaker_than_ci() -> None:
    """CI builds `--release` on manylinux; the local stand-in is a debug build.

    Recorded on the stage rather than in a comment, so the harness prints it in
    every report and cannot quietly overclaim what it proved.
    """
    maturin = next(stage for stage in STAGES if stage.stage_id == "7")

    assert maturin.weaker_than_ci
    assert "release" in maturin.weaker_than_ci


def test_rust_stages_are_grouped_so_they_can_be_reported_unverified() -> None:
    """Without a toolchain the Rust chain must skip, never silently pass."""
    from verify_cold_clone import _RUST_STAGES

    assert {"6a", "6b", "6c", "7"} == _RUST_STAGES
    assert all(
        stage.stage_id in _RUST_STAGES
        for stage in STAGES
        if stage.command[0] == "cargo"
    )


# --- the isolation is applied, not merely computed ---------------------------
#
# These exist because the first version of this harness BUILT an isolated
# environment and then never passed it to subprocess.run. Every stage inherited
# the developer's VIRTUAL_ENV and uv cache, so "cold" and "warm" measured the
# same thing and the "no inherited state" claim was false. The run output said so
# all along -- uv warned that VIRTUAL_ENV did not match the project environment --
# and the warning was read as noise until the cold cache directory turned out to
# contain zero files.
#
# Computing an environment is not applying one. That is what these assert.


def test_the_stage_environment_scrubs_inherited_python_state(
    tmp_path: object,
) -> None:
    """Variables that would leak the developer's interpreter are removed.

    Args:
        tmp_path: pytest temporary directory.
    """
    import os
    from pathlib import Path

    from verify_cold_clone import _stage_environment

    clone = Path(str(tmp_path)) / "clone"
    os.environ["VIRTUAL_ENV"] = "/somewhere/else/.venv"
    try:
        environment = _stage_environment(clone, None)
    finally:
        os.environ.pop("VIRTUAL_ENV", None)

    assert environment["UV_PROJECT_ENVIRONMENT"] == str(clone / ".venv")
    assert environment.get("VIRTUAL_ENV") != "/somewhere/else/.venv"


def test_a_cold_cache_directory_reaches_the_subprocess(tmp_path: object) -> None:
    """The regression test for the defect above.

    Runs a real subprocess through ``run_stage`` and asserts it actually saw the
    cache directory the harness configured. If ``env=`` is dropped again, the
    cold mode silently reverts to warm and this fails.

    Args:
        tmp_path: pytest temporary directory.
    """
    import sys
    from pathlib import Path

    from verify_cold_clone import Stage, _stage_environment, run_stage

    workspace = Path(str(tmp_path))
    cache = workspace / "cold-cache"
    cache.mkdir()
    environment = _stage_environment(workspace, cache)

    probe = Stage(
        "probe",
        "echo the cache dir",
        (
            sys.executable,
            "-c",
            "import os,sys; sys.exit(0 if os.environ.get('UV_CACHE_DIR') else 7)",
        ),
        None,
    )

    result = run_stage(probe, workspace, environment)

    assert result.status == "PASS", (
        "the configured UV_CACHE_DIR did not reach the subprocess, so a cold run "
        "would silently reuse the developer's warm cache and report a "
        "meaningless figure"
    )


def test_non_ascii_tool_output_does_not_crash_the_stage(tmp_path: object) -> None:
    """Defect 43: the harness crashed on cp1252 while REPORTING a failure.

    Windows defaults stdio to cp1252, so a tool emitting a byte outside it made
    the subprocess output undecodable — and a box-drawing character in the report
    then crashed the renderer *during* the failure it was reporting, replacing
    the finding with a ``UnicodeEncodeError``.

    Fixed by explicit utf-8 decoding with ``errors="replace"``. Nothing asserted
    it until M-AUDIT.1, so the fix rested on the harness happening not to be run
    against such output again.

    Args:
        tmp_path: pytest temporary directory.
    """
    import sys
    from pathlib import Path

    from verify_cold_clone import Stage, _stage_environment, run_stage

    workspace = Path(str(tmp_path))
    environment = _stage_environment(workspace, None)

    # Byte 0x81 is UNDEFINED in cp1252, so decoding it under the platform default
    # raises UnicodeDecodeError. That is the sharp case: a first version of this
    # test emitted a box-drawing character, which cp1252 decodes to mojibake
    # WITHOUT raising -- so it passed against the reintroduced defect and proved
    # nothing. The 0x92 that follows is the smart quote real tools emit.
    noisy = Stage(
        "noisy",
        "emit bytes the platform default cannot decode",
        (
            sys.executable,
            "-c",
            r"import sys; sys.stdout.buffer.write(b'\x81\x92 tool output\n'); "
            r"sys.stderr.buffer.write(b'\x81 failure detail\n'); sys.exit(3)",
        ),
        None,
    )

    result = run_stage(noisy, workspace, environment)

    assert result.status == "FAIL", (
        "the stage did not report the failure it was given. If decoding raised, "
        "the harness lost the finding it was in the middle of reporting."
    )
    assert "tool output" in result.detail or "failure detail" in result.detail, (
        f"the undecodable bytes took the surrounding text with them: "
        f"{result.detail!r}. errors='replace' should substitute the bad bytes "
        f"and keep everything else."
    )


def test_a_failing_command_is_reported_rather_than_raised(tmp_path: object) -> None:
    """SV-4 in miniature: a non-zero exit becomes a FAIL result, not an exception.

    Args:
        tmp_path: pytest temporary directory.
    """
    import sys
    from pathlib import Path

    from verify_cold_clone import Stage, _stage_environment, run_stage

    workspace = Path(str(tmp_path))
    failing = Stage(
        "broken",
        "deliberately failing stage",
        (sys.executable, "-c", "import sys; print('boom'); sys.exit(3)"),
        None,
    )

    result = run_stage(failing, workspace, _stage_environment(workspace, None))

    assert result.status == "FAIL"
    assert "exit 3" in result.detail
    assert "boom" in result.detail
