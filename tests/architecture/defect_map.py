"""The defect record, mapped to the mechanism that would catch each recurrence.

`contributing.md` §17: *"Every bug fix ships with a regression test that fails
before the fix. No exceptions."* That rule was written mid-build, so the defects
found before it — and every defect caught in a *specification* rather than in
code — were never audited against it. This is that audit, committed as data
rather than prose so a meta-test can keep it honest.

**Some defects are not mechanisable, and saying so is the correct answer.** An
ADR whose reversal cost was 77% wrong, a cost estimate overstated 37x, a
benchmark that settled a technology choice — those were caught by reading and
reasoning. `governance.md` §8.0 already records four of the nine disciplines as
*"unmechanisable in principle, not merely unimplemented"*. A row reading
:data:`Bucket.NOT_MECHANISABLE` with a reason is a real result; a manufactured
test to fill it would not be.

**Source.** Defects 1-30 were read from ``STONKS.md`` §7, which is present on
disk but **untracked** — so it is the written record, not a reconstruction.
Defects 31-45 are reconstructed from this project's own commits and reports
across M-GATE.1, M-CI.1, M-SEC.1, M-GATE.3, M-PERF.1, M-DOC.1, M-GATE.2 and
M3.0; the written record predates them.

This is a private data module (leading no underscore only because it is imported
by name from the meta-test and the docs generator). It is not a test module.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final


class Bucket(StrEnum):
    """How a defect is protected against recurrence.

    Exactly one applies to each defect. The distinction that matters is between
    COVERED (a named test fails) and STRUCTURAL (the mistake has no
    representation) — the second is stronger and is the house pattern.
    """

    COVERED = "covered"
    STRUCTURAL = "structurally impossible"
    GAP_CHEAP = "gap, cheap"
    GAP_EXPENSIVE = "gap, expensive"
    NOT_MECHANISABLE = "not mechanisable"


class Source(StrEnum):
    """Where the defect entry came from."""

    RECORD = "STONKS.md §7"
    RECONSTRUCTED = "reconstructed from commits and reports"


@dataclass(frozen=True, slots=True)
class Defect:
    """One recorded defect and its recurrence protection.

    Attributes:
        number: Its number in the consolidated record.
        summary: What went wrong, in one line.
        caught_by: The discipline or mechanism that originally found it.
        bucket: How a recurrence is protected against now.
        evidence: A test node id, a structural fact, or the reason no mechanical
            test is possible. **Never blank** — a row asserting coverage without
            naming a test fails the meta-test.
        source: Written record or reconstruction.
    """

    number: int
    summary: str
    caught_by: str
    bucket: Bucket
    evidence: str
    source: Source

    def __post_init__(self) -> None:
        """Refuse a row that cites nothing.

        Raises:
            ValueError: If any field a reader would rely on is blank.
        """
        for field_name in ("summary", "caught_by", "evidence"):
            if not getattr(self, field_name).strip():
                raise ValueError(f"defect {self.number}: {field_name} is blank")


_R: Final = Source.RECORD
_X: Final = Source.RECONSTRUCTED

DEFECTS: Final[tuple[Defect, ...]] = (
    # --- 1-30: read from STONKS.md §7 -------------------------------------
    Defect(
        1,
        "import-linter `:` vs `|` delimiter inverted; two contracts reported "
        "KEPT while enforcing nothing",
        "deliberate-violation probe (8.1)",
        Bucket.COVERED,
        "tests/architecture/test_contract_mutations.py::"
        "test_forbidden_edge_breaks_its_named_contract — asserts the NAMED "
        "contract breaks, which is exactly what an inverted delimiter defeats. "
        "M-AUDIT.1 measured this claim and found it PARTIAL: every "
        "sibling-independence case joined a different group, so inverting "
        "strategies|portfolio|risk in both layers contracts left all 26 cases "
        "green. Cases portfolio-imports-strategies and risk-imports-portfolio "
        "were added and observed to fail under that inversion.",
        _R,
    ),
    Defect(
        2,
        "ArcticDB `as_of` is transaction-time, not valid-time; driving it from "
        "the decision instant made backfills invisible",
        "smoke test + spec challenge (8.6)",
        Bucket.COVERED,
        "tests/data/historical/test_asof_contract.py::"
        "test_tx_asof_defaults_but_asof_does_not",
        _R,
    ),
    Defect(
        3,
        "token bucket reset to zero instead of consuming the reserved token; "
        "20 requests in 0.5s against a 10 req/s SEC ceiling",
        "verbatim self-verification (8.3)",
        Bucket.COVERED,
        "tests/intelligence/filings/test_client.py::"
        "test_twenty_rapid_requests_are_capped_at_ten_per_second",
        _R,
    ),
    Defect(
        4,
        "Hydra `_self_` last in defaults; `env=live` silently resolved to dev values",
        "end-to-end smoke test",
        Bucket.COVERED,
        "tests/config/test_settings.py::test_self_is_the_first_layer_not_the_last",
        _R,
    ),
    Defect(
        5,
        "`available_ts >= event_ts` wrong for scheduled announcements; splits "
        "are announced weeks before the ex-date",
        "test failure + domain reasoning",
        Bucket.COVERED,
        "tests/data/validation/test_schema.py — validate_schema (announcements) "
        "is a distinct entry point from validate_observation",
        _R,
    ),
    Defect(
        6,
        "MinIO URI malformed (`s3://host:port:bucket`); 70-second retry storm "
        "and an opaque error",
        "discharging a 3-milestone-old skip",
        Bucket.COVERED,
        "tests/data/historical/test_minio_integration.py — skips loudly when the "
        "bucket is absent rather than passing",
        _R,
    ),
    Defect(
        7,
        '`"mypy --strict"` matched the CI job NAME; the gate reported present '
        "while nothing ran it",
        "probe M2 failing to fire (8.1)",
        Bucket.COVERED,
        "tests/architecture/test_gate_integrity.py::"
        "test_mypy_strict_gate_fires_on_a_known_bad_input, plus _ci_run_commands "
        "which scans only `run:` steps",
        _R,
    ),
    Defect(
        8,
        "tier-gating check blind to untracked files; `git diff` cannot see them",
        "testing the gate on its own commit",
        Bucket.COVERED,
        "tests/architecture/test_tier_gating_parsing.py::"
        "test_changed_files_sees_untracked_files",
        _R,
    ),
    Defect(
        9,
        "ADR-0020's own reversal-cost field said 13 files; actual was 23 (77% off)",
        "measurement (8.8)",
        Bucket.NOT_MECHANISABLE,
        "check_tier_gating enforces the FORM of a reversal cost, not its truth. "
        "Nothing short of performing the reversal could verify the number, and "
        "the script says so itself. 8.0 records 8.8 as mechanised in form only.",
        _R,
    ),
    Defect(
        10,
        'ADR-0004 claimed a `src/` move touches "every import" (298 statements); '
        "measured cost was 8 lines in 5 files",
        "reversal-cost measurement (8.8)",
        Bucket.NOT_MECHANISABLE,
        "same as defect 9: the hand-wave word list rejects 'every import' by "
        "name, but a wrong COUNT is indistinguishable from a right one without "
        "performing the reversal",
        _R,
    ),
    Defect(
        11,
        "Apache AGE is ~40x slower than plain SQL recursive CTEs (39.3ms vs "
        "0.95ms median, at 1/100th the scale)",
        "deliberate investigation (8.9)",
        Bucket.NOT_MECHANISABLE,
        "8.0 records 8.9 as behavioural. A benchmark that settles a technology "
        "choice is commissioned because someone doubted a premise; no check "
        "generates the doubt.",
        _R,
    ),
    Defect(
        12,
        "no PG17 image carries both AGE and pgvector, but PGDG PACKAGES do",
        "probing packages, not images (8.7)",
        Bucket.NOT_MECHANISABLE,
        "the finding was a reframing of the question. docker/postgres/Dockerfile "
        "now encodes the answer and M3.0 verified both extensions load, but no "
        "check would have produced the insight.",
        _R,
    ),
    Defect(
        13,
        "`StrEnum` members ARE `str`, so an enum branch sat unreachable behind a "
        "string branch",
        "pushing to genuine 100% (8.2)",
        Bucket.COVERED,
        "scripts/check_critical_coverage.py — qrp/core/ is pinned at 100% under "
        "--cov-branch, and an unreachable branch is exactly what branch coverage "
        "reports",
        _R,
    ),
    Defect(
        14,
        "Polars refuses to compare differently-NAMED timezones; an opaque "
        "SchemaError instead of a leakage verdict",
        "new-consumer test",
        Bucket.COVERED,
        "tests/data/validation/test_leakage.py — the guard normalises to UTC "
        "before comparing, exercised by the feature-store consumers",
        _R,
    ),
    Defect(
        15,
        "pandas silently drops timezone on an ArcticDB round-trip",
        "type assertion",
        Bucket.COVERED,
        "tests/data/historical/test_asof_contract.py — round-trip tests assert "
        "tz-awareness survives",
        _R,
    ),
    Defect(
        16,
        "`pl.corr` returns NaN, not null, for a constant column",
        "coverage-to-100%",
        Bucket.COVERED,
        "tests/features/test_registry_and_reporting.py — redundancy reporting is "
        "pinned at 100% (qrp/features/redundancy.py floor)",
        _R,
    ),
    Defect(
        17,
        "real-host literal in a test file, twice in different milestones",
        "zero-network gate (8.4)",
        Bucket.COVERED,
        "tests/architecture/test_gate_integrity.py::test_the_network_guard_is_tree_wide",
        _R,
    ),
    Defect(
        18,
        "`mypy.ini` `files = qrp,tests`; the gate scripts were never type-checked",
        "extending a gate",
        Bucket.COVERED,
        "mypy.ini now reads `files = qrp,tests,scripts`, and "
        "tests/architecture/test_gate_integrity.py::"
        "test_mypy_strict_gate_fires_on_a_known_bad_input proves the gate fires",
        _R,
    ),
    Defect(
        19,
        "LMDB preallocates its map non-sparsely on Windows; ~40 stores exhausted "
        "the disk",
        "full-suite run",
        Bucket.COVERED,
        "CLOSED by M-AUDIT.1. tests/architecture/test_repository_invariants.py::"
        "test_every_lmdb_uri_in_the_test_tree_bounds_its_map scans every LMDB "
        "URI handed to a store and requires a map size; observed failing on an "
        "unbounded fixture. Guarded against vacuity by "
        "tests/architecture/test_repository_invariants.py::"
        "test_the_lmdb_scan_finds_the_stores_it_is_checking.",
        _R,
    ),
    Defect(
        20,
        "§10.1 FSM had no risk-veto edge; a vetoed order was stranded with no "
        "legal transition",
        "transcribing the diagram exactly (8.6)",
        Bucket.COVERED,
        "tests/core/test_order.py::test_every_legal_transition_is_accepted"
        "[VALIDATED-VETOED] and [RISK_APPROVED-VETOED], plus the exhaustive "
        "100-pair matrix",
        _R,
    ),
    Defect(
        21,
        "dedup docstring overclaimed; exact token matching cannot catch rewordings",
        "fixture design",
        Bucket.NOT_MECHANISABLE,
        "an overclaiming docstring is a prose defect. No check compares a "
        "docstring's claim to the algorithm's actual reach.",
        _R,
    ),
    Defect(
        22,
        "fracdiff tau=1e-5 buys 1.8% more memory for a 5x longer window",
        "measurement (8.8)",
        Bucket.NOT_MECHANISABLE,
        "a parameter trade-off surfaced by measuring. The measurement is "
        "recorded; nothing would have prompted it.",
        _R,
    ),
    Defect(
        23,
        "the Tier 3-4 shortlist wrongly listed ADR-0017 as unmeasured",
        "reading ADRs, not summaries (8.7)",
        Bucket.COVERED,
        "tests/architecture/test_doc_integrity.py::"
        "test_the_status_audit_fires_on_a_disagreement — the individual ADR wins "
        "over any derived document",
        _R,
    ),
    Defect(
        24,
        "conversational ADR numbering was wrong; 0003 is ArcticDB licensing, not "
        "the repository layout",
        "reading the index (8.7)",
        Bucket.COVERED,
        "tests/architecture/test_doc_integrity.py::"
        "test_the_reserved_adr_numbers_are_still_unused",
        _R,
    ),
    Defect(
        25,
        "writing `GOVERNANCE.md` on a case-insensitive filesystem would have "
        "destroyed the 37KB review that justified it",
        "filename check",
        Bucket.COVERED,
        "CLOSED by M-AUDIT.1. tests/architecture/test_repository_invariants.py::"
        "test_no_two_tracked_paths_differ_only_by_case sweeps `git ls-files`. "
        "Its detector is exercised against a constructed collision by "
        "tests/architecture/test_repository_invariants.py::"
        "test_the_case_check_detects_a_collision — writing two real colliding "
        "files to observe it would destroy one of them on this filesystem, "
        "which is the defect itself.",
        _R,
    ),
    Defect(
        26,
        "a coverage floor was already red at HEAD; filings/client.py at 97.87% "
        "against a 98.00% floor, while the commit claimed 17 floors green",
        "running the gate instead of trusting the previous report (8.7)",
        Bucket.COVERED,
        "scripts/check_critical_coverage.py runs in CI job 5 and in the "
        "cold-clone harness stage 4e; the floor is now 100.0 and met",
        _R,
    ),
    Defect(
        27,
        "docs/strategy_framework.md was orphaned from the mkdocs nav; "
        "--strict builds anyway, reporting it only at INFO",
        "reading build output rather than its exit code (8.3)",
        Bucket.COVERED,
        "tests/architecture/test_doc_integrity.py::"
        "test_the_orphan_audit_fires_on_an_unlisted_document",
        _R,
    ),
    Defect(
        28,
        "textbook HRP is not permutation-invariant; the same universe in a "
        "different column order gave a 0.61 absolute weight divergence",
        "a Hypothesis property that failed in the full suite and passed in "
        "isolation, chased rather than re-run (8.9)",
        Bucket.COVERED,
        "tests/portfolio/test_properties.py::"
        "test_permuting_the_assets_permutes_the_weights",
        _R,
    ),
    Defect(
        29,
        "check_tier_gating's tier regex matched PROSE; a Tier 2 record "
        "self-reported as Tier 3",
        "the gate refusing a correct change (8.6)",
        Bucket.COVERED,
        "tests/architecture/test_tier_gating_parsing.py::"
        "test_the_old_parser_really_did_misclassify_this_fixture — asserts the "
        "fixture still reproduces the defect, so the regression cannot go stale",
        _R,
    ),
    Defect(
        30,
        "PortfolioConstructorPort and SignalPort presuppose sizing; both take or "
        "return SizedIntent, so neither is implementable before ADR-0024",
        "reading the port before implementing it (8.7)",
        Bucket.NOT_MECHANISABLE,
        "a design-reading finding. No check infers that a port's INPUT TYPE "
        "presupposes an undecided governance question.",
        _R,
    ),
    # --- 31-45: reconstructed from this project's own commits ---------------
    Defect(
        31,
        "a coverage floor pinned under an invocation CI does not use; measured "
        "with a bare --cov against CI's --cov=qrp",
        "the M-CI.1 cold-clone harness, on its first cold run",
        Bucket.STRUCTURAL,
        "CriticalPath requires a keyword-only `measured_under`; blank raises and "
        "omission is a TypeError. A floor without its invocation is "
        "unconstructible. Also covered by "
        "tests/architecture/test_gate_invocation_parity.py::"
        "test_the_recorded_invocation_matches_the_one_ci_runs",
        _X,
    ),
    Defect(
        32,
        "ci.yml measured only `qrp`, so every scripts/ floor was unsatisfiable in CI",
        "the same cold run",
        Bucket.COVERED,
        "tests/architecture/test_gate_invocation_parity.py::"
        "test_ci_coverage_invocation_includes_scripts",
        _X,
    ),
    Defect(
        33,
        "check_gate_parity reported '0 undeclared' having compared an EMPTY "
        "LIST; a prose paragraph broke its extractor",
        "adding prose to CLAUDE.md and re-reading the output (8.3)",
        Bucket.COVERED,
        "tests/architecture/test_gate_invocation_parity.py::"
        "test_main_refuses_when_an_extractor_returns_nothing and "
        "tests/architecture/test_gate_invocation_parity.py::"
        "test_the_extractor_tolerates_prose_before_the_code_fence",
        _X,
    ),
    Defect(
        34,
        "gate names derived by truncating a joined string; `cargo clippy "
        "--all-targets -- -D warnings` became 'cargo clippy warning' and failed "
        "to match its own declaration",
        "running the checker rather than trusting it",
        Bucket.COVERED,
        "tests/architecture/test_gate_invocation_parity.py::"
        "test_gate_names_are_derived_from_shape_not_truncation",
        _X,
    ),
    Defect(
        35,
        "stripping a bare leading `uv` turned `uv sync` into `sync`, so a "
        "declared difference reported as undeclared",
        "the same run",
        Bucket.COVERED,
        "tests/architecture/test_gate_invocation_parity.py::"
        "test_gate_names_are_derived_from_shape_not_truncation — asserts "
        "gate_name(('uv','sync','--locked')) == 'uv sync'",
        _X,
    ),
    Defect(
        36,
        "`cd rust && ...` compared whole, hiding three Rust gates behind one "
        "command so cargo clippy's missing --all-features never surfaced",
        "the same run",
        Bucket.COVERED,
        "tests/architecture/test_gate_invocation_parity.py::"
        "test_the_parity_check_has_sites_to_compare, plus the extractor splitting "
        "on && and dropping `cd`",
        _X,
    ),
    Defect(
        37,
        "BOTH red-line guards passed VACUOUSLY; 12 and 4 files scanned, zero "
        "call expressions and zero ExecutionPort references examined",
        "measuring what each guard examines rather than how many files it opens",
        Bucket.COVERED,
        "tests/architecture/test_dormant_guard_probes.py::"
        "test_the_anti_deployment_guard_is_vacuous_and_the_no_order_guard_is_not"
        ", plus require_non_vacuous() in each guard and its two firing "
        "probes",
        _X,
    ),
    Defect(
        38,
        "the no-order-bypasses-Risk guard discovers by RAW SUBSTRING MATCH over "
        "source text; 'ExecutionPort' in a comment would match",
        "characterising the discovery mechanism (8.7)",
        Bucket.COVERED,
        "CLOSED 2026-08-13 by ADR-0028 option (a), structural AST discovery, "
        "demonstrated under ruling G1 rather than signed. "
        "tests/architecture/test_structural_port_discovery.py proves each of the "
        "four call shapes caught -- direct, injected method, aliased import, "
        "declared attribute -- and each of three prose forms NOT caught, with a "
        "case asserting the old substring rule matched all three so the "
        "strengthening is measured rather than claimed. The gate's activation is "
        "unchanged: require_non_vacuous still refuses the empty scope. Formerly: "
        "changing how a guard discovers violations "
        "changes what it asserts, which is Tier 4 under 8.10, so M-AUDIT.2 "
        "authored docs/adr/0028-no-order-guard-discovery-mechanism.md as "
        "Proposed rather than fixing it. Three options are stated with no "
        "recommendation. The deadline is P7.1, which ADR-0024 unblocks: the "
        "guard is vacuously safe only while the packages are empty. Also "
        "recorded in docs/dormant_guards.md and the guard's own docstring.",
        _X,
    ),
    Defect(
        39,
        "three performance budgets carried benchmark names truncated by the "
        "study table's column width",
        "the budget gate refusing rather than enforcing 22 of 25",
        Bucket.COVERED,
        "tests/architecture/test_performance_budgets.py::"
        "test_a_budgeted_benchmark_missing_from_the_report_is_not_a_pass",
        _X,
    ),
    Defect(
        40,
        "the migration-statement parser truncated at four words, so "
        "`CREATE TABLE IF NOT EXISTS schema_version` lost its own table name",
        "the test failing on a correct migration",
        Bucket.COVERED,
        "tests/database/test_migrations.py::"
        "test_migration_0001_creates_the_ledger_and_both_extensions — now "
        "asserts exactly three CREATE statements",
        _X,
    ),
    Defect(
        41,
        "THE SELF-DEFEATING ASSERTION STRING, three times: a test asserting a "
        "token's absence whose own assertion text contains that token",
        "the test failing on itself, each time",
        Bucket.COVERED,
        "tests/architecture/test_self_defeating_assertions.py — mechanised at "
        "M-AUDIT.1 and proved against all three historical instances",
        _X,
    ),
    Defect(
        42,
        "the cold-clone harness BUILT an isolated environment and never passed "
        "it to subprocess.run; every stage inherited the developer's VIRTUAL_ENV "
        "and warm cache, so cold and warm measured the same thing",
        "the cold cache directory containing zero files",
        Bucket.COVERED,
        "tests/architecture/test_cold_clone_harness.py::"
        "test_a_cold_cache_directory_reaches_the_subprocess — runs a real "
        "subprocess and asserts it sees the configured cache",
        _X,
    ),
    Defect(
        43,
        "Windows cp1252 encoding faults in the harness: subprocess output "
        "undecodable, and a box-drawing character crashed the report WHILE "
        "reporting a failure",
        "the harness crashing on its first real run",
        Bucket.COVERED,
        "CLOSED by M-AUDIT.1 for the decoding half. "
        "tests/architecture/test_cold_clone_harness.py::"
        "test_non_ascii_tool_output_does_not_crash_the_stage emits byte 0x81, "
        "which is UNDEFINED in cp1252; observed raising UnicodeDecodeError when "
        "errors='replace' is removed. A first version emitted a box-drawing "
        "character instead and passed against the reintroduced defect, because "
        "cp1252 decodes it to mojibake without raising. The RENDERING half is "
        "CLOSED by M-GATE.6: the stdout reconfigure was extracted as "
        "verify_cold_clone.force_utf8_stdout(), which pytest could not reach "
        "while it was inline, and "
        "tests/architecture/test_failure_paths.py::"
        "test_force_utf8_stdout_makes_the_report_survivable builds a real "
        "cp1252 TextIOWrapper, asserts a box-drawing character raises on it "
        "unaided, then asserts it does not after the call.",
        _X,
    ),
    Defect(
        44,
        "check_gate_parity paired a harness stage with the FIRST CI command "
        "sharing a head, so `pytest --benchmark-only` was compared against "
        "`pytest --cov=...`",
        "adding the benchmark stage and watching parity fail",
        Bucket.COVERED,
        "tests/architecture/test_gate_invocation_parity.py::"
        "test_a_flag_difference_in_a_harness_stage_is_detected — the matcher now "
        "picks the best token overlap",
        _X,
    ),
    Defect(
        45,
        "the harness's Docker-dependent stage set was pinned at exactly one "
        "entry and silently became three",
        "the pinned-set test failing when M3.0 added two stages",
        Bucket.COVERED,
        "tests/architecture/test_cold_clone_harness.py::"
        "test_exactly_the_container_stages_declare_a_docker_dependency",
        _X,
    ),
    Defect(
        46,
        "a patch onto an attribute the module does not define: "
        "setattr(mod, 'COVERAGE_JSON', ...) when the name is DEFAULT_REPORT, and "
        "'UV_LOCK' when it is PYTHON_LOCK; the gate then ran against the real files",
        "noticing two 'wrong verdict' findings were too convenient (8.3)",
        Bucket.COVERED,
        "tests/architecture/test_unfailable_probes.py::"
        "test_rule_one_catches_the_phantom_patch. setattr on a MISSING name "
        "silently succeeds, so the probe reported on nothing -- and these did not "
        "merely miss a defect, they MANUFACTURED two. Three negative controls "
        "keep the rule narrow: the real attribute, setattr on an object rather "
        "than a module, and monkeypatch.setattr, which already raises.",
        _X,
    ),
    Defect(
        47,
        "an assertion that its own substitution took effect: "
        "assert '\\|' in row.replace('|', '\\|'), which tests str.replace",
        "re-reading an assertion that could not fail",
        Bucket.COVERED,
        "tests/architecture/test_unfailable_probes.py::"
        "test_rule_two_catches_the_self_substitution, with "
        "tests/architecture/test_unfailable_probes.py::"
        "test_rule_two_does_not_flag_a_different_needle as the control -- the "
        "same shape with a needle that was NOT substituted in can genuinely fail.",
        _X,
    ),
    Defect(
        48,
        "three unfailable probes rest on domain facts no static rule sees: "
        "cp1252 decoding box-drawing bytes to mojibake without raising; "
        "isinstance(x, str) under text=True; an import appearing in co_names as "
        "its full dotted string",
        "each caught by reading, after the fact",
        Bucket.NOT_MECHANISABLE,
        "MEASURED, not assumed: mypy --strict --warn-unreachable and "
        "--enable-error-code redundant-expr were both run against a reproduction "
        "of the isinstance shape and neither flagged it, because assert "
        "isinstance is a narrowing construct mypy tolerates by design. The "
        "general catch is mutation testing, priced at M-AUDIT.2: 4,784 covered "
        "statements against a 163 s suite is ~217 hours naive. Priced and NOT "
        "adopted; see docs/unfailable_probes.md.",
        _X,
    ),
)
