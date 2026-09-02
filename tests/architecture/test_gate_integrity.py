"""Meta-gate: proves the standing verification gates still exist and still block.

governance.md 10 names *verification-gate erosion* as a failure mode of the
tier-based model, with the tripwire "a gate is skipped, disabled, made
non-blocking, or its deliberate-violation probe is removed". Every other gate in
this repository guards the production code. This one guards the gates.

The distinction that makes it worth writing: a deleted gate is loud, but a
*silently weakened* one is not. ``continue-on-error: true`` on a CI step, an
``if: false`` guard, a ``@pytest.mark.skip`` quietly added to a probe, or a
mutation case dropped when a contract is added — each leaves a green build that
enforces less than the build before it. That is the exact shape of the P0 M0.1
delimiter defect (governance.md 8.1), one level up.

What this module can and cannot prove:

    PROBED      the gate is observed to fail on a known-bad input, here, now.
    STRUCTURAL  the gate's presence and blocking status are asserted from the
                CI definition, but its firing is not re-probed here.
    UNVERIFIED  firing is not probed, and the reason is recorded.

``UNVERIFIED`` rows are declared in ``UNPROBED_GATES`` and asserted to be
non-empty and justified, so the gap is *visible in the test output* rather than
implied absent. A fabricated probe would be worse than an honest gap: it would
report coverage this module does not have.
"""

from __future__ import annotations

import ast
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from ._mutation import read_contract_names

REPO_ROOT = Path(__file__).resolve().parents[2]
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
PRE_COMMIT_CONFIG = REPO_ROOT / ".pre-commit-config.yaml"
IMPORTLINTER_CONFIG = REPO_ROOT / ".importlinter"
MUTATION_TEST = REPO_ROOT / "tests" / "architecture" / "test_contract_mutations.py"
MUTATION_HELPER = REPO_ROOT / "tests" / "architecture" / "_mutation.py"

# The two gates authored before the code they guard (CLAUDE.md, "The enforcement
# gates", items 3 and 4). Both were skipped-but-COLLECTED by design: their
# existence ahead of the production code was the point.
#
# **NEITHER IS DEFERRED ANY LONGER.** The no-order-bypasses-Risk guard was
# ACTIVATED at P8.1c, and the anti-deployment guard at M12.A U3, each after
# being observed failing on a violating fixture and passing on real code. The
# table is empty rather than deleted: an empty table is a recorded state that a
# test asserts, where a deleted one is a guarantee that quietly stopped.
DEFERRED_GUARDS: tuple[tuple[str, str], ...] = ()

# The two that WERE deferred, with the milestone each activated at. They must
# now exist, carry NO skip, and still hold a test -- the successor guarantee to
# "stays collected", and the one that catches a live gate being switched off by
# somebody fixing a build.
ACTIVATED_GUARDS = (
    ("test_anti_deployment.py", "M12.A U3"),
    ("test_no_order_bypasses_risk.py", "P8.1c"),
)


@dataclass(frozen=True)
class StandingGate:
    """One standing verification gate and how this module treats it.

    Attributes:
        gate_id: The identifier used in the CI job name.
        description: What the gate enforces, in one line.
        ci_command: A substring that must appear in the invocation named by
            ``via``.
        via: ``"run"`` if CI executes the gate as a shell command, ``"uses"`` if
            a GitHub action invokes it. The distinction matters: searching the
            wrong one silently passes.
    """

    gate_id: str
    description: str
    ci_command: str
    via: str = "run"


