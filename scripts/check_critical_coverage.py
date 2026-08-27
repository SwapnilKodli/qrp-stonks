"""Enforce branch-coverage floors on the paths governance.md §8.2 names critical.

§8.2 claims "genuine 100% coverage on critical paths". Until this script existed
that claim was convention, not enforcement: ``pytest-cov`` was installed but no
threshold was configured anywhere, so a regression on money arithmetic or the
order FSM would have been noticed late or not at all. The ADR-0019 audit recorded
the gap; this closes it.

**Why per-path floors and not a repository-wide number.** A blanket
``fail_under=100`` produces coverage theatre: it pressures contributors toward
assertion-free tests that execute lines without checking anything, and it makes
the number the goal rather than the protection. `contributing.md` §17 already
takes the position that coverage is a floor and a gap-finder, never a KPI —
Inozemtseva & Holmes (ICSE 2014) found coverage only weakly predicts suite
effectiveness once suite size is controlled for. So the floors here are narrow
and each one is justified by a prior commitment in the project record.

**Every floor below is a MEASURED value, pinned where it was found.** None was
lowered to make this pass, and none was raised to force work — both would be
`governance.md` §8.8 violations committed by the very script meant to enforce it.

Usage:
    uv run pytest --cov=qrp --cov=scripts --cov-branch --cov-report=json:coverage.json
    uv run python scripts/check_critical_coverage.py [--report coverage.json]

Exit status:
    0  every critical path meets its floor.
    1  a path regressed below its floor.
    2  the report is missing, a critical path matched no files at all, or a
       floor's declared service dependency is absent -- refused, never reported
       as a low number.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPORT = REPO_ROOT / "coverage.json"
CI_WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"

#: The coverage invocation every floor below was measured under.
#:
#: This is not documentation. It is compared against the invocation CI actually
#: runs, and a mismatch FAILS -- because M-GATE.1 pinned a floor measured with a
#: bare ``--cov`` while CI ran ``--cov=qrp``, which does not measure ``scripts/``
#: at all. The floor could not pass in CI and nothing noticed for two milestones,
#: since nothing recorded which command produced the number.
#:
#: Changing CI's coverage flags therefore breaks this check on purpose. That is
#: the point: the floors must be RE-MEASURED under the new invocation, not
#: assumed to carry over.
COVERAGE_INVOCATION = "--cov=qrp --cov=scripts --cov-branch"


@dataclass(frozen=True)
class ServiceDependency:
    """A service a floor's measurement cannot be taken without.

    Coverage floors carried an invocation from M-GATE.3 and nothing else, and
    M-PERF.2 found the half that was missing: some floors are only reachable
    with a container running. `governance.md` §8.8's rule is that **a pinned
    number carries its context**, and for these floors the invocation is only
    half of it -- the same lesson performance budgets learned when they gained
    an environment fingerprint. This is that field, in the same idiom.

    Attributes:
        service: Human name, used in the refusal.
        variable: The environment variable the dependent tests gate on. Presence
            is what is checked -- not reachability. A test that skips on an unset
            variable is what makes the coverage differ, so the variable is the
            thing that actually determines whether the number is comparable.
        provision: The command that supplies it, quoted back in the refusal so
            the reader does not have to go looking.
    """

    service: str
    variable: str
    provision: str

    def available(self) -> bool:
        """Whether this dependency is configured for the current process.

        Returns:
            True when the variable is set to something non-blank.
        """
        return bool(os.environ.get(self.variable, "").strip())


#: The three services floors below depend on. Named once so a floor cites the
#: dependency rather than restating a variable name that could drift from the
#: workflow that sets it.
MLFLOW = ServiceDependency(
    "MLflow",
    "QRP_MLFLOW_URL",
    "docker compose up -d --wait postgres mlflow && "
    "export QRP_MLFLOW_URL=http://localhost:5000",
)
POSTGRES = ServiceDependency(
    "PostgreSQL",
    "QRP_POSTGRES_DSN",
    "docker compose up -d --wait postgres && uv run python scripts/migrate.py && "
    "export QRP_POSTGRES_DSN=...",
)
CLICKHOUSE = ServiceDependency(
    "ClickHouse",
    "QRP_CLICKHOUSE_URL",
    "docker compose up -d --wait clickhouse && "
    "uv run python scripts/migrate_clickhouse.py && export QRP_CLICKHOUSE_URL=...",
)


@dataclass(frozen=True)
class CriticalPath:
    """One path held to a coverage floor.

    Attributes:
        prefix: Repository-relative path, forward-slashed. A directory prefix
            matches every file beneath it; a ``.py`` suffix matches one file.
        floor: Minimum ``percent_covered`` (statements and branches together).
        rationale: Where the commitment comes from. A floor without a source is
            an arbitrary number, and arbitrary numbers get argued away.
        requires: Services whose absence makes this floor unmeasurable. Empty
            for a floor measured offline, which is most of them. **This one does
            default**, unlike ``measured_under`` -- an empty tuple states "this
            number needs nothing", which is a claim, whereas a blank invocation
            states nothing at all.
    """

    prefix: str
    floor: float
    rationale: str
    measured_under: str = field(kw_only=True)
    requires: tuple[ServiceDependency, ...] = field(default=(), kw_only=True)

    def __post_init__(self) -> None:
        """Refuse a floor that does not say how it was measured.

        Raises:
            ValueError: If the invocation is missing or blank. **Not a default.**
                A percentage is meaningless without the command that produced it,
                and M-GATE.1 proved that concretely: a floor pinned at 55% under a
                bare ``--cov`` could not pass under CI's ``--cov=qrp``, and
                nothing noticed for two milestones because nothing recorded which
                invocation the number came from.
        """
        if not self.measured_under.strip():
            raise ValueError(
                f"{self.prefix}: a floor must record the invocation it was "
                f"measured under. A percentage without its command is not a "
                f"measurement of the thing being enforced (governance.md 8.8)."
            )


# Derived from explicit prior commitments in the record, not invented here:
#   ADR-0009      "qrp/core reaches 100%"
#   ADR-0010      "the kernel at 100% branch coverage"
#   ADR-0015      the transport "exercised hermetically and at 100% branch coverage"
#   docs/data_cleaning.md §254  "Branch coverage is 100% on qrp/data/validation
#                                and qrp/data/cleaning"
#   governance-review §7        "money arithmetic, enum branches, comparison/
#                                division paths"
# plus the four knowability-critical modules governance.md §8.2 governs by name:
# rate limiting, dissemination derivation, vintage resolution, knowability.
CRITICAL_PATHS = (
    CriticalPath(
        "qrp/core/",
        100.0,
        "ADR-0009, ADR-0010: the kernel at 100% branch coverage",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/data/validation/",
        100.0,
        "docs/data_cleaning.md: schema, range, freshness and the validation gate",
        measured_under=COVERAGE_INVOCATION,
    ),
    # The floor FOLLOWS the guard. It moved out of qrp/data/validation at
    # roadmap.md P2.5 (ratified ADR-0013 Option B), and a prefix floor left
    # behind would still report 100% -- of the modules that stayed. The guard is
    # the platform's single structural defence against look-ahead, so it keeps
    # the 100% it was measured at, at its new path.
    CriticalPath(
        "qrp/knowability/",
        100.0,
        "docs/data_cleaning.md: the knowability guard, moved by ADR-0013 Option B",
        measured_under=COVERAGE_INVOCATION,
    ),
    # P6.1b, extended by P7.1a. governance.md 9 makes sizing AND the risk veto
    # non-delegable, and skill.md 10 makes Risk of Ruin the master constraint.
    # This is the ONE place the cap and the Kelly fraction are applied and the
    # ONE place a position can be refused, so an uncovered branch here is either
    # a path on which a position is sized by code nothing exercised, or a control
    # that has never been observed binding. The floor stays at a MEASURED 100.0
    # across the seven modules P7.1a leaves in the package.
    CriticalPath(
        "qrp/risk/",
        100.0,
        "ADR-0024 Option C sizing plus the P7.1a control table and veto",
        measured_under=COVERAGE_INVOCATION,
    ),
    # P8.1b. skill.md 11 names cost/impact omission the most common way
    # retail-grade backtests lie, and Core Axiom 1 requires EV net of ALL
    # frictions. An uncovered branch here is a friction that has never been
    # observed being charged -- which is how one gets dropped without the shape
    # of anything changing.
    CriticalPath(
        "qrp/backtesting/",
        100.0,
        "skill.md 11: cost omission is the most common way a backtest lies",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M12.B U2. architecture.md 21.2's decay detection against a threshold
    # committed before deployment. An uncovered branch here is a crossing rule
    # nothing exercised -- and the one that matters most is UNDECIDED, which
    # exists so a detector cannot report "within criteria" over a sample too
    # small to say either way (skill.md 19.5).
    CriticalPath(
        "qrp/learning/",
        100.0,
        "architecture.md 21.2: a pre-committed threshold, and undecided is not healthy",
        measured_under=COVERAGE_INVOCATION,
        requires=(POSTGRES,),
    ),
    # M12.A U2. skill.md 14's retirement criteria, evaluated for the first
    # time. An uncovered branch here is a comparison nothing exercised, and the
    # two that matter most are the refusals: an observation knowable only AFTER
    # the assessment instant, and a proposal that outruns its own evidence.
    # Both are how a retirement gets justified by something nobody checked.
    CriticalPath(
        "qrp/evaluation/",
        100.0,
        "skill.md 14: the pre-committed criteria, assessed and never acted on",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M12.A U1. roadmap.md P12.4 T2's labelling. An uncovered branch here is a
    # barrier path nothing exercised, and the one that matters most is the
    # knowability rule: a label timestamped before its barrier was touched is
    # look-ahead by construction, and look-ahead in a TRAINING set is silent --
    # the model simply scores well.
    CriticalPath(
        "qrp/ml/labelling.py",
        100.0,
        "roadmap.md P12.4 T2: the barriers, and a label knowable only at its touch",
        measured_under=COVERAGE_INVOCATION,
    ),
    # P8.2. architecture.md 12.2 makes leakage tests a required gate and
    # contributing.md 9 permits CPCV or purged/embargoed walk-forward only. An
    # uncovered branch here is a splitting path nothing exercised -- and a
    # splitter that leaks does so silently, which is exactly why skill.md 11
    # calls standard k-fold's failure mode the dangerous one.
    CriticalPath(
        "qrp/ml/validation/",
        100.0,
        "skill.md 11: purging and embargo, whose failure is silent",
        measured_under=COVERAGE_INVOCATION,
    ),
    # P9.1. architecture.md 9.1 makes the Risk Engine's veto authority the thing
    # the runtime invokes around EVERY order, and 10.2 makes idempotency,
    # reconciliation and crash recovery the reliability contract. An uncovered
    # branch here is a path through the order runtime nothing exercised -- and
    # the paths that go wrong here leave real orders at a real venue.
    CriticalPath(
        "qrp/execution/",
        100.0,
        "architecture.md 9.1 and 10.2: every order path, and the recovery from it",
        measured_under=COVERAGE_INVOCATION,
    ),
    # P8.3a, widened by P8.3b to the reality checks, the Monte Carlo, the stress
    # scenarios and the DSR/PBO half of the golden master -- all measured at
    # 100.0 under the same invocation.
    #
    # architecture.md 4.15 makes the trial count a first-class,
    # non-optional output and names the failure it prevents: SILENT multiple
    # testing. contributing.md 9 item 6 gives the arithmetic -- omitting the
    # count inflates the Deflated Sharpe. An uncovered branch here is a path
    # through a go/no-go gate that nothing exercised, and the gate is the last
    # thing between a fitted backtest and capital.
    CriticalPath(
        "qrp/optimization/",
        100.0,
        "architecture.md 4.15: silent multiple testing, and the three go/no-go gates",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M-RUNTIME.1 U3. skill.md 19.3's performance attribution. Both
    # decompositions refuse rather than approximate -- Brinson when the weights
    # do not sum to one, the factor split when an exposure was estimated after
    # the period it explains -- and an uncovered branch here is one of those
    # refusals never exercised. The second is a leakage guard: an in-sample
    # exposure makes the residual absorb the fit and a drawdown then reads as
    # "factor" rather than "alpha decay", which is a reason to keep a book
    # running.
    CriticalPath(
        "qrp/analytics/",
        100.0,
        "skill.md 19.3: the attribution identities, and the in-sample refusal",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M-RUNTIME.1 U3. skill.md 13's panel, rendered. The package computes
    # nothing -- tests/architecture/test_reporting_computes_nothing.py walks its
    # AST -- so every branch here is a rendering branch, and an unexercised one
    # is a section a reader sees that nothing produced in a test.
    CriticalPath(
        "qrp/reporting/",
        100.0,
        "skill.md 13: every figure rendered with its trial count and blind spot",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M-RUNTIME.1 U2. architecture.md 11.1's SLO table and 11.3's escalation.
    # An uncovered branch here is a threshold comparison nothing exercised, and
    # what this package decides is whether somebody is woken up -- a monitor
    # that silently grades every reading HEALTHY is indistinguishable from a
    # healthy system, which is the failure 11.1 exists to prevent.
    CriticalPath(
        "qrp/monitoring/",
        100.0,
        "architecture.md 11.1 and 11.3: the SLO thresholds and the breach records",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/data/cleaning/",
        100.0,
        "docs/data_cleaning.md: non-destructive cleaning",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/data/realtime/",
        100.0,
        "ADR-0015: transport exercised hermetically",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/intelligence/sources.py",
        100.0,
        "the shared rate-limited source layer",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/intelligence/filings/dissemination.py",
        100.0,
        "dissemination derivation — decides available_ts, so it decides leakage",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/intelligence/filings/client.py",
        100.0,
        "MEASURED at 100%, RAISED from a 98.0 floor that no longer held: the run "
        "measured 97.87%, because the note this replaces recorded 98.22% against "
        "a statement count that had since changed. The three lines it excused "
        "(the UrllibFetcher response mapping) are now covered by patching "
        "urlopen, which the autouse refuse_network guard already forbids calling "
        "for real -- so §8.4 is upheld, not traded away. What is asserted is the "
        "mapping that is ours: status and lower-cased headers, HTTPError back "
        "into a response so retry logic keeps one owner, and OSError translated "
        "with its cause kept. The socket beneath remains untested by design.",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/intelligence/macro/vintages.py",
        100.0,
        "ALFRED vintage resolution",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/intelligence/news/knowability.py",
        100.0,
        "the knowability model",
        measured_under=COVERAGE_INVOCATION,
    ),
    # roadmap.md P4.1 requires these two at 100%, and the reason is that both
    # fail SILENTLY. parity.py is the feature layer's leakage boundary — the last
    # place `asof` can leak before every upstream guarantee is void — so an
    # uncovered branch there is a path on which the look-ahead check does not
    # happen and nothing downstream can tell. fracdiff.py decides how far back a
    # window reaches; a wrong branch reads the future and the backtest still
    # reports a Sharpe ratio. Both measured at 100.00% and pinned there.
    CriticalPath(
        "qrp/features/parity.py",
        100.0,
        "P4.1: the feature-layer leakage boundary and available_ts propagation",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/features/transforms/fracdiff.py",
        100.0,
        "P4.1: fractional differentiation's causal window",
        measured_under=COVERAGE_INVOCATION,
    ),
    # The rest of qrp/features. P4.1 required 100% on the two above; the package
    # reached 100% throughout, so these are pinned there — at the MEASURED value,
    # which happens to be 100, not at an aspiration. The first draft of this
    # table pinned several at rounded display figures (90 against a true 89.52),
    # and the gate rejected them: a floor read off a rounded report is an
    # estimate, and governance.md 8.8 does not accept estimates here either.
    CriticalPath(
        "qrp/features/store.py",
        100.0,
        "P4.1: the two-context computation path",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/features/registry.py",
        100.0,
        "P4.1: the parity guarantee",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/features/cache.py",
        100.0,
        "P4.1: the online cache seam",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/features/redundancy.py",
        100.0,
        "P4.1: redundancy reporting",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/features/transforms/bars.py",
        100.0,
        "P4.1: information-driven bars",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/features/transforms/rolling.py",
        100.0,
        "P4.1: causal rolling statistics",
        measured_under=COVERAGE_INVOCATION,
    ),
    # roadmap.md P5.1 pins the registration validator and the lifecycle mapping,
    # for the reason that governed M4.1's leakage boundary: both DECIDE whether
    # something may proceed, so an uncovered branch is a path on which the
    # decision is not made. A validator with an unreached branch has never run on
    # the input it was written for. The package reached 100% throughout, so all
    # three decision-bearing modules are pinned at the measured value.
    # `qrp/strategies/__init__.py` is deliberately NOT pinned: it is re-exports
    # only and decides nothing, so a floor on it would measure import success
    # rather than a decision path and dilute what this list means.
    CriticalPath(
        "qrp/strategies/registry.py",
        100.0,
        "P5.1: the edge_rationale and retirement-criteria registration validator",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/strategies/lifecycle.py",
        100.0,
        "P5.1: the lifecycle transition mapping and the tighten-only criteria",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/strategies/signals.py",
        100.0,
        "P5.1: signal causality and available_ts propagation",
        measured_under=COVERAGE_INVOCATION,
    ),
    # roadmap.md P6.1 M6.1a. Same reasoning as the P5.1 block above: each of
    # these DECIDES whether something may proceed, so an uncovered branch is a
    # path on which the decision has never been made. The covariance validator
    # is the sharpest case -- it is the only thing standing between a raw sample
    # matrix and an allocator, and skill.md 9 names that matrix as the origin of
    # Markowitz's curse. Measured at 100% across the package and pinned there.
    CriticalPath(
        "qrp/portfolio/covariance.py",
        100.0,
        "P6.1a: the estimator gate -- an unshrunk sample covariance cannot be built",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/portfolio/hrp.py",
        100.0,
        "P6.1a: the three HRP stages and the no-inversion allocation path",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/portfolio/weights.py",
        100.0,
        "P6.1a: the allocation invariant and available_ts as max-of-signals",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/portfolio/black_litterman.py",
        100.0,
        "P6.1a: posterior blending, and the required tau and Omega",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M-GATE.1. This floor is LOW and deliberately so; it is pinned at the
    # measured value, which is what this table promises, rather than at a number
    # that would flatter it.
    #
    # 74% is the whole file, measured under CI's own invocation
    # (--cov=qrp --cov=scripts --cov-branch). The original 55% was measured with
    # a bare --cov and was therefore both unsatisfiable in CI (scripts/ was not
    # in scope) and measured against a laxer mode; M-SEC.1 fixed the scope, added
    # tests for the git plumbing, and re-pinned at the measured value.
    #
    # The parsing half -- adr_header, parse_tier,
    # parse_status, validate_reversal_cost, boundary_paths, adr_files,
    # undeclared_tiers -- is fully exercised by
    # tests/architecture/test_tier_gating_parsing.py, and that is the half where
    # both real defects lived: prose matching the tier pattern, and the inline
    # declaration form being unreadable, which left ADR-0013 and ADR-0017 outside
    # every check keyed on tier.
    #
    # The uncovered remainder is now the error branches of main() and the
    # subprocess failure paths. The read-only git plumbing IS tested as of
    # M-SEC.1 -- resolving a base, listing changed files including untracked
    # ones, and the whole main() flow all run harmlessly against the real
    # repository. The earlier claim that they could not be tested without a fake
    # git was wrong: they needed no fake, only to be called.
    #
    # The floor exists to stop the PARSER's coverage regressing. Raise it when
    # the plumbing gets honest tests; never lower it (governance.md 8.10).
    CriticalPath(
        "scripts/check_tier_gating.py",
        75.0,
        "M-GATE.1: the ADR tier and reversal-cost parser, header-scoped",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M-SEC.1. Both scripts are read-lockfile-and-report; the uncovered remainder
    # is argparse plumbing and the subprocess call to the pinned scanner, which
    # needs the network the default suite forbids. The PARSING is what is pinned,
    # and the parsing is where a defect would be silent -- a scan report
    # misparsed into zero findings looks exactly like a clean tree.
    CriticalPath(
        "scripts/generate_sbom.py",
        75.0,
        "M-SEC.1: deterministic SBOM generation from the two lockfiles",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "scripts/scan_dependencies.py",
        60.0,
        "M-SEC.1: advisory-report parsing, severity and fixed-version extraction",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M-GATE.3. The extraction and comparison logic is what is pinned; the
    # uncovered remainder is argparse and the report rendering. A misparse here
    # would report parity that does not hold, which is the failure this whole
    # check exists to prevent -- one layer up from the floors it guards.
    CriticalPath(
        "scripts/check_gate_parity.py",
        70.0,
        "M-GATE.3: gate invocation extraction and token-level comparison",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M-AUDIT.1. The renderer is the only path by which the published defect map
    # can disagree with the enforced one. Pinned high because the failure is
    # silent: a table that renders wrong, or a --check that passes on a stale
    # document, republishes a summary that has stopped matching its source --
    # which is defect 23 in the map this very script's floors help protect.
    CriticalPath(
        "scripts/render_defect_map.py",
        96.0,
        "M-AUDIT.1: defect-map rendering and the staleness refusal",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M-PERF.1. The derivation rule and the environment refusal are what is
    # pinned. A misderived ceiling is a budget that never fires; a refusal that
    # silently passes is a comparison across machines that were never
    # comparable. Both are the "green while measuring nothing" class.
    CriticalPath(
        "scripts/check_performance_budgets.py",
        78.0,
        "M-PERF.1: variance derivation and the environment-mismatch refusal",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M-DOC.1. The four audits are what is pinned. A miswritten extractor here
    # reports a clean sweep of an empty set -- which is how the orphaned page
    # survived a --strict build in the first place, and how this very script
    # briefly reported OK while extracting zero commands from CLAUDE.md.
    CriticalPath(
        "scripts/check_doc_integrity.py",
        75.0,
        "M-DOC.1: orphan, dead-reference, cross-link and status audits; "
        "M-GATE.4 raised this from 72.0 when the inline-link audit closed the "
        "reach gap that let a broken ADR link through",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M-GATE.4. What is pinned is the enumeration and the refusals. A surface
    # that silently shrinks reports full coverage of a smaller claim, and a
    # completeness check is the last place that should be possible -- this gate
    # exists because the mutation gate did exactly that for one sibling group.
    CriticalPath(
        "scripts/check_gate_coverage.py",
        77.0,
        "M-GATE.4: claim-surface enumeration and the uncovered-element refusals",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M-GATE.6. The floors check reads a coverage report it did not write, so a
    # truncated or half-written one is a real state -- a pytest run killed
    # mid-write leaves exactly that. What is pinned is the refusal path: an
    # unparseable report must exit 2 with a message, not a JSONDecodeError
    # traceback that CI reads as a broken tool and retries.
    CriticalPath(
        "scripts/check_critical_coverage.py",
        57.0,
        "M-GATE.6: the unreadable-report refusal and the invocation-mismatch gate",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M-GATE.5. The semantic diff and the ORDERING inside main(): cross-validation
    # runs before --update writes, so re-pinning cannot launder a contract file
    # that has drifted from architecture.md 3.2. A pin taken over a drifted file
    # freezes the drift and reports green for the life of the project, which is
    # the exact trap this gate exists to avoid.
    CriticalPath(
        "scripts/check_contract_pin.py",
        87.0,
        "M-GATE.5: canonical semantic diff, cross-validation, and the "
        "refuse-before-update ordering",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M3.0. The four refusals the runner's correctness rests on -- discovery,
    # vacuity, gap and checksum -- are pure and exercised offline, so they are
    # covered on every run. The uncovered remainder is the apply path and main(),
    # which need a live Postgres; those tests skip when Docker is down, and
    # pinning them would make the floor depend on whether a daemon was running.
    # M-INFRA.1. The store-agnostic half of both runners: discovery, the vacuity
    # refusal, the gap check and the checksum rule. Pure, offline, and exercised
    # by BOTH suites -- so it is pinned where a shared core should be, at 100.
    #
    # This is where M3.0's guarantee now lives. The scripts/migrate.py floor
    # below still reads 55.0 because the PostgreSQL half was re-covered by
    # offline main() tests rather than by moving the number: no floor was
    # lowered, which governance.md 8.10 would make a Tier 4 act.
    CriticalPath(
        "scripts/_migrations.py",
        100.0,
        "M-INFRA.1: the discovery, gap, vacuity and checksum guards both runners share",
        measured_under=COVERAGE_INVOCATION,
    ),
    # M-INFRA.1. ClickHouse DDL is not transactional, so the partial-application
    # refusal is the only thing standing between a half-applied migration and a
    # runner that reports success. An uncovered branch here is a refusal nothing
    # exercised, on the one store that cannot roll back.
    #
    # The uncovered remainder is the HTTP error-translation arm and main()'s
    # argparse tail. The live tests skip when Docker is down, which is why this
    # is pinned at what the CONTAINER-DEPENDENT run measures and CI runs job 11.
    CriticalPath(
        "scripts/migrate_clickhouse.py",
        97.0,
        "M-INFRA.1: intent before apply, and the partial-application refusal",
        measured_under=COVERAGE_INVOCATION,
        requires=(CLICKHOUSE,),
    ),
    # roadmap.md P12.4 U1. Pinned at what CI job 5 MEASURES -- the run with no
    # containers -- not at what this machine measures with MLflow up.
    #
    # That distinction is the whole reason these five are split the way they
    # are. The lineage rules, the scheme refusals and the canonical ordering are
    # pure functions of their inputs and reach 100% with no server, so they are
    # pinned there. `client.py` is the thin shell that genuinely needs one; its
    # remaining lines are exercised by the live tests in the MLflow CI job, and
    # pinning it at the container-dependent number would make this check fail in
    # the job that runs it.
    CriticalPath(
        "qrp/experiment_tracking/tags.py",
        100.0,
        "P12.4: lineage encodes, decodes, and refuses to invent what is absent",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/experiment_tracking/provenance.py",
        100.0,
        "P12.4: skill.md 15's four required fields, and the trial-count floor",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/experiment_tracking/endpoint.py",
        100.0,
        "P12.4: the scheme refusals that make a Databricks endpoint unbuildable",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/experiment_tracking/runs.py",
        100.0,
        "P12.4: canonical ordering, so an identical run is not recorded as new",
        measured_under=COVERAGE_INVOCATION,
    ),
    # Low deliberately, and honest about why: everything testable without a
    # server was moved OUT of this module into tags.py. What remains is the
    # network shell. Same posture as scripts/migrate.py below.
    CriticalPath(
        "qrp/experiment_tracking/client.py",
        40.0,
        "P12.4: the MLflow shell; its logic lives in tags.py at 100%",
        measured_under=COVERAGE_INVOCATION,
        requires=(MLFLOW,),
    ),
    # roadmap.md P12.4 U2. Pinned at what CI job 5 measures -- the run with no
    # containers -- on the same reasoning as the experiment_tracking floors
    # above. aliases.py is four lines and 100% of them matter: it is the module
    # that names the champion alias without ever writing it.
    CriticalPath(
        "qrp/ml/registry/aliases.py",
        100.0,
        "P12.4: the two aliases, and the one this codebase never writes",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/ml/registry/lineage.py",
        100.0,
        "P12.4: skill.md 13's evidence, and the same-study agreement check",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "qrp/ml/registry/verdict.py",
        100.0,
        "P12.4: the Protocol seam to P8.3a's GoNoGo across contract 5",
        measured_under=COVERAGE_INVOCATION,
    ),
    # The non-advancing-verdict refusal fires BEFORE any network call, which is
    # why this is 71 rather than 40: the guarantee that matters most does not
    # need a container. The remainder is the live registry surface, exercised by
    # the MLflow CI job.
    CriticalPath(
        "qrp/ml/registry/client.py",
        71.0,
        "P12.4: a non-advancing verdict cannot be registered, proved offline",
        measured_under=COVERAGE_INVOCATION,
        requires=(MLFLOW,),
    ),
    # roadmap.md P12.4 U3. This module is the ONLY route by which a boundary
    # file changes without a ratified Tier 3+ ADR, so an unexercised branch here
    # is a bound nothing checked -- on the one path that edits a constitution.
    # 100% is the right floor for it and no other number would be defensible.
    CriticalPath(
        "scripts/_g1_claims.py",
        100.0,
        "P12.4: ruling G1's four bounds, each observed refusing and accepting",
        measured_under=COVERAGE_INVOCATION,
    ),
    CriticalPath(
        "scripts/migrate.py",
        55.0,
        "M3.0: migration discovery, gap refusal, vacuity refusal and checksums",
        measured_under=COVERAGE_INVOCATION,
    ),
)


def _normalise(path: str) -> str:
    """Return a forward-slashed repository-relative path.

    Args:
        path: A path key from ``coverage.json``, possibly Windows-separated.

    Returns:
        The same path with forward slashes.
    """
    return path.replace("\\", "/")


def _matches(file_path: str, prefix: str) -> bool:
    """Report whether a measured file falls under a critical path.

    Args:
        file_path: Normalised path of a measured file.
        prefix: The critical path's prefix.

    Returns:
        True if the file is the prefix or lies beneath it.
    """
    return file_path == prefix or file_path.startswith(prefix)


def load_report(path: Path) -> dict[str, float]:
    """Read per-file coverage percentages from a coverage JSON report.

    Args:
        path: Path to ``coverage.json``.

    Returns:
        Normalised file path mapped to its ``percent_covered``.

    Raises:
        FileNotFoundError: If the report does not exist.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        _normalise(name): float(entry["summary"]["percent_covered"])
        for name, entry in data["files"].items()
    }


