"""Standing gate: no research-side package may write an MLflow registry alias.

Governing rules:
    - skill.md Core Axiom 6 and 18: generative models and the learning plane may
      PROPOSE but never DISPOSE; the production system never modifies itself.
    - architecture.md 18.1: the Learning plane may NOT "write to any model or
      registry alias". Only the Deployment plane reassigns ``@challenger`` and
      ``@champion``, and only behind the Governance Gate and four-eyes review
      (architecture.md 18.2).
    - contributing.md 12 and 17: the anti-deployment test is one of the five
      mandatory, non-negotiable CI gates.

Activation:
    **ACTIVATED at M12.A U3**, corrected from roadmap.md P12.6 T7 on measured
    evidence. The gate was authored in roadmap.md P0 M0.1 and skipped because
    qrp/evaluation, qrp/learning and qrp/research_memory held nothing but
    docstrings — twelve files and, as M-GATE.2 measured, **zero call
    expressions**. :func:`require_non_vacuous` refuses a zero-candidate scope by
    design, so the gate could not honestly have activated earlier.

    M12.A U2 put the first real code in the learning plane.
    :func:`candidate_count` went **0 to 63**, and the gate was then observed
    FAILING on a fixture whose learning-plane module calls
    ``set_registered_model_alias``, and PASSING on the real tree — both through
    this module's own :func:`_scan_package`, which is parameterised on ``root``
    for exactly that purpose. Only then was the skip removed.

    P12.6 T7 remains the milestone that closes the loop this guard protects;
    what changed is that the guard itself no longer waits for it. The correction
    is Tier 2 under governance.md 4.2.1 ruling G1 — a strictly strengthening
    change, demonstrated. **governance.md 9.3 still says P12.6 and is a boundary
    file: reported, not edited.**

Note that the import-graph half of this guarantee is already ACTIVE: ``.importlinter``
contract 9 forbids qrp.evaluation, qrp.learning and qrp.research_memory from
importing qrp.experiment_tracking at all, so the MLflow client is unreachable from
research-side code today. This test closes the remaining gap — a direct ``mlflow``
call that bypasses the platform's own adapter.
"""

from __future__ import annotations

import ast
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# architecture.md 3.1: the three research-side packages of the Learning plane.
RESEARCH_SIDE_PACKAGES = ("evaluation", "learning", "research_memory")

