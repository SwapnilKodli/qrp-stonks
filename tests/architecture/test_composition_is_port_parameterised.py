"""The composed decision path names no backtest type, and cannot.

`skill.md` §16: one execution abstraction shared by backtest, paper and live is
the single most effective defence against research-to-production skew. P8.1c
proved the four domain objects are shared; M-RUNTIME.1 U1 composed them. **If the
composition acquires anything backtest-specific, the parity P8.1c proved is lost
at the layer above it** — the objects would still be shared and the thing driving
them would not be.

Two independent guarantees, and the first is structural
--------------------------------------------------------

1. **`.importlinter` contract 2 puts ``execution`` below ``backtesting``**, so
   :mod:`qrp.execution.composition` cannot import a backtest type at all. The
   names are not in its reach, and a composition written for the backtest fails
   ``lint-imports`` before it fails a test.
2. **This module walks the composition's AST anyway**, for the shapes a layer
   contract does not see: a type named in a string annotation, a duck-typed
   attribute access, a comment-level assumption that becomes a call. The
   ADR-0028 lesson applies — a substring rule catches prose and misses code, so
   the walk is structural.

The second guarantee earns its place because the first cannot fire on a
*rename*. If ``SimulatedBroker`` moved into ``qrp.core`` tomorrow, contract 2
would be satisfied and the composition would still be backtest-specific.

Every rule is run against a planted violation, because a rule that has only ever
seen clean code is a rule nobody has seen work (`governance.md` §8.1).
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: The module under scrutiny.
COMPOSITION: Final = REPO_ROOT / "qrp" / "execution" / "composition.py"

#: The package the composition must not reach.
_BACKTEST_PACKAGE: Final = "qrp.backtesting"

#: Types that exist only to serve a backtest. Named here rather than discovered,
#: because the check has to know what it is looking for -- and each one is a
#: thing a composition could plausibly reach for and must not.
_BACKTEST_ONLY_TYPES: Final = frozenset(
    {
        "SimulatedBroker",
        "SimulatedAck",
        "SimulatedFill",
        "MarketSnapshot",
        "ReferenceRun",
        "ReferenceRow",
        "ReferenceEvent",
        "ScreenResult",
        "CostModel",
        "CostSchedule",
        "FillPolicy",
        "EventEngine",
    }
)


def identifiers(path: Path) -> set[str]:
    """Return every identifier the module names, including in annotations.

    Args:
        path: The module to walk.

    Returns:
        Every ``Name`` id, ``Attribute`` attr, and word inside a string
        annotation. String forms are included because ``from __future__ import
        annotations`` turns every annotation into one, and a check that read only
        live objects would see none of them.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            found.add(node.id)
        elif isinstance(node, ast.Attribute):
            found.add(node.attr)
        elif isinstance(node, ast.arg | ast.AnnAssign | ast.FunctionDef):
            continue
    for node in ast.walk(tree):
        annotation = getattr(node, "annotation", None) or getattr(node, "returns", None)
        if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
            found.update(
                part.strip("[](),|")
                for part in annotation.value.replace("|", " ").split()
            )
    return found


def backtest_imports(path: Path) -> list[str]:
    """Return anything the module imports from the backtesting package.

    Args:
        path: The module to walk.

    Returns:
        ``module::name`` for each offender, sorted.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    offenders: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
            _BACKTEST_PACKAGE
        ):
            offenders.extend(f"{node.module}::{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Import):
            offenders.extend(
                f"{alias.name}::*"
                for alias in node.names
                if alias.name.startswith(_BACKTEST_PACKAGE)
            )
    return sorted(offenders)


def backtest_types_named(path: Path) -> list[str]:
    """Return the backtest-only types the module names anywhere.

    Args:
        path: The module to walk.

    Returns:
        The offending identifiers, sorted.
    """
    return sorted(identifiers(path) & _BACKTEST_ONLY_TYPES)


def test_the_composition_imports_nothing_from_backtesting() -> None:
    """Guarantee one, asserted rather than left to the contract alone."""
    offenders = backtest_imports(COMPOSITION)

    assert not offenders, (
        f"the composition imports from the backtesting package: {offenders}. "
        f".importlinter contract 2 puts execution BELOW backtesting, so this "
        f"should have failed lint-imports first -- if it did not, the contract "
        f"has been weakened."
    )


def test_the_composition_names_no_backtest_only_type() -> None:
    """Guarantee two: the shape a layer contract cannot see."""
    offenders = backtest_types_named(COMPOSITION)

    assert not offenders, (
        f"the composition names these backtest-only types: {offenders}. P10 and "
        f"P11 supply a different ExecutionPort and must change nothing else; a "
        f"composition that knows what kind of port it holds has lost the parity "
        f"P8.1c proved, at the layer above it."
    )


def test_the_import_rule_fires_on_a_planted_import(tmp_path: Path) -> None:
    """Observed refusing, on the shape contract 2 already forbids.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    planted = tmp_path / "planted_import.py"
    planted.write_text(
        "from qrp.backtesting.execution import SimulatedBroker\n"
        "import qrp.backtesting.golden\n",
        encoding="utf-8",
    )

    offenders = backtest_imports(planted)

    assert len(offenders) == 2
    assert any("SimulatedBroker" in name for name in offenders)


def test_the_naming_rule_fires_on_a_planted_annotation(tmp_path: Path) -> None:
    """The case contract 2 would **not** catch: a name without an import.

    A string annotation naming a backtest type -- which is what every annotation
    becomes under ``from __future__ import annotations`` -- reaches no import
    system at all. It is still a composition that knows which runtime it is in.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    planted = tmp_path / "planted_annotation.py"
    planted.write_text(
        "from __future__ import annotations\n"
        "\n"
        "\n"
        "def drive(broker: SimulatedBroker, market: MarketSnapshot) -> None:\n"
        "    return None\n",
        encoding="utf-8",
    )

    assert backtest_imports(planted) == []
    assert backtest_types_named(planted) == ["MarketSnapshot", "SimulatedBroker"]


def test_the_naming_rule_fires_on_a_planted_attribute(tmp_path: Path) -> None:
    """And on the duck-typed shape: reaching a backtest concept by attribute.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    planted = tmp_path / "planted_attribute.py"
    planted.write_text(
        "def drive(port: object) -> object:\n    return port.SimulatedBroker\n",
        encoding="utf-8",
    )

    assert backtest_types_named(planted) == ["SimulatedBroker"]


def test_the_scan_is_not_vacuous() -> None:
    """The hazard is present, so absence is a result rather than a tautology.

    A boundary proved against types that do not exist proves nothing, which is
    the vacuous-pass shape this repository has shipped before.
    """
    import qrp.backtesting.execution as backtest_execution
    import qrp.backtesting.golden as backtest_golden

    assert COMPOSITION.exists()
    assert len(identifiers(COMPOSITION)) > 40
    for name in ("SimulatedBroker", "SimulatedAck", "MarketSnapshot"):
        assert hasattr(backtest_execution, name), name
    for name in ("ReferenceRun", "ReferenceRow"):
        assert hasattr(backtest_golden, name), name


def test_the_pipeline_takes_the_port_as_a_parameter() -> None:
    """The positive statement of the same property, on the live signature."""
    import inspect

    from qrp.execution.composition import DecisionPipeline

    parameters = inspect.signature(DecisionPipeline.__init__).parameters

    assert list(parameters) == ["self", "execution", "engine", "stage", "journal"]
    assert parameters["execution"].annotation == "ExecutionPort"
    assert parameters["execution"].default is inspect.Parameter.empty
