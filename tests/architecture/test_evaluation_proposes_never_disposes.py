"""The learning plane observes and proposes. It never disposes. M12.A U2.4.

`skill.md` Core Axiom 6, `governance.md` §9.2 and `architecture.md` §18.1's
plane-rights matrix: the Learning plane **may not** write to any model or
registry alias, place an order, or touch live capital. A function here that
changed a strategy's disposition is the failure the whole import isolation
exists to prevent — and it would be *inside* the isolation, where contract 9
cannot see it.

**Scope: all three learning-plane packages.** It started at ``qrp/evaluation``
because that was the only one with code. M12.B U2 put a decay detector in
``qrp/learning``, and §21.2 describes that package as the thing which *"launches
research automatically"* — so ``launch``, ``enqueue`` and ``schedule`` join the
verb list. Enqueuing is P12.6's ``ResearchSchedulerPort``, it needs the
``research_queue`` schema, and that schema is an unratified record.
``qrp/research_memory`` is in scope while empty, which costs nothing and makes
the first module to arrive there arrive under the gate.

Contract 9 orders packages. It says nothing about what a package does within its
own layer, and nothing at all about a direct ``mlflow`` call that bypasses the
platform's own adapter. So this walks the AST, in the same shape as
``test_reporting_computes_nothing.py``, and **every rule is run against a
planted violation** (`governance.md` §8.1).

The rules
---------

===================================  ========================================
forbidden                            why
===================================  ========================================
a ``def`` named for a disposal verb   naming it is the first half of doing it
a **call** to such a name             and calling it is the second
a public callable returning ``None``  a disposing function acts and returns
                                      nothing; a proposing one returns a record
importing a production-mutating       contract 9 covers the ``qrp`` ones; this
package, or ``mlflow``                covers the direct-client gap
===================================  ========================================

The third rule is the one that catches a shape the others miss. A function
called ``update_book`` trips no verb list, but its ``-> None`` says it exists
for its effect — and an observer has no effects.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

import pytest

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
LEARNING_PLANE: Final = ("evaluation", "learning", "research_memory")

#: Verbs that name a change to a strategy's disposition. Substring-matched, so
#: ``retire``, ``auto_retire`` and ``retire_now`` are all caught.
_DISPOSAL_VERBS: Final = frozenset(
    {
        "retire",
        "promote",
        "demote",
        "deploy",
        "disable",
        "enable",
        "activate",
        "deactivate",
        "resize",
        "veto",
        "transition",
        "rollback",
        "launch",
        "enqueue",
        "schedule",
        "approve",
        "alias",
        "flatten",
        "halt",
    }
)

#: Packages whose import would give this plane a hand on production. The ``qrp``
#: entries are already forbidden by `.importlinter` contract 9 and are restated
#: here because the REASON lives in this file; ``mlflow`` is the gap contract 9
#: cannot close, since it is an external package.
_PRODUCTION_MUTATORS: Final = frozenset(
    {
        "mlflow",
        "qrp.strategies",
        "qrp.risk",
        "qrp.execution",
        "qrp.live",
        "qrp.paper",
        "qrp.experiment_tracking",
    }
)


def learning_plane_sources() -> tuple[Path, ...]:
    """Return every Python module in the three learning-plane packages.

    Returns:
        The module paths, sorted within each package.
    """
    return tuple(
        path
        for package in LEARNING_PLANE
        for path in sorted((REPO_ROOT / "qrp" / package).rglob("*.py"))
    )


def _names_a_disposal(name: str) -> bool:
    """Return whether an identifier names a change of disposition.

    Args:
        name: The identifier.

    Returns:
        ``True`` if it contains a disposal verb.
    """
    lowered = name.lower()
    return any(verb in lowered for verb in _DISPOSAL_VERBS)


def dispositions_in(tree: ast.AST) -> tuple[str, ...]:
    """Return every way this tree could change a strategy's disposition.

    Args:
        tree: A parsed module.

    Returns:
        One finding per violation, empty when the module only observes.
    """
    findings: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            if _names_a_disposal(node.name):
                findings.append(f"line {node.lineno}: defines {node.name}()")
            elif not node.name.startswith("_") and _returns_none(node):
                findings.append(
                    f"line {node.lineno}: {node.name}() returns None, so it "
                    f"exists for its effect"
                )
        elif isinstance(node, ast.Call):
            called = _called_name(node)
            if called is not None and _names_a_disposal(called):
                findings.append(f"line {node.lineno}: calls {called}()")
        elif isinstance(node, ast.Import):
            findings.extend(
                f"line {node.lineno}: imports {alias.name}"
                for alias in node.names
                if _is_production_mutator(alias.name)
            )
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module is not None
            and _is_production_mutator(node.module)
        ):
            findings.append(f"line {node.lineno}: imports from {node.module}")
    return tuple(findings)


def _returns_none(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Return whether a function is annotated to return ``None``.

    An unannotated function counts as returning ``None`` here rather than being
    waved through: ``mypy --strict`` forbids one anyway, and a rule that skipped
    what it could not read would be satisfiable by deleting an annotation.

    Args:
        node: The function definition.

    Returns:
        ``True`` if the annotation is ``None`` or absent.
    """
    annotation = node.returns
    if annotation is None:
        return True
    return isinstance(annotation, ast.Constant) and annotation.value is None