# Every gate CI is required to run, as a blocking step. Sourced from
# .github/workflows/ci.yml job names 1-7 and CLAUDE.md "Commands".
STANDING_GATES = (
    StandingGate("1", "ruff lint", "ruff check ."),
    StandingGate("2", "ruff format check", "ruff format --check ."),
    StandingGate("3", "mypy --strict", "mypy --strict"),
    StandingGate("4", "import-linter dependency contracts", "lint-imports"),
    StandingGate("4b", "contract mutation gate", "test_contract_mutations.py"),
    # This module guards the others; it must also guard itself. Without this row
    # the meta-gate could be dropped from CI and every remaining assertion here
    # would simply stop running — silently, and green.
    StandingGate("4c", "gate-integrity meta-test", "test_gate_integrity.py"),
    StandingGate("4d", "tier gating", "scripts/check_tier_gating.py"),
    StandingGate("4e", "critical-path coverage floors", "check_critical_coverage.py"),
    StandingGate("4g", "gate invocation parity", "check_gate_parity.py"),
    StandingGate("4h", "documentation integrity", "check_doc_integrity.py"),
    # The mutation gate proves each contract CAN break. This proves the cases
    # cover the whole surface those contracts claim — the question M-AUDIT.1
    # showed was unasked, when inverting one delimiter left all 26 cases green.
    StandingGate("4i", "gate coverage completeness", "check_gate_coverage.py"),
    # The tier gate demands an ADR when .importlinter CHANGES, and stops looking
    # once the change is merged. This asserts the semantics themselves, every
    # run -- a different guarantee, not a redundant one (M-GATE.5 §T5).
    StandingGate("4j", "contract semantics pin", "check_contract_pin.py"),
    # A gate's reporting path runs only when something is already wrong, so a
    # defect there survives every green run. The `relative_to` class reached
    # FOUR occurrences before this made it mechanical.
    StandingGate("4k", "failure-path hardening", "tests/architecture/test_failure"),
    # An unfailable probe does not merely miss defects -- two of them nearly
    # MANUFACTURED findings at M-GATE.6. Class A covers one sub-case; this
    # covers the phantom patch and the self-substitution.
    StandingGate("4l", "unfailable probes", "tests/architecture/test_unfailable"),
    # skill.md 10 makes VaR's incoherence a risk fact, and governance.md 9 makes
    # the veto non-delegable. The P7.1a guarantee -- that no signature in
    # qrp/risk can express a VaR-bound limit -- is therefore a standing gate in
    # its own right rather than one assertion inside the suite, where a `-k` or a
    # skip would remove it without removing a CI step. M-GATE.7.
    StandingGate("4m", "no VaR-bound limit is representable", "test_var_cannot_bind"),
    # skill.md 11's central claim: look-ahead is impossible because the engine
    # is event-driven, not because a test looks for it. The enumeration of the
    # PyO3 surface and the wall-clock scan ARE that claim, so they get a CI step
    # rather than living inside the suite. P8.1a.
    StandingGate(
        "4n", "the event engine cannot look ahead", "test_event_engine_surface"
    ),
    # architecture.md 12.2 makes golden-master drift a CI failure. The gate
    # verifies across PROCESSES under three hash seeds -- an in-process repeat
    # runs under exactly one seed and cannot catch a dict-iteration dependency,
    # which is how a master that cannot fail gets pinned. P8.1d.
    StandingGate(
        "4o", "the golden master reproduces bit-for-bit", "check_golden_master.py"
    ),
    # skill.md 11: standard k-fold fails in finance because labels overlap in
    # time, and the leak is SILENT. architecture.md 12.2 makes leakage tests a
    # required gate; before M-GATE.8 they ran only inside the suite, where one
    # `-k` removes them without removing a CI step. P8.2 built them, P8.3b
    # registered them.
    StandingGate("4p", "purged folds cannot leak", "test_leakage_gate.py"),
    # architecture.md 7: standard k-fold is not available in the API. The AST
    # walk and the import-surface enumeration are that guarantee, and
    # scikit-learn is in the lockfile so the hazard is present rather than
    # hypothetical. M-GATE.8.
    StandingGate("4q", "plain k-fold is unreachable", "test_kfold_is_unavailable.py"),
    # skill.md 11 (report DSR, not raw Sharpe) and architecture.md 8.1 (only the
    # event-driven tier feeds a DSR/PBO gate). Both are structural in
    # qrp/optimization; a structural guarantee with no CI step of its own is one
    # skip away from not running. M-GATE.8.
    StandingGate(
        "4r", "raw Sharpe cannot reach a verdict", "test_raw_sharpe_cannot_decide.py"
    ),
    # ADR-0010 is a ratified Tier 4 record and its Mermaid diagram is the
    # authority on the order lifecycle. The gate PARSES the diagram and compares
    # it against the code's transition table rather than trusting a
    # transcription -- the P7.1b idiom, which is how ADR-0031's missing edge was
    # found. M-GATE.9.
    StandingGate(
        "4s",
        "the order FSM matches the ratified diagram",
        "test_order_fsm_matches_the_diagram.py",
    ),
    # architecture.md 10.2: reconciliation REPORTS and never resolves. Neither
    # side is authoritative -- our book can be stale and the broker's can be
    # wrong -- so an automatic resolution silently picks a winner over real
    # positions at a real venue. M-GATE.9.
    StandingGate(
        "4t",
        "reconciliation reports and never resolves",
        "tests/execution/test_reconciliation.py",
    ),
    # skill.md 12: benchmark against the ARRIVAL price. VWAP as a benchmark
    # rewards trading when everyone else does, which is the behaviour it should
    # be measuring. The walk enumerates the benchmarking surface and asserts
    # arrival price is the only member. M-GATE.9.
    StandingGate(
        "4u",
        "arrival price is the only execution benchmark",
        "tests/execution/test_algorithms.py",
    ),
    # skill.md 16: one execution abstraction across backtest, paper and live.
    # Contract 2 makes the backtest types unreachable from the composition but
    # cannot fire on a rename; the AST walk covers the shapes a layer contract
    # does not see. M-RUNTIME.1 U1, M-GATE.9.
    StandingGate(
        "4v",
        "the composition is parameterised by its port",
        "test_composition_is_port_parameterised.py",
    ),
    # A statistic computed in qrp/reporting is a second implementation of one
    # that already exists upstream, and the copy a READER sees is the one that
    # goes stale -- so the disagreement reaches a person as a number in a report
    # rather than reaching CI as a failing test. M-RUNTIME.1 U3, M-GATE.9.
    StandingGate(
        "4w",
        "the reporting package computes nothing",
        "test_reporting_computes_nothing.py",
    ),
    # architecture.md 11.1's table is PARSED and compared cell for cell in both
    # directions. The reverse direction is the load-bearing one: it is what stops
    # a monitoring package implementing the easy half of the table and reading as
    # though it covered all of it. M-GATE.9.
    StandingGate(
        "4x",
        "the SLO table matches architecture.md 11.1",
        "tests/monitoring/test_slo.py",
    ),
    # CLAUDE.md gate 3 and a governance.md 9 red line, ACTIVATED at M12.A U3
    # after eight milestones skipped-but-collected. Carried only by `pytest`
    # until M-GATE.10, where one `-k` would have removed a red-line gate without
    # removing a CI step.
    StandingGate(
        "4y",
        "no research-side package writes a registry alias",
        "tests/architecture/test_anti_deployment.py",
    ),
    # architecture.md 18.1: the Learning plane may not write a model or a
    # registry alias. Contract 9 orders packages and cannot see a disposing
    # callable INSIDE one, which is where the failure would live. M-GATE.10.
    StandingGate(
        "4z",
        "the learning plane proposes and never disposes",
        "test_evaluation_proposes_never_disposes.py",
    ),
    # skill.md Core Axiom 6 and tech_stack.md 3.9. A summariser that ranks
    # strategies is a promotion decision wearing prose, and there is no
    # exception for "just the analysis". M-GATE.10.
    StandingGate(
        "4aa",
        "no LLM in the learning plane or the training pipeline",
        "test_no_llm_in_the_learning_plane.py",
    ),
    # ADR-0013 Option B's whole purpose: a plane cut off from qrp.data can still
    # reach the knowability guard. Assessing a strategy on a figure that
    # surfaced afterwards is how a retirement gets justified after the fact.
    # M-GATE.10.
    StandingGate(
        "4ab",
        "the learning plane reads only what was knowable",
        "tests/evaluation/test_retirement.py",
    ),
    # A triple-barrier label timestamped at its event bar is look-ahead by
    # construction, and look-ahead in a TRAINING set is silent -- the model
    # simply scores well. M-GATE.10.
    StandingGate(
        "4ac",
        "a label is knowable only at its touch",
        "tests/ml/test_labelling.py",
    ),
    # skill.md 19.1's delayed-label problem: an outcome surfaces days to weeks
    # after the prediction it resolves. A resolution written back against the
    # prediction's own timestamp reads perfectly and is look-ahead, and every
    # figure computed from it inherits the error silently. M-GATE.11.
    StandingGate(
        "4ad",
        "the learning plane reads only outcomes that had surfaced",
        "tests/evaluation/test_prediction_records.py",
    ),
    # skill.md 14's affordance rule applied to architecture.md 21.2's
    # pre-committed threshold, plus 19.5's sample floor: below it the verdict is
    # UNDECIDED and no comparison is made, because a detector reporting "within
    # criteria" over four events is trusted for a claim it never made.
    # M-GATE.11.
    StandingGate(
        "4ae",
        "a decay threshold cannot be loosened, and undecided is not healthy",
        "tests/learning/test_decay.py",
    ),
    # skill.md 19.4: Kelly consumes probabilities, so an overconfident model
    # over-bets -- 9's whole case for fractional Kelly. The binning is configured
    # with no default because it moves every figure, and the Murphy
    # decomposition separates two forecasters a single Brier score cannot.
    # M-GATE.11.
    StandingGate(
        "4af",
        "calibration is binned by decision, and the decomposition separates",
        "tests/evaluation/test_calibration.py",
    ),
    # Scoring an absent event as an error grades a forecaster on noise. The
    # check also holds the cross-plane seam: contract 9 puts TripleBarrierLabel
    # out of reach of qrp.evaluation, so the agreement between `label == 0` and
    # BarrierTouched.VERTICAL is asserted from outside both planes. M-GATE.11.
    StandingGate(
        "4ag",
        "a vertical close is not a wrong prediction",
        "tests/evaluation/test_attribution.py",
    ),
    # P12.4 U1.4 measured the MLflow client making a full round trip with ZERO
    # interceptions at refuse_network's chokepoint: it uses `requests`, which the
    # fixture does not patch. Widening the fixture is ADR-0027 (Tier 4, Proposed).
    # This closes the exposure from the other side instead, and it only holds if
    # it runs -- inside the suite it would be one `-k` away from not running.
    StandingGate(
        "4ah",
        "no tracking endpoint points outside loopback",
        "tests/architecture/test_tracking_endpoints_are_loopback.py",
    ),
    # roadmap.md P12.4 U2 wrote the platform's first real alias-writing code, in
    # qrp/ml/registry -- which the anti-deployment guard does NOT scan. That gate
    # asks which PACKAGES may write an alias; this asks which ALIAS may be
    # written anywhere, and answers: only challenger. Without it a champion write
    # in the registry would be caught by nothing.
    StandingGate(
        "4ai",
        "no code writes or removes the champion alias",
        "tests/architecture/test_champion_is_unwritable.py",
    ),
    # P12.4 U3 gave check_tier_gating a route by which a boundary file changes
    # without a ratified Tier 3+ ADR. That is only defensible while the route
    # stays narrow, so the four bounds are a standing gate rather than a suite
    # test -- inside the suite they would be one `-k` away from not running.
    StandingGate(
        "4aj",
        "a G1 claim is bounded to a correction of fact",
        "tests/architecture/test_g1_claims.py",
    ),
    # The reversion test G1 claim 0001 cites. governance.md 4.2.1 requires a
    # correction to be demonstrated; for a correction of FACT the demonstration
    # is a test that fails when the correction is reverted. If it stops running,
    # the claim's demonstration stops existing.
    StandingGate(
        "4ak",
        "governance 9.3 states the measured activation points",
        "tests/architecture/test_activation_points_are_factual.py",
    ),
    # P8.3a's GoNoGo has no partial-pass state, no force and no waive. The
    # registry is the obvious place for one to be introduced by accident, and
    # this refusal fires before any network call -- so it holds with no container
    # running and belongs in the gate chain rather than only in the suite.
    StandingGate(
        "4al",
        "a non-advancing verdict cannot be registered",
        "tests/ml/test_registry_client.py",
    ),
    # P12.C U2 gave the learning plane a durable store, and CLAUDE.md's
    # no-latest-read invariant is easy to hold while writing one module and easy
    # to lose in the next. A DEFAULTED asof is the specific hazard: a missing
    # parameter fails loudly, a defaulted one silently answers a different
    # question. Inside the suite it would be one `-k` away from not running.
    #
    # Renumbered 4ai -> 4am at P12.C U4.5: P12.4 merged first and holds 4ai.
    StandingGate(
        "4am",
        "no historical read resolves without an asof",
        "tests/architecture/test_no_latest_read.py",
    ),
    # P12.C U1. The append-only rule on edgelog.kg_edge_events is the Tier 4 half
    # of ADR-0041 and carries architecture.md 20's look-ahead surface. Migration
    # 0006 shipped it as a BEFORE UPDATE OR DELETE trigger and was MEASURED
    # losing the entire log to a TRUNCATE, which a row-level trigger does not
    # fire on. 0007 closed it. Until P12.C no migration test had a standing-gate
    # row at all, so nothing asserted these still exist and still block.
    StandingGate(
        #
        # Renumbered 4aj -> 4an at P12.C U4.5: P12.4 merged first and holds 4aj.
        "4an",
        "the ratified schemas hold at the database level",
        "tests/database/test_schema_p12c.py",
    ),
    # M-CI.2 U2. The first CI run failed four jobs on citations spelled in a case
    # that names no file -- invisible on NTFS, fatal on ext4. This is the only
    # gate in the chain that CANNOT pass vacuously on the developer's machine:
    # it walks directory entries rather than asking Path.exists(), which is the
    # call that hid the defect for the repository's entire history.
    StandingGate(
        "4ao",
        "every citation resolves case-sensitively",
        "tests/architecture/test_citations_resolve_case_sensitively.py",
    ),
    # M-GATE.12 U1. Phase 2 of the tier gate accepted any ratified Tier 3+ ADR
    # present in the diff, so M-CI.2's citation sweep -- which touched 22 of
    # them -- made a change to five constitutions look "carried". Eighth instance
    # of green-while-measuring-nothing, in the gate guarding the constitutions.
    # A carrying record must now DECLARE the path, and that declaration is what
    # this probes, both directions, against a real temporary repository.
    StandingGate(
        "4ap",
        "a carrying ADR declares the boundary it carries",
        "tests/architecture/test_tier_gate_scope.py",
    ),
    # M-BASELINE.1 U1.7. Renumbered 4ao -> 4aq at the merge of main: M-CI.2 and
    # M-GATE.12 landed first and hold 4ao and 4ap. P12.4 U1.3 required every
    # baseline fit to increment P8.3a's trial ledger and could not -- the ledger
    # accepts only a NetReturnSeries, only net_of_cost builds one, and that needs
    # an event-driven run nothing produces from a model. architecture.md 4.15
    # calls an uncounted search SILENT multiple testing, so the mark that breaks
    # the silence is a standing gate rather than a suite test; inside the suite
    # it would be one `-k` away from not running.
    StandingGate(
        "4aq",
        "a baseline search is marked uncounted",
        "tests/architecture/test_baseline_search_is_marked_uncounted.py",
    ),
    # M-BASELINE.1 U2.2. skill.md 6 makes complex ML conditional on beating a
    # parsimonious baseline. The comparison type cannot be built wrongly, but
    # nothing in a type system stops a NEW type carrying a model's returns with
    # no baseline beside it -- that half is this walk.
    StandingGate(
        "4ar",
        "a model result carries its baseline comparison",
        "tests/architecture/test_baseline_comparison_is_required.py",
    ),
    # M-BASELINE.1 U1 (close-out). mypy.ini exempts SciPy and scikit-learn from
    # --strict on a containment claim that named ONE package. qrp/ml made it
    # false and the containment gate fired, correctly. The Founder widened the
    # scope; a widened containment claim is a weaker one, so the invariant it
    # was always standing in for is now mechanical rather than prose. Catches
    # annotations, postponed string annotations, dataclass fields and public
    # aliases, and is observed NOT firing on in-body use -- the usage the
    # exemption exists to permit.
    StandingGate(
        "4as",
        "no untyped numeric reaches a public surface",
        "tests/architecture/test_untyped_numerics_stay_off_surfaces.py",
    ),
    # M-CONV.1 U1. The converter's whole reason for existing is that a
    # prediction stamped at its bar's OPEN is look-ahead by construction and
    # fails no test that is not specifically looking for it. This is that test:
    # knowability as a CHAIN -- bar, feature, prediction, event, fill -- with
    # available_ts a maximum the whole way, plus the determinism proof under a
    # permuted input and the converted-versus-fixture distinction, so a reader
    # can tell which stream produced a number.
    StandingGate(
        "4at",
        "a prediction is knowable as a chain",
        "tests/backtesting/test_conversion.py",
    ),
    # M-CONV.1 U2. skill.md 18's anti-pattern is counting the final experiment
    # and ignoring the search that found it. A grid of C candidates over F folds
    # is C x F looks at the data plus a refit; counting one entry understates the
    # exposure by that factor, in the direction that flatters the result.
    StandingGate(
        "4au",
        "every baseline fit reaches the trial ledger",
        "tests/optimization/test_counting.py",
    ),
    # M-DATA.1 U3. A status code is not evidence of content: the survey found
    # BSE answering HTTP 200 with an HTML error page, which anything trusting
    # the status parses as data. Three shape failures, each observed and each
    # DISTINGUISHABLE by a `kind` field -- a web page, an empty body, half a
    # file -- plus the fixing-time knowability that stops a rate dated D being
    # read at the start of D.
    StandingGate(
        "4av",
        "a market-data response is shape-checked, not trusted",
        "tests/data/market/test_ecb.py",
    ),
    # M-DATA.1 U4. skill.md 11 names survivorship as one of the two biases that
    # flatter every result they touch. The mark is undroppable and has no clean
    # variant, and this walk asserts it reaches the RESULT rather than stopping
    # at the universe -- the number is what gets read and acted on.
    StandingGate(
        "4aw",
        "a survivorship mark travels with the result",
        "tests/architecture/test_survivorship_mark_travels.py",
    ),
    # M-PAPER.1 U2. The Founder ruled paper is the OPERATING MODE, not a stage,
    # so this adapter runs for months without anyone re-reading its wiring. A
    # "we only trade paper" that lived in configuration would decay long before
    # then. This walks the AST of every module in qrp/paper and asserts the live
    # host is not an expression the package can produce -- and it only holds if
    # it runs, which inside the suite is one `-k` away from not happening.
    StandingGate(
        "4ax",
        "qrp.paper cannot name a live venue",
        "tests/architecture/test_paper_cannot_name_a_live_host.py",
    ),
    StandingGate("9", "performance budgets", "check_performance_budgets.py"),
    StandingGate("4f", "coverage data is actually produced", "--cov=qrp"),
    StandingGate("5", "pytest", "uv run pytest"),
    StandingGate("5b", "deferred guards stay collected", "--collect-only"),
    StandingGate("6a", "cargo fmt", "cargo fmt --all --check"),
    StandingGate("6b", "cargo clippy denies warnings", "cargo clippy"),
    StandingGate("6c", "cargo test", "cargo test"),
    StandingGate("7", "maturin wheel build", "PyO3/maturin-action", via="uses"),
)

