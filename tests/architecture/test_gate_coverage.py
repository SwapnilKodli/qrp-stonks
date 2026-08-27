"""The completeness gate, and the claim surface it enumerates.

`governance.md` §8.1: a gate never observed to fail on a known-bad input is not a
gate. This module observes ``check_gate_coverage`` failing on each shape it
claims to catch, and pins the enumeration so the surface cannot silently shrink.

The subtle failure is a surface that *shrinks*. Every check here would still pass
over an emptier architecture, reporting complete coverage of less — which is the
vacuous pass this repository has now fixed four times, applied to a completeness
check.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path
from typing import Final

import pytest
from check_gate_coverage import (
    PAIR_COVERAGE_FLOOR,
    pair_coverage,
    uncovered_contracts,
    uncovered_groups,
    unexpressed_architecture_edges,
    unprobed_architecture_edges,
)

from tests.architecture.claim_surface import (
    ARCHITECTURE,
    CONTRACTS,
    SurfaceError,
    architecture_forbidden_edges,
    contracts,
    declared_pairs,
    sibling_groups,
)
from tests.architecture.test_contract_mutations import MUTATION_CASES

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: Measured by M-GATE.4 against architecture.md 3.2 and .importlinter. Pinned so
#: a surface that stops being enumerable fails loudly rather than reporting full
#: coverage of a smaller claim.
EXPECTED_CONTRACTS: Final = 9
EXPECTED_GROUPS: Final = 6
EXPECTED_ARCHITECTURE_EDGES: Final = 5
EXPECTED_PAIRS: Final = 173


# --- the surface is enumerated, and from the right places --------------------


def test_the_surface_comes_from_the_architecture_not_the_tests() -> None:
    """The whole point, asserted structurally.

    A completeness check reading the test file to decide what the tests should
    cover is circular: it would have called the delimiter gap fully covered.
    """
    module = REPO_ROOT / "tests" / "architecture" / "claim_surface.py"
    tree = ast.parse(module.read_text(encoding="utf-8"), filename=str(module))

    imported: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.append(node.module)

    assert imported, "the AST walk found no imports, so this proves nothing"
    assert not [name for name in imported if "test_" in name], (
        f"claim_surface imports {imported}. Deriving the claim surface from the "
        f"tests it checks is circular and would report the delimiter gap as "
        f"fully covered."
    )
    assert ARCHITECTURE.name == "architecture.md"
    assert CONTRACTS.name == ".importlinter"


def test_the_enumeration_matches_what_was_measured() -> None:
    """Pinned counts. A shrinking surface is a quietly weakened claim."""
    assert len(contracts()) == EXPECTED_CONTRACTS
    assert len(sibling_groups()) == EXPECTED_GROUPS
    assert len(architecture_forbidden_edges()) == EXPECTED_ARCHITECTURE_EDGES
    assert len(declared_pairs()) == EXPECTED_PAIRS


def test_every_sibling_group_belongs_to_a_layers_contract() -> None:
    """Only a ``layers`` contract has a ``|`` delimiter to invert."""
    layered = {c.contract_id for c in contracts() if c.kind == "layers"}

    assert layered
    for group in sibling_groups():
        assert group.contract_id in layered
        assert len(group.members) >= 2


def test_an_unreadable_architecture_refuses_rather_than_returning_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A surface parsed from nothing reports complete coverage of nothing.

    Args:
        monkeypatch: Redirects the source file.
        tmp_path: Scratch tree.
    """
    from tests.architecture import claim_surface

    empty = tmp_path / "architecture.md"
    empty.write_text("# no graph here\n", encoding="utf-8")
    monkeypatch.setattr(claim_surface, "ARCHITECTURE", empty)

    with pytest.raises(SurfaceError, match=re.escape("no `-. FORBIDDEN .-x` arrows")):
        claim_surface.architecture_forbidden_edges()


def test_a_truncated_contract_file_refuses(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Nine contracts are declared; parsing three must not read as three.

    Args:
        monkeypatch: Redirects the source file.
        tmp_path: Scratch tree.
    """
    from tests.architecture import claim_surface

    truncated = tmp_path / ".importlinter"
    truncated.write_text(
        "[importlinter:contract:1-x]\nname = 1. x\ntype = forbidden\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(claim_surface, "CONTRACTS", truncated)

    with pytest.raises(SurfaceError, match="nine are declared"):
        claim_surface.contracts()


# --- the gate finds what it claims to ----------------------------------------


def test_the_real_tree_is_fully_covered() -> None:
    """Everything the gate enforces, holding today."""
    assert unexpressed_architecture_edges() == []
    assert unprobed_architecture_edges() == []
    assert uncovered_groups() == []
    assert uncovered_contracts() == []


def test_pair_coverage_has_not_regressed() -> None:
    """A ratchet. Lowering the floor is a weakening, never a fix."""
    covered, total = pair_coverage()

    assert total == EXPECTED_PAIRS
    assert covered >= PAIR_COVERAGE_FLOOR


def test_an_uncovered_group_is_detected(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove every case naming contract 5 and its four groups go uncovered.

    Args:
        monkeypatch: Shrinks the case list the checker reads.
    """
    import check_gate_coverage

    kept = tuple(
        case
        for case in MUTATION_CASES
        if case.contract_id != "5-no-circular-dependencies"
    )
    monkeypatch.setattr(check_gate_coverage, "MUTATION_CASES", kept)

    findings = check_gate_coverage.uncovered_groups()

    assert findings
    assert all("5-no-circular-dependencies" in finding for finding in findings)


def test_an_uncovered_contract_is_detected(monkeypatch: pytest.MonkeyPatch) -> None:
    """A contract nothing names has never been observed to break.

    Args:
        monkeypatch: Shrinks the case list the checker reads.
    """
    import check_gate_coverage

    monkeypatch.setattr(check_gate_coverage, "MUTATION_CASES", MUTATION_CASES[:1])

    assert len(check_gate_coverage.uncovered_contracts()) == EXPECTED_CONTRACTS - 1


def test_an_empty_case_list_refuses_rather_than_passing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Class B, applied to the completeness check itself.

    Args:
        monkeypatch: Empties the case list.
    """
    import check_gate_coverage

    monkeypatch.setattr(check_gate_coverage, "MUTATION_CASES", ())

    assert check_gate_coverage.main() == 2


def test_main_reports_success_on_the_real_tree() -> None:
    """The control. A check that fails on everything blocks every run."""
    import check_gate_coverage

    assert check_gate_coverage.main() == 0


# --- every case is named AND collected ---------------------------------------


def test_every_mutation_case_is_a_collected_test() -> None:
    """A case counted as coverage must actually run.

    The case list is data; pytest parametrises over it. A case whose id pytest
    does not collect is coverage on paper only — the distinction `governance.md`
    §8.1 exists to make.
    """
    finished = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/architecture/test_contract_mutations.py",
            "--collect-only",
            "-q",
            "--no-header",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    collected = finished.stdout

    missing = [
        case.summary for case in MUTATION_CASES if f"[{case.summary}]" not in collected
    ]

    assert not missing, (
        f"these mutation cases are declared but not collected, so they are "
        f"counted as coverage and never run: {missing}"
    )


def test_the_collection_probe_actually_collected_something() -> None:
    """Guard the guard: an empty collection makes the check above vacuous."""
    assert len(MUTATION_CASES) >= 33