# MLflow client methods that move or remove a registry alias, plus the deprecated
# stage transition it replaced (deprecated in MLflow 2.9.0 per tech_stack.md 2).
ALIAS_WRITING_CALLS = frozenset(
    {
        "set_registered_model_alias",
        "delete_registered_model_alias",
        "transition_model_version_stage",
    }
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


def _scan_package(package: str, root: Path = REPO_ROOT) -> dict[str, list[str]]:
    """Scan one research-side package for registry-alias writes.

    Args:
        package: Package name directly beneath ``qrp/``.
        root: Tree to scan. Parameterised so a fixture tree can be scanned by
            the SAME code path the real one uses — a probe against a
            reimplementation would prove something about the reimplementation.

    Returns:
        A mapping of relative file path to the offending call names.
    """
    offenders: dict[str, list[str]] = {}
    base = root / "qrp" / package
    if not base.exists():
        return offenders
    for path in sorted(base.rglob("*.py")):
        writes = _alias_writes_in_file(path)
        if writes:
            offenders[str(path.relative_to(root))] = writes
    return offenders


def candidate_count(root: Path = REPO_ROOT) -> int:
    """Return how many call expressions this guard actually inspects.

    Not the file count. The assertion examines ``ast.Call`` nodes, so a tree of
    docstring-only ``__init__.py`` files gives twelve files and **zero
    candidates** — and a guard with zero candidates cannot fail.

    Args:
        root: Tree to scan.

    Returns:
        The number of call expressions in scope.
    """
    total = 0
    for package in RESEARCH_SIDE_PACKAGES:
        base = root / "qrp" / package
        if not base.exists():
            continue
        for path in sorted(base.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            total += sum(1 for node in ast.walk(tree) if isinstance(node, ast.Call))
    return total


def require_non_vacuous(root: Path = REPO_ROOT) -> None:
    """Refuse to report a pass over an empty scope.

    A guard that examines nothing and reports green is the project's
    most-repeated defect shape (governance.md 8.1), and it is invisible because
    it is indistinguishable from success. This is the same refusal
    ``check_gate_parity.main()`` makes when an extractor returns nothing.

    Runs only when the guard is ACTIVATED — while the test is skipped this is
    never reached, which is correct: today the scope is legitimately empty
    because the code it guards does not exist yet.

    Args:
        root: Tree to scan.

    Raises:
        AssertionError: If the scope contains no call expressions.
    """
    count = candidate_count(root)
    assert count > 0, (
        f"the anti-deployment guard examined {count} call expressions across "
        f"{RESEARCH_SIDE_PACKAGES}. A guard over an empty scope passes VACUOUSLY "
        f"-- it reports green having checked nothing, which is indistinguishable "
        f"from success and is why the failure mode survives. If the research-side "
        f"packages are still empty this gate is not ready to activate; if they "
        f"are not, the scan is looking in the wrong place."
    )


def test_no_research_side_package_writes_a_registry_alias() -> None:
    """The learning plane observes production; it never promotes a model."""
    require_non_vacuous()

    offenders: dict[str, list[str]] = {}
    for package in RESEARCH_SIDE_PACKAGES:
        offenders.update(_scan_package(package))

    assert not offenders, (
        f"research-side packages must never write an MLflow registry alias, but "
        f"found: {offenders}. Promotion is legal only via the architecture.md 18.2 "
        f"path: immutable validation_history row -> Governance Gate with an "
        f"independent reviewer and four-eyes -> @challenger -> shadow -> canary -> "
        f"@champion, with armed rollback. See skill.md Core Axiom 6."
    )


def test_the_guard_fires_on_the_shipped_registry_client_in_the_learning_plane(
    tmp_path: Path,
) -> None:
    """roadmap.md P12.4 U2: the guard meets real alias-writing code at last.

    Until now this gate had only ever been proved against a HAND-WRITTEN fixture
    module -- one authored to be caught. M12.A said so plainly, and it was the
    honest limit of the evidence available then, because no code anywhere in the
    tree wrote a registry alias.

    P12.4 U2 wrote the first. So the probe no longer needs to invent an
    offender: it copies ``qrp/ml/registry/client.py`` -- the real adapter, the
    one that ships -- into a fixture ``qrp/learning/`` tree and asserts the guard
    finds it. What is demonstrated is now that the gate catches THE ACTUAL CODE
    if it is ever moved into the learning plane, rather than that it catches a
    module written to be caught.

    Scanned through :func:`_scan_package`, parameterised on ``root``, so this is
    the same code path the real tree takes.
    """
    real = REPO_ROOT / "qrp" / "ml" / "registry" / "client.py"
    assert real.exists(), (
        f"{real} is gone. This probe copies the REAL registry client rather than "
        f"a fixture; if the adapter moved, the probe is measuring nothing and "
        f"must be repointed rather than deleted."
    )

    plane = tmp_path / "qrp" / "learning"
    plane.mkdir(parents=True)
    shutil.copy(real, plane / "client.py")

    offenders = _scan_package("learning", tmp_path)

    assert offenders, (
        "the anti-deployment guard did NOT flag the real registry client placed "
        "in qrp/learning/. Either the adapter stopped writing aliases -- in "
        "which case repoint this probe -- or the guard has stopped detecting "
        "them, which is the regression it exists to prevent."
    )
    found = next(iter(offenders.values()))
    assert "set_registered_model_alias" in found
    assert "delete_registered_model_alias" in found


def test_the_guard_passes_on_the_real_tree_with_alias_code_present() -> None:
    """The negative control, and it now means something it could not before.

    Before P12.4 this assertion was cheap: nothing in the repository wrote a
    registry alias, so the guard passed over a tree with no offenders available
    anywhere. It now passes over a tree that DOES contain alias-writing code --
    in ``qrp/ml/registry``, outside the learning plane -- which is the
    arrangement architecture.md 18.1 requires and the first time this gate has
    distinguished the two.
    """
    registry = REPO_ROOT / "qrp" / "ml" / "registry" / "client.py"
    assert _alias_writes_in_file(registry), (
        "the registry client writes no registry alias, so this control proves "
        "nothing. It exists to show the guard separates a LEGAL alias write "
        "outside the learning plane from an illegal one inside it."
    )

    assert not {
        package: found
        for package in RESEARCH_SIDE_PACKAGES
        if (found := _scan_package(package))
    }