# Gates whose FIRING this module does not probe, each with the reason. Asserted
# non-empty: an empty table would claim complete probe coverage, which is false.
UNPROBED_GATES = {
    "5": (
        "Probing that pytest fails on a failing test is tautological — it would "
        "assert the test runner runs tests. The gates pytest carries (the "
        "mutation gate, the deferred guards) are probed individually."
    ),
    "6a": "Requires a Rust toolchain, which the Python-only env may not carry.",
    "6b": "Requires a Rust toolchain, which the Python-only env may not carry.",
    "6c": "Requires a Rust toolchain, which the Python-only env may not carry.",
    "7": (
        "maturin build needs a Rust toolchain and produces a wheel; probing it "
        "on known-bad input means breaking the crate, which is not cheap."
    ),
    "gitleaks": (
        "The secret-scanning hook runs in the pre-commit hook environment, not "
        "the pytest environment. Probing it means committing a known-bad "
        "credential fixture; that is deliberately not done here. Its presence "
        "in .pre-commit-config.yaml IS asserted."
    ),
}


def _ci_text() -> str:
    """Return the CI workflow definition as text.

    Returns:
        The full contents of ``.github/workflows/ci.yml``.
    """
    return CI_WORKFLOW.read_text(encoding="utf-8")


def _ci_run_commands() -> str:
    """Return only the shell commands CI actually executes.

    Scanning the whole workflow for a gate's command is not sufficient, and the
    difference is not academic: the first draft of this module did exactly that
    and a deliberate-violation probe caught it. Gutting the ``mypy --strict``
    ``run:`` step still left the string in the *job name* (``3. mypy --strict``),
    so the gate reported present while nothing ran it — the same silently
    permissive shape as the P0 M0.1 delimiter defect (governance.md 8.1).

    Returns:
        The concatenated command text of every ``run:`` step, one per line,
        including the bodies of block scalars (``run: |``).
    """
    commands: list[str] = []
    lines = CI_WORKFLOW.read_text(encoding="utf-8").splitlines()

    index = 0
    while index < len(lines):
        match = re.match(r"^(\s*)-?\s*run:\s*(.*)$", lines[index])
        index += 1
        if match is None:
            continue

        indent, inline = match.group(1), match.group(2).strip()
        if inline not in {"|", ">", "|-", ">-"}:
            commands.append(inline)
            continue

        # Block scalar: consume the more-indented lines that follow.
        while index < len(lines):
            body = lines[index]
            if body.strip() and len(body) - len(body.lstrip()) <= len(indent):
                break
            commands.append(body.strip())
            index += 1

    return "\n".join(commands)


