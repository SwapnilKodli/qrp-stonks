"""Standing gate: no research-side package may write an MLflow registry alias.

Governing rules:
    - skill.md Core Axiom 6 and 18: generative models and the learning plane may
      PROPOSE but never DISPOSE; the production system never modifies itself.
    - ARCHITECTURE.md 18.1: the Learning plane may NOT "write to any model or
      registry alias". Only the Deployment plane reassigns ``@challenger`` and
      ``@champion``, and only behind the Governance Gate and four-eyes review
      (ARCHITECTURE.md 18.2).
    - CONTRIBUTING.md 12 and 17: the anti-deployment test is one of the five
      mandatory, non-negotiable CI gates.

Activating milestone:
    ROADMAP.md P12.6 T7 ("activate the anti-deployment CI test"). The gate is
    authored here in ROADMAP.md P0 M0.1 and skipped only because qrp/evaluation,
    qrp/learning and qrp/research_memory contain no code yet. It must remain
    COLLECTED — visible in ``pytest --collect-only`` — so the gate exists before
    the code it guards, exactly as ROADMAP.md 3 requires. Deleting it because it
    "does nothing yet" is a forbidden shortcut.

Note that the import-graph half of this guarantee is already ACTIVE: ``.importlinter``
contract 9 forbids qrp.evaluation, qrp.learning and qrp.research_memory from
importing qrp.experiment_tracking at all, so the MLflow client is unreachable from
research-side code today. This test closes the remaining gap — a direct ``mlflow``
call that bypasses the platform's own adapter.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

# ARCHITECTURE.md 3.1: the three research-side packages of the Learning plane.
RESEARCH_SIDE_PACKAGES = ("evaluation", "learning", "research_memory")

# MLflow client methods that move or remove a registry alias, plus the deprecated
# stage transition it replaced (deprecated in MLflow 2.9.0 per TECH_STACK.md 2).
ALIAS_WRITING_CALLS = frozenset(
    {
        "set_registered_model_alias",
        "delete_registered_model_alias",
        "transition_model_version_stage",
    }
)

ACTIVATION_REASON = (
    "Activated in ROADMAP P12.6 — target code does not yet exist "
    "(qrp/evaluation, qrp/learning and qrp/research_memory are empty namespaces)"
)


def _alias_writes_in_file(path: Path) -> list[str]:
    """Return the alias-writing attribute calls found in a single module.

    Args:
        path: Python source file to scan.

    Returns:
        The names of any registry-alias-writing calls, in source order.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute) and func.attr in ALIAS_WRITING_CALLS:
            found.append(func.attr)
        elif isinstance(func, ast.Name) and func.id in ALIAS_WRITING_CALLS:
            found.append(func.id)
    return found


def _scan_package(package: str) -> dict[str, list[str]]:
    """Scan one research-side package for registry-alias writes.

    Args:
        package: Package name directly beneath ``qrp/``.

    Returns:
        A mapping of repository-relative file path to the offending call names.
    """
    offenders: dict[str, list[str]] = {}
    for path in sorted((REPO_ROOT / "qrp" / package).rglob("*.py")):
        writes = _alias_writes_in_file(path)
        if writes:
            offenders[str(path.relative_to(REPO_ROOT))] = writes
    return offenders


@pytest.mark.skip(reason=ACTIVATION_REASON)
def test_no_research_side_package_writes_a_registry_alias() -> None:
    """The learning plane observes production; it never promotes a model."""
    offenders: dict[str, list[str]] = {}
    for package in RESEARCH_SIDE_PACKAGES:
        offenders.update(_scan_package(package))

    assert not offenders, (
        f"research-side packages must never write an MLflow registry alias, but "
        f"found: {offenders}. Promotion is legal only via the ARCHITECTURE.md 18.2 "
        f"path: immutable validation_history row -> Governance Gate with an "
        f"independent reviewer and four-eyes -> @challenger -> shadow -> canary -> "
        f"@champion, with armed rollback. See skill.md Core Axiom 6."
    )