def _called_name(node: ast.Call) -> str | None:
    """Return the name a call invokes, as written.

    Args:
        node: The call expression.

    Returns:
        The attribute or bare name, or ``None`` for a call on an expression.
    """
    if isinstance(node.func, ast.Attribute):
        return node.func.attr
    if isinstance(node.func, ast.Name):
        return node.func.id
    return None


def _is_production_mutator(module: str) -> bool:
    """Return whether an imported module would give this plane a hand on production.

    Args:
        module: The dotted module name.

    Returns:
        ``True`` if it is, or lies under, a forbidden package.
    """
    return any(
        module == forbidden or module.startswith(f"{forbidden}.")
        for forbidden in _PRODUCTION_MUTATORS
    )


def test_the_walk_has_something_to_walk() -> None:
    """A gate over docstring-only modules is the vacuous pass, not a clean plane.

    This is the shape M-GATE.2 found in the anti-deployment guard: twelve files
    and zero call expressions, green forever, measuring nothing.
    """
    sources = learning_plane_sources()
    substantive = [path for path in sources if path.name != "__init__.py"]

    assert substantive, (
        f"the learning plane holds only package initialisers: "
        f"{[p.name for p in sources]}. A walk over those inspects no behaviour "
        f"and reports green having checked nothing."
    )
    calls = sum(
        1
        for path in substantive
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call)
    )
    assert calls > 0, "no call expressions in scope; this gate cannot fail."


def test_the_learning_plane_disposes_of_nothing() -> None:
    """All three packages, module by module."""
    for path in learning_plane_sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        findings = dispositions_in(tree)

        assert not findings, (
            f"{path.name} can change a strategy's disposition: {list(findings)}. "
            f"ARCHITECTURE.md 18.1 gives the Learning plane no such right, and "
            f"GOVERNANCE.md 9 makes the decision non-delegable. The output of "
            f"this plane is a proposal a person acts on."
        )


PLANTED: Final = (
    (
        "disposal-def",
        "def retire_strategy(key):\n    return None\n",
        "defines retire_strategy()",
    ),
    (
        "disposal-def-prefixed",
        "def auto_promote(key):\n    return key\n",
        "defines auto_promote()",
    ),
    (
        "disposal-call",
        "def observe(key):\n    return client.set_registered_model_alias(key)\n",
        "calls set_registered_model_alias()",
    ),
    (
        "disposal-call-bare",
        "def observe(key):\n    return deploy(key)\n",
        "calls deploy()",
    ),
    (
        "research-launch",
        "def launch_experiment(key):\n    return key\n",
        "defines launch_experiment()",
    ),
    (
        "queue-enqueue",
        "def observe(key):\n    return queue.enqueue(key)\n",
        "calls enqueue()",
    ),
    (
        "effectful-callable",
        "def update_book(book) -> None:\n    book.append(1)\n",
        "returns None, so it exists for its effect",
    ),
    (
        "unannotated-callable",
        "def observe(key):\n    return key\n",
        "returns None, so it exists for its effect",
    ),
    ("mlflow-import", "import mlflow\n", "imports mlflow"),
    (
        "mlflow-from",
        "from mlflow.tracking import MlflowClient\n",
        "imports from mlflow.tracking",
    ),
    (
        "strategies-import",
        "from qrp.strategies.lifecycle import transition\n",
        "imports from qrp.strategies.lifecycle",
    ),
)


@pytest.mark.parametrize(
    ("label", "source", "expected"), PLANTED, ids=[case[0] for case in PLANTED]
)
def test_each_rule_fires_on_a_planted_disposal(
    label: str, source: str, expected: str
) -> None:
    """`governance.md` §8.1 — every rule proven to fire, not assumed to.

    Args:
        label: What was planted.
        source: The planted module body.
        expected: The finding it must produce.
    """
    findings = dispositions_in(ast.parse(source))

    assert findings, f"the {label} plant produced no finding; the rule is dead."
    assert any(expected in finding for finding in findings), (
        f"the {label} plant produced {list(findings)}, none mentioning {expected!r}."
    )


def test_observing_constructs_are_not_findings() -> None:
    """The rules leave an observer able to observe.

    A rule that flagged an assessment, a digest or a private helper would be
    satisfied only by a package that did nothing, which is a different kind of
    vacuous pass.
    """
    permitted = (
        "from qrp.knowability import filter_to_knowable\n"
        "def assess(behaviour, criteria) -> Assessment:\n"
        "    return Assessment(behaviour, ())\n"
        "def observed_at(frame, asof) -> tuple:\n"
        "    return tuple(filter_to_knowable(frame, asof).iter_rows())\n"
        "def _compare(a, b) -> Comparison:\n"
        "    return Comparison(a, b)\n"
        "class Assessment:\n"
        "    def __post_init__(self) -> None:\n"
        "        pass\n"
        "    def proposal(self) -> Proposal:\n"
        "        return Proposal()\n"
    )

    assert dispositions_in(ast.parse(permitted)) == ()


def test_no_proposed_action_names_a_disposal() -> None:
    """The enum has no member a caller could read as an instruction.

    Checked against the enum's own members rather than the module's source text
    — a test whose assertion string contains the token it asserts absent cannot
    pass, and this repository has shipped that defect.
    """
    from qrp.evaluation.retirement import ProposedAction

    named = {member.name for member in ProposedAction} | {
        member.value for member in ProposedAction
    }

    assert not {name for name in named if _names_a_disposal(name)}, sorted(named)
    assert len(ProposedAction) == 2
