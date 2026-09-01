"""Cold-clone verification: prove the repository builds and passes from nothing.

governance.md 8.5 asks that a Definition of Done be demonstrable end-to-end from
a clean checkout. It was written from a real defect: the Phase-0 DoD had never
been demonstrable, and passed only against accumulated local state. Two later
defects had the same shape -- a malformed MinIO URI that surfaced three
milestones after it was written, and LMDB exhausting the disk at suite scale.
Neither was visible to a developer whose working tree already carried the state
that hid them.

governance.md 8.0 recorded that discipline as *Partial*, on the grounds that
every CI job runs `actions/checkout` plus `uv sync --locked`. That reasoning
describes the WORKFLOW FILE. There is no git remote and no CI run has ever
executed, so nothing had ever observed this repository building from cold. This
script is that observation, run locally.

What it does
------------

Clones ``HEAD`` into a temporary directory -- no shared ``.venv``, no inherited
environment -- builds it, and runs every standing gate in the CI order, timing
each. A failing stage does NOT abort the run: the point is a complete picture of
what a cold environment does, not the first thing that breaks.

Two cache modes, because they answer different questions:

* ``--cache warm`` reuses the developer's uv cache. This is what a rebuild costs.
* ``--cache cold`` points ``UV_CACHE_DIR`` at an empty directory, so every wheel
  is fetched. **This is the number roadmap.md M0.1's "CI < 10 min cold"
  criterion is about**, and it is the only honest way to answer it.

What it does NOT prove, stated plainly
--------------------------------------

* **It is not a CI run.** There is no remote and no runner. A GitHub-hosted
  runner has different CPU, different disk, and a network this machine does not
  share. A local figure must not be extrapolated to CI, and this script refuses
  to do so.
* **It is one machine.** Cross-machine variance is unmeasured.
* **A skipped stage is never a pass.** Container-dependent stages skip loudly
  when the Docker daemon is down, and the verdict says which ran.

Usage:
    uv run python scripts/verify_cold_clone.py [--cache warm|cold] [--keep]

Exit status:
    0  every stage that ran passed.
    1  at least one stage failed.
    2  the clone or the environment build could not be prepared.
"""

from __future__ import annotations

import argparse
import io
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[1]
CI_WORKFLOW: Final = REPO_ROOT / ".github" / "workflows" / "ci.yml"

#: Marker used when a stage did not run. Never rendered as a pass.
SKIPPED: Final = "SKIP"


@dataclass(frozen=True, slots=True)
class Stage:
    """One gate the cold clone must run.

    Attributes:
        stage_id: Identifier, matching the CI job numbering where one exists.
        name: What the stage checks, in one line.
        command: Argument vector, run inside the clone.
        ci_job: The ``name:`` of the CI job this stage stands in for, or ``None``
            if the gate is not in CI at all — which is itself drift worth
            reporting rather than hiding.
        needs_docker: Whether the stage requires a running Docker daemon.
        weaker_than_ci: Stated where the local stand-in checks less than CI does.
            Recorded so the harness cannot quietly overclaim.
    """

    stage_id: str
    name: str
    command: tuple[str, ...]
    ci_job: str | None
    needs_docker: bool = False
    weaker_than_ci: str = ""


@dataclass(slots=True)
class Result:
    """The outcome of one stage.

    Attributes:
        stage: The stage that ran.
        status: ``"PASS"``, ``"FAIL"`` or :data:`SKIPPED`.
        seconds: Wall-clock elapsed.
        detail: Reason for a skip, or the tail of the failure output.
    """

    stage: Stage
    status: str
    seconds: float
    detail: str = ""