def _ci_action_uses() -> str:
    """Return the action references CI invokes.

    Gate 7 (the wheel build) runs through ``PyO3/maturin-action`` rather than a
    shell command, so a run-command scan alone would report it missing.

    Returns:
        The concatenated ``uses:`` values of every step, one per line.
    """
    text = CI_WORKFLOW.read_text(encoding="utf-8")
    return "\n".join(re.findall(r"^\s*-?\s*uses:\s*(\S+)", text, flags=re.MULTILINE))


def _console_script(name: str) -> str | None:
    """Locate a console script installed alongside the running interpreter.

    Args:
        name: Console-script name, e.g. ``ruff``.

    Returns:
        An absolute path to the executable, or ``None`` if it is not installed.
    """
    bin_dir = Path(sys.executable).parent
    for candidate in (
        bin_dir / name,
        bin_dir / f"{name}.exe",
        bin_dir / "Scripts" / name,
    ):
        if candidate.exists():
            return str(candidate)
    return shutil.which(name)


def test_every_standing_gate_has_a_ci_step() -> None:
    """Each gate in STANDING_GATES is still invoked by the CI workflow.

    Matched against executed commands only, never against job or step names —
    see ``_ci_run_commands`` for the probe that forced this distinction.
    """
    invocations = {"run": _ci_run_commands(), "uses": _ci_action_uses()}
    missing = [
        gate.gate_id
        for gate in STANDING_GATES
        if gate.ci_command not in invocations[gate.via]
    ]

    assert not missing, (
        f"standing gates absent from {CI_WORKFLOW.name}: {missing}. Removing a "
        f"gate from CI is a governance.md 10 tripwire (verification-gate "
        f"erosion), not a Tier 1 cleanup. Re-adding the step is the fix; "
        f"deleting the row from STANDING_GATES is not."
    )


