"""A VaR-bound limit is unrepresentable in ``qrp.risk``.

`skill.md` §10 and `architecture.md` §9.2 both require VaR to be **reported and
never binding**. `roadmap.md` P7.1's acceptance criterion says it plainly: *"VaR
never used as the coherent measure."*

**This module does the stronger thing and keeps the weaker one**, exactly as
``tests/architecture/test_mvo_unrepresentable.py`` does for mean-variance
optimisation.

The AST walk below asserts that **no callable in ``qrp/risk`` accepts a VaR-shaped
type in any parameter while returning, or being, a limit**. That makes the
operation unspellable — there is no signature to write it against — rather than
merely absent today. The runtime probe that follows is the cheap belt-and-braces
half: it catches the case where someone reaches the constructor untyped.

Why the signature check is the load-bearing one: a test that a VaR limit is
absent proves it for the paths someone thought to test. A signature that cannot
express one proves it for the paths nobody thought of, which is the distinction
`PROJECT_HANDOFF.md` §7.3 names as the house pattern.
"""

from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path
from typing import Final, cast

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.risk.limits import CVaRBudget
from qrp.risk.measures import CoherentRiskMeasure, ConfidenceLevel, ValueAtRisk

PACKAGE_ROOT: Final = Path("qrp/risk")

#: Type names that carry a VaR reading. A limit constructed from one of these
#: would be a VaR-bound limit whatever it was called.
_VAR_TYPES: Final = frozenset(
    {
        "ValueAtRisk",
        "VaR",
        "Diagnostic",
        "ValueAtRiskMeasure",
        "QuantileLoss",
    }
)

#: Names that denote "this is a limit". A parameter or return annotated with one
#: of these is part of the binding surface.
_LIMIT_TYPES: Final = frozenset(
    {
        "Limit",
        "LimitBook",
        "PositionLimit",
        "GrossExposureLimit",
        "NetExposureLimit",
        "SectorLimit",
        "CorrelationLimit",
        "VolatilityLimit",
        "DrawdownLimit",
        "CVaRBudget",
        "LimitBreach",
    }
)

#: Symbols whose presence would mean a VaR limit arrived under its own name.
_FORBIDDEN_SYMBOLS: Final = (
    "var_limit",
    "value_at_risk_limit",
    "var_budget",
    "VaRLimit",
    "VaRBudget",
    "ValueAtRiskLimit",
    "ValueAtRiskBudget",
)


