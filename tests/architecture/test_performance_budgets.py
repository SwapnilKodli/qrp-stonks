"""Performance budgets, and proof the gate fires on known-bad input.

`governance.md` §8.1: a gate must be **observed to fail on a known-bad input**
before it is trusted. Three things must be observed here, because a performance
budget has three distinct ways of being a lie:

1. a slow path that is not caught,
2. a budget with no record of how it was measured,
3. a comparison made across environments that were never comparable.

**Nothing here runs a benchmark.** The budgets are enforced by an opt-in gate,
not by this suite, and these tests exercise the gate's logic against synthetic
reports so the default suite gains no timing sensitivity and therefore no new
flake surface.
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any, Final

import pytest
from check_performance_budgets import (
    BENCHMARK_INVOCATION,
    BUDGETS,
    MAX_USABLE_CV,
    MEASURED_ON,
    MEASURED_ON_CI,
    TARGET_FALSE_POSITIVE_RATE,
    PerformanceBudget,
    _render_study,
    check,
    ci_benchmark_invocation,
    coefficient_of_variation,
    cold_and_warm,
    derive_budgets,
    derive_ceiling,
    environment_fingerprint,
    headroom_multiplier,
    leave_one_out_z,
    main,
)
from scipy import stats as scipy_stats

#: A multiplier for the unit cases below, solved for the same sample size and
#: path count they use. Written as a call rather than a literal so a change to
#: the rule moves the tests with it instead of leaving them asserting yesterday's
#: number.
K7: Final = headroom_multiplier(7, 24)


def _report(path: Path, medians_us: dict[str, float]) -> Path:
    """Write a synthetic pytest-benchmark report.

    Args:
        path: Where to write it.
        medians_us: Benchmark name to median in microseconds.

    Returns:
        The path written.
    """
    document: dict[str, Any] = {
        "benchmarks": [
            {"name": name, "stats": {"median": value / 1e6}}
            for name, value in medians_us.items()
        ]
    }
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


# --- budgets carry their measurement context --------------------------------


def test_every_budget_records_its_invocation_and_environment() -> None:
    """A duration without its machine is not a measurement of anything."""
    for budget in BUDGETS:
        assert budget.measured_under.strip(), budget.benchmark
        assert budget.environment.strip(), budget.benchmark


def test_a_budget_without_an_invocation_is_refused() -> None:
    """PROBE 2a. Observed refusing, not assumed."""
    with pytest.raises(ValueError, match="measured under"):
        PerformanceBudget("x", 1.0, "why", measured_under="  ", environment=MEASURED_ON)


def test_a_budget_without_an_environment_is_refused() -> None:
    """PROBE 2b. The half that coverage floors did not need and budgets do."""
    with pytest.raises(ValueError, match="environment fingerprint"):
        PerformanceBudget(
            "x", 1.0, "why", measured_under=BENCHMARK_INVOCATION, environment=" "
        )


def test_the_context_fields_are_required_at_all() -> None:
    """Omitting either must be a TypeError, never a silent default."""
    with pytest.raises(TypeError):
        PerformanceBudget("x", 1.0, "why")  # type: ignore[call-arg]


def test_every_budget_was_measured_under_the_same_command() -> None:
    """One command across every environment, or the numbers are not comparable.

    This used to assert one *machine* as well, which was right while one
    existed. M-GATE.12 U3 derived a second set on the CI runner, and the
    invocation — not the machine — is what must be identical: a median from
    ``--benchmark-only`` is not comparable to one from a different command
    whatever the hardware.
    """
    assert {budget.measured_under for budget in BUDGETS} == {BENCHMARK_INVOCATION}


def test_the_two_environments_cover_exactly_the_same_benchmarks() -> None:
    """A stronger invariant than the single-machine assertion it replaced.

    An environment missing a benchmark the other budgets would enforce nothing
    for that path on that machine — and the gap would be invisible, because
    ``check()`` selects by fingerprint and would simply have nothing to compare.
    A budget set that silently covers less on one machine is the cross-machine
    dishonesty this gate exists to prevent, wearing different clothes.
    """
    covered = {
        environment: {
            budget.benchmark for budget in BUDGETS if budget.environment == environment
        }
        for environment in {budget.environment for budget in BUDGETS}
    }

    assert set(covered) == {MEASURED_ON, MEASURED_ON_CI}
    assert covered[MEASURED_ON] == covered[MEASURED_ON_CI], (
        f"the two environments budget different benchmarks. Only on "
        f"{MEASURED_ON}: {sorted(covered[MEASURED_ON] - covered[MEASURED_ON_CI])}; "
        f"only on {MEASURED_ON_CI}: "
        f"{sorted(covered[MEASURED_ON_CI] - covered[MEASURED_ON])}."
    )


def test_this_machine_has_budgets_recorded_for_it() -> None:
    """Every machine the gate runs on must have budgets of its own.

    This asserted ``environment_fingerprint() == MEASURED_ON`` until M-BASELINE.1
    -- true on the machine the budgets were first derived on, and false on every
    other, including the CI runner. It failed job 5 on all three CI runs.

    The property was never "this is the Windows machine". It is "the budgets
    cover wherever this is running", which is what makes the enforcement in
    :func:`check` reachable rather than permanently refused. A test whose meaning
    changes with the machine measures no fixed property, the same defect as a
    test that diffs against a moving branch pointer.
    """
    recorded = {budget.environment for budget in BUDGETS}

    assert environment_fingerprint() in recorded, (
        f"this machine is {environment_fingerprint()} and the budgets cover "
        f"{sorted(recorded)}. check_performance_budgets will REFUSE here rather "
        f"than enforce anything. Derive budgets for this machine and add them "
        f"alongside: uv run python scripts/check_performance_budgets.py --study 7"
    )


def test_the_fingerprint_is_stable_across_calls() -> None:
    """An unstable fingerprint would refuse on the machine that produced it."""
    assert environment_fingerprint() == environment_fingerprint()


# --- the gate fires ---------------------------------------------------------


def _applicable() -> tuple[PerformanceBudget, ...]:
    """The budgets ``check`` will actually select on this machine.

    Scaling a report off every budget in the file was correct while one
    environment existed. With two, the dict is keyed by benchmark name and the
    second environment's entry silently overwrites the first -- so a report
    "inflated above every ceiling" was built from the OTHER machine's ceilings
    and landed comfortably under this one's. ``test_a_slow_path_is_caught``
    stopped catching a slow path the moment the CI set was pinned beside the
    host set, which is the probe failing to probe.

    Returns:
        This machine's budgets.
    """
    here = environment_fingerprint()
    return tuple(budget for budget in BUDGETS if budget.environment == here)


def test_a_slow_path_is_caught(tmp_path: Path) -> None:
    """PROBE 1. A path exceeding its ceiling fails, naming the overrun.

    Args:
        tmp_path: pytest temporary directory.
    """
    mine = _applicable()
    inflated = {b.benchmark: b.ceiling_us * 1.5 for b in mine}

    assert mine, "no budgets for this machine; the probe would prove nothing"
    assert check(_report(tmp_path / "slow.json", inflated), BUDGETS) == 1


def test_a_path_within_budget_passes(tmp_path: Path) -> None:
    """The negative control. A gate that fails on everything proves nothing.

    Args:
        tmp_path: pytest temporary directory.
    """
    mine = _applicable()
    within = {b.benchmark: b.ceiling_us * 0.5 for b in mine}

    assert mine, "no budgets for this machine; the probe would prove nothing"
    assert check(_report(tmp_path / "fast.json", within), BUDGETS) == 0


def test_a_budgeted_benchmark_missing_from_the_report_is_not_a_pass(
    tmp_path: Path,
) -> None:
    """A budget whose benchmark no longer runs enforces nothing.

    This fired for real during M-PERF.1: three budgets carried names truncated by
    the study table's column width, and the gate refused rather than silently
    enforcing 22 of 25.

    Args:
        tmp_path: pytest temporary directory.
    """
    partial = {BUDGETS[0].benchmark: BUDGETS[0].ceiling_us * 0.5}

    assert check(_report(tmp_path / "partial.json", partial), BUDGETS) == 1


def test_an_environment_mismatch_refuses_to_compare(tmp_path: Path) -> None:
    """PROBE 3. The distinction this milestone exists to make.

    A median from another machine is not a measurement of this one. Comparing
    across them yields a pass or a fail that means nothing, so the gate exits 2
    and refuses — it does not warn, and it does not skip in a way that reads as
    green.

    Args:
        tmp_path: pytest temporary directory.
    """
    elsewhere = tuple(
        PerformanceBudget(
            b.benchmark,
            b.ceiling_us,
            b.rationale,
            measured_under=b.measured_under,
            environment="Linux6.8-3.12.4-0000000000000000",
        )
        for b in BUDGETS
    )
    within = {b.benchmark: b.ceiling_us * 0.5 for b in elsewhere}

    verdict = check(_report(tmp_path / "elsewhere.json", within), elsewhere)

    assert verdict == 2, (
        "a foreign-environment report must be REFUSED, not compared. Note the "
        "durations were all well within budget: a naive check would have "
        "reported a confident pass on numbers from another machine."
    )


def test_a_missing_report_is_refused_not_treated_as_empty(tmp_path: Path) -> None:
    """No report and no breaches must never look alike."""
    assert check(tmp_path / "absent.json", BUDGETS) == 2


# --- the derivation rule ----------------------------------------------------


def test_the_ceiling_scales_with_measured_spread() -> None:
    """The rule's whole point: headroom is derived, never chosen.

    A flat multiplier would give a quiet path an unfireable budget and a noisy
    one a flaky budget. This gives each path headroom proportional to its own
    observed noise.
    """
    quiet = [100.0, 101.0, 100.5, 99.5, 100.2, 100.8, 100.1]
    noisy = [100.0, 130.0, 80.0, 120.0, 90.0, 110.0, 95.0]

    quiet_ceiling = derive_ceiling(quiet, K7)
    noisy_ceiling = derive_ceiling(noisy, K7)

    assert quiet_ceiling is not None
    assert noisy_ceiling is not None
    assert quiet_ceiling / 100.0 < noisy_ceiling / 100.0


def test_a_path_too_noisy_to_budget_is_left_unbudgeted() -> None:
    """An honest gap beats a fabricated gate.

    A path this noisy would need headroom so wide the budget could never fire,
    which `governance.md` §8.1 calls a comment rather than a gate.
    """
    wild = [10.0, 100.0, 5.0, 200.0, 8.0, 150.0, 12.0]

    assert coefficient_of_variation(wild) > MAX_USABLE_CV
    assert derive_ceiling(wild, K7) is None


def test_too_few_observations_yield_no_budget() -> None:
    """Two runs cannot characterise a spread."""
    assert derive_ceiling([100.0, 101.0], K7) is None


def test_the_ceiling_exceeds_every_run_it_was_derived_from() -> None:
    """A ceiling inside its own sample would fire on a run that set it.

    M-PERF.3 U1 measured the old rule doing exactly that: the CI ceiling for
    ``test_end_to_end_ingestion_baseline`` sat 1.26 between-run sigmas above the
    mean, which is inside the spread of the six runs that produced it.
    """
    observations = [100.0, 105.0, 98.0, 110.0, 102.0, 99.0, 103.0]

    ceiling = derive_ceiling(observations, K7)

    assert ceiling is not None
    assert ceiling > max(observations)


def test_the_anchor_is_the_mean_and_run_order_no_longer_changes_it() -> None:
    """M-PERF.3 U2 amended the anchor, and this is the amendment being observed.

    M-PERF.2 anchored on element 0 because the enforcing job draws one cold
    observation. That was right about the job and wrong about the anchor: a
    single cold draw is itself one sample from the between-run distribution, so
    it inherits that draw's luck. Warm/cold is refuted at 0.99-1.00, so every
    repeat IS a cold draw and their mean estimates the same quantity with less
    noise. Order therefore carries no meaning any more, and this asserts it
    carries none -- the previous version of this test asserted the opposite, on
    the previous rule.
    """
    ascending = [100.0, 110.0, 120.0]
    descending = [120.0, 110.0, 100.0]

    low = derive_ceiling(ascending, K7)
    high = derive_ceiling(descending, K7)

    assert low is not None
    assert high == low, (
        "the same multiset in a different run order produced a different "
        "ceiling, so the anchor is still a single run rather than their mean"
    )


def test_a_path_that_warms_up_is_left_unbudgeted_rather_than_stretched() -> None:
    """U1.4. The failure mode this milestone was opened to catch.

    A path whose cold run is dramatically slower than its warm ones has no
    single number that is both honest and useful: a ceiling covering the cold
    run would be twenty times the warm ones and could never fire. The rule
    refuses rather than stretching, and the number is recorded in the study
    table so the gap is visible rather than silent.
    """
    warms_up = [196572.5, 8000.0, 8000.0, 8000.0, 8000.0, 8000.0, 8000.0]

    cold, warm, ratio = cold_and_warm(warms_up)

    assert cold > warm
    assert ratio < 0.05
    assert coefficient_of_variation(warms_up) > MAX_USABLE_CV
    assert derive_ceiling(warms_up, K7) is None


# --- M-PERF.3 U2: the multiplier is solved, and the unbudgeting is measured --


def test_the_multiplier_is_solved_from_the_sample_not_chosen() -> None:
    """The amendment's whole claim. A smaller sample must widen the bound.

    The old rule used a three-sigma convention with sigma treated as KNOWN. It
    is estimated from a handful of runs, and a t prediction bound on six runs is
    far wider than three. If this ever returned 3.0 the rule would have quietly
    reverted to the convention it replaced.
    """
    six = headroom_multiplier(6, 24)
    twelve = headroom_multiplier(12, 24)

    assert six > 3.0, "the multiplier collapsed back to the three-sigma convention"
    assert six > twelve, (
        "more runs did not tighten the bound, so the multiplier is not being "
        "solved from the sample size"
    )


def test_more_paths_widen_the_bound_because_any_one_of_them_fails_the_job() -> None:
    """The Sidak step, which is what makes the stated rate a PER-RUN rate."""
    assert headroom_multiplier(6, 40) > headroom_multiplier(6, 4)


def test_a_sample_too_small_to_estimate_a_spread_is_refused() -> None:
    """Two observations give one degree of freedom and a noise estimate."""
    with pytest.raises(ValueError, match="at least three runs"):
        headroom_multiplier(2, 10)


def test_budgeting_nothing_is_refused_rather_than_divided_by() -> None:
    """A false-alarm rate spread across no paths is not a rate."""
    with pytest.raises(ValueError, match="at least one budgeted path"):
        headroom_multiplier(6, 0)


def test_the_solved_multiplier_implies_the_rate_it_claims() -> None:
    """The stated false-positive rate is the one the arithmetic produces.

    Recomputed here from the multiplier rather than asserted as a literal, so a
    change to either side has to move the other.
    """
    paths = 23
    runs = 6
    multiplier = headroom_multiplier(runs, paths)

    per_path = float(scipy_stats.t.sf(multiplier / (1 + 1 / runs) ** 0.5, runs - 1))

    assert 1 - (1 - per_path) ** paths == pytest.approx(
        TARGET_FALSE_POSITIVE_RATE, rel=1e-6
    )


def test_a_single_excursion_leaves_the_path_unbudgeted() -> None:
    """U2.4, from the real case. Do not stretch a ceiling to cover noise.

    These are the six medians M-PERF.3 U1 measured for
    ``test_black_litterman_blend`` on six independent runners: five inside 2.5%
    of one another and one 19% away, on the runner that was FASTEST overall. A
    ceiling covering 206.5 would sit 19% above a path whose underlying spread is
    about 1%, and would then miss every regression smaller than that. The rule
    refuses instead, and the number is recorded.
    """
    measured = [172.7, 172.6, 173.2, 176.8, 172.5, 206.5]

    assert coefficient_of_variation(measured) < MAX_USABLE_CV, (
        "the CV clause would have caught this on its own, so the leave-one-out "
        "clause is not what is under test"
    )
    assert leave_one_out_z(measured) > headroom_multiplier(6, 23)
    assert derive_ceiling(measured, headroom_multiplier(6, 23)) is None


def test_the_same_path_without_its_excursion_is_budgetable() -> None:
    """The negative control. A clause that refuses everything proves nothing.

    The one 206.5 replaced by a value from the same neighbourhood. Everything
    else is the measured data, so what changed between this and the case above
    is the excursion and nothing else.
    """
    without = [172.7, 172.6, 173.2, 176.8, 172.5, 175.0]

    assert leave_one_out_z(without) < headroom_multiplier(6, 23)
    assert derive_ceiling(without, headroom_multiplier(6, 23)) is not None


def test_leave_one_out_needs_enough_observations_to_mean_anything() -> None:
    """Three runs leave two to estimate a spread from, which is not an estimate."""
    assert leave_one_out_z([100.0, 101.0, 130.0]) == 0.0


def test_derive_budgets_reports_why_a_path_was_left_out() -> None:
    """An unbudgeted path with no recorded reason is an unexplained gap."""
    collected = {
        "steady": [100.0, 101.0, 99.0, 100.5, 100.2, 99.8],
        "excursion": [172.7, 172.6, 173.2, 176.8, 172.5, 206.5],
        "wild": [10.0, 100.0, 5.0, 200.0, 8.0, 150.0],
    }

    ceilings, unbudgeted, multiplier = derive_budgets(collected)

    assert set(ceilings) == {"steady"}
    assert multiplier == headroom_multiplier(6, len(ceilings))
    assert "leave-one-out" in unbudgeted["excursion"]
    assert str(MAX_USABLE_CV) in unbudgeted["wild"]


def test_dropping_a_path_loosens_the_bound_on_the_rest_and_still_settles() -> None:
    """The fixed point exists: dropping a path only ever relaxes the correction.

    So the iteration cannot oscillate, and this asserts the settled state rather
    than trusting the loop bound.
    """
    collected = {
        f"path-{index}": [100.0, 101.0, 99.0, 100.5, 100.2, 99.8] for index in range(30)
    }
    collected["excursion"] = [172.7, 172.6, 173.2, 176.8, 172.5, 206.5]

    ceilings, unbudgeted, multiplier = derive_budgets(collected)

    assert set(unbudgeted) == {"excursion"}
    assert multiplier == headroom_multiplier(6, len(ceilings))


def test_a_quiet_path_is_held_tighter_than_the_old_flat_margin_allowed() -> None:
    """The rule tightens where the data is tight, which a flat margin cannot.

    M-DATA.1's replaced margin gave EVERY path at least 17.67% of headroom
    whatever its own spread. The quietest path measured at U1 has a between-run
    CV of 0.0047; holding it to 17.67% would have hidden a threefold larger
    regression than its own noise.
    """
    quiet = [59750.8, 59302.5, 60085.1, 59800.0, 59700.0, 59866.0]

    ceiling = derive_ceiling(quiet, headroom_multiplier(6, 23))

    assert ceiling is not None
    assert ceiling / statistics.fmean(quiet) - 1 < 0.1767


def test_cold_and_warm_degenerates_safely_on_a_single_run() -> None:
    """One observation has nothing to compare against; it must not divide by it."""
    assert cold_and_warm([42.0]) == (42.0, 42.0, 1.0)


def test_every_budget_sits_above_the_measurement_it_was_derived_from() -> None:
    """Recorded in each rationale, so the derivation is auditable from the table.

    Accepts any of the three anchor labels this repository has pinned under.
    ``p95`` is M-PERF.1's, ``cold`` is M-PERF.2's, ``mean`` is M-PERF.3's. The
    property under test is that a ceiling sits above the value it derives from,
    which is true of all three -- the label is metadata, and a budget that
    records no anchor at all records nothing auditable whatever its rule.
    """
    import re

    for budget in BUDGETS:
        match = re.search(r"(?:cold|p95|mean) ([\d.]+)us", budget.rationale)
        assert match, f"{budget.benchmark} does not record the value it derives from"
        assert budget.ceiling_us > float(match.group(1))


# --- the gate stays out of the default suite --------------------------------


def test_no_budget_check_runs_in_the_default_suite() -> None:
    """The gate is opt-in. This module tests its LOGIC, never its timings.

    A default-suite test that measured a duration would add exactly the flake
    surface `contributing.md` §17 warns about — and a quarantined test is worse
    than none.

    Checked by inspecting this module's own signatures rather than by grepping
    its source: the first attempt asserted ``"--benchmark-only" not in source``
    and failed on its own assertion string, which is a test that cannot pass
    rather than a property that holds.
    """
    import inspect
    import sys as _sys

    module = _sys.modules[__name__]
    timed = [
        name
        for name, function in inspect.getmembers(module, inspect.isfunction)
        if name.startswith("test_")
        and "benchmark" in inspect.signature(function).parameters
    ]

    assert not timed, (
        f"these tests take the pytest-benchmark fixture and would time real "
        f"work in the default suite: {timed}"
    )


def test_ci_invocation_matches_the_one_budgets_were_measured_under() -> None:
    """Reuses M-GATE.3's extractor rather than parsing the workflow twice."""
    live = ci_benchmark_invocation()

    assert live, "CI has no benchmark step; the budgets enforce nothing there"
    assert live == BENCHMARK_INVOCATION, (
        f"CI runs {live!r} but the budgets were measured under {BENCHMARK_INVOCATION!r}"
    )