def test_no_ci_step_is_made_non_blocking() -> None:
    """No CI step opts out of failing the build.

    ``continue-on-error: true`` and ``if: false`` both leave a step visible in
    the workflow while removing its power to block. Either is erosion.
    """
    text = _ci_text()

    non_blocking = re.findall(r"continue-on-error:\s*true", text)
    disabled = re.findall(r"if:\s*false", text)

    assert not non_blocking, (
        "a CI step sets continue-on-error: true, so it reports failure without "
        "blocking the merge. governance.md 8.10: weakening a standing gate is "
        "never a Tier 1 or Tier 2 act."
    )
    assert not disabled, "a CI step is guarded by `if: false` and can never run."


def test_every_import_contract_has_a_mutation_case() -> None:
    """Adding a contract without a mutation case leaves it unverified.

    This is the specific hole governance.md 8.1 was written from: a contract can
    report ``KEPT`` while enforcing nothing, and only a deliberate-violation
    probe distinguishes the two.
    """
    assert MUTATION_TEST.exists(), (
        "the contract mutation gate has been deleted. It is the only thing "
        "proving the import-linter contracts enforce anything at all."
    )
    assert MUTATION_HELPER.exists(), (
        "the mutation harness _mutation.py has been deleted; the gate cannot "
        "inject a forbidden edge without it."
    )

    contract_names = read_contract_names(IMPORTLINTER_CONFIG)
    mutation_source = MUTATION_TEST.read_text(encoding="utf-8")

    unreferenced = sorted(
        slug for slug in contract_names if slug not in mutation_source
    )

    assert not unreferenced, (
        f"import-linter contracts with no mutation case: {unreferenced}. Every "
        f"contract must be observed to BREAK on the edge it governs before it "
        f"is trusted (governance.md 8.1)."
    )


