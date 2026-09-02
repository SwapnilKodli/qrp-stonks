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
import math
import platform
import statistics
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from scipy import stats as scipy_stats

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

#: The false-positive rate the headroom is solved for: how often the whole
#: budgeted set may raise a breach on unchanged code, per run.
#:
#: **This is the one convention in the rule, and it is the only thing chosen.**
#: Everything else -- the anchor, the per-path headroom, which paths are
#: budgetable at all -- is solved from the measured sample. One false alarm in
#: twenty runs is the point at which a gate is still worth reading; a gate that
#: cries wolf more often than that gets ignored, and an ignored gate is
#: `governance.md` §8.1's "comment rather than a gate".
TARGET_FALSE_POSITIVE_RATE: Final = 0.05


def headroom_multiplier(sample_size: int, path_count: int) -> float:
    """Solve for the sigma multiplier a one-run false-alarm rate implies.

    **The enforcing job draws ONE new observation and asks whether it exceeds a
    ceiling built from a sample.** That is a one-sided PREDICTION bound, not a
    confidence bound on the mean, and with a standard deviation estimated from a
    handful of runs the two differ a lot. M-DATA.1's flat margin used a
    three-sigma convention with sigma treated as known; it is not known, it is
    estimated from the study, and pretending otherwise is most of why the
    resulting ceiling sat inside the runner's own spread.

    So::

        alpha = 1 - (1 - TARGET_FALSE_POSITIVE_RATE) ** (1 / path_count)
        k     = t(1 - alpha, sample_size - 1) * sqrt(1 + 1 / sample_size)

    The Sidak step spreads the per-run budget across the paths, because any one
    of them breaching fails the job. **It is conservative here**: M-PERF.3 U1
    measured a run-level effect -- ranking every path within each run gave rank
    sums of 128, 144, 157, 196, 135 and 65 -- so paths within a run are
    positively correlated, and the true per-run rate is BELOW the independent
    bound this computes.

    Args:
        sample_size: Runs behind the estimate. At least three.
        path_count: How many paths the run enforces at once.

    Returns:
        The multiplier ``k`` in ``ceiling = mean * (1 + k * CV)``.

    Raises:
        ValueError: If the sample is too small to estimate a spread from, or no
            path is being budgeted. Both would make the answer meaningless
            rather than merely wide.
    """
    if sample_size < 3:
        raise ValueError(
            f"a headroom multiplier needs at least three runs; got "
            f"{sample_size}. Two observations give one degree of freedom and a "
            f"standard deviation that is mostly noise."
        )
    if path_count < 1:
        raise ValueError(
            "a headroom multiplier needs at least one budgeted path; with none "
            "there is no false-alarm rate to spread across."
        )
    alpha = 1 - (1 - TARGET_FALSE_POSITIVE_RATE) ** (1 / path_count)
    quantile = float(scipy_stats.t.ppf(1 - alpha, sample_size - 1))
    return quantile * math.sqrt(1 + 1 / sample_size)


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


def leave_one_out_z(run_medians: list[float]) -> float:
    """Return the largest standardised residual under leave-one-out.

    **This is the statistic the gate actually performs.** The enforcing job
    compares one new draw against a ceiling built from the other observations,
    so the honest question of a sample is: does any of its own members exceed
    what the rest would have permitted?

    Args:
        run_medians: One median per whole-suite run, microseconds.

    Returns:
        The largest ``(value - mean of the rest) / sd of the rest``, or ``0.0``
        for a sample too small or too degenerate to say.
    """
    if len(run_medians) < 4:
        return 0.0
    worst = 0.0
    for index, value in enumerate(run_medians):
        rest = run_medians[:index] + run_medians[index + 1 :]
        mean = statistics.fmean(rest)
        spread = statistics.stdev(rest)
        if spread > 0:
            worst = max(worst, (value - mean) / spread)
    return worst


