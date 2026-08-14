"""Temporary and permanent impact are separately typed, and neither substitutes.

`architecture.md` §8.2 states both halves in one sentence — *"square-root law
``I ≈ Y·σ·√(Q/V)`` (temporary impact exponent ≈ 0.5), plus **linear permanent
impact per Almgren-Chriss**"* — and the failure mode this module guards is
**conflating them**.

"Linear impact is forbidden" means **linear temporary impact**. Linear permanent
impact is correct and required. A single impact type with a configurable exponent
would satisfy neither reading: it could be made linear-temporary, which
`skill.md` §12 names an anti-pattern that drastically underestimates the cost of
large orders, and it could be made square-root-permanent, which is the same
mistake facing the other way.

So the guarantee is structural and asserted by AST walk, the M6.1a MVO pattern:

1. The two models are **separate classes sharing no base**, so neither can be
   passed where the other is expected.
2. The **permanent** model declares no exponent field at all.
3. The **temporary** model's exponent is typed, and that type's band excludes
   one, so a linear temporary model has no expression.
"""

from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest

from qrp.backtesting.impact import (
    MAX_TEMPORARY_EXPONENT,
    MIN_TEMPORARY_EXPONENT,
    LinearPermanentImpact,
    SquareRootImpact,
    TemporaryImpactExponent,
)
from qrp.core.exceptions import InvariantViolationError

PACKAGE_ROOT: Final = Path("qrp/backtesting")
IMPACT_MODULE: Final = PACKAGE_ROOT / "impact.py"

#: The class that models temporary impact.
_TEMPORARY: Final = "SquareRootImpact"

#: The class that models permanent impact.
_PERMANENT: Final = "LinearPermanentImpact"

#: The type that bounds the temporary exponent.
_EXPONENT_TYPE: Final = "TemporaryImpactExponent"


def _classes(path: Path) -> dict[str, ast.ClassDef]:
    """Return every class definition in a module, by name.

    Args:
        path: The module to parse.

    Returns:
        Class name to its definition node.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.name: node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)
    }


def _annotated_fields(node: ast.ClassDef) -> dict[str, set[str]]:
    """Return each annotated field of a class and the names in its annotation.

    Args:
        node: The class definition.

    Returns:
        Field name to the identifiers appearing in its annotation.
    """
    fields: dict[str, set[str]] = {}
    for statement in node.body:
        if isinstance(statement, ast.AnnAssign) and isinstance(
            statement.target, ast.Name
        ):
            fields[statement.target.id] = {
                child.id
                for child in ast.walk(statement.annotation)
                if isinstance(child, ast.Name)
            }
    return fields


def test_temporary_and_permanent_impact_are_separate_classes() -> None:
    """Both exist, and neither is the other."""
    classes = _classes(IMPACT_MODULE)

    assert _TEMPORARY in classes
    assert _PERMANENT in classes
    assert classes[_TEMPORARY] is not classes[_PERMANENT]


def test_neither_impact_model_inherits_from_the_other_or_a_shared_base() -> None:
    """A shared base would make one substitutable for the other.

    Read from the AST rather than from ``__mro__``: the source is where a future
    base class would be added, and this fails at that edit rather than at the
    first call site that relies on the separation.
    """
    classes = _classes(IMPACT_MODULE)
    bases = {
        name: [base.id for base in classes[name].bases if isinstance(base, ast.Name)]
        for name in (_TEMPORARY, _PERMANENT)
    }

    assert bases[_TEMPORARY] == []
    assert bases[_PERMANENT] == []
    assert set(SquareRootImpact.__mro__) & set(LinearPermanentImpact.__mro__) == {
        object
    }


def test_the_permanent_model_declares_no_exponent() -> None:
    """Linear by design: there is no field an exponent could be put in."""
    fields = _annotated_fields(_classes(IMPACT_MODULE)[_PERMANENT])

    assert set(fields) == {"coefficient"}
    assert not any("exponent" in name.lower() for name in fields)


def test_the_temporary_models_exponent_is_the_bounded_type() -> None:
    """A bare ``Decimal`` exponent would admit one; the bounded type does not."""
    fields = _annotated_fields(_classes(IMPACT_MODULE)[_TEMPORARY])

    assert fields["exponent"] == {_EXPONENT_TYPE}
    assert "Decimal" not in fields["exponent"]


def test_no_other_class_in_the_package_declares_an_exponent() -> None:
    """One bounded exponent in the package, not several to keep in step."""
    holders = [
        f"{path}::{name}"
        for path in sorted(PACKAGE_ROOT.rglob("*.py"))
        for name, node in _classes(path).items()
        for field in _annotated_fields(node)
        if "exponent" in field.lower()
    ]

    assert holders == [f"{IMPACT_MODULE}::{_TEMPORARY}"], holders


def test_the_band_excludes_one_so_linear_temporary_is_unspellable() -> None:
    """`skill.md` §12's ~0.4-0.7 range, and one is outside it."""
    assert Decimal("0.4") == MIN_TEMPORARY_EXPONENT
    assert Decimal("0.7") == MAX_TEMPORARY_EXPONENT
    assert not (MIN_TEMPORARY_EXPONENT <= Decimal(1) <= MAX_TEMPORARY_EXPONENT)