def test_no_guard_is_deferred_any_longer() -> None:
    """The table is empty, and its emptiness is a recorded fact.

    A parametrised test over an empty table collects zero cases and disappears
    from the run without failing -- the vacuous shape this repository keeps
    finding. So the emptiness is asserted directly, and the guards that used to
    be in it are asserted present and live below.
    """
    assert DEFERRED_GUARDS == (), (
        f"a guard has been deferred again: {DEFERRED_GUARDS}. Both red-line "
        f"guards were activated on measured evidence; re-deferring one is a "
        f"governance.md 10 tripwire, not a build fix."
    )
    assert ACTIVATED_GUARDS, (
        "ACTIVATED_GUARDS is empty as well, so this module now records nothing "
        "about either red-line guard. The deferred table did not simply become "
        "empty -- its entries moved."
    )


@pytest.mark.parametrize(("filename", "milestone"), ACTIVATED_GUARDS)
def test_activated_guard_is_present_and_carries_no_skip(
    filename: str, milestone: str
) -> None:
    """A former deferred guard still exists, still holds a test, and still runs.

    ``pytest.mark.skip`` kept them collected while they waited. Now that they do
    not wait, the marker's ABSENCE is the guarantee: a gate can be activated and
    then quietly re-skipped by somebody unblocking a build, and that would be
    indistinguishable from a green run.

    Args:
        filename: Guard module under ``tests/architecture/``.
        milestone: The milestone it was activated at.
    """
    path = REPO_ROOT / "tests" / "architecture" / filename
    assert path.exists(), (
        f"{filename} has been deleted. It was activated at {milestone} after "
        f"being observed failing on a violating fixture; deleting it is a "
        f"governance.md 10 tripwire and a forbidden shortcut."
    )

    tree = ast.parse(path.read_text(encoding="utf-8"))
    tests = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    ]
    assert tests, f"{filename} contains no test function; the guard is a shell."

    skipped = [
        node.name
        for node in tests
        for decorator in node.decorator_list
        for named in ast.walk(decorator)
        if isinstance(named, ast.Attribute) and named.attr == "skip"
    ]
    assert not skipped, (
        f"{filename} carries a skip marker again on {skipped}. It was activated "
        f"at {milestone}; re-skipping it switches off a governance.md 9 red-line "
        f"gate while leaving the build green."
    )


def test_ci_asserts_the_deferred_guards_are_collected() -> None:
    """CI itself checks collection, not just this module."""
    assert "tests/architecture --collect-only" in _ci_run_commands(), (
        "CI no longer asserts the deferred guard tests are collected. Without "
        "it, deleting a guard produces a green build."
    )


def test_pre_commit_still_runs_the_four_local_gates() -> None:
    """ruff, mypy, lint-imports and gitleaks are all still wired to pre-commit."""
    text = PRE_COMMIT_CONFIG.read_text(encoding="utf-8")
    required = ("ruff-check", "ruff-format", "mypy", "lint-imports", "gitleaks")
    missing = [hook for hook in required if f"id: {hook}" not in text]

    assert not missing, (
        f"pre-commit hooks removed: {missing}. CLAUDE.md pins these four gates "
        f"to the commit itself so a bypass requires --no-verify, which is a "
        f"forbidden shortcut."
    )


