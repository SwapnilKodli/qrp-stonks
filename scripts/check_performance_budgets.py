"""Enforce performance budgets derived from measured run-to-run variance.

contributing.md 19 requires hot paths to carry explicit budgets; architecture.md
12.2 names ``pytest-benchmark`` regression budgets. The mechanism has existed
since P0 and every benchmark in this repository is **recorded**. None was
**budgeted**, and a recorded number detects nothing.

**THIS GATE IS OPT-IN AND SINGLE-MACHINE. IT IS NOT CONTINUOUSLY ENFORCED.**

Saying so plainly is not a caveat, it is the point. governance.md 8.0 exists
because a discipline *believed* mechanical but only conventional is the same
failure class as an import contract reporting ``KEPT`` while enforcing nothing.
There is no CI and no second machine here, so a budget presented as continuously
enforced would be that mistake in its purest form.

Why an environment fingerprint, and why a mismatch REFUSES
----------------------------------------------------------

M-GATE.3 made a coverage floor record the invocation it was measured under, and
noted an unclosed gap: *parity compares commands, not environments*. For coverage
that gap is theoretical — a percentage is a percentage. **For a benchmark it is
the whole problem.** A median measured on this CPU, this Python, this build of
scipy is not a measurement of anything on a different one.

So a fingerprint mismatch **exits non-zero and refuses to compare**. It does not
warn, and it does not skip in a way that reads as green. Refusing is the honest
failure; a silent cross-environment comparison is the dishonest pass.

What the fingerprint does NOT capture
-------------------------------------

Background load, thermal state, CPU frequency scaling, and whether a browser was
open. Those move a median more than a Python patch release does, and none of them
is observable from here. **This is why the derivation rule is built on measured
run-to-run spread rather than a chosen multiplier** — the noise the fingerprint
cannot see is exactly what the variance study measures.

Usage:
    uv run python scripts/check_performance_budgets.py --study 7   # measure
    uv run python scripts/check_performance_budgets.py             # enforce

Exit status:
    0  every budgeted path is within budget.
    1  a path exceeded its budget, or a budget is malformed.
    2  the environment does not match, or the report is missing — refused, never
       compared across environments.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

REPO_ROOT: Final = Path(__file__).resolve().parents[1]
DEFAULT_REPORT: Final = REPO_ROOT / "benchmarks.json"

#: The command the budgets were measured under, and the one the gate expects.
#: Compared against CI by :func:`ci_benchmark_invocation`, which reuses
#: M-GATE.3's extractor rather than adding a second one.
BENCHMARK_INVOCATION: Final = "uv run pytest --benchmark-only"

#: Repeats behind the variance study. Seven whole-suite runs, not seven rounds
#: within one run: pytest-benchmark's own stddev describes variation *inside* a
#: process, and a budget has to survive variation *between* them — a cold import,
#: a different allocator state, whatever else the machine was doing.
STUDY_REPEATS: Final = 7

#: Coefficient of variation above which no useful budget exists. A path this
#: noisy would need headroom so wide the budget could never fire, which
#: governance.md 8.1 calls a comment rather than a gate. Left unbudgeted with the
#: number recorded instead.
MAX_USABLE_CV: Final = 0.35


@dataclass(frozen=True)
class PerformanceBudget:
    """One benchmarked path held to a ceiling.

    Attributes:
        benchmark: The pytest-benchmark test name.
        ceiling_us: Maximum permitted median, microseconds.
        rationale: The commitment this enforces and where it came from.
        measured_under: The invocation that produced the number.
        environment: The environment fingerprint it was measured on.
    """

    benchmark: str
    ceiling_us: float
    rationale: str
    measured_under: str = field(kw_only=True)
    environment: str = field(kw_only=True)

    def __post_init__(self) -> None:
        """Refuse a budget that cannot say how or where it was measured.

        Raises:
            ValueError: If either context field is blank. **Neither is
                defaultable.** A duration without its machine is not a
                measurement of anything, and M-GATE.3 proved the weaker version
                of this concretely for coverage.
        """
        if not self.measured_under.strip():
            raise ValueError(
                f"{self.benchmark}: a budget must record the invocation it was "
                f"measured under (governance.md 8.8)."
            )
        if not self.environment.strip():
            raise ValueError(
                f"{self.benchmark}: a budget must record the environment "
                f"fingerprint it was measured on. A median from another machine "
                f"is not a measurement of this one."
            )
        if self.ceiling_us <= 0:
            raise ValueError(f"{self.benchmark}: ceiling must be positive")


def environment_fingerprint() -> str:
    """Return a stable identifier for the measuring environment.

    Covers OS, CPU model, core count, Python version and the resolved versions of
    the packages on the measured paths. Stable across runs on one machine and
    different across machines.

    **Not covered**, and it matters: background load, thermal state, and CPU
    frequency scaling. Those move a median more than a patch release does. The
    derivation rule absorbs them by being built on measured spread.

    Returns:
        A short hex digest, prefixed with a human-readable summary.
    """
    parts = describe_environment()
    digest = hashlib.sha256(
        "|".join(f"{k}={v}" for k, v in sorted(parts.items())).encode()
    ).hexdigest()[:16]
    return f"{parts['system']}-{parts['python']}-{digest}"


def describe_environment() -> dict[str, str]:
    """Return the fields the fingerprint is built from.

    Separate from the hash so a mismatch can name **which** field differs rather
    than only that two digests disagree.

    Returns:
        Field name to value.
    """
    described = {
        "system": f"{platform.system()}{platform.release()}",
        "machine": platform.machine(),
        "processor": platform.processor(),
        "python": platform.python_version(),
    }
    for package in ("numpy", "polars", "scipy", "scikit-learn"):
        described[package] = _package_version(package)
    return described


def _package_version(name: str) -> str:
    """Return an installed package's version.

    Args:
        name: Distribution name.

    Returns:
        The version, or ``"absent"``.
    """
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version(name)
    except PackageNotFoundError:
        return "absent"


def ci_benchmark_invocation() -> str:
    """Return the benchmark command CI runs, read from the workflow.

    Reuses M-GATE.3's extractor rather than parsing the workflow a second time —
    two readings of one file is exactly the drift this project keeps finding.

    Returns:
        The invocation, or the empty string when CI has no benchmark step.
    """
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    try:
        from check_gate_parity import ci_run_commands
    finally:
        sys.path.pop(0)

    for command in ci_run_commands():
        if "--benchmark-only" in command:
            trimmed = [
                token for token in command if not token.startswith("--benchmark-json")
            ]
            return " ".join(trimmed)
    return ""


# --- the derivation rule -----------------------------------------------------
#
# ONE RULE, STATED ONCE, APPLIED UNIFORMLY:
#
#     ceiling = p95_of_run_medians * (1 + 3 * coefficient_of_variation)
#
# Why this shape rather than a flat multiplier. governance.md 8.8 forbids an
# estimate wearing a gate's clothes, and "2x looks safe" is exactly that. The
# headroom here is a function of each path's OWN measured spread: a quiet path
# gets a tight ceiling and a noisy one gets a wide one, automatically.
#
# Why p95 of the run medians rather than the max. The max of seven runs is one
# observation of the tail and is itself high-variance; the p95 is stable enough
# to pin against while still sitting above ordinary noise.
#
# Why 3 CV of headroom. Under an approximately normal spread, 3 standard
# deviations above the mean is exceeded roughly 0.13% of the time, one-sided.
# Applied on top of the p95 rather than the mean, the implied false-positive rate
# is BELOW that -- the two margins compound. The honest statement is that this
# was chosen to make a spurious failure rare rather than derived from a required
# rate, and run medians are not guaranteed normal. What makes it defensible is
# that it scales with observed noise; what makes it a judgement is the 3.
#
# Against the two failure modes:
#   TOO TIGHT -> flakes, gets quarantined, and contributing.md 17 says a
#                permanently-ignored test is worse than none. The 3-CV term is
#                what buys the margin, and it is measured, not chosen per path.
#   TOO LOOSE -> never fires, and governance.md 8.1 says it is a comment. A flat
#                2x on Money construction (CV ~0.03) would be ~60x its noise and
#                would never fire; this rule gives it ~1.1x instead.
#
# A path whose CV exceeds MAX_USABLE_CV is left UNBUDGETED with the number
# recorded. An honest gap beats a fabricated gate.


def cold_and_warm(run_medians: list[float]) -> tuple[float, float, float]:
    """Split a study sample into its cold run and the warm runs after it.

    Args:
        run_medians: One median per whole-suite run, in RUN ORDER.

    Returns:
        The cold median, the mean of the warm medians, and the warm/cold ratio.
        With a single observation the warm figure and the ratio degenerate to
        the cold value and ``1.0`` -- there is nothing to compare it against.
    """
    cold = run_medians[0]
    warm = run_medians[1:]
    if not warm or cold <= 0:
        return cold, cold, 1.0
    warm_mean = statistics.fmean(warm)
    return cold, warm_mean, warm_mean / cold


def derive_ceiling(run_medians: list[float]) -> float | None:
    """Derive a ceiling from a path's run-to-run medians, anchored on the COLD run.

    **Element 0 must be the cold run** -- the study's first repeat, taken in the
    same state as the enforcing job's single run. :func:`run_study` appends in
    run order so that holds by construction; a caller that sorts first would
    silently anchor on the fastest run instead.

    M-PERF.1 anchored this on ``percentile(run_medians, 95)``. The enforcing job
    does not sample a distribution and take a percentile -- it draws exactly one
    observation, cold. A ceiling at the sample p95 is therefore breached by
    roughly one run in twenty by construction, and the paths where that bites
    hardest are the I/O-bound ones, which are the ones most worth budgeting.

    Args:
        run_medians: One median per whole-suite run, in RUN ORDER, microseconds.

    Returns:
        The derived ceiling, or ``None`` when the path is too noisy to budget.
    """
    if len(run_medians) < 3:
        return None
    spread = coefficient_of_variation(run_medians)
    if spread > MAX_USABLE_CV:
        return None
    return run_medians[0] * (1 + 3 * spread)


def coefficient_of_variation(values: list[float]) -> float:
    """Return the standard deviation as a fraction of the mean.

    Args:
        values: The observations.

    Returns:
        The coefficient of variation, or ``0.0`` for a degenerate sample.
    """
    mean = statistics.fmean(values)
    if mean <= 0 or len(values) < 2:
        return 0.0
    return statistics.stdev(values) / mean


def read_medians(report: Path) -> dict[str, float]:
    """Read each benchmark's median from a pytest-benchmark report.

    Args:
        report: Path to the JSON report.

    Returns:
        Benchmark name to median in microseconds.

    Raises:
        FileNotFoundError: If the report is absent, or present but unparseable.
            Both are the same failure to the caller -- there is no usable
            report -- and both must reach main()'s handler rather than escaping
            as a JSONDecodeError traceback. The two named exceptions are the
            only ones converted; broadening would hide a real defect behind a
            clean refusal (M-GATE.6 §0.3).
    """
    if not report.exists():
        raise FileNotFoundError(
            f"{report} does not exist. Produce it with:\n"
            f"    {BENCHMARK_INVOCATION} --benchmark-json={report.name}"
        )
    try:
        text = report.read_text(encoding="utf-8")
        document: dict[str, Any] = json.loads(text)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise FileNotFoundError(
            f"{report} exists but is not a readable benchmark report "
            f"({type(error).__name__}: {error}). It is empty, truncated, or "
            f"written by a run that did not finish. Regenerate it with:\n"
            f"    {BENCHMARK_INVOCATION} --benchmark-json={report.name}"
        ) from error
    return {
        entry["name"]: float(entry["stats"]["median"]) * 1e6
        for entry in document.get("benchmarks", [])
    }


def run_study(repeats: int) -> dict[str, list[float]]:
    """Run the benchmark suite repeatedly and collect per-run medians.

    Args:
        repeats: Whole-suite runs.

    Returns:
        Benchmark name to one median per run, microseconds.
    """
    collected: dict[str, list[float]] = {}
    for index in range(repeats):
        destination = REPO_ROOT / f".benchmark-study-{index}.json"
        sys.stdout.write(f"  run {index + 1}/{repeats} ...")
        sys.stdout.flush()
        subprocess.run(
            [
                "uv",
                "run",
                "pytest",
                "--benchmark-only",
                f"--benchmark-json={destination}",
                "-q",
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        for name, median in read_medians(destination).items():
            collected.setdefault(name, []).append(median)
        destination.unlink(missing_ok=True)
        sys.stdout.write(" done\n")
    return collected


def _render_study(collected: dict[str, list[float]]) -> str:
    """Render the variance table.

    Args:
        collected: Per-benchmark run medians.

    Returns:
        The table text.
    """
    lines = [
        "",
        f"VARIANCE STUDY - {len(next(iter(collected.values()), []))} whole-suite "
        f"repeats",
        f"  environment: {environment_fingerprint()}",
        f"  invocation:  {BENCHMARK_INVOCATION}",
        "  rule:        ceiling = cold x (1 + 3 x CV). COLD is repeat 1, the only",
        "               repeat taken in the state the enforcing job runs in. w/c",
        "               is warm-mean / cold: near 1.0 means the path does not warm",
        "               up, so the repeats are near-independent cold samples and",
        "               the CV is a fair estimate of what one cold run may draw.",
        "",
        f"  {'benchmark':<46} {'cold':>9} {'warm':>9} {'w/c':>6} "
        f"{'min':>9} {'max':>9} {'stdev':>8} {'CV':>6} {'ceiling':>10}",
        f"  {'-' * 46} {'-' * 9} {'-' * 9} {'-' * 6} {'-' * 9} {'-' * 9} "
        f"{'-' * 8} {'-' * 6} {'-' * 10}",
    ]
    for name in sorted(collected):
        values = collected[name]
        spread = coefficient_of_variation(values)
        ceiling = derive_ceiling(values)
        cold, warm, ratio = cold_and_warm(values)
        rendered = f"{ceiling:>10.1f}" if ceiling is not None else f"{'UNBUDGETED':>10}"
        lines.append(
            f"  {name[:46]:<46} {cold:>9.2f} {warm:>9.2f} {ratio:>6.3f} "
            f"{min(values):>9.2f} {max(values):>9.2f} "
            f"{statistics.stdev(values) if len(values) > 1 else 0.0:>8.2f} "
            f"{spread:>6.3f} {rendered}"
        )
    lines.append("")
    # Machine-readable, and deliberately so. The table truncates names at 46
    # characters and that already cost a milestone at M-PERF.1, where three
    # budgets were pinned under truncated names and the gate refused rather than
    # silently enforcing 22 of 25. These lines carry the FULL name so a pinning
    # step can prefix-match against the declared set instead of transcribing.
    lines.append("  MACHINE-READABLE (full name|ceiling|rationale fragment):")
    for name in sorted(collected):
        values = collected[name]
        cold, _warm, ratio = cold_and_warm(values)
        ceiling = derive_ceiling(values)
        rendered = "UNBUDGETED" if ceiling is None else f"{ceiling:.1f}"
        lines.append(
            f"    {name}|{rendered}|cold {cold:.1f}us, CV "
            f"{coefficient_of_variation(values):.3f}, {len(values)} repeats, "
            f"warm/cold {ratio:.2f}"
        )
    lines.append("")
    return "\n".join(lines)


def check(report: Path, budgets: tuple[PerformanceBudget, ...]) -> int:
    """Compare a benchmark report against the budgets.

    Args:
        report: The pytest-benchmark JSON report.
        budgets: The declared budgets.

    Returns:
        A process exit status.
    """
    # SELECTED by fingerprint, not refused when any differs.
    #
    # M-PERF.1 wrote this to refuse the moment ANY budget carried another
    # machine's fingerprint, which was right while one machine existed. The
    # first CI run made that a permanent red: budgets measured on Windows can
    # never match a Linux runner, and the gate had no way to hold both.
    #
    # The guarantee is unchanged and is the reason this is a selection rather
    # than a relaxation: a budget is still compared ONLY against a report from
    # the environment it was measured on. What changed is that the file may hold
    # several such environments, each answering for itself. An environment with
    # no budgets still refuses — silence is not a pass.
    current = environment_fingerprint()
    applicable = tuple(budget for budget in budgets if budget.environment == current)
    if not applicable:
        recorded = sorted({budget.environment for budget in budgets})
        differing = _differing_fields(recorded[0])
        sys.stderr.write(
            "check_performance_budgets: NO BUDGETS FOR THIS ENVIRONMENT - "
            "REFUSING TO COMPARE.\n\n"
            f"  budgets are recorded for: {recorded}\n"
            f"  this machine is:          {current}\n"
            f"  differing from the first: {differing}\n\n"
            "  A median measured on another machine is not a measurement of "
            "this one.\n  Comparing across them would produce a pass or a fail "
            "that means nothing,\n  so the check refuses rather than misleads "
            "(governance.md 8.3).\n\n"
            "  Derive budgets for this machine and add them ALONGSIDE the "
            "existing ones:\n"
            "    uv run python scripts/check_performance_budgets.py --study 7\n"
        )
        return 2
    budgets = applicable

    try:
        medians = read_medians(report)
    except FileNotFoundError as exc:
        sys.stderr.write(f"check_performance_budgets: {exc}\n")
        return 2

    breaches: list[str] = []
    missing: list[str] = []
    for budget in budgets:
        measured = medians.get(budget.benchmark)
        if measured is None:
            missing.append(budget.benchmark)
            continue
        if measured > budget.ceiling_us:
            over = (measured / budget.ceiling_us - 1) * 100
            breaches.append(
                f"  {budget.benchmark}: {measured:.1f}us > {budget.ceiling_us:.1f}us "
                f"ceiling (+{over:.1f}%)\n      {budget.rationale}"
            )

    if missing:
        sys.stderr.write(
            "check_performance_budgets: BUDGETED BENCHMARK NOT IN THE REPORT.\n\n"
            + "\n".join(f"  {name}" for name in sorted(missing))
            + "\n\n  A budget whose benchmark no longer runs enforces nothing. "
            "Either the\n  benchmark was renamed or the report is partial; "
            "neither is a pass.\n"
        )
        return 1

    if breaches:
        sys.stderr.write(
            "check_performance_budgets: PERFORMANCE BUDGET EXCEEDED.\n\n"
            + "\n".join(breaches)
            + "\n\n  Budgets are derived from measured run-to-run spread, not "
            "chosen. A breach\n  means this path is slower than its own noise "
            "explains. Profile before\n  loosening: raising a budget needs the "
            "same justification lowering a coverage\n  floor does "
            "(governance.md 8.10).\n"
        )
        return 1

    sys.stdout.write(
        f"check_performance_budgets: {len(budgets)} budget(s) met on {current}. OK\n"
    )
    return 0


def _differing_fields(recorded: str) -> str:
    """Name the environment fields that differ, where it can be determined.

    Args:
        recorded: The fingerprint the budgets carry.

    Returns:
        A human-readable list, or a note that only the digest is comparable.
    """
    current = describe_environment()
    recorded_prefix = recorded.rsplit("-", 1)[0]
    current_prefix = environment_fingerprint().rsplit("-", 1)[0]
    if recorded_prefix != current_prefix:
        return f"system/python ({recorded_prefix} vs {current_prefix})"
    return (
        "digest only - the summary matches, so a package version differs. "
        f"This machine: {current}"
    )


# --- the budgets -------------------------------------------------------------
#
# Derived by `--study 7` on the environment each entry records. Every value is
# DERIVED FROM MEASUREMENT by the rule above; none was chosen.
#: The environment the budgets below were measured on. A mismatch REFUSES to
#: compare rather than producing a pass or a fail that means nothing.
MEASURED_ON: Final = "Windows10-3.13.7-db313553fa2bc3fa"

#: The CI runner, measured by dispatched run 33074338341. Recorded so job 9
#: compares against numbers from the machine it runs on -- it had been
#: permanently red since the first CI run, correctly, for want of these.
MEASURED_ON_CI: Final = "Linux6.17.0-1022-azure-3.12.3-50282b7015a949bf"


BUDGETS: Final[tuple[PerformanceBudget, ...]] = (
    PerformanceBudget(
        "test_annotated_asof_read_baseline",
        10905.7,
        "data: annotated as-of read, the cleaning-aware variant (p95 10358.9us, CV "
        "0.018, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_bar_construction_baseline",
        7.9,
        "kernel: THE PRICE OF THE LEAKAGE GUARANTEE. Bar pays the timestamp guard, the "
        "currency check and the OHLC ordering check on the hottest replay path, so "
        "this budget is a budget on how much that guarantee may cost (p95 6.7us, CV "
        "0.060, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_black_litterman_blend",
        597.8,
        "portfolio: the Black-Litterman posterior blend (p95 410.2us, CV 0.152, 7 "
        "repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_cleaning_pass_baseline",
        4707.2,
        "data: the non-destructive cleaning pass (p95 4023.1us, CV 0.057, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_definition_fingerprinting",
        9.2,
        "strategies: content-hashing a strategy definition at registration (p95 7.7us, "
        "CV 0.063, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_dissemination_derivation_baseline",
        25869.0,
        "intelligence: EDGAR dissemination-time derivation, the knowability anchor for "
        "filings (p95 24700.3us, CV 0.016, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_dollar_bar_construction",
        9792.7,
        "features: information-driven dollar bars (p95 8440.3us, CV 0.053, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_end_to_end_ingestion_baseline",
        17230.1,
        "data: end-to-end ingestion, fetch through store (p95 16008.7us, CV 0.025, 7 "
        "repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_fractional_differentiation",
        279185.1,
        "features: fractional differentiation, the heaviest transform in the tree (p95 "
        "207616.8us, CV 0.115, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_frame_materialisation_baseline",
        341.0,
        "data: frame materialisation on the read path (p95 308.0us, CV 0.036, 7 "
        "repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_gap_detection_baseline",
        19520.7,
        "data: gap detection on the streaming path, which reports and never repairs "
        "(p95 12315.3us, CV 0.195, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_hrp_allocation",
        3224.2,
        "portfolio: full HRP allocation, three stages, no matrix inversion (p95 "
        "3013.2us, CV 0.023, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_ingestion_throughput_baseline",
        83266.3,
        "data: real-time ingestion burst throughput (p95 50336.0us, CV 0.218, 7 "
        "repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_ledoit_wolf_estimation",
        2969.7,
        "portfolio: Ledoit-Wolf shrinkage, the estimator that makes Covariance "
        "obtainable (p95 2634.1us, CV 0.042, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_money_addition_baseline",
        4.3,
        "kernel: exact-decimal arithmetic, the platform's most-executed operation (p95 "
        "2.7us, CV 0.198, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_money_construction_baseline",
        1.7,
        "kernel: Money is constructed on every price, size and cost in the system (p95 "
        "1.5us, CV 0.034, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_offline_batch_compute",
        7925.4,
        "features: offline batch compute, the parity counterpart of the online path "
        "(p95 5844.6us, CV 0.119, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_online_single_feature_lookup_on_a_cache_hit",
        47.7,
        "features: online lookup on a cache hit, the serving hot path (p95 27.0us, CV "
        "0.256, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_online_single_feature_lookup_on_a_cache_miss",
        2717.9,
        "features: online lookup on a cache miss (p95 2362.8us, CV 0.050, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_signal_knowability_over_a_representative_universe",
        89.8,
        "strategies: signal available_ts propagation over a universe (p95 82.5us, CV "
        "0.029, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_single_symbol_asof_read_baseline",
        4003.0,
        "data: the as-of read, which every historical access goes through (p95 "
        "3537.9us, CV 0.044, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_strategy_registration",
        399.8,
        "strategies: registration, where edge_rationale and retirement criteria are "
        "enforced (p95 368.0us, CV 0.029, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_stream_recording_baseline",
        26175.3,
        "data: stream recording for deterministic replay (p95 17065.7us, CV 0.178, 7 "
        "repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_submissions_parse_baseline",
        302.9,
        "intelligence: EDGAR submissions parse (p95 269.2us, CV 0.042, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_universe_reconstruction_baseline",
        11568.9,
        "data: survivorship-free universe reconstruction from membership history (p95 "
        "9753.3us, CV 0.062, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    # --- the CI runner (M-GATE.12 U3) ---------------------------------
    #
    # Derived on GitHub Actions ubuntu-latest by dispatched run 33074338341,
    # from the same seven-repeat variance study and the same invocation. These
    # sit ALONGSIDE the Windows entries: check() selects the set whose
    # fingerprint matches the machine it is running on, so neither is ever
    # compared against the other's report.
    #
    # The runner is Python 3.12.3 and the developer host is 3.13.7 -- a
    # divergence the fingerprint surfaced and docs/performance.md records.
    # It is one more reason these are two sets rather than one.
    PerformanceBudget(
        "test_annotated_asof_read_baseline",
        9351.9,
        "data: annotated as-of read, the cleaning-aware variant (p95 "
        "7281.0us, CV 0.095, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_bar_construction_baseline",
        4.3,
        "kernel: THE PRICE OF THE LEAKAGE GUARANTEE. Bar pays the timestamp "
        "guard, the currency check and the OHLC ordering check on the hottest "
        "replay path, so this budget is a budget on how much that guarantee "
        "may cost (p95 4.2us, CV 0.007, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_black_litterman_blend",
        194.4,
        "portfolio: the Black-Litterman posterior blend (p95 191.0us, CV "
        "0.006, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_cleaning_pass_baseline",
        2625.7,
        "data: the non-destructive cleaning pass (p95 2508.3us, CV 0.016, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_definition_fingerprinting",
        3.7,
        "strategies: content-hashing a strategy definition at registration "
        "(p95 3.6us, CV 0.007, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_dissemination_derivation_baseline",
        18130.4,
        "intelligence: EDGAR dissemination-time derivation, the knowability "
        "anchor for filings (p95 17290.0us, CV 0.016, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_dollar_bar_construction",
        5387.5,
        "features: information-driven dollar bars (p95 5226.9us, CV 0.010, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_end_to_end_ingestion_baseline",
        11031.4,
        "data: end-to-end ingestion, fetch through store (p95 8714.4us, CV "
        "0.089, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_fractional_differentiation",
        150165.9,
        "features: fractional differentiation, the heaviest transform in the "
        "tree (p95 147036.8us, CV 0.007, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_frame_materialisation_baseline",
        214.3,
        "data: frame materialisation on the read path (p95 211.3us, CV 0.005, "
        "7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_gap_detection_baseline",
        6689.4,
        "data: gap detection on the streaming path, which reports and never "
        "repairs (p95 6551.9us, CV 0.007, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_hrp_allocation",
        1523.4,
        "portfolio: full HRP allocation, three stages, no matrix inversion "
        "(p95 1489.3us, CV 0.008, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_ingestion_throughput_baseline",
        25687.9,
        "data: real-time ingestion burst throughput (p95 23270.0us, CV 0.035, "
        "7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_ledoit_wolf_estimation",
        2050.7,
        "portfolio: Ledoit-Wolf shrinkage, the estimator that makes "
        "Covariance obtainable (p95 1997.3us, CV 0.009, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_money_addition_baseline",
        1.5,
        "kernel: exact-decimal arithmetic, the platform's most-executed "
        "operation (p95 1.4us, CV 0.010, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_money_construction_baseline",
        1.3,
        "kernel: Money is constructed on every price, size and cost in the "
        "system (p95 1.1us, CV 0.066, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_offline_batch_compute",
        3416.7,
        "features: offline batch compute, the parity counterpart of the "
        "online path (p95 3293.4us, CV 0.012, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_online_single_feature_lookup_on_a_cache_hit",
        9.7,
        "features: online lookup on a cache hit, the serving hot path (p95 "
        "9.4us, CV 0.011, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_online_single_feature_lookup_on_a_cache_miss",
        1564.8,
        "features: online lookup on a cache miss (p95 1502.4us, CV 0.014, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_signal_knowability_over_a_representative_universe",
        30.0,
        "strategies: signal available_ts propagation over a universe (p95 "
        "28.7us, CV 0.015, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_single_symbol_asof_read_baseline",
        2548.7,
        "data: the as-of read, which every historical access goes through "
        "(p95 2201.3us, CV 0.053, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_strategy_registration",
        198.6,
        "strategies: registration, where edge_rationale and retirement "
        "criteria are enforced (p95 194.2us, CV 0.008, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_stream_recording_baseline",
        9178.2,
        "data: stream recording for deterministic replay (p95 8741.3us, CV "
        "0.017, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_submissions_parse_baseline",
        141.2,
        "intelligence: EDGAR submissions parse (p95 133.5us, CV 0.019, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_universe_reconstruction_baseline",
        7809.7,
        "data: survivorship-free universe reconstruction from membership "
        "history (p95 6276.1us, CV 0.081, 7 repeats)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
)


def main() -> int:
    """Run the study or the check.

    Returns:
        A process exit status.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=int, default=0, help="whole-suite repeats")
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument(
        "--environment",
        action="store_true",
        help="print this machine's fingerprint and its parts, then exit",
    )
    arguments = parser.parse_args()

    if arguments.environment:
        # Printed before a study so the log carries the fingerprint the numbers
        # belong to. A derived budget pasted under the wrong environment is the
        # cross-machine comparison this whole gate exists to refuse, arriving by
        # transcription instead.
        parts = describe_environment()
        sys.stdout.write(f"fingerprint: {environment_fingerprint()}\n")
        for name in sorted(parts):
            sys.stdout.write(f"  {name}: {parts[name]}\n")
        return 0

    if arguments.study:
        collected = run_study(arguments.study)
        sys.stdout.write(_render_study(collected))
        return 0

    return check(arguments.report, BUDGETS)


if __name__ == "__main__":
    sys.exit(main())