def test_the_runtime_refuses_a_linear_temporary_model_verbatim() -> None:
    """The untyped path is closed too, and the refusal explains itself."""
    with pytest.raises(InvariantViolationError) as caught:
        SquareRootImpact(
            coefficient=Decimal("1"), exponent=TemporaryImpactExponent(Decimal(1))
        )

    assert "LINEAR temporary model" in str(caught.value)


def test_the_ast_rule_would_catch_a_merged_model() -> None:
    """`governance.md` §8.1: the gate is observed firing on what it claims to catch.

    A single impact class with a bare ``Decimal`` exponent is the shape that
    would let temporary and permanent be confused. Both rules see it.
    """
    merged = ast.parse(
        "class Impact:\n"
        "    coefficient: Decimal\n"
        "    exponent: Decimal\n"
        "\n"
        "class Permanent(Impact):\n"
        "    pass\n"
    )
    classes = {
        node.name: node for node in ast.walk(merged) if isinstance(node, ast.ClassDef)
    }

    assert _annotated_fields(classes["Impact"])["exponent"] == {"Decimal"}
    assert [
        base.id for base in classes["Permanent"].bases if isinstance(base, ast.Name)
    ] == ["Impact"]


def test_no_float_literal_reaches_the_cost_package() -> None:
    """``Money`` refuses a float, and nothing here offers it one.

    The stronger claim than a boundary check: the package contains **no float at
    all**, so there is no float-to-``Decimal`` conversion to get wrong. Asserted
    over the AST, where ``1.5`` is an ``ast.Constant`` of type ``float`` whatever
    it is spelled next to.
    """
    offenders = [
        f"{path}:{node.lineno}"
        for path in sorted(PACKAGE_ROOT.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant) and isinstance(node.value, float)
    ]

    assert not offenders, (
        f"float literals in the cost package at {offenders}. Money refuses a "
        f"float at construction, and a float anywhere upstream of it is a "
        f"precision loss that Decimal arithmetic cannot undo."
    )


def test_the_float_scan_would_catch_one() -> None:
    """The negative control for the rule above."""
    offending = [
        node
        for node in ast.walk(ast.parse("rate = 0.0005\n"))
        if isinstance(node, ast.Constant) and isinstance(node.value, float)
    ]

    assert len(offending) == 1


def test_the_golden_master_path_uses_only_correctly_rounded_operations() -> None:
    """§0.2's determination, read off the source rather than asserted.

    ``Decimal.sqrt`` is correctly rounded by the General Decimal Arithmetic
    specification; ``Decimal.__pow__`` with a non-integer exponent is not. The
    branch that reaches ``pow`` must be guarded by ``is_golden_master_safe``, so
    the exact path never takes it.
    """
    source = IMPACT_MODULE.read_text(encoding="utf-8")
    tree = ast.parse(source)
    branches = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.If)
        and any(
            isinstance(child, ast.Attribute) and child.attr == "is_golden_master_safe"
            for child in ast.walk(node.test)
        )
    ]

    assert len(branches) == 1
    exact = branches[0].body
    inexact = branches[0].orelse
    assert any(
        isinstance(node, ast.Attribute) and node.attr == "sqrt"
        for statement in exact
        for node in ast.walk(statement)
    )
    assert any(
        isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow)
        for statement in inexact
        for node in ast.walk(statement)
    )
    assert not any(
        isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow)
        for statement in exact
        for node in ast.walk(statement)
    )


@pytest.mark.parametrize("forbidden", ["exp", "log", "log10", "ln", "cos", "sin"])
def test_no_libm_transcendental_appears_in_the_package(forbidden: str) -> None:
    """Only ``pow`` is outside the guarantee here, and it is guarded.

    ``exp``, ``log`` and the trigonometrics vary between libm implementations and
    versions. None appears; if one arrived it would widen the inexact set without
    widening the marking that reports it.

    Args:
        forbidden: The operation that must not appear.
    """
    offenders = [
        f"{path}:{node.lineno}"
        for path in sorted(PACKAGE_ROOT.rglob("*.py"))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(node, ast.Attribute) and node.attr == forbidden
    ]

    assert not offenders, f"{forbidden} appears at {offenders}"