# --- M-GATE.12 U3: several environments, each answering for itself -----------


def _budget(name: str, ceiling: float, environment: str) -> PerformanceBudget:
    """Build a budget for a named environment.

    Args:
        name: The benchmark.
        ceiling: Its ceiling in microseconds.
        environment: The fingerprint it was measured on.

    Returns:
        The budget.
    """
    return PerformanceBudget(
        benchmark=name,
        ceiling_us=ceiling,
        rationale="a fixture budget for the multi-environment selection",
        measured_under=BENCHMARK_INVOCATION,
        environment=environment,
    )


def test_budgets_for_another_environment_are_not_compared(tmp_path: Path) -> None:
    """The guarantee, unchanged: a median from another machine is not evidence.

    M-PERF.1 expressed it by refusing when ANY budget carried a foreign
    fingerprint. That was right while one machine existed and became a permanent
    red the moment CI ran. The rule is now a SELECTION, and this asserts the
    selection is empty rather than lenient.
    """
    report = _report(tmp_path / "r.json", {"test_bar_construction_baseline": 1.0})

    status = check(
        report, (_budget("test_bar_construction_baseline", 5.0, "Elsewhere"),)
    )

    assert status == 2


def test_only_this_machine_s_budgets_are_applied(tmp_path: Path) -> None:
    """Two environments in one file, and the foreign ceiling is not consulted.

    The foreign budget's ceiling is deliberately one the report would BREACH. If
    selection leaked, this would fail — which is what makes it a measurement of
    the selection rather than of the happy path.
    """
    report = _report(tmp_path / "r.json", {"test_bar_construction_baseline": 4.0})

    status = check(
        report,
        (
            _budget("test_bar_construction_baseline", 1.0, "Elsewhere"),
            _budget("test_bar_construction_baseline", 9.0, environment_fingerprint()),
        ),
    )

    assert status == 0


