"""`qrp.reporting` renders. It does not compute. M-RUNTIME.1 U3.5.

A statistic computed in the reporting package would be a second implementation
of one that already lives in :mod:`qrp.optimization` or :mod:`qrp.analytics`,
and the two would disagree the first time either changed. The copy a *reader*
sees would be the wrong one, so the disagreement would reach a person as a
number in a report rather than reaching CI as a failing test.

Contract 5 cannot see this. It orders packages; it says nothing about what a
package does inside its own layer. So this walks the AST, in the same shape as
U1's ``test_composition_is_port_parameterised.py``, and every rule is run
against a **planted violation** so the walk is known to fire rather than
believed to (`governance.md` §8.1).

The rules
---------

===============================  =================================================
forbidden                        why
===============================  =================================================
``+ - * / // % ** @``            arithmetic on a figure is computing it
unary ``+`` / ``-``              a negated figure is a figure this module made
``+=``, ``*=``, …                the same, spelled differently
``sum min max abs round``        aggregation is computing
``pow divmod``                   the same
``< <= > >=``                    comparing a figure to a level is a *decision*,
                                 and ``evaluate_gates`` owns those
``decimal fractions math``       importing a numeric library to render text is
``statistics numpy polars``      the shape the other rules exist to prevent
``scipy``
===============================  =================================================

Equality, identity and membership comparisons stay permitted: ``if not rows``
and ``x is None`` are control flow, not arithmetic. Markdown is what makes the
arithmetic rule affordable — a Markdown table needs no column widths, so the
renderer needs no ``max(len(...))`` and no padding.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

import pytest

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
REPORTING: Final = REPO_ROOT / "qrp" / "reporting"

#: Every arithmetic binary operator. ``Add`` is included even though string
#: concatenation is harmless, because permitting it would permit
#: ``metric.value + other.value`` and the AST cannot tell the two apart under
#: `from __future__ import annotations`. Joining strings is spelled ``" ".join``
#: or an f-string throughout the package.
_ARITHMETIC: Final = (
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.MatMult,
)

#: Builtins that turn several figures into one.
_AGGREGATORS: Final = frozenset({"sum", "min", "max", "abs", "round", "pow", "divmod"})

#: Ordering comparisons. Equality and membership are control flow and stay.
_ORDERINGS: Final = (ast.Lt, ast.LtE, ast.Gt, ast.GtE)

#: Numeric libraries. Importing one to render text is the shape the other rules
#: exist to prevent, arriving through the import list instead.
_NUMERIC_MODULES: Final = frozenset(
    {"decimal", "fractions", "math", "statistics", "numpy", "polars", "scipy"}
)


def reporting_sources() -> tuple[Path, ...]:
    """Return every Python module in the reporting package.

    Returns:
        The module paths, sorted.
    """
    return tuple(sorted(REPORTING.glob("*.py")))


def computations_in(tree: ast.AST) -> tuple[str, ...]:
    """Return every computation this tree performs, as readable findings.

    Args:
        tree: A parsed module.

    Returns:
        One finding per violation, empty when the module only renders.
    """
    findings: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(node.op, _ARITHMETIC):
            findings.append(
                f"line {node.lineno}: arithmetic operator {type(node.op).__name__}"
            )
        elif isinstance(node, ast.AugAssign) and isinstance(node.op, _ARITHMETIC):
            findings.append(
                f"line {node.lineno}: augmented assignment {type(node.op).__name__}"
            )
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
            findings.append(f"line {node.lineno}: unary {type(node.op).__name__}")
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _AGGREGATORS
        ):
            findings.append(f"line {node.lineno}: call to {node.func.id}()")
        elif isinstance(node, ast.Compare) and any(
            isinstance(op, _ORDERINGS) for op in node.ops
        ):
            findings.append(f"line {node.lineno}: ordering comparison")
        elif isinstance(node, ast.Import):
            findings.extend(
                f"line {node.lineno}: imports {alias.name}"
                for alias in node.names
                if alias.name.split(".")[0] in _NUMERIC_MODULES
            )
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module is not None
            and node.module.split(".")[0] in _NUMERIC_MODULES
        ):
            findings.append(f"line {node.lineno}: imports from {node.module}")
    return tuple(findings)


def test_the_walk_has_something_to_walk() -> None:
    """A gate over an empty file list is the vacuous pass, not a clean package."""
    sources = reporting_sources()

    assert len(sources) >= 2, (
        f"the reporting package holds {[p.name for p in sources]}. A walk over "
        f"one file or none reports 'no computations found' about a package it "
        f"did not read."
    )
    assert any(path.name != "__init__.py" for path in sources), (
        "the package holds only __init__.py, so this gate is checking an "
        "export list rather than a renderer."
    )


def test_the_reporting_package_computes_nothing() -> None:
    """The whole package, module by module."""
    for path in reporting_sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        findings = computations_in(tree)

        assert not findings, (
            f"{path.name} computes rather than renders: {list(findings)}. "
            f"Whatever this is, qrp.optimization or qrp.analytics already "
            f"computes it, and the copy a reader sees would be the one that "
            f"went stale."
        )


PLANTED: Final = (
    ("arithmetic", "total = metric.value + other.value\n", "arithmetic operator Add"),
    ("division", "ratio = numerator / denominator\n", "arithmetic operator Div"),
    ("augmented", "def f(total, value):\n    total += value\n", "augmented assignment"),
    ("negation", "flipped = -metric.value\n", "unary USub"),
    ("aggregation", "worst = sum(m.value for m in metrics)\n", "call to sum()"),
    ("maximum", "width = max(m.value for m in metrics)\n", "call to max()"),
    ("rounding", "shown = round(metric.value)\n", "call to round()"),
    ("ordering", "flag = metric.value > threshold\n", "ordering comparison"),
    ("numeric-import", "import statistics\n", "imports statistics"),
    ("numeric-from", "from decimal import Decimal\n", "imports from decimal"),
)


@pytest.mark.parametrize(
    ("label", "source", "expected"), PLANTED, ids=[p[0] for p in PLANTED]
)
def test_each_rule_fires_on_a_planted_statistic(
    label: str, source: str, expected: str
) -> None:
    """`governance.md` §8.1 — every rule proven to fire, not assumed to.

    Args:
        label: What was planted.
        source: The planted module body.
        expected: The finding it must produce.
    """
    findings = computations_in(ast.parse(source))

    assert findings, f"the {label} plant produced no finding; the rule is dead."
    assert any(expected in finding for finding in findings), (
        f"the {label} plant produced {list(findings)}, none mentioning {expected!r}."
    )


def test_rendering_constructs_are_not_findings() -> None:
    """The rules leave a renderer able to render.

    A rule that flagged f-strings, ``str.join``, equality or a conditional
    expression would be satisfied only by a package that produced no output,
    which is a different kind of vacuous pass.
    """
    permitted = (
        'body = " | ".join(cells)\n'
        'row = f"| {body} |"\n'
        'verdict = "PASS" if outcome.passed else "REFUSED"\n'
        "if outcome.name == 't-statistic':\n"
        "    pass\n"
        "if not metrics:\n"
        "    pass\n"
        "count = len(metrics)\n"
        "from qrp.optimization import PanelMetric\n"
    )

    assert computations_in(ast.parse(permitted)) == ()


def test_reporting_cannot_import_analytics() -> None:
    """Contract 5's independent siblings, asserted where a reader will look.

    ``lint-imports`` already enforces this. Restated here because the *reason*
    lives in this file: a renderer that could reach the attribution could
    recompute it, and the point of handing the result in is that it cannot.
    """
    for path in reporting_sources():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module is not None:
                assert not node.module.startswith("qrp.analytics"), path.name
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith("qrp.analytics"), path.name