def evaluate(
    measured: dict[str, float],
) -> tuple[list[str], list[str], list[str]]:
    """Check every critical path against its floor.

    Args:
        measured: Per-file coverage percentages.

    Returns:
        A triple of (failure messages, unmatched-path messages, refusals).
    """
    failures: list[str] = []
    unmatched: list[str] = []
    refusals: list[str] = []

    for critical in CRITICAL_PATHS:
        # REFUSE, do not report a low number. M-PERF.2 U3.
        #
        # `qrp/experiment_tracking/client.py` read 31.48% against a 40% floor and
        # `scripts/migrate_clickhouse.py` 80.98% against 97% -- not because
        # either regressed, but because the run had no MLflow and no ClickHouse
        # and the tests that cover those lines skipped. A number produced that
        # way is not a low measurement. It is a misconfiguration wearing a
        # measurement's clothes, and reporting it as a floor breach sends the
        # reader to profile code that is fine.
        #
        # Exactly the same call as refusing to compare two machines' benchmark
        # medians, and it exits 2 for the same reason: a pass or a fail computed
        # here would mean nothing either way.
        absent = [need for need in critical.requires if not need.available()]
        if absent:
            refusals.append(
                f"  {critical.prefix} (floor {critical.floor:.2f}%) needs "
                + ", ".join(f"{need.service} [${need.variable}]" for need in absent)
                + "\n      "
                + "\n      ".join(need.provision for need in absent)
            )
            continue

        hits = {
            name: percent
            for name, percent in measured.items()
            if _matches(name, critical.prefix)
        }
        if not hits:
            unmatched.append(
                f"  {critical.prefix} matched NO measured file. Either the path "
                f"was renamed or moved, or coverage no longer measures it — in "
                f"both cases this floor silently stopped guarding anything."
            )
            continue

        for name, percent in sorted(hits.items()):
            if percent + 1e-9 < critical.floor:
                failures.append(
                    f"  {name}: {percent:.2f}% < {critical.floor:.2f}% floor\n"
                    f"      ({critical.rationale})"
                )

    return failures, unmatched, refusals