def test_a_breach_on_this_machine_is_still_caught_beside_a_foreign_budget(
    tmp_path: Path,
) -> None:
    """The control. Selection must not become a way to pass by adding entries."""
    report = _report(tmp_path / "r.json", {"test_bar_construction_baseline": 40.0})

    status = check(
        report,
        (
            _budget("test_bar_construction_baseline", 100.0, "Elsewhere"),
            _budget("test_bar_construction_baseline", 9.0, environment_fingerprint()),
        ),
    )

    assert status == 1


def test_the_environment_flag_prints_the_fingerprint_and_its_parts(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Job 13 prints this before a study so the log carries the fingerprint.

    A derived budget pasted under the wrong environment is the cross-machine
    comparison this gate exists to refuse, arriving by transcription instead.
    """
    monkeypatch.setattr("sys.argv", ["check_performance_budgets.py", "--environment"])

    status = main()
    printed = capsys.readouterr().out

    assert status == 0
    assert f"fingerprint: {environment_fingerprint()}" in printed
    assert "python:" in printed
    assert "system:" in printed


# --- the study table is the evidence, so it is tested like one ---------------


def test_a_non_positive_ceiling_is_refused() -> None:
    """A ceiling of zero would pass every report ever produced."""
    with pytest.raises(ValueError, match="ceiling must be positive"):
        PerformanceBudget(
            "x",
            0.0,
            "why",
            measured_under=BENCHMARK_INVOCATION,
            environment=MEASURED_ON,
        )


def test_a_degenerate_sample_has_no_spread() -> None:
    """One observation, or a nonsensical mean, must not divide by it."""
    assert coefficient_of_variation([5.0]) == 0.0
    assert coefficient_of_variation([0.0, 0.0]) == 0.0


def test_the_study_table_states_the_rule_it_derived_under() -> None:
    """The rule has to survive as a rendered artifact rather than as folklore.

    Amended at M-PERF.3 U2 along with the rule. The multiplier is SOLVED per
    study, so the table prints the value it used -- a table stating a rule the
    run did not apply is worse than one stating none.
    """
    rendered = _render_study({"test_quiet_path": [100.0, 101.0, 99.0, 100.5]})

    assert "ceiling = mean x (1 + k x CV)" in rendered
    assert f"k = {headroom_multiplier(4, 1):.4f}" in rendered
    assert "w/c" in rendered
    assert "loo z" in rendered
    assert "test_quiet_path" in rendered


def test_the_study_table_marks_an_unbudgetable_path_rather_than_omitting_it() -> None:
    """U1.4. An honest gap is recorded; a silently missing row is not a gap.

    ``ledoit_wolf_estimation`` reached CV 0.376 on the developer host at
    M-PERF.2 U2 and was dropped from both environments. It has to appear in the
    table saying so, or the reason for the drop lives only in a commit message.
    """
    rendered = _render_study({"test_wild_path": [10.0, 100.0, 5.0, 200.0, 8.0]})

    assert "UNBUDGETED" in rendered
    assert "test_wild_path" in rendered


def test_the_machine_readable_block_carries_the_full_benchmark_name() -> None:
    """The table truncates at 46 characters; this block must not.

    M-PERF.1 pinned three budgets from truncated names and the gate refused
    rather than silently enforcing 22 of 25. The pinning step prefix-matches
    against these lines, so a truncated name here would reintroduce exactly
    that hazard one layer down.
    """
    long_name = "test_online_single_feature_lookup_on_a_cache_miss_with_a_long_tail"
    assert len(long_name) > 46

    rendered = _render_study({long_name: [100.0, 101.0, 99.0, 100.5]})

    machine_readable = [
        line for line in rendered.splitlines() if line.strip().startswith(long_name)
    ]

    assert machine_readable, "the full name never appears; prefix-matching would fail"
    assert machine_readable[0].count("|") == 2
    assert "between-run CV " in machine_readable[0]
    assert "headroom " in machine_readable[0]
