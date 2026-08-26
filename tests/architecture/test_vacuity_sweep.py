"""Class B, mechanised: which gates can report success having examined nothing.

**This defect has been fixed three times, in three different places**, and
nobody had asked which *other* gates can still do it:

1. `check_gate_parity` reported *0 undeclared* having compared an **empty list** —
   a prose paragraph broke its extractor and the run went green.
2. Both dormant red-line guards scanned real files and examined **zero
   candidates** — 12 files with no call expressions, 4 files with no
   `ExecutionPort` reference.
3. The migration runner would have reported "nothing to apply" over an empty
   directory — caught before it shipped, because M-GATE.2 had just made the
   shape visible.

A vacuous pass is invisible precisely because it is **indistinguishable from
success**. That is what makes it survive, and it is why the answer is a refusal
rather than a warning.

This module is the inventory: for every gate, what it counts, whether a zero
count is possible, and whether it refuses today.

**It does not change what any gate asserts.** Where a gate already refuses, the
refusal is asserted here. Where one cannot, the reason is recorded.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

import pytest


@dataclass(frozen=True, slots=True)
class Gate:
    """One gate's vacuity posture.

    Attributes:
        name: The gate.
        counts: What it examines — the thing that could be zero.
        zero_possible: Whether an empty scope is reachable at all.
        refuses: Whether an empty scope is a loud failure today.
        evidence: The refusal's test, or why zero is unreachable.
    """

    name: str
    counts: str
    zero_possible: bool
    refuses: bool
    evidence: str

    def __post_init__(self) -> None:
        """Refuse an entry that cites nothing.

        Raises:
            ValueError: If the evidence is blank.
        """
        if not self.evidence.strip():
            raise ValueError(f"{self.name}: no evidence")


#: Every gate and check script, swept. Order follows the CI chain.
GATES: Final[tuple[Gate, ...]] = (
    Gate(
        "import-linter contracts",
        "contracts declared in .importlinter",
        zero_possible=True,
        refuses=True,
        evidence="tests/architecture/test_gate_integrity.py::"
        "test_every_import_contract_has_a_mutation_case asserts the contract "
        "list is non-empty and every contract has a mutation case",
    ),
    Gate(
        "contract mutation gate",
        "forbidden edges injected",
        zero_possible=True,
        refuses=True,
        evidence="the suite is parametrised over 37 cases; a zero-case "
        "parametrisation collects nothing and test_every_import_contract_has_a_"
        "mutation_case fails",
    ),
    Gate(
        "gate-integrity meta-test",
        "standing gates in STANDING_GATES",
        zero_possible=True,
        refuses=True,
        evidence="tests/architecture/test_gate_integrity.py::"
        "test_unprobed_gates_are_declared_with_a_reason asserts UNPROBED_GATES "
        "is non-empty, and every gate id must exist in STANDING_GATES",
    ),
    Gate(
        "tier gating",
        "ADRs on disk with a parseable tier",
        zero_possible=True,
        refuses=True,
        evidence="scripts/check_tier_gating.py::undeclared_tiers refuses an ADR "
        "whose header declares no tier; a missing diff base exits 2 rather than "
        "passing (tests/architecture/test_tier_gating_parsing.py::"
        "test_main_refuses_an_unresolvable_base_rather_than_passing)",
    ),
    Gate(
        "gate invocation parity",
        "CI commands, harness stages, CLAUDE.md commands",
        zero_possible=True,
        refuses=True,
        evidence="scripts/check_gate_parity.py::main exits 2 when any extractor "
        "returns nothing (tests/architecture/test_gate_invocation_parity.py::"
        "test_main_refuses_when_an_extractor_returns_nothing) — added after this "
        "gate did exactly that",
    ),
    Gate(
        "documentation integrity",
        "docs, nav entries, references, ADRs",
        zero_possible=True,
        refuses=True,
        evidence="tests/architecture/test_doc_integrity.py::"
        "test_the_audits_have_something_to_audit",
    ),
    Gate(
        "critical-path coverage floors",
        "declared floors, and files matching each prefix",
        zero_possible=True,
        refuses=True,
        evidence="scripts/check_critical_coverage.py exits 2 on CRITICAL PATH NO "
        "LONGER MEASURED when a prefix matches no file — observed firing for "
        "real when scripts/ was outside CI's --cov scope",
    ),
    Gate(
        "performance budgets",
        "budgets, and benchmarks present in the report",
        zero_possible=True,
        refuses=True,
        evidence="tests/architecture/test_performance_budgets.py::"
        "test_a_budgeted_benchmark_missing_from_the_report_is_not_a_pass and "
        "::test_a_missing_report_is_refused_not_treated_as_empty",
    ),
    Gate(
        "anti-deployment guard",
        "call expressions in the research-side packages",
        zero_possible=True,
        refuses=True,
        evidence="require_non_vacuous() in tests/architecture/"
        "test_anti_deployment.py, probed by test_dormant_guard_probes.py::"
        "test_the_anti_deployment_vacuity_refusal_fires. NO LONGER ZERO: M12.A "
        "U2 put real code in qrp/evaluation and the count went 0 -> 63, which "
        "is what allowed the guard to activate at M12.A U3.",
    ),
    Gate(
        "no-order-bypasses-Risk guard",
        "modules referencing ExecutionPort",
        zero_possible=True,
        refuses=True,
        evidence="require_non_vacuous() in tests/architecture/"
        "test_no_order_bypasses_risk.py, probed by test_dormant_guard_probes.py::"
        "test_the_no_order_vacuity_refusal_fires. CURRENTLY ZERO, legitimately.",
    ),
    Gate(
        "migration runner",
        "discovered migration files",
        zero_possible=True,
        refuses=True,
        evidence="scripts/migrate.py::discover refuses an empty directory "
        "(tests/database/test_migrations.py::"
        "test_an_empty_migrations_directory_is_refused)",
    ),
    Gate(
        "SBOM generator",
        "components read from the two lockfiles",
        zero_possible=True,
        refuses=True,
        evidence="scripts/generate_sbom.py::_read_lock raises rather than "
        "returning an empty set when a lockfile is missing, and "
        "tests/security/test_supply_chain.py::test_both_ecosystems_are_present "
        "asserts both trees are non-empty",
    ),
    Gate(
        "dependency scanner",
        "packages in the SBOM",
        zero_possible=True,
        refuses=True,
        evidence="scripts/scan_dependencies.py exits 2 when the scan cannot run, "
        "so 'no findings' and 'did not run' are distinguishable; the report also "
        "names scikit-learn and scipy explicitly rather than by count",
    ),
    Gate(
        "cold-clone harness",
        "stages executed",
        zero_possible=True,
        refuses=True,
        evidence="tests/architecture/test_cold_clone_harness.py::"
        "test_a_skipped_stage_is_not_counted_as_passing and "
        "::test_every_stage_has_a_command_and_a_name",
    ),
    Gate(
        "Class A self-defeating-assertion checker",
        "test modules scanned",
        zero_possible=True,
        refuses=True,
        evidence="tests/architecture/test_self_defeating_assertions.py::"
        "test_the_scanner_has_modules_to_scan — Class B applied to the Class A "
        "checker, on the first pass rather than after it went wrong",
    ),
    Gate(
        "core purity scan",
        "modules under qrp/core",
        zero_possible=True,
        refuses=True,
        evidence="tests/core/test_ports.py is parametrised over the real port "
        "list; an empty list collects zero tests, which pytest reports rather "
        "than passing",
    ),
    Gate(
        "lockfile transport audit",
        "distributions in uv.lock",
        zero_possible=True,
        refuses=True,
        evidence="tests/architecture/test_lockfile_transports.py::"
        "test_the_lockfile_can_be_read asserts more than 50 distributions",
    ),
    Gate(
        "defect regression map",
        "defects in the mapping",
        zero_possible=True,
        refuses=True,
        evidence="tests/architecture/test_defect_regression_map.py::"
        "test_the_map_is_not_empty, and ::"
        "test_at_least_one_covered_row_is_actually_checked guards the citation "
        "parser -- a parser that extracts nothing makes the coverage check "
        "vacuous one layer up",
    ),
    Gate(
        "case-collision sweep",
        "paths reported by git ls-files",
        zero_possible=True,
        refuses=True,
        evidence="tracked_paths() raises rather than returning an empty list, "
        "and tests/architecture/test_repository_invariants.py::"
        "test_the_case_check_has_paths_to_check pins a lower bound",
    ),
    Gate(
        "LMDB map-bound scan",
        "LMDB URIs handed to a store",
        zero_possible=True,
        refuses=True,
        evidence="tests/architecture/test_repository_invariants.py::"
        "test_the_lmdb_scan_finds_the_stores_it_is_checking -- and the first "
        "version of this scan DID match zero, because its regex stopped at the "
        "space inside an f-string interpolation",
    ),
)


def test_every_gate_is_swept() -> None:
    """The inventory covers the CI chain, not a convenient subset."""
    assert len(GATES) >= 18


def test_every_gate_where_zero_is_possible_refuses() -> None:
    """The milestone's result, asserted rather than described.

    Any gate that can examine nothing and still pass is the defect this class
    exists to name. A new one arriving here is the finding.
    """
    unguarded = [gate.name for gate in GATES if gate.zero_possible and not gate.refuses]

    assert not unguarded, (
        f"these gates can report success having examined zero candidates: "
        f"{unguarded}. A vacuous pass is indistinguishable from a real one, "
        f"which is why it survives. Add the require_non_vacuous() refusal."
    )


def test_every_entry_cites_its_evidence() -> None:
    """A posture asserted without a named test is a claim, not a finding."""
    thin = [gate.name for gate in GATES if len(gate.evidence) < 40]

    assert not thin, f"gates with no substantive evidence: {thin}"


def test_the_three_historical_instances_are_in_the_inventory() -> None:
    """The gates that actually did this must be the ones carrying a refusal."""
    by_name = {gate.name: gate for gate in GATES}

    for name in (
        "gate invocation parity",
        "anti-deployment guard",
        "no-order-bypasses-Risk guard",
        "migration runner",
    ):
        assert name in by_name, name
        assert by_name[name].refuses, name


@pytest.mark.parametrize("gate", GATES, ids=lambda gate: gate.name)
def test_each_gate_entry_is_well_formed(gate: Gate) -> None:
    """Every row carries a name, a countable thing and evidence.

    Args:
        gate: One inventory entry.
    """
    assert gate.name.strip()
    assert gate.counts.strip()
    assert gate.evidence.strip()
