"""The vectorized fast screen's output cannot reach a validation verdict.

`architecture.md` §8.1: the screen is for triage and the event-driven engine is
*"the only engine whose results feed DSR/PBO gates"*. `roadmap.md` M8.1 T7 marks
the screen **never for go/no-go**.

**The gates do not exist yet — P8.3 builds them.** That is exactly why the
guarantee has to be structural now: by the time DSR and PBO are written, the
question "which tier produced this number?" will be asked by someone who was not
here, about a function someone else wrote. A rule that fails when a screen result
is wired into a gate is worth more than a note saying not to.

`skill.md` §11: confusing the two tiers is how a cheap approximation acquires the
authority of an expensive one. It does not happen by decision. It happens because
both tiers produce "a number per candidate", someone writes a function taking
"the results", and a year later nobody remembers which tier fed it.

So, three rules — the M6.1a ``PosteriorExpectedReturns`` pattern:

1. The two result types **share no base**, so neither is substitutable.
2. **No callable resembling a validation gate accepts a** ``ScreenResult``.
3. **No callable accepts both types**, which would be the seam where they get
   compared as though interchangeable.

Each is run against a planted consumer, so none is a probe that has only ever
seen clean code (`governance.md` §8.1).
"""

from __future__ import annotations

import ast
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest

from qrp.backtesting.golden import ReferenceRun, require_event_driven
from qrp.backtesting.screen import ScreenResult
from qrp.core.exceptions import InvariantViolationError
from tests.architecture.test_no_order_bypasses_risk import (
    EXECUTION_SUBMIT_MARKER,
    RISK_EVALUATE_MARKER,
)

QRP_ROOT: Final = Path("qrp")

#: The triage tier's result type. Nothing may read it as a decision.
_SCREEN_TYPE: Final = "ScreenResult"

#: The event-driven tier's result type. The only one a gate may read.
_ENGINE_TYPE: Final = "ReferenceRun"

#: Name fragments that mark a callable as a validation gate. P8.3 builds DSR,
#: PBO and the t > 3.0 hurdle; P12 adds promotion. Any of these accepting a
#: screen result is the failure this module exists to catch, and listing them
#: before they exist is the point — the rule has to be in place when they arrive.
_VERDICT_MARKERS: Final = (
    "verdict",
    "deflated",
    "sharpe",
    "pbo",
    "overfit",
    "promote",
    "promotion",
    "gate",
    "approve",
    "validate",
    "validation",
    "go_no_go",
    "significance",
    "reality_check",
    "hurdle",
)


def _modules() -> list[Path]:
    """Return every Python module under ``qrp/``.

    Returns:
        The modules, sorted.
    """
    return sorted(QRP_ROOT.rglob("*.py"))


def annotation_names(node: ast.AST | None) -> set[str]:
    """Collect every identifier appearing in an annotation.

    Args:
        node: The annotation node, or ``None``.

    Returns:
        Every ``Name`` identifier and ``Attribute`` attribute inside it,
        including those nested in subscripts, unions and quoted forwards.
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
            found.update(part for part in child.value.replace("|", " ").split())
    return found


def parameter_types(node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    """Return every type named in a callable's parameters.

    Args:
        node: The function definition.

    Returns:
        The identifiers appearing in its parameter annotations.
    """
    found: set[str] = set()
    for argument in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
        found |= annotation_names(argument.annotation)
    return found


def looks_like_a_gate(node: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Report whether a callable is a validation gate by name or return type.

    Args:
        node: The function definition.

    Returns:
        Whether its name or return annotation names a verdict.
    """
    surface = node.name.lower() + " " + " ".join(annotation_names(node.returns)).lower()
    return any(marker in surface for marker in _VERDICT_MARKERS)


def gate_consumers_of_the_screen(paths: list[Path]) -> list[str]:
    """Return every gate-shaped callable that accepts a screen result.

    Args:
        paths: Modules to scan.

    Returns:
        ``path::name`` for each offender.
    """
    offenders: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            if _SCREEN_TYPE in parameter_types(node) and looks_like_a_gate(node):
                offenders.append(f"{path.as_posix()}::{node.name}")
    return offenders


def callables_accepting_both(paths: list[Path]) -> list[str]:
    """Return every callable accepting both tiers' result types.

    Args:
        paths: Modules to scan.

    Returns:
        ``path::name`` for each offender.
    """
    offenders: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            taken = parameter_types(node)
            if _SCREEN_TYPE in taken and _ENGINE_TYPE in taken:
                offenders.append(f"{path.as_posix()}::{node.name}")
    return offenders