def _annotation_names(node: ast.AST | None) -> set[str]:
    """Collect every identifier appearing in an annotation.

    Args:
        node: The annotation node, or ``None``.

    Returns:
        Every ``Name`` identifier and ``Attribute`` attribute inside it,
        including those nested in subscripts and unions.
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
            # A stringised annotation, which `from __future__ import annotations`
            # does not produce but a quoted forward reference does.
            found.update(part for part in child.value.replace("|", " ").split())
    return found


def _module_paths() -> list[Path]:
    """Return every module in the risk package.

    Returns:
        The Python files, sorted.
    """
    return sorted(PACKAGE_ROOT.rglob("*.py"))


def test_no_callable_in_risk_binds_a_limit_to_a_var_type() -> None:
    """No signature in ``qrp.risk`` accepts a VaR reading on the limit surface.

    A function that takes a VaR-shaped type **and** returns or constructs a limit
    is the operation `roadmap.md` P7.1 forbids. There is no such signature, so
    there is nothing to call.
    """
    offenders: list[str] = []
    for path in _module_paths():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            parameters = [
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
            ]
            taken: set[str] = set()
            for argument in parameters:
                taken |= _annotation_names(argument.annotation)
            returned = _annotation_names(node.returns)
            if taken & _VAR_TYPES and (returned | taken) & _LIMIT_TYPES:
                offenders.append(f"{path}::{node.name}")

    assert not offenders, (
        f"these signatures would let a VaR reading bind a limit: {offenders}. "
        f"architecture.md 9.2 reports VaR and binds on CVaR; roadmap.md P7.1's "
        f"acceptance criterion is that VaR is never used as the coherent measure."
    )


def test_the_ast_rule_would_catch_a_var_bound_limit() -> None:
    """The gate fires on the thing it claims to catch (`governance.md` §8.1).

    A probe that only ever ran against clean code proves nothing about whether it
    can fail. This one runs the same rule against a synthesised offender.
    """
    offending = ast.parse(
        "def budget_from_var(measure: ValueAtRisk, cap: Decimal) -> CVaRBudget: ...\n"
    )
    node = offending.body[0]
    assert isinstance(node, ast.FunctionDef)

    taken = set().union(
        *(_annotation_names(argument.annotation) for argument in node.args.args)
    )
    returned = _annotation_names(node.returns)

    assert taken & _VAR_TYPES
    assert (returned | taken) & _LIMIT_TYPES


def test_no_var_limit_arrives_under_its_own_name() -> None:
    """The belt-and-braces half: a recognisable symbol would be caught too."""
    offenders: list[str] = []
    for path in _module_paths():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                if node.name in _FORBIDDEN_SYMBOLS:
                    offenders.append(f"{path}::{node.name}")
            elif isinstance(node, ast.Name) and node.id in _FORBIDDEN_SYMBOLS:
                offenders.append(f"{path}::{node.id}")

    assert not offenders, f"a VaR-bound limit appeared by name: {offenders}"


def _classes_holding_a_measure() -> dict[str, list[str]]:
    """Map each class in ``qrp/risk`` to the measure types it stores as a field.

    Returns:
        Class name to sorted measure-type names, for every class with at least
        one measure-typed field.
    """
    holders: dict[str, list[str]] = {}
    measures = {"CoherentRiskMeasure", "RiskMeasure", *_VAR_TYPES}
    for path in _module_paths():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            found: set[str] = set()
            for statement in node.body:
                if isinstance(statement, ast.AnnAssign):
                    found |= _annotation_names(statement.annotation) & measures
            if found:
                holders[node.name] = sorted(found)
    return holders


def test_exactly_one_limit_holds_a_measure_and_it_must_be_coherent() -> None:
    """The binding surface is one constructor wide, and it demands coherence.

    If a second limit took a measure, the guarantee would have to hold in two
    places. It holds in one.
    """
    holders = _classes_holding_a_measure()
    limit_holders = {
        name: types for name, types in holders.items() if name in _LIMIT_TYPES
    }

    assert limit_holders == {"CVaRBudget": ["CoherentRiskMeasure"]}, holders


def test_every_class_holding_a_var_is_a_reporting_surface_not_a_limit() -> None:
    """VaR is stored, as §9.2 requires it reported — but never by a limit.

    Three classes hold a VaR-shaped type and all three are reporting surfaces:
    ``RiskEngine`` carries the measure so it can publish a reading on every
    ruling, and ``Approval`` and ``Veto`` carry the readings themselves. None of
    them binds anything — every bound lives on a limit in the
    :class:`~qrp.risk.limits.LimitBook`, and no limit holds a VaR.
    """
    var_holders = {
        name
        for name, types in _classes_holding_a_measure().items()
        if set(types) & _VAR_TYPES
    }

    assert var_holders == {"RiskEngine", "Approval", "Veto"}
    assert not var_holders & _LIMIT_TYPES


def test_the_runtime_refuses_a_var_measure_verbatim() -> None:
    """The untyped path is closed too, and the refusal explains itself."""
    # The `cast` is the point of the test, not a workaround: the typed path is
    # already closed, so the only way to reach the constructor with a VaR is to
    # lie to the type checker. The runtime still refuses.
    untyped = cast("CoherentRiskMeasure", ValueAtRisk(ConfidenceLevel(Decimal("0.95"))))
    with pytest.raises(InvariantViolationError) as caught:
        CVaRBudget(Decimal("0.05"), untyped)

    assert "COHERENT risk measure" in str(caught.value)