@pytest.mark.skipif(
    _console_script("ruff") is None, reason="ruff is not installed in this env"
)
def test_ruff_gate_fires_on_a_known_bad_input(tmp_path: Path) -> None:
    """Ruff, under this repository's own configuration, rejects a bad file.

    The probe copies ``ruff.toml`` so the *configured* gate is exercised, not
    ruff's defaults — a repository could select so few rules that the gate is
    decorative, and that would pass a defaults-based probe.

    Args:
        tmp_path: pytest-provided scratch directory.
    """
    shutil.copy(REPO_ROOT / "ruff.toml", tmp_path / "ruff.toml")
    bad = tmp_path / "gate_probe_bad.py"
    bad.write_text("import os\n", encoding="utf-8")

    executable = _console_script("ruff")
    assert executable is not None
    result = subprocess.run(
        [executable, "check", str(bad)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
    )

    assert result.returncode != 0, (
        f"ruff accepted a file with an unused import. The lint gate is not "
        f"firing. stdout={result.stdout!r}"
    )
    assert "F401" in result.stdout, (
        f"ruff failed, but not on the expected rule; the probe is no longer "
        f"testing what it claims. stdout={result.stdout!r}"
    )


@pytest.mark.skipif(
    _console_script("mypy") is None, reason="mypy is not installed in this env"
)
def test_mypy_strict_gate_fires_on_a_known_bad_input(tmp_path: Path) -> None:
    """``mypy --strict`` rejects an untyped definition.

    ``--strict`` is passed explicitly, exactly as CI invokes it, so this probes
    the flag the gate depends on rather than the ambient configuration.

    Args:
        tmp_path: pytest-provided scratch directory.
    """
    bad = tmp_path / "gate_probe_untyped.py"
    bad.write_text(
        '"""Probe."""\n\n\ndef identity(value):\n    return value\n', encoding="utf-8"
    )

    executable = _console_script("mypy")
    assert executable is not None
    result = subprocess.run(
        [executable, "--strict", "--no-incremental", str(bad)],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
    )

    assert result.returncode != 0, (
        f"mypy --strict accepted an untyped function definition. The type gate "
        f"is not firing. stdout={result.stdout!r}"
    )
    assert "no-untyped-def" in result.stdout, (
        f"mypy failed for some other reason; the probe no longer tests what it "
        f"claims. stdout={result.stdout!r}"
    )


def test_the_network_guard_is_tree_wide() -> None:
    """The outbound-network guard lives at the test-tree root, not in a package.

    `governance.md` §8.4 claims the default suite makes no outbound call. Until
    ADR-0020 that guard sat in ``tests/intelligence/conftest.py``, so the claim
    held for one package and not the tree — the discipline read as mechanical
    while covering a fraction of what it named. This asserts the scope matches
    the claim.
    """
    root_conftest = REPO_ROOT / "tests" / "conftest.py"
    source = root_conftest.read_text(encoding="utf-8")

    assert "def refuse_network" in source, (
        "the outbound-network guard is no longer defined in tests/conftest.py. "
        "Moving it back into a package silently narrows governance.md 8.4 to "
        "whatever that package covers."
    )
    assert "autouse=True" in source, (
        "refuse_network is no longer autouse, so suites inherit it only by "
        "remembering to request it — which is the failure mode hoisting it fixed."
    )
    assert "LOOPBACK_HOSTS" in source, (
        "the loopback allowance is gone. Without it the MinIO and Redpanda "
        "integration tests cannot reach their local containers, and the guard "
        "would break three passing tests rather than protect anything."
    )


def test_critical_coverage_floors_are_declared_and_sourced() -> None:
    """Every coverage floor names where its commitment came from.

    A floor with no source is an arbitrary number, and arbitrary numbers get
    argued down the first time they are inconvenient.
    """
    checker = REPO_ROOT / "scripts" / "check_critical_coverage.py"
    assert checker.exists(), (
        "the critical-path coverage gate has been deleted. governance.md 8.2 "
        "returns to being convention rather than enforcement."
    )

    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    try:
        from check_critical_coverage import CRITICAL_PATHS
    finally:
        sys.path.pop(0)

    assert CRITICAL_PATHS, "the critical-path table is empty; the gate guards nothing."

    unsourced = [
        critical.prefix
        for critical in CRITICAL_PATHS
        if len(critical.rationale.strip()) < 20
    ]
    assert not unsourced, (
        f"coverage floors with no stated source: {unsourced}. Every floor must "
        f"name the prior commitment it enforces."
    )


def test_tier_gating_parser_is_probed_for_firing() -> None:
    """Gate 4d had no firing probe, and was not declared unprobed either.

    That gap is exactly the shape this module exists to catch: the tier check ran
    on every commit and reported OK, and nothing established that it could report
    anything else. Two real defects lived inside it — prose matching the tier
    pattern, and the inline declaration form being invisible entirely, which left
    two Tier 3 records outside the reversal-cost check.
    """
    probe = REPO_ROOT / "tests" / "architecture" / "test_tier_gating_parsing.py"
    assert probe.exists(), (
        "the tier-gating probe module has been deleted. Gate 4d returns to being "
        "trusted rather than observed (governance.md 8.1)."
    )

    assert "4d" not in UNPROBED_GATES, (
        "gate 4d is declared unprobed while a probe module exists; the two "
        "tables have drifted apart."
    )


def test_the_tier_gate_refuses_an_ambiguous_header() -> None:
    """Observe gate 4d failing, here, rather than trusting the probe module.

    A contradictory header is the known-bad input: guessing between two declared
    tiers is what the parser exists to refuse.
    """
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    try:
        from check_tier_gating import parse_tier
    finally:
        sys.path.pop(0)

    contradictory = "# ADR-9999: Bad\n\n- **Tier:** 2\n- **Tier:** 4\n\n## Context\n"

    with pytest.raises(ValueError, match="more than one tier"):
        parse_tier(contradictory)


def test_the_tier_gate_reads_both_declaration_forms() -> None:
    """Both header forms in the real register must parse.

    The inline form is not cosmetic: ADR-0013 and ADR-0017 use it, and while it
    was unreadable both sat outside every check keyed on tier.
    """
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    try:
        from check_tier_gating import parse_tier, undeclared_tiers
    finally:
        sys.path.pop(0)

    assert parse_tier("# A\n\n- **Tier:** 2\n\n## Context\n") == 2
    assert parse_tier("# A\n\n**Status: Accepted** · **Tier: 3**\n\n## Context\n") == 3
    assert undeclared_tiers() == [], (
        "an ADR in docs/adr/ declares no readable tier. Every record keyed on "
        "tier — the reversal-cost check, and what may authorise a boundary "
        "change — silently skips it."
    )


def test_gate_invocation_parity_is_probed_for_firing() -> None:
    """Gate 4g: every gate must run the same way everywhere.

    Registered so the probe module cannot be deleted silently. Without it, a
    stage running `pytest --cov=qrp` where CI runs
    `pytest --cov=qrp --cov=scripts --cov-branch` reports green -- which is the
    M-GATE.1 defect, and it survived two milestones exactly that way.
    """
    probe = REPO_ROOT / "tests" / "architecture" / "test_gate_invocation_parity.py"
    assert probe.exists(), (
        "the invocation-parity probe has been deleted. A gate invoked two ways "
        "enforces two things, and the weaker one is the one that passes."
    )

    assert "4g" not in UNPROBED_GATES, (
        "gate 4g is declared unprobed while a probe module exists; the two "
        "tables have drifted apart."
    )


def test_every_coverage_floor_records_its_invocation() -> None:
    """A floor without its command is not a measurement of what is enforced.

    governance.md 8.8. Asserted here as well as in the parity suite, because this
    module is the one that guards the other gates.
    """
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    try:
        from check_critical_coverage import (
            COVERAGE_INVOCATION,
            CRITICAL_PATHS,
            ci_coverage_invocation,
        )
    finally:
        sys.path.pop(0)

    assert all(c.measured_under.strip() for c in CRITICAL_PATHS)
    assert ci_coverage_invocation() == COVERAGE_INVOCATION, (
        "CI's coverage invocation no longer matches the one the floors were "
        "measured under; every floor must be re-measured."
    )


def test_performance_budgets_are_probed_for_firing() -> None:
    """Gate 9: budgets derived from measured variance, refusing across machines.

    Registered so the probe module cannot be deleted silently. The gate has three
    distinct ways of lying -- a slow path uncaught, a budget with no measurement
    context, and a comparison across environments that were never comparable --
    and all three are observed failing in the probe module.
    """
    probe = REPO_ROOT / "tests" / "architecture" / "test_performance_budgets.py"
    assert probe.exists(), (
        "the performance-budget probe has been deleted. A recorded benchmark "
        "detects nothing; only a budget does."
    )

    assert "9" not in UNPROBED_GATES, (
        "gate 9 is declared unprobed while a probe module exists; the two "
        "tables have drifted apart."
    )


def test_the_performance_gate_is_opt_in_and_says_so() -> None:
    """It is single-machine and not continuously enforced, and must not imply it.

    governance.md 8.0's failure class is a discipline believed mechanical but
    only conventional. A budget gate that cannot run on CI's machine, presented
    as enforcement, would be exactly that.
    """
    script = REPO_ROOT / "scripts" / "check_performance_budgets.py"
    text = script.read_text(encoding="utf-8")

    assert "OPT-IN AND SINGLE-MACHINE" in text
    assert "NOT CONTINUOUSLY ENFORCED" in text


def test_documentation_integrity_is_probed_for_firing() -> None:
    """Gate 4h: nothing orphaned, no dead reference, no broken ADR link.

    Two documentation defects were caught by hand and none by a gate. Registered
    so the probe module cannot be deleted silently.
    """
    probe = REPO_ROOT / "tests" / "architecture" / "test_doc_integrity.py"
    assert probe.exists(), (
        "the documentation-integrity probe has been deleted. An orphaned page "
        "and a dangling reference both look present and are not."
    )

    assert "4h" not in UNPROBED_GATES


def test_the_dormant_guards_are_probed_for_firing() -> None:
    """Gates 3 and 4 enforce governance.md 9's two red lines.

    Both were collected-and-skipped since Phase 0 and neither had ever been
    observed to fail -- which by 8.1's own definition made them assertions. The
    probes are registered so they cannot be deleted silently, and so a future
    session cannot return the guards to unproven.
    """
    probe = REPO_ROOT / "tests" / "architecture" / "test_dormant_guard_probes.py"
    assert probe.exists(), (
        "the dormant-guard probes have been deleted. Both guards return to "
        "collected-but-unproven, which is where they spent the whole project."
    )

    transports = REPO_ROOT / "tests" / "architecture" / "test_lockfile_transports.py"
    assert transports.exists(), (
        "the lockfile transport audit has been deleted. governance.md 8.4's "
        "stated bound goes back to being untested."
    )


def test_both_dormant_guards_expose_a_vacuity_refusal() -> None:
    """A guard over an empty scope must refuse, not pass.

    Both currently examine ZERO candidates -- twelve docstring-only files give no
    call expressions, and an empty submitters set makes the order assertion
    trivially true. Legitimate today; a silent pass at activation would not be.
    """
    sys.path.insert(0, str(REPO_ROOT))
    try:
        from tests.architecture import (
            test_anti_deployment,
            test_no_order_bypasses_risk,
        )
    finally:
        sys.path.pop(0)

    for module in (test_anti_deployment, test_no_order_bypasses_risk):
        assert hasattr(module, "require_non_vacuous"), module.__name__
        assert hasattr(module, "candidate_count"), module.__name__


def test_unprobed_gates_are_declared_with_a_reason() -> None:
    """The probe-coverage gap is stated, not implied absent.

    governance.md 8.3 requires reporting the actual result rather than a claim
    of success. A meta-gate that silently omitted the gates it cannot probe
    would misreport its own coverage.
    """
    assert UNPROBED_GATES, (
        "UNPROBED_GATES is empty, which claims every standing gate is probed "
        "for firing. That is not true of this module and must not be implied."
    )

    unjustified = sorted(k for k, v in UNPROBED_GATES.items() if len(v.strip()) < 40)
    assert not unjustified, (
        f"unprobed gates without a substantive reason: {unjustified}. 'TODO' or "
        f"'hard' is not a reason."
    )

    known = {gate.gate_id for gate in STANDING_GATES} | {"gitleaks"}
    unknown = sorted(set(UNPROBED_GATES) - known)
    assert not unknown, (
        f"UNPROBED_GATES names gates that are not standing gates: {unknown}. "
        f"The two tables have drifted apart."
    )