#: Every gate, in the order roadmap.md M0.1 requires:
#: sync -> ruff -> mypy -> lint-imports -> pytest -> cargo -> maturin.
#:
#: CI runs the independent Rust jobs alongside the Python chain to stay inside
#: the 10-minute budget. This harness runs everything SERIALLY and on purpose: a
#: serial total is the honest upper bound, and parallelising it would produce a
#: number that describes this machine's core count rather than the work.
STAGES: Final[tuple[Stage, ...]] = (
    Stage("1a", "uv sync --locked", ("uv", "sync", "--locked"), "1-2. sync + ruff"),
    Stage("1b", "ruff check", ("uv", "run", "ruff", "check", "."), "1-2. sync + ruff"),
    Stage(
        "2",
        "ruff format --check",
        ("uv", "run", "ruff", "format", "--check", "."),
        "1-2. sync + ruff",
    ),
    Stage("3", "mypy --strict", ("uv", "run", "mypy", "--strict"), "3. mypy --strict"),
    Stage("4", "lint-imports", ("uv", "run", "lint-imports"), "4. lint-imports"),
    Stage(
        "4b",
        "contract mutation gate",
        ("uv", "run", "pytest", "tests/architecture/test_contract_mutations.py", "-q"),
        "4b. contract mutation gate",
    ),
    Stage(
        "4c",
        "gate integrity",
        ("uv", "run", "pytest", "tests/architecture/test_gate_integrity.py", "-q"),
        "4c. gate integrity",
    ),
    Stage(
        "4d",
        "tier gating",
        ("uv", "run", "python", "scripts/check_tier_gating.py"),
        "4d. tier gating",
    ),
    Stage(
        "4g",
        "gate invocation parity",
        ("uv", "run", "python", "scripts/check_gate_parity.py"),
        "4d. tier gating",
    ),
    Stage(
        "4h",
        "documentation integrity",
        ("uv", "run", "python", "scripts/check_doc_integrity.py"),
        "4d. tier gating",
    ),
    Stage(
        "4i",
        "gate coverage completeness",
        ("uv", "run", "python", "scripts/check_gate_coverage.py"),
        "4d. tier gating",
    ),
    Stage(
        "4j",
        "contract semantics pin",
        ("uv", "run", "python", "scripts/check_contract_pin.py"),
        "4d. tier gating",
    ),
    Stage(
        "4k",
        "failure-path hardening",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_failure_paths.py",
            "tests/architecture/test_relative_path_fallbacks.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4l",
        "unfailable probes",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_unfailable_probes.py",
            "tests/architecture/test_self_defeating_assertions.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4m",
        "no VaR-bound limit is representable",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_var_cannot_bind_a_limit.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4n",
        "the event engine cannot look ahead",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_event_engine_surface.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4p",
        "purged folds cannot leak",
        ("uv", "run", "pytest", "tests/architecture/test_leakage_gate.py", "-q"),
        "4d. tier gating",
    ),
    Stage(
        "4q",
        "plain k-fold is unreachable",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_kfold_is_unavailable.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4ah",
        "no tracking endpoint points outside loopback",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_tracking_endpoints_are_loopback.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4ai",
        "no code writes or removes the champion alias",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_champion_is_unwritable.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4ao",
        "every citation resolves case-sensitively",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_citations_resolve_case_sensitively.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4ap",
        "a carrying ADR declares the boundary it carries",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_tier_gate_scope.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4aq",
        "a baseline search is marked uncounted",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_baseline_search_is_marked_uncounted.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4ar",
        "a model result carries its baseline comparison",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_baseline_comparison_is_required.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4as",
        "no untyped numeric reaches a public surface",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_untyped_numerics_stay_off_surfaces.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4at",
        "a prediction is knowable as a chain",
        (
            "uv",
            "run",
            "pytest",
            "tests/backtesting/test_conversion.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4au",
        "every baseline fit reaches the trial ledger",
        (
            "uv",
            "run",
            "pytest",
            "tests/optimization/test_counting.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4av",
        "a market-data response is shape-checked, not trusted",
        (
            "uv",
            "run",
            "pytest",
            "tests/data/market/test_ecb.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4aw",
        "a survivorship mark travels with the result",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_survivorship_mark_travels.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4ax",
        "qrp.paper cannot name a live venue",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_paper_cannot_name_a_live_host.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    # Renumbered 4ai -> 4am at P12.C U4.5: P12.4 merged first and holds 4ai.
    Stage(
        "4am",
        "no historical read resolves without an asof",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_no_latest_read.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4aj",
        "a G1 claim is bounded to a correction of fact",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_g1_claims.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4ak",
        "governance 9.3 states the measured activation points",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_activation_points_are_factual.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4al",
        "a non-advancing verdict cannot be registered",
        (
            "uv",
            "run",
            "pytest",
            "tests/ml/test_registry_client.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4r",
        "raw Sharpe cannot reach a verdict",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_raw_sharpe_cannot_decide.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4s",
        "the order FSM matches the ratified diagram",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_order_fsm_matches_the_diagram.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4t",
        "reconciliation reports and never resolves",
        ("uv", "run", "pytest", "tests/execution/test_reconciliation.py", "-q"),
        "4d. tier gating",
    ),
    Stage(
        "4u",
        "arrival price is the only execution benchmark",
        ("uv", "run", "pytest", "tests/execution/test_algorithms.py", "-q"),
        "4d. tier gating",
    ),
    Stage(
        "4v",
        "the composition is parameterised by its port",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_composition_is_port_parameterised.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4w",
        "the reporting package computes nothing",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_reporting_computes_nothing.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4x",
        "the SLO table matches architecture.md 11.1",
        ("uv", "run", "pytest", "tests/monitoring/test_slo.py", "-q"),
        "4d. tier gating",
    ),
    Stage(
        "4y",
        "the anti-deployment guard",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_anti_deployment.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4z",
        "the learning plane disposes of nothing",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_evaluation_proposes_never_disposes.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4aa",
        "no LLM in the learning plane",
        (
            "uv",
            "run",
            "pytest",
            "tests/architecture/test_no_llm_in_the_learning_plane.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4ab",
        "the learning plane reads only what was knowable",
        (
            "uv",
            "run",
            "pytest",
            "tests/evaluation/test_retirement.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4ac",
        "a label is knowable only at its touch",
        (
            "uv",
            "run",
            "pytest",
            "tests/ml/test_labelling.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4ad",
        "the learning plane reads only outcomes that had surfaced",
        (
            "uv",
            "run",
            "pytest",
            "tests/evaluation/test_prediction_records.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4ae",
        "a decay threshold cannot be loosened, and undecided is not healthy",
        (
            "uv",
            "run",
            "pytest",
            "tests/learning/test_decay.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4af",
        "calibration is binned by decision, and the decomposition separates",
        (
            "uv",
            "run",
            "pytest",
            "tests/evaluation/test_calibration.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "4ag",
        "a vertical close is not a wrong prediction",
        (
            "uv",
            "run",
            "pytest",
            "tests/evaluation/test_attribution.py",
            "-q",
        ),
        "4d. tier gating",
    ),
    Stage(
        "10",
        "the ratified schemas hold, and a trial count survives a process",
        (
            "uv",
            "run",
            "pytest",
            "tests/database/test_migrations.py",
            "tests/database/test_schema_p12c.py",
            "tests/optimization/test_store.py",
            "tests/optimization/test_process_boundary.py",
            "-q",
        ),
        "10. postgres migrations",
    ),
    Stage(
        "11",
        "the ClickHouse migration substrate",
        (
            "uv",
            "run",
            "pytest",
            "tests/database/test_clickhouse_migrations.py",
            "-q",
        ),
        "11. clickhouse migrations",
    ),
    Stage(
        "12",
        "the MLflow tracking client and its lineage rules",
        (
            "uv",
            "run",
            "pytest",
            "tests/experiment_tracking",
            "-q",
        ),
        "12. mlflow tracking client",
    ),
    Stage(
        "4o",
        "the golden master reproduces bit-for-bit",
        ("uv", "run", "python", "scripts/check_golden_master.py"),
        "4d. tier gating",
    ),
    Stage(
        "5",
        "pytest with coverage",
        (
            "uv",
            "run",
            "pytest",
            "--cov=qrp",
            "--cov=scripts",
            "--cov-branch",
            "--cov-report=json:coverage.json",
        ),
        "5. pytest",
    ),
    Stage(
        "4e",
        "critical-path coverage floors",
        ("uv", "run", "python", "scripts/check_critical_coverage.py"),
        "5. pytest",
    ),
    Stage(
        "5b",
        "deferred guards stay collected",
        ("uv", "run", "pytest", "tests/architecture", "--collect-only", "-q"),
        "5. pytest",
    ),
    Stage(
        "6a",
        "cargo fmt --check",
        ("cargo", "fmt", "--all", "--check"),
        "6. cargo fmt + clippy + test",
    ),
    Stage(
        "6b",
        "cargo clippy -D warnings",
        (
            "cargo",
            "clippy",
            "--all-targets",
            "--all-features",
            "--",
            "-D",
            "warnings",
        ),
        "6. cargo fmt + clippy + test",
    ),
    Stage(
        "6c",
        "cargo test",
        ("cargo", "test", "--all-features"),
        "6. cargo fmt + clippy + test",
    ),
    Stage(
        "7",
        "maturin build",
        ("uv", "run", "maturin", "build"),
        "7. maturin build",
        weaker_than_ci=(
            "CI builds --release via PyO3/maturin-action with manylinux 2014; "
            "this is a local debug build, so it proves the crate compiles and "
            "links but not that the release wheel is producible"
        ),
    ),
    Stage(
        "9a",
        "measure the benchmarks",
        ("uv", "run", "pytest", "--benchmark-only", "--benchmark-json=benchmarks.json"),
        "9. performance budgets",
    ),
    Stage(
        "9b",
        "performance budgets",
        ("uv", "run", "python", "scripts/check_performance_budgets.py"),
        "9. performance budgets",
        weaker_than_ci=(
            "this stage is SINGLE-MACHINE. The budgets record the environment "
            "they were measured on and the check refuses to compare across a "
            "different one, so on any other machine it reports a mismatch and "
            "exits 2 rather than passing or failing on numbers that were never "
            "comparable"
        ),
    ),
    Stage(
        "8a",
        "SBOM is current",
        ("uv", "run", "python", "scripts/generate_sbom.py", "--check"),
        "8. supply chain",
    ),
    Stage(
        "8b",
        "dependency vulnerability scan",
        ("uv", "run", "python", "scripts/scan_dependencies.py"),
        "8. supply chain",
        weaker_than_ci=(
            "this stage REPORTS findings and does not block on them; it blocks "
            "only when the scan could not run. Promoting findings to blocking "
            "needs a triage owner and a severity threshold, both the Founder's"
        ),
    ),
    Stage(
        "10a",
        "build the PG17 image with AGE and pgvector",
        ("docker", "build", "-t", "qrp-postgres:17.2-age-pgvector", "docker/postgres"),
        "10. postgres migrations",
        needs_docker=True,
    ),
    Stage(
        "10b",
        "apply the migrations",
        ("uv", "run", "python", "scripts/migrate.py"),
        "10. postgres migrations",
        needs_docker=True,
        weaker_than_ci=(
            "this stage needs QRP_POSTGRES_DSN pointing at a running instance; "
            "without it the runner exits 2 rather than applying anything, which "
            "is the refusal working -- a migration run against the wrong database "
            "is not recoverable by re-running it"
        ),
    ),
    Stage(
        "docs",
        "mkdocs --strict",
        ("uv", "run", "mkdocs", "build", "--strict"),
        None,
    ),
    Stage(
        "containers",
        "container-dependent integration tests",
        (
            "uv",
            "run",
            "pytest",
            "tests/data/historical/test_minio_integration.py",
            "tests/data/realtime/test_redpanda_integration.py",
            "-q",
        ),
        None,
        needs_docker=True,
    ),
)

#: Rust stages, named so the harness can report the toolchain as unverified
#: rather than silently passing when it is absent.
_RUST_STAGES: Final = frozenset({"6a", "6b", "6c", "7"})

#: CI jobs with no local equivalent, with the reason. `wheels` is the only one:
#: it runs inside PyO3/maturin-action on manylinux, which is a container image
#: this harness deliberately does not pull.
_CI_JOBS_WITHOUT_A_LOCAL_STAGE: Final[dict[str, str]] = {
    # M-GATE.12 U3. A seven-repeat variance study, dispatch-only, whose whole
    # purpose is to measure THE RUNNER. Reproducing it in the cold-clone harness
    # would measure the developer's machine instead -- which the harness already
    # does whenever someone runs `--study 7` locally, and which is why
    # CLAUDE.md lists it under "on demand, not in the default chain".
    #
    # Mirroring it here would also add several minutes to every cold run for a
    # number that changes only when the environment does.
    "13. performance study (dispatch only)": (
        "measures the CI runner by design; a local stage would measure the "
        "developer's machine and answer a different question"
    ),
}


@dataclass(slots=True)
class Run:
    """A whole harness run.

    Attributes:
        results: One per stage, in execution order.
        clone: Where the clone was made.
        cache_mode: ``"warm"`` or ``"cold"``.
        rust_available: Whether a Rust toolchain was found.
        docker_available: Whether the Docker daemon answered.
    """

    results: list[Result] = field(default_factory=list)
    clone: Path | None = None
    cache_mode: str = "warm"
    rust_available: bool = False
    docker_available: bool = False

    @property
    def failed(self) -> list[Result]:
        """Return the stages that failed."""
        return [r for r in self.results if r.status == "FAIL"]

    @property
    def total_seconds(self) -> float:
        """Return the summed wall clock of every stage that ran."""
        return sum(r.seconds for r in self.results)


def rust_available() -> bool:
    """Report whether a Rust toolchain is on PATH.

    Returns:
        True if ``cargo`` can be executed.
    """
    return shutil.which("cargo") is not None


def docker_available() -> bool:
    """Report whether the Docker daemon answers.

    ``docker info`` rather than ``docker --version``: the client being installed
    says nothing about the daemon running, and on this project's Windows host the
    daemon stops often enough that the distinction is the whole point.

    Returns:
        True if the daemon responded.
    """
    if shutil.which("docker") is None:
        return False
    try:
        finished = subprocess.run(
            ["docker", "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return finished.returncode == 0


def clone_head(destination: Path) -> None:
    """Clone the repository's committed ``HEAD`` into ``destination``.

    Uncommitted work is deliberately excluded. A harness that copied the working
    tree would prove the developer's directory works, which is the thing already
    in doubt.

    Args:
        destination: Directory to create the clone in.

    Raises:
        RuntimeError: If the clone fails.
    """
    finished = subprocess.run(
        [
            "git",
            "clone",
            "--no-hardlinks",
            "--quiet",
            str(REPO_ROOT),
            str(destination),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if finished.returncode != 0:
        raise RuntimeError(f"git clone failed: {finished.stderr.strip()}")


def _stage_environment(clone: Path, cache_dir: Path | None) -> dict[str, str]:
    """Build the environment a stage runs under.

    Every variable that could leak the developer's state is removed rather than
    overridden, so a stage that depends on one fails here instead of passing on
    a machine that happens to have it set.

    Args:
        clone: The clone directory.
        cache_dir: An empty uv cache for a cold run, or ``None`` to inherit.

    Returns:
        The environment mapping.
    """
    environment = dict(os.environ)
    for leaky in ("VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME", "UV_PROJECT_ENVIRONMENT"):
        environment.pop(leaky, None)
    if cache_dir is not None:
        environment["UV_CACHE_DIR"] = str(cache_dir)
    environment["UV_PROJECT_ENVIRONMENT"] = str(clone / ".venv")
    return environment


def run_stage(stage: Stage, clone: Path, environment: dict[str, str]) -> Result:
    """Execute one stage inside the clone and time it.

    Args:
        stage: The stage to run.
        clone: The clone directory.
        environment: Environment for the subprocess.

    Returns:
        The result, never raising for a non-zero exit — a failing gate is data.
    """
    working_directory = clone / "rust" if stage.stage_id.startswith("6") else clone
    started = time.perf_counter()
    try:
        finished = subprocess.run(
            list(stage.command),
            cwd=working_directory,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        return Result(
            stage, "FAIL", time.perf_counter() - started, f"not runnable: {exc}"
        )

    elapsed = time.perf_counter() - started
    if finished.returncode == 0:
        return Result(stage, "PASS", elapsed)

    output = (finished.stdout + finished.stderr).strip().splitlines()
    tail = " | ".join(line.strip() for line in output[-4:] if line.strip())
    return Result(stage, "FAIL", elapsed, f"exit {finished.returncode}: {tail[:400]}")


def ci_job_names() -> list[str]:
    """Return every job ``name:`` declared in the CI workflow.

    Parsed textually rather than with a YAML library: this script must run in the
    cold clone before anything beyond the lockfile is installed, and adding a
    parser dependency to answer one question would be a poor trade.

    Returns:
        Job names, in file order.
    """
    names: list[str] = []
    for line in CI_WORKFLOW.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("name:") and line.startswith("    name:"):
            names.append(stripped.removeprefix("name:").strip())
    return names


def drift() -> tuple[list[str], list[str]]:
    """Compare the harness's stage list against CI's job list.

    A cold-run harness that silently omits a gate is the same defect class as a
    gate that reports green while measuring nothing — governance.md 8.1 applied
    to the harness itself.

    Returns:
        CI jobs no stage covers, and harness stages naming no CI job.
    """
    covered = {stage.ci_job for stage in STAGES if stage.ci_job is not None}
    jobs = set(ci_job_names())

    uncovered = sorted(
        job for job in jobs - covered if job not in _CI_JOBS_WITHOUT_A_LOCAL_STAGE
    )
    local_only = sorted(stage.name for stage in STAGES if stage.ci_job is None)
    return uncovered, local_only


def execute(cache_mode: str, keep: bool) -> Run:
    """Clone, build and run every stage.

    Args:
        cache_mode: ``"warm"`` to inherit the uv cache, ``"cold"`` for an empty one.
        keep: Preserve the clone even when every stage passes.

    Returns:
        The completed run.

    Raises:
        RuntimeError: If the clone could not be created.
    """
    run = Run(cache_mode=cache_mode)
    run.rust_available = rust_available()
    run.docker_available = docker_available()

    workspace = Path(tempfile.mkdtemp(prefix="qrp-cold-"))
    clone = workspace / "clone"
    run.clone = clone
    clone_head(clone)

    cache_dir = workspace / "uv-cache" if cache_mode == "cold" else None
    if cache_dir is not None:
        cache_dir.mkdir()
    environment = _stage_environment(clone, cache_dir)

    for stage in STAGES:
        if stage.stage_id in _RUST_STAGES and not run.rust_available:
            run.results.append(Result(stage, SKIPPED, 0.0, "no Rust toolchain on PATH"))
            continue
        if stage.needs_docker and not run.docker_available:
            run.results.append(
                Result(stage, SKIPPED, 0.0, "Docker daemon is not answering")
            )
            continue
        run.results.append(run_stage(stage, clone, environment))

    if not run.failed and not keep:
        shutil.rmtree(workspace, ignore_errors=True)
        run.clone = None
    return run


def _render(run: Run) -> str:
    """Render a run as a report.

    Args:
        run: The completed run.

    Returns:
        The report text.
    """
    lines = [
        "",
        f"COLD-CLONE VERIFICATION - cache: {run.cache_mode}",
        f"  machine: {platform.platform()} | {os.cpu_count()} cores | "
        f"python {platform.python_version()}",
        f"  rust toolchain: {'present' if run.rust_available else 'ABSENT'}"
        f" | docker daemon: {'up' if run.docker_available else 'DOWN'}",
        "",
        f"  {'stage':<6} {'gate':<40} {'verdict':<8} {'seconds':>9}",
        f"  {'-' * 6} {'-' * 40} {'-' * 8} {'-' * 9}",
    ]
    for result in run.results:
        lines.append(
            f"  {result.stage.stage_id:<6} {result.stage.name[:40]:<40} "
            f"{result.status:<8} {result.seconds:>9.1f}"
        )
        if result.detail:
            lines.append(f"         -> {result.detail}")

    ran = [r for r in run.results if r.status != SKIPPED]
    skipped = [r for r in run.results if r.status == SKIPPED]
    lines += [
        "",
        f"  stages run: {len(ran)}   passed: {len(ran) - len(run.failed)}   "
        f"failed: {len(run.failed)}   skipped: {len(skipped)}",
        f"  TOTAL WALL CLOCK: {run.total_seconds:.1f}s "
        f"({run.total_seconds / 60:.2f} min), serial",
        "",
    ]
    if skipped:
        lines.append("  SKIPPED - these are NOT passes:")
        lines += [
            f"    {r.stage.stage_id}: {r.stage.name} - {r.detail}" for r in skipped
        ]
        lines.append("")

    weaker = [r.stage for r in ran if r.stage.weaker_than_ci]
    if weaker:
        lines.append("  WEAKER THAN CI:")
        lines += [f"    {s.stage_id}: {s.weaker_than_ci}" for s in weaker]
        lines.append("")

    lines += [
        "  This is a LOCAL run. There is no git remote and no CI run has ever",
        "  executed, so this figure must not be extrapolated to a CI runner:",
        "  different CPU, different disk, different network. Cross-machine",
        "  variance is UNMEASURED.",
        "",
    ]
    if run.clone is not None:
        lines.append(f"  clone preserved at: {run.clone}")
        lines.append("")
    return "\n".join(lines)


def force_utf8_stdout() -> bool:
    """Make stdout able to carry a stage's arbitrary output.

    A stage's failure detail is tool output and may carry any byte. The Windows
    console defaults to cp1252, which cannot encode the box-drawing characters
    this harness renders — and a harness that crashes while REPORTING a failure
    hides the failure it just found. Replace rather than raise.

    Extracted from ``main`` so it can be tested. That is the whole of defect
    43's rendering half: inline, it was unreachable under pytest, because pytest
    replaces ``sys.stdout`` with a capture object that is not a
    ``TextIOWrapper``, so the branch never ran and nothing asserted it.

    Returns:
        True if stdout was reconfigured; False if it is not a stream that can be.
    """
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        return True
    return False


def main() -> int:
    """Run the cold-clone verification.

    Returns:
        A process exit status.
    """
    force_utf8_stdout()

    parser = argparse.ArgumentParser(description="Cold-clone verification harness.")
    parser.add_argument("--cache", choices=("warm", "cold"), default="warm")
    parser.add_argument("--keep", action="store_true", help="preserve the clone")
    arguments = parser.parse_args()

    uncovered, local_only = drift()
    if uncovered:
        sys.stdout.write(
            f"\nDRIFT: CI jobs with no harness stage: {uncovered}\n"
            "A harness that omits a gate proves less than it claims.\n"
        )
    if local_only:
        sys.stdout.write(
            f"\nDRIFT: harness stages absent from CI: {local_only}\n"
            "These run locally and would NOT run on a CI runner.\n"
        )

    try:
        run = execute(arguments.cache, arguments.keep)
    except RuntimeError as exc:
        sys.stderr.write(f"verify_cold_clone: could not prepare the clone: {exc}\n")
        return 2

    sys.stdout.write(_render(run))
    return 1 if run.failed or uncovered else 0


if __name__ == "__main__":
    sys.exit(main())