def derive_ceiling(run_medians: list[float], multiplier: float) -> float | None:
    """Derive a ceiling from a path's run-to-run medians, anchored on their MEAN.

    **Amended at M-PERF.3 U2, and the amendment is what the anchor and the
    headroom are measured on.** Two things changed and both were measured:

    *The anchor.* M-PERF.2 anchored on the cold run -- element 0 -- because the
    enforcing job draws one cold observation. That reasoning was right about the
    enforcing job and wrong about the anchor: a single cold draw is itself one
    sample from the between-run distribution, so anchoring on it inherits that
    draw's luck. Warm/cold is refuted three times over at 0.99-1.00, which means
    every repeat IS a cold draw -- so their MEAN is the better estimate of the
    same quantity, and nothing about cold anchoring is given up by averaging.

    *The headroom.* One term, per path, from that path's own between-run spread,
    scaled by :func:`headroom_multiplier`. The flat ``BETWEEN_RUN_MARGIN`` it
    replaces was a single number applied to paths whose measured CVs range from
    0.005 to 0.118 -- more than twentyfold -- which is what put the noisiest
    path permanently in breach while leaving the quietest ones unguarded.

    A path is left UNBUDGETED, with its number recorded, when either:

    * its between-run CV exceeds :data:`MAX_USABLE_CV`, the clause already in
      force; or
    * **its own sample breaks this rule under leave-one-out.** A ceiling the
      calibration data itself exceeds is not a ceiling, and widening one to
      swallow such an excursion is stretching a ceiling to cover noise --
      it would blind the path to every regression smaller than the excursion.

    Args:
        run_medians: One median per whole-suite run, microseconds.
        multiplier: From :func:`headroom_multiplier`, for this sample size and
            budgeted-path count.

    Returns:
        The derived ceiling, or ``None`` when no meaningful ceiling exists.
    """
    if len(run_medians) < 3:
        return None
    spread = coefficient_of_variation(run_medians)
    if spread > MAX_USABLE_CV:
        return None
    if leave_one_out_z(run_medians) > multiplier:
        return None
    return statistics.fmean(run_medians) * (1 + multiplier * spread)