def test_no_validation_gate_accepts_a_screen_result() -> None:
    """The load-bearing rule, over the whole package."""
    offenders = gate_consumers_of_the_screen(_modules())

    assert not offenders, (
        f"these gate-shaped callables accept a ScreenResult: {offenders}. "
        f"ARCHITECTURE.md 8.1: the vectorized screen is NEVER used for go/no-go, "
        f"and the event-driven engine is the only engine whose results feed "
        f"DSR/PBO gates."
    )


def test_no_callable_accepts_both_tiers_results() -> None:
    """The seam where the two would be compared as interchangeable."""
    offenders = callables_accepting_both(_modules())

    assert not offenders, (
        f"these callables accept both a ScreenResult and a ReferenceRun: "
        f"{offenders}. A cheap approximation and an expensive measurement are "
        f"not two values of one kind, and a function taking either will be "
        f"handed the wrong one."
    )


def test_the_two_result_types_share_no_base() -> None:
    """Neither is substitutable for the other, at the type level."""
    assert set(ScreenResult.__mro__) & set(ReferenceRun.__mro__) == {object}
    assert not issubclass(ScreenResult, ReferenceRun)
    assert not issubclass(ReferenceRun, ScreenResult)


def test_the_screen_result_carries_no_verdict_field() -> None:
    """There is nothing on the type a gate could read as a ruling."""
    fields = {field.lower() for field in ScreenResult.__dataclass_fields__}

    assert not any(
        marker in field for field in fields for marker in _VERDICT_MARKERS
    ), sorted(fields)


def test_the_rules_would_catch_a_planted_consumer(tmp_path: Path) -> None:
    """`governance.md` §8.1: fired on what they claim to catch."""
    planted = tmp_path / "gates.py"
    planted.write_text(
        "def deflated_sharpe(results: list[ScreenResult]) -> float:\n"
        "    return 0.0\n"
        "\n"
        "def compare(screen: ScreenResult, engine: ReferenceRun) -> bool:\n"
        "    return True\n"
        "\n"
        "def triage(results: list[ScreenResult]) -> list[str]:\n"
        "    return []\n",
        encoding="utf-8",
    )

    gate_offenders = gate_consumers_of_the_screen([planted])
    both_offenders = callables_accepting_both([planted])

    assert [name.split("::")[-1] for name in gate_offenders] == ["deflated_sharpe"]
    assert [name.split("::")[-1] for name in both_offenders] == ["compare"]


def test_a_legitimate_triage_consumer_is_not_flagged(tmp_path: Path) -> None:
    """The negative control: consuming a screen result for triage is the point."""
    innocent = tmp_path / "triage.py"
    innocent.write_text(
        "def shortlist(results: list[ScreenResult]) -> list[str]:\n"
        "    return []\n"
        "\n"
        "def rank(results: list[ScreenResult]) -> list[ScreenResult]:\n"
        "    return results\n",
        encoding="utf-8",
    )

    assert gate_consumers_of_the_screen([innocent]) == []
    assert callables_accepting_both([innocent]) == []


def test_the_seam_refuses_a_screen_result_verbatim() -> None:
    """The runtime half: a screen result handed to the gate seam is refused."""
    result = ScreenResult(
        candidate="alpha",
        gross_edge=Decimal(100),
        coarse_cost=Decimal(10),
        coarse_net_edge=Decimal(90),
    )

    with pytest.raises(InvariantViolationError) as caught:
        require_event_driven(result)

    assert "NEVER used for go/no-go" in str(caught.value)


def test_the_seam_accepts_an_event_driven_result() -> None:
    """The negative control for the seam."""
    run = ReferenceRun(events_delivered=0, rows=(), golden_master_safe=True)

    assert require_event_driven(run) is run


def test_the_screen_touches_neither_execution_nor_risk_ports() -> None:
    """It does not execute, so it has no business reaching either port.

    The no-order-bypasses-Risk guard is live as of P8.1c and would require the
    screen to reach the risk port if it reached the execution port. It reaches
    neither, which is the right answer rather than a lucky one.

    **The port names are imported from the guard, not written here.** The first
    draft spelled them as literals and
    ``tests/architecture/test_self_defeating_assertions.py`` caught it on the
    first run: a test asserting a token's absence while its own module contains
    that token can only pass by accident. Reading the guard's own constants is
    both correct and the single source of truth.
    """
    source = (QRP_ROOT / "backtesting" / "screen.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    reachable = (
        {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        | {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        | {
            node.name.split(".")[-1]
            for node in ast.walk(tree)
            if isinstance(node, ast.alias)
        }
    )

    assert EXECUTION_SUBMIT_MARKER not in reachable
    assert RISK_EVALUATE_MARKER not in reachable
