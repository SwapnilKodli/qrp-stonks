"""Proves every import-linter contract fails, by name, on the edge it governs.

``lint-imports`` reporting "9 kept, 0 broken" only means no violation exists
today. It does not mean the contracts would catch one. During ROADMAP.md P0 M0.1
two contracts were authored with ``:`` (which *permits* sibling imports) where
``|`` (independent) was meant; both reported ``KEPT`` while enforcing nothing, and
only a hand-injected violation exposed them.

This module converts that one-off manual probe into a standing gate. For every
forbidden edge in ARCHITECTURE.md 3.2 it injects the import into a disposable copy
of the tree and asserts the **named** contract responsible reports ``BROKEN``.

Asserting only a non-zero exit code would be insufficient: a single injected
import (``qrp.strategies -> qrp.risk``) breaks four contracts at once, so a coarse
assertion passes even when the contract nominally responsible enforces nothing.
That is precisely the blind spot this suite exists to close.

The negative controls matter equally. An over-restrictive contract blocks
legitimate work in a later milestone, and is discovered late and expensively.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.architecture._mutation import (
    BROKEN,
    KEPT,
    REPO_ROOT,
    LintImportsReportError,
    LintReport,
    MutationCase,
    copy_tree,
    inject_imports,
    parse_report,
    read_contract_names,
    run_lint_imports,
)

EXPECTED_CONTRACT_COUNT = 9

CONTRACT_CORE_PURE = "1-core-imports-nothing-internal"
CONTRACT_INWARD = "2-dependencies-point-inward"
CONTRACT_STRATEGIES = "3-strategies-may-not-import-risk-or-execution"
CONTRACT_NO_CYCLES = "5-no-circular-dependencies"
CONTRACT_RISK_ISOLATED = "6-risk-isolated-from-strategy-paths"
CONTRACT_INTEL_KNOWLEDGE = "7-intelligence-and-knowledge-import-only-core-and-data"
CONTRACT_ADAPTERS = "4-domain-never-imports-an-adapter"
CONTRACT_RESEARCH_PLANE = "8-production-must-not-depend-on-the-learning-plane"
CONTRACT_LEARNING_INWARD = "9-learning-plane-imports-only-core-and-itself"


# Every forbidden edge from ARCHITECTURE.md 3.2. Cases 10-16 defend contract 8,
# the software encoding of skill.md Core Axiom 6 and 18: the production system
# never modifies itself directly. A silently-permissive contract 8 would leave the
# platform's central guarantee unenforced while CI displayed green.
MUTATION_CASES: tuple[MutationCase, ...] = (
    MutationCase(
        rule=1,
        edges=(("core", "qrp.data"),),
        contract_id=CONTRACT_CORE_PURE,
        summary="core-imports-data",
    ),
    MutationCase(
        rule=1,
        edges=(("core", "qrp.features"),),
        contract_id=CONTRACT_CORE_PURE,
        summary="core-imports-features",
    ),
    # A submodule of core, not just its __init__. ROADMAP.md P1.1 populated
    # qrp/core with real modules including the ports subpackage, so this edge
    # became expressible for the first time. It matters because ports are where a
    # concrete adapter type would most plausibly be imported by mistake.
    MutationCase(
        rule=1,
        edges=(("core.ports", "qrp.execution"),),
        contract_id=CONTRACT_CORE_PURE,
        summary="core-ports-imports-execution",
    ),
    MutationCase(
        rule=3,
        edges=(("strategies", "qrp.risk"),),
        contract_id=CONTRACT_STRATEGIES,
        summary="strategies-imports-risk",
    ),
    MutationCase(
        rule=3,
        edges=(("strategies", "qrp.execution"),),
        contract_id=CONTRACT_STRATEGIES,
        summary="strategies-imports-execution",
    ),
    MutationCase(
        rule=2,
        edges=(("portfolio", "qrp.execution"),),
        contract_id=CONTRACT_INWARD,
        summary="portfolio-imports-execution",
    ),
    MutationCase(
        rule=2,
        edges=(("features", "qrp.ml"),),
        contract_id=CONTRACT_INWARD,
        summary="features-imports-ml",
    ),
    MutationCase(
        rule=6,
        edges=(("risk", "qrp.strategies"),),
        contract_id=CONTRACT_RISK_ISOLATED,
        summary="risk-imports-strategies",
    ),
    MutationCase(
        rule=7,
        edges=(("intelligence", "qrp.features"),),
        contract_id=CONTRACT_INTEL_KNOWLEDGE,
        summary="intelligence-imports-features",
    ),
    MutationCase(
        rule=7,
        edges=(("knowledge", "qrp.strategies"),),
        contract_id=CONTRACT_INTEL_KNOWLEDGE,
        summary="knowledge-imports-strategies",
    ),
    MutationCase(
        rule=8,
        edges=(("strategies", "qrp.learning"),),
        contract_id=CONTRACT_RESEARCH_PLANE,
        summary="strategies-imports-learning",
    ),
    MutationCase(
        rule=8,
        edges=(("strategies", "qrp.evaluation"),),
        contract_id=CONTRACT_RESEARCH_PLANE,
        summary="strategies-imports-evaluation",
    ),
    MutationCase(
        rule=8,
        edges=(("strategies", "qrp.research_memory"),),
        contract_id=CONTRACT_RESEARCH_PLANE,
        summary="strategies-imports-research-memory",
    ),
    MutationCase(
        rule=8,
        edges=(("risk", "qrp.learning"),),
        contract_id=CONTRACT_RESEARCH_PLANE,
        summary="risk-imports-learning",
    ),
    MutationCase(
        rule=8,
        edges=(("execution", "qrp.learning"),),
        contract_id=CONTRACT_RESEARCH_PLANE,
        summary="execution-imports-learning",
    ),
    MutationCase(
        rule=8,
        edges=(("live", "qrp.learning"),),
        contract_id=CONTRACT_RESEARCH_PLANE,
        summary="live-imports-learning",
    ),
    MutationCase(
        rule=8,
        edges=(("paper", "qrp.research_memory"),),
        contract_id=CONTRACT_RESEARCH_PLANE,
        summary="paper-imports-research-memory",
    ),
    # A genuine two-package cycle: data imports features (upward, forbidden) while
    # features imports data (downward, permitted). Together they form the cycle
    # that ARCHITECTURE.md 3.2 rule 5 exists to make unrepresentable.
    MutationCase(
        rule=5,
        edges=(("data", "qrp.features"), ("features", "qrp.data")),
        contract_id=CONTRACT_NO_CYCLES,
        summary="data-features-cycle",
    ),
    # --- Sibling-independence cases -------------------------------------------
    # These edges join packages that sit in the SAME layer, so they are caught
    # only by the `|` (independent) delimiter and by nothing else in the contract
    # set. They are the direct regression tests for the P0 M0.1 defect, where `:`
    # was used in place of `|` and the contracts enforced nothing while reporting
    # KEPT. Without these cases, inverting a delimiter would leave this suite
    # green — which would reproduce the very blind spot it exists to close.
    MutationCase(
        rule=2,
        edges=(("live", "qrp.paper"),),
        contract_id=CONTRACT_INWARD,
        summary="live-imports-paper",
    ),
    MutationCase(
        rule=5,
        edges=(("intelligence", "qrp.knowledge"),),
        contract_id=CONTRACT_NO_CYCLES,
        summary="intelligence-imports-knowledge",
    ),
    MutationCase(
        rule=5,
        edges=(("dashboard", "qrp.reporting"),),
        contract_id=CONTRACT_NO_CYCLES,
        summary="dashboard-imports-reporting",
    ),
    MutationCase(
        rule=6,
        edges=(("portfolio", "qrp.risk"),),
        contract_id=CONTRACT_RISK_ISOLATED,
        summary="portfolio-imports-risk",
    ),
    # The two cases below close a gap found by M-AUDIT.1, and the gap was in the
    # suite's own coverage of the defect it was written for.
    #
    # Every sibling-independence case above joins a DIFFERENT sibling group --
    # live|paper, intelligence|knowledge, dashboard|reporting. None joins
    # strategies|portfolio|risk, which is the group whose delimiter was actually
    # inverted in P0 M0.1. Inverting `|` to `:` in that group, in BOTH layers
    # contracts, was measured to leave all 26 cases green: contract 3 (forbidden)
    # and contract 6 (independence) still fired, so the tree stayed protected,
    # but the two contracts that silently stopped enforcing did so undetected.
    #
    # That is the P0 defect's exact shape -- a contract reporting KEPT while
    # enforcing nothing -- surviving inside the gate built to catch it.
    MutationCase(
        rule=2,
        edges=(("portfolio", "qrp.strategies"),),
        contract_id=CONTRACT_INWARD,
        summary="portfolio-imports-strategies",
    ),
    MutationCase(
        rule=5,
        edges=(("risk", "qrp.portfolio"),),
        contract_id=CONTRACT_NO_CYCLES,
        summary="risk-imports-portfolio",
    ),
    # The five cases below close the rest of that surface, found by M-GATE.4 by
    # enumerating the sibling groups from .importlinter rather than from here.
    #
    # A sibling GROUP is the enforcement unit -- measured, not assumed. A first
    # attempt treated each `a | b` position as separately mutable; import-linter
    # refuses that outright ("Layer cannot have a mixture of independent and
    # non-independent elements"), so a group's delimiter is one setting.
    #
    # Six groups exist across the two layers contracts and one had NO case at
    # all: contract 5's live|paper. `live-imports-paper` above looks like it
    # covers that relationship, but it names contract 2 -- so the same package
    # pair was probed against one contract and not the other, and contract 5's
    # delimiter had never been observed to do anything. The remaining four cases
    # give every member of every group a case naming its own contract, so a
    # member silently dropped from a group is visible too.
    MutationCase(
        rule=2,
        edges=(("portfolio", "qrp.risk"),),
        contract_id=CONTRACT_INWARD,
        summary="portfolio-imports-risk-inward",
    ),
    MutationCase(
        rule=5,
        edges=(("reporting", "qrp.monitoring"),),
        contract_id=CONTRACT_NO_CYCLES,
        summary="reporting-imports-monitoring",
    ),
    MutationCase(
        rule=5,
        edges=(("monitoring", "qrp.analytics"),),
        contract_id=CONTRACT_NO_CYCLES,
        summary="monitoring-imports-analytics",
    ),
    MutationCase(
        rule=5,
        edges=(("paper", "qrp.live"),),
        contract_id=CONTRACT_NO_CYCLES,
        summary="paper-imports-live",
    ),
    MutationCase(
        rule=5,
        edges=(("strategies", "qrp.portfolio"),),
        contract_id=CONTRACT_NO_CYCLES,
        summary="strategies-imports-portfolio",
    ),
    # --- The knowability package (ROADMAP.md P2.5, ratified ADR-0013 Option B) --
    #
    # The guard moved out of qrp.data so the learning plane could reach it
    # without contract 9 being weakened. The move is only safe while the
    # DIRECTION holds: qrp.knowability imports core and third-party ONLY.
    #
    # ADR-0013's Consequences put it as "validation knows nothing about storage".
    # An import back into qrp.data would recreate exactly the coupling the move
    # exists to remove, and it would do so silently -- nothing about a
    # knowability module importing a storage module looks wrong from the outside.
    #
    # knowability sits immediately above core, so the edge is UPWARD and breaks
    # both layers contracts. Each is named separately: M-AUDIT.1's finding was
    # that a case naming one contract says nothing about another.
    MutationCase(
        rule=2,
        edges=(("knowability", "qrp.data"),),
        contract_id=CONTRACT_INWARD,
        summary="knowability-imports-data",
    ),
    MutationCase(
        rule=5,
        edges=(("knowability", "qrp.data"),),
        contract_id=CONTRACT_NO_CYCLES,
        summary="knowability-imports-data-cycle",
    ),
    # The kernel must not reach the guard either. qrp.knowability was added to
    # contract 1's forbidden list by the same amendment, and an entry with no
    # case is an entry nothing has ever observed enforcing (M-GATE.4).
    MutationCase(
        rule=1,
        edges=(("core", "qrp.knowability"),),
        contract_id=CONTRACT_CORE_PURE,
        summary="core-imports-knowability",
    ),
    # --- Composition-layer cases ----------------------------------------------
    # ROADMAP.md P1.2 added qrp.config, the first package holding real adapters
    # (the OTel logger, the DI container). These edges became expressible with it.
    #
    # The exhaustive layers contract already did its job here: adding qrp.config
    # broke contract 5 until the package was given a declared layer, which is
    # exactly the architecture-drift alarm `exhaustive = True` exists to raise.
    MutationCase(
        rule=1,
        edges=(("core", "qrp.config"),),
        contract_id=CONTRACT_CORE_PURE,
        summary="core-imports-config",
    ),
    # The domain must not reach the container or any adapter it wires. This is
    # what keeps dependency injection from degrading into a service locator.
    MutationCase(
        rule=4,
        edges=(("strategies", "qrp.config"),),
        contract_id=CONTRACT_ADAPTERS,
        summary="strategies-imports-config",
    ),
    MutationCase(
        rule=2,
        edges=(("config", "qrp.strategies"),),
        contract_id=CONTRACT_INWARD,
        summary="config-imports-strategies",
    ),
    MutationCase(
        rule=8,
        edges=(("learning", "qrp.config"),),
        contract_id=CONTRACT_LEARNING_INWARD,
        summary="learning-imports-config",
    ),
)

# Imports the architecture explicitly permits. These guard against the opposite
# failure: a contract so restrictive it blocks legitimate work in a later phase.
PERMITTED_EDGES: tuple[tuple[str, str], ...] = (
    ("features", "qrp.core"),
    ("strategies", "qrp.core"),
    ("intelligence", "qrp.data"),
    ("learning", "qrp.research_memory"),
    ("backtesting", "qrp.execution"),
)


@pytest.fixture(scope="session")
def contract_names() -> dict[str, str]:
    """Contract identifier mapped to the name ``lint-imports`` reports."""
    return read_contract_names()


def _run_against_copy(
    tmp_path: Path,
    names: dict[str, str],
    edges: tuple[tuple[str, str], ...],
) -> LintReport:
    """Copy the tree, inject the given edges, and lint the copy.

    Args:
        tmp_path: pytest-provided scratch directory.
        names: Contract identifier to name mapping.
        edges: Imports to inject; empty for an unmutated baseline.

    Returns:
        The parsed report for the copied tree.
    """
    tree = copy_tree(tmp_path / "mutant")
    if edges:
        inject_imports(tree, edges)
    return run_lint_imports(tree, list(names.values()))


def test_baseline_unmutated_copy_keeps_every_contract(
    tmp_path: Path, contract_names: dict[str, str]
) -> None:
    """A pristine copy must report 9 kept and 0 broken.

    Ordered first deliberately: if the harness cannot reproduce a clean run, every
    other result in this module is meaningless.
    """
    report = _run_against_copy(tmp_path, contract_names, ())

    assert report.exit_code == 0, f"clean tree should lint cleanly:\n{report.output}"
    assert report.kept_count == EXPECTED_CONTRACT_COUNT
    assert report.broken_count == 0
    assert set(report.statuses.values()) == {KEPT}


@pytest.mark.parametrize("case", MUTATION_CASES, ids=lambda c: c.summary)
def test_forbidden_edge_breaks_its_named_contract(
    tmp_path: Path, contract_names: dict[str, str], case: MutationCase
) -> None:
    """Injecting a forbidden edge must break the contract that governs it.

    Other contracts may break too; that is expected and does not fail the test.
    What must hold is that the *named* contract fires, because a contract can
    otherwise sit permissive behind another that happens to catch the same edge.

    For rule 8 cases this is the software encoding of skill.md Core Axiom 6 and
    18 — the production system never modifies itself directly. The learning plane
    observes production; production must never depend on it.
    """
    report = _run_against_copy(tmp_path, contract_names, case.edges)
    expected_name = contract_names[case.contract_id]

    assert report.exit_code != 0, (
        f"ARCHITECTURE.md 3.2 rule {case.rule}: injecting {case.summary} left "
        f"lint-imports passing.\n{report.output}"
    )
    assert expected_name in report.statuses, (
        f"contract {case.contract_id!r} was not reported at all.\n{report.output}"
    )
    assert report.statuses[expected_name] == BROKEN, (
        f"ARCHITECTURE.md 3.2 rule {case.rule}: contract {case.contract_id!r} "
        f"reported KEPT despite {case.summary}. The contract is permissive and "
        f"enforces nothing. Check the layer delimiters: `|` makes siblings "
        f"independent, `:` lets them import each other.\n{report.output}"
    )


@pytest.mark.parametrize(
    "edge", PERMITTED_EDGES, ids=lambda e: f"{e[0]}-imports-{e[1].split('.')[-1]}"
)
def test_permitted_edge_keeps_every_contract(
    tmp_path: Path, contract_names: dict[str, str], edge: tuple[str, str]
) -> None:
    """An architecturally permitted import must leave all contracts kept.

    Over-restriction is as costly as permissiveness: it blocks legitimate work in
    a later milestone and is discovered only when that milestone starts.
    """
    report = _run_against_copy(tmp_path, contract_names, (edge,))

    assert report.exit_code == 0, (
        f"{edge[0]} -> {edge[1]} is permitted by ARCHITECTURE.md 3.2 but a "
        f"contract rejected it.\n{report.output}"
    )
    assert report.broken_count == 0
    assert report.kept_count == EXPECTED_CONTRACT_COUNT


def test_mutations_cover_every_contract_that_governs_an_edge(
    contract_names: dict[str, str],
) -> None:
    """Every contract id referenced by the matrix must exist in ``.importlinter``."""
    referenced = {case.contract_id for case in MUTATION_CASES}
    unknown = referenced - set(contract_names)
    assert not unknown, f"matrix references contracts that do not exist: {unknown}"


def test_working_tree_is_untouched_by_mutation(
    tmp_path: Path, contract_names: dict[str, str]
) -> None:
    """Mutations must never reach the real repository."""
    real_init = REPO_ROOT / "qrp" / "strategies" / "__init__.py"
    before = real_init.read_text(encoding="utf-8")

    _run_against_copy(tmp_path, contract_names, (("strategies", "qrp.risk"),))

    assert real_init.read_text(encoding="utf-8") == before


def test_parser_rejects_output_with_no_summary_line() -> None:
    """A report without a summary must raise, never yield an empty mapping.

    A parser that degraded to "no contracts found" would let every mutation test
    pass while proving nothing — the exact false-green this suite prevents.
    """
    with pytest.raises(LintImportsReportError, match="summary line"):
        parse_report(output="totally unexpected output", exit_code=1, known_names=["x"])


def test_parser_rejects_count_mismatch() -> None:
    """A summary disagreeing with the matched contracts must raise."""
    output = "1. alpha KEPT\nContracts: 2 kept, 0 broken."

    with pytest.raises(LintImportsReportError, match="parsed 1 contract results"):
        parse_report(output=output, exit_code=0, known_names=["1. alpha"])


def test_parser_reads_statuses_from_a_wrapped_report() -> None:
    """Contract names wrapped across lines by rich must still be matched."""
    output = (
        "Analyzed 47 files, 1 dependencies.\n"
        "1. a very long contract name that rich has\nwrapped BROKEN\n"
        "2. short one KEPT\n"
        "Contracts: 1 kept, 1 broken.\n"
    )
    names = ["1. a very long contract name that rich has wrapped", "2. short one"]

    report = parse_report(output=output, exit_code=1, known_names=names)

    assert report.statuses[names[0]] == BROKEN
    assert report.statuses[names[1]] == KEPT
    assert report.broken_count == 1