def derive_budgets(
    collected: dict[str, list[float]],
) -> tuple[dict[str, float], dict[str, str], float]:
    """Derive every ceiling from one study, solving for the multiplier it implies.

    The multiplier depends on how many paths are enforced together, and which
    paths are enforceable depends on the multiplier. So this iterates to a fixed
    point, which it reaches in a handful of passes because dropping a path only
    ever loosens the Sidak correction on the rest.

    Args:
        collected: Benchmark name to one median per run, in run order.

    Returns:
        The ceilings, the unbudgeted paths mapped to why, and the multiplier the
        final set implies.
    """
    sample_size = min(len(values) for values in collected.values())
    budgetable = sorted(collected)
    multiplier = 0.0
    for _ in range(len(collected) + 1):
        multiplier = headroom_multiplier(sample_size, max(len(budgetable), 1))
        keep = [
            name
            for name in budgetable
            if derive_ceiling(collected[name], multiplier) is not None
        ]
        if keep == budgetable:
            break
        budgetable = keep
    ceilings: dict[str, float] = {}
    unbudgeted: dict[str, str] = {}
    for name in sorted(collected):
        ceiling = (
            derive_ceiling(collected[name], multiplier) if name in budgetable else None
        )
        if ceiling is None:
            spread = coefficient_of_variation(collected[name])
            excursion = leave_one_out_z(collected[name])
            unbudgeted[name] = (
                f"CV {spread:.4f} exceeds {MAX_USABLE_CV}"
                if spread > MAX_USABLE_CV
                else f"leave-one-out z {excursion:.1f} exceeds k {multiplier:.2f}"
            )
        else:
            ceilings[name] = ceiling
    return ceilings, unbudgeted, multiplier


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
    ceilings, unbudgeted, multiplier = derive_budgets(collected)
    repeats = len(next(iter(collected.values()), []))
    lines = [
        "",
        f"VARIANCE STUDY - {repeats} whole-suite repeats",
        f"  environment: {environment_fingerprint()}",
        f"  invocation:  {BENCHMARK_INVOCATION}",
        f"  rule:        ceiling = mean x (1 + k x CV), k = {multiplier:.4f}",
        "               k is SOLVED, not chosen: a one-sided t prediction",
        f"               bound at a {TARGET_FALSE_POSITIVE_RATE:.0%} per-run "
        "false-alarm rate,",
        f"               spread across {len(ceilings)} budgeted path(s) on "
        f"{repeats} runs.",
        "               Headroom is PER PATH, from that path's own between-run",
        "               CV. A path whose own sample breaks the rule under",
        "               leave-one-out is left UNBUDGETED rather than covered",
        "               by a wider ceiling.",
        "",
        f"  {'benchmark':<46} {'mean':>9} {'warm':>9} {'w/c':>6} "
        f"{'min':>9} {'max':>9} {'stdev':>8} {'CV':>6} {'loo z':>6} {'ceiling':>10}",
        f"  {'-' * 46} {'-' * 9} {'-' * 9} {'-' * 6} {'-' * 9} {'-' * 9} "
        f"{'-' * 8} {'-' * 6} {'-' * 6} {'-' * 10}",
    ]
    for name in sorted(collected):
        values = collected[name]
        spread = coefficient_of_variation(values)
        ceiling = ceilings.get(name)
        _cold, warm, ratio = cold_and_warm(values)
        rendered = f"{ceiling:>10.1f}" if ceiling is not None else f"{'UNBUDGETED':>10}"
        lines.append(
            f"  {name[:46]:<46} {statistics.fmean(values):>9.2f} {warm:>9.2f} "
            f"{ratio:>6.3f} {min(values):>9.2f} {max(values):>9.2f} "
            f"{statistics.stdev(values) if len(values) > 1 else 0.0:>8.2f} "
            f"{spread:>6.3f} {leave_one_out_z(values):>6.1f} {rendered}"
        )
    if unbudgeted:
        lines.append("")
        lines.append("  UNBUDGETED, with the number and the reason:")
        for name, reason in sorted(unbudgeted.items()):
            lines.append(f"    {name}: {reason}")
    lines.append("")
    # Machine-readable, and deliberately so. The table truncates names at 46
    # characters and that already cost a milestone at M-PERF.1, where three
    # budgets were pinned under truncated names and the gate refused rather than
    # silently enforcing 22 of 25. These lines carry the FULL name so a pinning
    # step can prefix-match against the declared set instead of transcribing.
    lines.append("  MACHINE-READABLE (full name|ceiling|rationale fragment):")
    for name in sorted(collected):
        values = collected[name]
        ceiling = ceilings.get(name)
        rendered = "UNBUDGETED" if ceiling is None else f"{ceiling:.1f}"
        spread = coefficient_of_variation(values)
        lines.append(
            f"    {name}|{rendered}|mean {statistics.fmean(values):.1f}us, "
            f"between-run CV {spread:.4f}, {len(values)} runs, k {multiplier:.2f}, "
            f"headroom {multiplier * spread * 100:.1f}%"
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
MEASURED_ON_CI: Final = "Linux6.17.0-1022-azure-3.13.7-d08639caba957e44"


BUDGETS: Final[tuple[PerformanceBudget, ...]] = (
    # --- the developer host -------------------------------------------
    #
    # STILL DERIVED UNDER THE PREVIOUS RULE, and that is a REPORTED GAP rather
    # than a decision. M-PERF.3 U3 re-derived the CI set under the amended rule
    # and attempted the same for this machine; the seven-repeat study returned
    # between-run CVs of 0.06 to 0.37 against the 0.008 to 0.089 M-PERF.2
    # measured on the same machine, and a direct measurement of the host during
    # it found ~53% sustained CPU and roughly 7.5 cores busy in processes this
    # session does not own. Those numbers were DISCARDED rather than pinned,
    # for the same reason M-PERF.2 discarded its contaminated attempt: a
    # measurement taken under known contention is not a measurement of the
    # path, and pinning it would inflate every ceiling here three- to sixfold
    # and blind this environment to any regression smaller than that.
    #
    # So the two environments are currently derived by DIFFERENT rules and are
    # NOT comparable to each other. Re-deriving this set needs a quiet machine;
    # until then it enforces what it always enforced and claims nothing more.
    # `test_black_litterman_blend` is dropped here as well, so both environments
    # still cover exactly the same benchmarks.
    PerformanceBudget(
        "test_annotated_asof_read_baseline",
        17106.5,
        "data: annotated as-of read, the cleaning-aware variant (cold 11652.9us, CV "
        "0.156, 7 repeats, warm/cold 0.79)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_bar_construction_baseline",
        8.1,
        "kernel: THE PRICE OF THE LEAKAGE GUARANTEE. Bar pays the timestamp guard, "
        "the currency check and the OHLC ordering check on the hottest replay path, "
        "so this budget is a budget on how much that guarantee may cost (cold 6.0us, "
        "CV 0.115, 7 repeats, warm/cold 0.94)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_cleaning_pass_baseline",
        5010.2,
        "data: the non-destructive cleaning pass (cold 3926.5us, CV 0.092, 7 repeats, "
        "warm/cold 0.81)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_definition_fingerprinting",
        8.3,
        "strategies: content-hashing a strategy definition at registration (cold "
        "6.9us, CV 0.070, 7 repeats, warm/cold 0.87)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_dissemination_derivation_baseline",
        34078.5,
        "intelligence: EDGAR dissemination-time derivation, the knowability anchor "
        "for filings (cold 26093.8us, CV 0.102, 7 repeats, warm/cold 0.79)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_dollar_bar_construction",
        9199.3,
        "features: information-driven dollar bars (cold 7312.6us, CV 0.086, 7 "
        "repeats, warm/cold 0.88)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_end_to_end_ingestion_baseline",
        17802.8,
        "data: end-to-end ingestion, fetch through store (cold 15129.4us, CV 0.036, 7 "
        "repeats, warm/cold 0.95)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_fractional_differentiation",
        224272.2,
        "features: fractional differentiation, the heaviest transform in the tree "
        "(cold 166004.6us, CV 0.117, 7 repeats, warm/cold 0.92)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_frame_materialisation_baseline",
        345.8,
        "data: frame materialisation on the read path (cold 293.9us, CV 0.054, 7 "
        "repeats, warm/cold 0.92)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_gap_detection_baseline",
        14090.1,
        "data: gap detection on the streaming path, which reports and never repairs "
        "(cold 9221.3us, CV 0.176, 7 repeats, warm/cold 0.92)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_hrp_allocation",
        10093.8,
        "portfolio: full HRP allocation, three stages, no matrix inversion (cold "
        "4989.5us, CV 0.341, 7 repeats, warm/cold 0.50)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_ingestion_throughput_baseline",
        56306.3,
        "data: real-time ingestion burst throughput (cold 36633.9us, CV 0.179, 7 "
        "repeats, warm/cold 0.88)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_money_addition_baseline",
        2.3,
        "kernel: exact-decimal arithmetic, the platform's most-executed operation "
        "(cold 1.9us, CV 0.076, 7 repeats, warm/cold 0.88)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_money_construction_baseline",
        1.7,
        "kernel: Money is constructed on every price, size and cost in the system "
        "(cold 1.4us, CV 0.071, 7 repeats, warm/cold 0.93)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_offline_batch_compute",
        7877.7,
        "features: offline batch compute, the parity counterpart of the online path "
        "(cold 5559.4us, CV 0.139, 7 repeats, warm/cold 0.74)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_online_single_feature_lookup_on_a_cache_hit",
        22.4,
        "features: online lookup on a cache hit, the serving hot path (cold 17.5us, "
        "CV 0.093, 7 repeats, warm/cold 0.87)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_online_single_feature_lookup_on_a_cache_miss",
        3014.3,
        "features: online lookup on a cache miss (cold 2271.5us, CV 0.109, 7 repeats, "
        "warm/cold 0.83)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_signal_knowability_over_a_representative_universe",
        113.2,
        "strategies: signal available_ts propagation over a universe (cold 77.4us, CV "
        "0.154, 7 repeats, warm/cold 0.95)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_single_symbol_asof_read_baseline",
        7430.1,
        "data: the as-of read, which every historical access goes through (cold "
        "4373.2us, CV 0.233, 7 repeats, warm/cold 0.67)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_strategy_registration",
        489.9,
        "strategies: registration, where edge_rationale and retirement criteria are "
        "enforced (cold 350.2us, CV 0.133, 7 repeats, warm/cold 0.93)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_stream_recording_baseline",
        18627.8,
        "data: stream recording for deterministic replay (cold 13372.4us, CV 0.131, 7 "
        "repeats, warm/cold 0.75)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_submissions_parse_baseline",
        300.1,
        "intelligence: EDGAR submissions parse (cold 246.8us, CV 0.072, 7 repeats, "
        "warm/cold 0.88)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    PerformanceBudget(
        "test_universe_reconstruction_baseline",
        11412.1,
        "data: survivorship-free universe reconstruction from membership history "
        "(cold 8599.9us, CV 0.109, 7 repeats, warm/cold 0.82)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON,
    ),
    # --- the CI runner ------------------------------------------------
    #
    # Re-derived at M-PERF.3 U3 from SIX INDEPENDENT RUNNERS -- the first sample
    # ever taken of the distribution job 9 actually draws from. Every earlier
    # study measured repeats inside ONE runner, which cannot see the runner.
    # Ceilings follow the amended rule; not one was widened to clear a breach,
    # and nine of the twenty-three came out TIGHTER than what they replace.
    PerformanceBudget(
        "test_annotated_asof_read_baseline",
        7425.5,
        "data: annotated as-of read, the cleaning-aware variant (mean 5891.3us, "
        "between-run CV 0.0492, 6 independent CI runs, k 5.2979, headroom 26.0%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_bar_construction_baseline",
        4.1,
        "kernel: THE PRICE OF THE LEAKAGE GUARANTEE. Bar pays the timestamp "
        "guard, the currency check and the OHLC ordering check on the hottest "
        "replay path, so this budget is a budget on how much that guarantee may "
        "cost (mean 3.6us, between-run CV 0.0230, 6 independent CI runs, k "
        "5.2979, headroom 12.2%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_cleaning_pass_baseline",
        3341.2,
        "data: the non-destructive cleaning pass (mean 2390.7us, between-run CV "
        "0.0750, 6 independent CI runs, k 5.2979, headroom 39.8%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_definition_fingerprinting",
        4.1,
        "strategies: content-hashing a strategy definition at registration (mean "
        "3.5us, between-run CV 0.0311, 6 independent CI runs, k 5.2979, headroom "
        "16.5%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_dissemination_derivation_baseline",
        17175.0,
        "intelligence: EDGAR dissemination-time derivation, the knowability "
        "anchor for filings (mean 14673.2us, between-run CV 0.0322, 6 independent "
        "CI runs, k 5.2979, headroom 17.1%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_dollar_bar_construction",
        5682.9,
        "features: information-driven dollar bars (mean 4777.9us, between-run CV "
        "0.0358, 6 independent CI runs, k 5.2979, headroom 18.9%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_end_to_end_ingestion_baseline",
        12081.0,
        "data: end-to-end ingestion, fetch through store (mean 8073.8us, "
        "between-run CV 0.0937, 6 independent CI runs, k 5.2979, headroom 49.6%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_fractional_differentiation",
        180167.4,
        "features: fractional differentiation, the heaviest transform in the tree "
        "(mean 136607.8us, between-run CV 0.0602, 6 independent CI runs, k "
        "5.2979, headroom 31.9%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_frame_materialisation_baseline",
        338.2,
        "data: frame materialisation on the read path (mean 216.7us, between-run "
        "CV 0.1058, 6 independent CI runs, k 5.2979, headroom 56.1%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_gap_detection_baseline",
        5578.0,
        "data: gap detection on the streaming path, which reports and never "
        "repairs (mean 5202.7us, between-run CV 0.0136, 6 independent CI runs, k "
        "5.2979, headroom 7.2%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_hrp_allocation",
        1950.9,
        "portfolio: full HRP allocation, three stages, no matrix inversion (mean "
        "1550.6us, between-run CV 0.0487, 6 independent CI runs, k 5.2979, "
        "headroom 25.8%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_ingestion_throughput_baseline",
        21096.1,
        "data: real-time ingestion burst throughput (mean 19127.7us, between-run "
        "CV 0.0194, 6 independent CI runs, k 5.2979, headroom 10.3%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_money_addition_baseline",
        1.3,
        "kernel: exact-decimal arithmetic, the platform's most-executed operation "
        "(mean 1.1us, between-run CV 0.0307, 6 independent CI runs, k 5.2979, "
        "headroom 16.3%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_money_construction_baseline",
        1.0,
        "kernel: Money is constructed on every price, size and cost in the system "
        "(mean 0.8us, between-run CV 0.0511, 6 independent CI runs, k 5.2979, "
        "headroom 27.1%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_offline_batch_compute",
        4691.1,
        "features: offline batch compute, the parity counterpart of the online "
        "path (mean 3299.7us, between-run CV 0.0796, 6 independent CI runs, k "
        "5.2979, headroom 42.2%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_online_single_feature_lookup_on_a_cache_hit",
        9.2,
        "features: online lookup on a cache hit, the serving hot path (mean "
        "8.3us, between-run CV 0.0200, 6 independent CI runs, k 5.2979, headroom "
        "10.6%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_online_single_feature_lookup_on_a_cache_miss",
        2264.4,
        "features: online lookup on a cache miss (mean 1513.0us, between-run CV "
        "0.0937, 6 independent CI runs, k 5.2979, headroom 49.7%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_signal_knowability_over_a_representative_universe",
        64.5,
        "strategies: signal available_ts propagation over a universe (mean "
        "39.7us, between-run CV 0.1180, 6 independent CI runs, k 5.2979, headroom "
        "62.5%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_single_symbol_asof_read_baseline",
        2196.8,
        "data: the as-of read, which every historical access goes through (mean "
        "1957.0us, between-run CV 0.0231, 6 independent CI runs, k 5.2979, "
        "headroom 12.3%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_strategy_registration",
        219.6,
        "strategies: registration, where edge_rationale and retirement criteria "
        "are enforced (mean 184.8us, between-run CV 0.0356, 6 independent CI "
        "runs, k 5.2979, headroom 18.8%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_stream_recording_baseline",
        8930.3,
        "data: stream recording for deterministic replay (mean 7486.2us, "
        "between-run CV 0.0364, 6 independent CI runs, k 5.2979, headroom 19.3%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_submissions_parse_baseline",
        143.1,
        "intelligence: EDGAR submissions parse (mean 123.6us, between-run CV "
        "0.0299, 6 independent CI runs, k 5.2979, headroom 15.8%)",
        measured_under=BENCHMARK_INVOCATION,
        environment=MEASURED_ON_CI,
    ),
    PerformanceBudget(
        "test_universe_reconstruction_baseline",
        5499.7,
        "data: survivorship-free universe reconstruction from membership history "
        "(mean 4970.3us, between-run CV 0.0201, 6 independent CI runs, k 5.2979, "
        "headroom 10.7%)",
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
