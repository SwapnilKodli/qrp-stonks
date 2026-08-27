"""Standing gate: a model's net returns cannot be carried without a baseline.

`skill.md` §6 makes complex ML **conditional on beating a parsimonious
baseline**. `roadmap.md` M-BASELINE.1 U2 asks for that condition made mechanical
rather than documented — the same pattern as M6.1a's unrepresentable MVO,
P8.1d's screen isolation and P8.3a's raw Sharpe, where the affordance is absent
instead of guarded.

The two halves, and which is which
----------------------------------

**Structural**, and this gate does not carry it:
:class:`~qrp.optimization.baseline_comparison.BaselineComparison` cannot be
constructed wrongly. Both sides are ``NetReturnSeries``, which only
``net_of_cost`` builds, so a gross comparison is unrepresentable. It requires the
``Split`` it was measured on, so an in-sample one has no evidence to supply. Its
margin has no default and refuses a blank basis. None of that needs a test —
those are constructor invariants.

**Mechanical**, and this gate is it: nothing in a type system stops a *new* type
carrying a model's returns with no baseline beside it. That is the shape §6
forbids and the shape this walk refuses.

The residual, stated rather than implied
----------------------------------------

This gate sees **declared fields on classes**. A result computed and printed as a
bare ``Decimal``, or passed positionally through a function and never stored, is
outside what it can reach — and outside what any type-level guarantee could reach
either. `roadmap.md` M-BASELINE.1 U2.1 asked for that residual precisely: the
guarantee holds for every type that *stores* a model result, and does not extend
to arithmetic performed and discarded in a single expression.

What makes it non-vacuous is that the scope is real: ``NetReturnSeries`` is the
one type in this repository that can only be obtained from an event-driven,
net-of-cost run, so a class holding one is holding a result somebody will report.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

PACKAGE_ROOT: Final = REPO_ROOT / "qrp"

#: A model's measured result. Only ``net_of_cost`` constructs one, so a class
#: holding it is holding something reportable rather than an intermediate.
RESULT_TYPE: Final = "NetReturnSeries"

#: What must accompany it.
COMPARISON_TYPE: Final = "BaselineComparison"

#: The comparison itself holds two result series — it is the type that performs
#: the comparison, so requiring it to contain one would be circular. Named here
#: rather than special-cased in the walk, so the single exemption is visible.
EXEMPT: Final = frozenset({COMPARISON_TYPE})


def _annotation_names(node: ast.expr | None) -> set[str]:
    """Return every name mentioned in an annotation.

    Walked rather than string-matched, so ``tuple[NetReturnSeries, ...]`` and
    ``NetReturnSeries | None`` are both seen for what they are.

    Args:
        node: The annotation, or ``None``.

    Returns:
        The names.
    """
    if node is None:
        return set()
    found: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            found.add(child.id)
        elif isinstance(child, ast.Attribute):
            found.add(child.attr)
        elif isinstance(child, ast.Constant) and isinstance(child.value, str):
            try:
                found |= _annotation_names(ast.parse(child.value, mode="eval").body)
            except SyntaxError:
                continue
    return found


def _field_types(node: ast.ClassDef) -> set[str]:
    """Return every type named across a class's annotated fields.

    Args:
        node: The class.

    Returns:
        The names.
    """
    found: set[str] = set()
    for statement in node.body:
        if isinstance(statement, ast.AnnAssign):
            found |= _annotation_names(statement.annotation)
    return found


def scan(root: Path = PACKAGE_ROOT) -> dict[str, list[str]]:
    """Find every type carrying model returns without a baseline comparison.

    Args:
        root: Tree to scan. Parameterised so a planted fixture is scanned by the
            SAME code path the real tree is.

    Returns:
        A mapping of file name to offending class names.
    """
    offenders: dict[str, list[str]] = {}
    if not root.exists():
        return offenders
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        bad = [
            node.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef)
            and node.name not in EXEMPT
            and RESULT_TYPE in (types := _field_types(node))
            and COMPARISON_TYPE not in types
        ]
        if bad:
            offenders[path.name] = bad
    return offenders


def candidate_count(root: Path = PACKAGE_ROOT) -> int:
    """Return how many result-carrying types this gate inspects.

    A gate over an empty scope passes VACUOUSLY — green having checked nothing,
    indistinguishable from success (`governance.md` §8.1). The exempt comparison
    is counted: it is a real type in scope, and excluding it would let the count
    reach zero while the walk still had something to look at.

    Args:
        root: Tree to scan.

    Returns:
        The number of types carrying a result series.
    """
    if not root.exists():
        return 0
    total = 0
    for path in sorted(root.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and RESULT_TYPE in _field_types(node):
                total += 1
    return total


def test_no_type_carries_model_returns_without_a_baseline() -> None:
    """skill.md 6's condition, mechanised."""
    count = candidate_count()
    assert count > 0, (
        f"this gate inspected {count} types carrying {RESULT_TYPE}. A guard over "
        f"an empty scope reports green having checked nothing. If the comparison "
        f"has moved, the scan is looking in the wrong place."
    )

    offenders = scan()

    assert not offenders, (
        f"these carry a model's net returns with no {COMPARISON_TYPE} beside "
        f"them: {offenders}. skill.md 6 makes complex ML conditional on beating "
        f"a parsimonious baseline, so a result presented without one is a claim "
        f"the condition was never applied to."
    )


