"""Executes the full import-linter contract set in-process.

Unlike the two guard tests beside it, this test is deliberately NOT skipped. The
nine contracts in ``.importlinter`` constrain packages that already exist, so they
must hold from commit #1 — that is the acceptance criterion of ROADMAP.md P0 M0.1
("``lint-imports`` passes with all contracts").

Governing rules:
    - ARCHITECTURE.md 3.2: the nine dependency-direction rules.
    - CONTRIBUTING.md 6.2: "Violation fails the build."
    - CONTRIBUTING.md 12: import-linter contracts are a mandatory CI gate.

Running the contracts here as well as in the CI ``lint-imports`` step is
intentional: it means a developer running ``pytest`` locally cannot merge a
boundary violation without seeing it, rather than discovering it only in CI.
"""

from __future__ import annotations

from pathlib import Path

from importlinter.cli import EXIT_STATUS_SUCCESS, lint_imports

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_FILENAME = REPO_ROOT / ".importlinter"

# ARCHITECTURE.md 3.2 defines nine dependency rules; .importlinter encodes each as
# exactly one named contract. Asserting the count stops a contract from being
# quietly dropped, which CONTRIBUTING.md 13 lists as a forbidden shortcut.
EXPECTED_CONTRACT_COUNT = 9

_CONTRACT_HEADER = "[importlinter:contract:"


def test_importlinter_config_exists() -> None:
    """The contract file must be present at the repository root."""
    assert CONFIG_FILENAME.is_file(), f"missing dependency contracts: {CONFIG_FILENAME}"


def test_every_architecture_rule_has_a_contract() -> None:
    """All nine ARCHITECTURE.md 3.2 rules must be encoded as named contracts."""
    config_text = CONFIG_FILENAME.read_text(encoding="utf-8")
    declared = config_text.count(_CONTRACT_HEADER)
    assert declared == EXPECTED_CONTRACT_COUNT, (
        f"expected {EXPECTED_CONTRACT_COUNT} contracts encoding ARCHITECTURE.md 3.2, "
        f"found {declared}. Contracts may not be removed or weakened without an ADR "
        f"and Architecture Authority approval (CONTRIBUTING.md 2.2, 13)."
    )


def test_production_never_depends_on_the_learning_plane_contract_is_present() -> None:
    """Contract 8 encodes skill.md Core Axiom 6 and may never be absent.

    This is asserted separately from the count above so that deleting the single
    most important contract produces a failure that names it, rather than an
    off-by-one on a total.
    """
    config_text = CONFIG_FILENAME.read_text(encoding="utf-8")
    assert "8-production-must-not-depend-on-the-learning-plane" in config_text, (
        "the contract forbidding strategies/risk/execution/live/paper from importing "
        "evaluation/learning/research_memory is missing. It is the software encoding "
        "of skill.md Core Axiom 6 and ARCHITECTURE.md 18: the production trading "
        "system can never modify itself."
    )


def test_all_import_contracts_hold() -> None:
    """Every dependency contract in ``.importlinter`` must currently pass."""
    exit_code = lint_imports(config_filename=str(CONFIG_FILENAME))
    assert exit_code == EXIT_STATUS_SUCCESS, (
        "import-linter reported a broken contract. Run `lint-imports` for the "
        "offending import chain; see ARCHITECTURE.md 3.2 for the rule it violates."
    )