def ci_coverage_invocation() -> str:
    """Return the coverage flags CI actually runs, read from the workflow.

    Read rather than restated: a constant that merely *claimed* to match CI would
    be one more thing that can silently drift, which is the defect this whole
    check exists to close.

    Returns:
        The space-joined ``--cov*`` flags from CI's pytest step, or the empty
        string when the workflow has no coverage run.
    """
    text = CI_WORKFLOW.read_text(encoding="utf-8")
    for line in text.splitlines():
        stripped = line.strip()
        if (
            stripped.startswith("run:")
            and " pytest " in stripped
            and "--cov" in stripped
        ):
            flags = [
                token
                for token in stripped.split()
                if token.startswith("--cov") and not token.startswith("--cov-report")
            ]
            return " ".join(flags)
    return ""


def main() -> int:
    """Run the critical-path coverage check.

    Returns:
        A process exit status.
    """
    parser = argparse.ArgumentParser(
        description="Enforce critical-path coverage floors."
    )
    parser.add_argument(
        "--report", default=str(DEFAULT_REPORT), help="coverage JSON path"
    )
    arguments = parser.parse_args()

    # Phase 0: the floors were measured under a stated invocation. If CI now runs
    # a different one, every number below describes something else and must be
    # re-measured rather than trusted.
    live = ci_coverage_invocation()
    if live and live != COVERAGE_INVOCATION:
        sys.stderr.write(
            "check_critical_coverage: COVERAGE INVOCATION MISMATCH.\n\n"
            f"  floors were measured under: {COVERAGE_INVOCATION}\n"
            f"  CI now runs:                {live}\n\n"
            "  Every floor below is a percentage produced by the first "
            "command. Under a different one they measure something else.\n"
            "  Re-measure and re-pin; do not assume they carry over "
            "(governance.md 8.8).\n"
        )
        return 1

    report = Path(arguments.report)
    if not report.exists():
        sys.stderr.write(
            f"check_critical_coverage: no coverage report at {report}.\n"
            "Run: uv run pytest --cov=qrp --cov-branch "
            "--cov-report=json:coverage.json\n"
            "Refusing to pass without data — a check that measured nothing "
            "proves nothing (governance.md 8.3).\n"
        )
        return 2

    # A report that EXISTS but cannot be parsed is not the same as a missing one,
    # and both are failures. An empty or truncated coverage.json -- a pytest run
    # killed mid-write, a bad merge -- otherwise escaped as a bare
    # JSONDecodeError traceback, which in CI reads as a broken tool rather than
    # as a finding. UnicodeDecodeError and JSONDecodeError are named exactly;
    # broadening the handler would let a real defect through as a clean refusal
    # (M-GATE.6 §0.3).
    try:
        measured = load_report(report)
    except (json.JSONDecodeError, UnicodeDecodeError, KeyError) as error:
        sys.stderr.write(
            f"check_critical_coverage: THE COVERAGE REPORT IS UNREADABLE.\n\n"
            f"  {report}\n"
            f"  {type(error).__name__}: {error}\n\n"
            "  The file exists but is not a coverage report this can parse -- "
            "empty,\n  truncated, or written by a run that did not finish. "
            "Regenerate it:\n\n"
            "    uv run pytest --cov=qrp --cov=scripts --cov-branch "
            "--cov-report=json:coverage.json\n"
        )
        return 2

    failures, unmatched, refusals = evaluate(measured)

    if refusals:
        sys.stderr.write(
            "check_critical_coverage: A FLOOR'S DEPENDENCY IS ABSENT - REFUSING "
            "TO MEASURE.\n\n"
            + "\n".join(refusals)
            + "\n\n  These floors were pinned where the service was running. "
            "Without it the\n  tests covering those lines SKIP, so the number "
            "this run would report is\n  not a low measurement -- it is a "
            "misconfiguration wearing a measurement's\n  clothes, and acting on "
            "it means profiling code that is fine.\n\n  Same call as refusing to "
            "compare benchmark medians across machines\n  (governance.md 8.3). "
            "Provide the dependency, or run the check where it\n  exists. Do not "
            "lower the floor: governance.md 8.10 makes that a Tier 4 act.\n"
        )
        return 2

    if unmatched:
        sys.stderr.write(
            "check_critical_coverage: CRITICAL PATH NO LONGER MEASURED.\n\n"
            + "\n".join(unmatched)
            + "\n"
        )
        return 2

    if failures:
        sys.stderr.write(
            "check_critical_coverage: CRITICAL-PATH COVERAGE REGRESSED.\n\n"
            + "\n".join(failures)
            + "\n\ngovernance.md 8.2 holds these paths at a measured floor. The "
            "floors are pinned where coverage was measured, not aspirational, so "
            "a failure here means a real regression -- add the test rather than "
            "lowering the floor. Lowering it is a Tier 4 act (governance.md "
            "8.10), never a fix.\n"
        )
        return 1

    sys.stdout.write(
        f"check_critical_coverage: {len(CRITICAL_PATHS)} critical paths meet "
        f"their measured floors. OK\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