def test_the_gate_fires_on_a_planted_uncompared_result(tmp_path: Path) -> None:
    """Observe it failing, rather than trusting that it would."""
    planted = tmp_path / "result.py"
    planted.write_text(
        "from dataclasses import dataclass\n"
        "from qrp.optimization.returns import NetReturnSeries\n"
        "@dataclass(frozen=True)\n"
        "class ModelResult:\n"
        "    name: str\n"
        "    returns: NetReturnSeries\n",
        encoding="utf-8",
    )

    assert scan(tmp_path) == {"result.py": ["ModelResult"]}


def test_the_gate_fires_on_returns_hidden_in_a_container(tmp_path: Path) -> None:
    """Wrapping the result in a container is not a way past it."""
    planted = tmp_path / "sweep.py"
    planted.write_text(
        "from dataclasses import dataclass\n"
        "from qrp.optimization.returns import NetReturnSeries\n"
        "@dataclass(frozen=True)\n"
        "class Sweep:\n"
        "    runs: tuple[NetReturnSeries, ...]\n",
        encoding="utf-8",
    )

    assert scan(tmp_path) == {"sweep.py": ["Sweep"]}


def test_the_gate_passes_on_a_planted_result_that_carries_its_comparison(
    tmp_path: Path,
) -> None:
    """The negative control, without which the legal shape would be blocked too.

    A gate that flagged every result-carrying type would satisfy the two tests
    above while making it impossible to report a model at all — including one
    that did beat its baseline.
    """
    planted = tmp_path / "result.py"
    planted.write_text(
        "from dataclasses import dataclass\n"
        "from qrp.optimization.returns import NetReturnSeries\n"
        "from qrp.optimization.baseline_comparison import BaselineComparison\n"
        "@dataclass(frozen=True)\n"
        "class ModelResult:\n"
        "    returns: NetReturnSeries\n"
        "    comparison: BaselineComparison\n",
        encoding="utf-8",
    )

    assert scan(tmp_path) == {}


def test_the_compared_result_type_cannot_omit_its_comparison() -> None:
    """The structural half, asserted from the AST rather than by construction.

    ``ComparedResult`` is the type through which a candidate is presented. A
    default on its comparison field would let one be built without a baseline
    while every other assertion here still passed.
    """
    source = PACKAGE_ROOT / "optimization" / "baseline_comparison.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))

    compared = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ClassDef) and node.name == "ComparedResult"
    )
    comparisons = [
        (statement.target.id, statement.value is not None)
        for statement in compared.body
        if isinstance(statement, ast.AnnAssign)
        and isinstance(statement.target, ast.Name)
        and COMPARISON_TYPE in _annotation_names(statement.annotation)
    ]

    assert comparisons == [("comparison", False)], (
        f"ComparedResult's baseline comparison is {comparisons}, expected "
        f"exactly [('comparison', False)] — one field, no default. A default "
        f"would make the comparison optional, which is the omission skill.md 6 "
        f"forbids."
    )
