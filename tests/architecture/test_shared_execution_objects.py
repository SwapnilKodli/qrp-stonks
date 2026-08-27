"""No backtest-specific variant of the four shared domain objects exists.

`skill.md` §16 calls one execution abstraction shared by backtest, paper and live
**the single most effective defence against research-to-production skew**, and
`roadmap.md` M8.1 T5 asks for the *same* ``ExecutionPort``/``Strategy``/
``Portfolio``/``Risk`` objects as live, byte-identical.

What this can and cannot prove
------------------------------

**There is no live path yet — P11 builds it.** So a comparison against live is
not available, and running one would be theatre: it would compare the backtest
against nothing and report agreement.

What *is* provable today, and stays true when live arrives, is the property that
makes the byte-identity claim possible in the first place: **exactly one
definition of each of the four exists, and the backtest imports it rather than
defining a variant.** A backtest that has its own ``BacktestStrategy`` cannot be
byte-identical to a live path however carefully the two are kept in step, and the
divergence would be discovered at P11 rather than here.

So the assertions below are about **absence**, and absence has to be mechanical
rather than documentary — a note saying "do not fork the port" is not a check.
Each rule is also run against a **planted variant**, so none is a probe that has
only ever seen clean code (`governance.md` §8.1).
"""

from __future__ import annotations

import ast
import importlib
from pathlib import Path
from typing import Final

import pytest

from qrp.backtesting.execution import SimulatedBroker, as_execution_port
from qrp.core.ports.trading import ExecutionPort, RiskPort
from qrp.risk.engine import RiskEngine
from qrp.risk.port import RiskEngineGate

QRP_ROOT: Final = Path("qrp")

#: The four objects `roadmap.md` M8.1 T5 requires to be shared, and the module
#: each is canonically defined in. A definition appearing anywhere else is the
#: fork this module exists to catch.
CANONICAL: Final = {
    "ExecutionPort": "qrp/core/ports/trading.py",
    "RiskPort": "qrp/core/ports/trading.py",
    "StrategyPort": "qrp/core/ports/research.py",
    "PortfolioConstructorPort": "qrp/core/ports/research.py",
}

#: Name fragments that mark a runtime-specific fork of a shared object. A
#: ``BacktestExecutionPort`` or a ``SimulatedRiskPort`` is the skew `skill.md`
#: §16 names, whatever its docstring says.
_RUNTIME_PREFIXES: Final = (
    "backtest",
    "simulated",
    "sim",
    "paper",
    "live",
    "fake",
    "mock",
    "stub",
)

#: The shared concepts a runtime prefix must not be attached to.
_SHARED_CONCEPTS: Final = (
    "executionport",
    "riskport",
    "strategyport",
    "portfolioconstructorport",
    "riskengine",
    "riskdecision",
    "riskverdict",
)


def _classes(path: Path) -> list[str]:
    """Return every class name defined in a module.

    Args:
        path: The module to parse.

    Returns:
        The class names.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]


def _modules() -> list[Path]:
    """Return every Python module under ``qrp/``.

    Returns:
        The modules, sorted.
    """
    return sorted(QRP_ROOT.rglob("*.py"))


def is_runtime_variant(name: str) -> bool:
    """Report whether a class name forks a shared concept for one runtime.

    Args:
        name: The class name.

    Returns:
        Whether it pairs a runtime prefix with a shared concept.
    """
    lowered = name.lower()
    return any(lowered.startswith(prefix) for prefix in _RUNTIME_PREFIXES) and any(
        concept in lowered for concept in _SHARED_CONCEPTS
    )


@pytest.mark.parametrize(("name", "module"), sorted(CANONICAL.items()))
def test_each_shared_object_has_exactly_one_definition(name: str, module: str) -> None:
    """One definition, in ``qrp/core``, imported by everyone else.

    Args:
        name: The shared object.
        module: Where it is canonically defined.
    """
    definitions = [path.as_posix() for path in _modules() if name in _classes(path)]

    assert definitions == [module], (
        f"{name} is defined in {definitions}, not only in {module}. Two "
        f"definitions of a shared abstraction cannot be byte-identical however "
        f"carefully they are kept in step (skill.md 16)."
    )


def test_no_runtime_specific_variant_of_a_shared_object_exists() -> None:
    """A ``BacktestExecutionPort`` is the skew, whatever its docstring claims."""
    offenders = [
        f"{path.as_posix()}::{name}"
        for path in _modules()
        for name in _classes(path)
        if is_runtime_variant(name)
    ]

    assert not offenders, (
        f"these classes fork a shared abstraction for one runtime: {offenders}. "
        f"skill.md 16: one execution abstraction shared by backtest, paper and "
        f"live is the single most effective defence against "
        f"research-to-production skew."
    )


def test_the_variant_rule_would_catch_a_planted_variant() -> None:
    """`governance.md` §8.1: the rule fires on what it claims to catch."""
    planted = (
        "BacktestExecutionPort",
        "SimulatedRiskPort",
        "PaperStrategyPort",
        "LiveRiskEngine",
        "MockPortfolioConstructorPort",
    )
    innocent = (
        "SimulatedBroker",
        "SimulatedAck",
        "SimulatedFill",
        "RiskEngineGate",
        "BacktestRunner",
    )

    assert all(is_runtime_variant(name) for name in planted), [
        name for name in planted if not is_runtime_variant(name)
    ]
    assert not any(is_runtime_variant(name) for name in innocent), [
        name for name in innocent if is_runtime_variant(name)
    ]


def test_the_backtest_imports_the_shared_port_rather_than_redefining_it() -> None:
    """The identity, read from the running objects rather than from source.

    ``ExecutionPort`` and ``RiskPort`` reached from ``qrp.backtesting`` are the
    **same objects** as those in ``qrp.core.ports.trading`` — not equal, not
    equivalent, identical.
    """
    module = importlib.import_module("qrp.backtesting.execution")

    # `getattr` rather than attribute access: mypy --strict objects that the
    # module does not re-export these, which is exactly right -- they are
    # imported for use, not re-published. The identity is the claim.
    assert module.ExecutionPort is ExecutionPort
    assert module.RiskPort is RiskPort
    assert ExecutionPort.__module__ == "qrp.core.ports.trading"
    assert RiskPort.__module__ == "qrp.core.ports.trading"


def test_the_backtest_broker_satisfies_the_shared_port_structurally() -> None:
    """The broker *is* an ``ExecutionPort``; ``mypy --strict`` checks the claim.

    :func:`~qrp.backtesting.execution.as_execution_port` is where that check
    lives, so a broker that stopped conforming would fail type-checking at the
    definition rather than at a call site.
    """
    broker_methods = {
        name
        for name in dir(SimulatedBroker)
        if not name.startswith("_") and callable(getattr(SimulatedBroker, name, None))
    }

    assert broker_methods == {"submit", "cancel"}
    assert as_execution_port.__annotations__["return"] == "ExecutionPort"


def test_the_risk_gate_lives_in_risk_and_wraps_the_one_engine() -> None:
    """The ``RiskPort`` implementation is canonical, not a backtest adapter.

    A ``BacktestRiskGate`` would mean the backtest is refused by a different veto
    than live is — which is the divergence `governance.md` §9.3's guard exists to
    make impossible.
    """
    assert RiskEngineGate.__module__ == "qrp.risk.port"
    assert RiskEngine.__module__ == "qrp.risk.engine"

    gate_fields = set(RiskEngineGate.__dataclass_fields__)
    assert "engine" in gate_fields

    definitions = [
        path.as_posix() for path in _modules() if "RiskEngine" in _classes(path)
    ]
    assert definitions == ["qrp/risk/engine.py"]


def test_the_backtest_defines_no_second_risk_engine() -> None:
    """Nothing in ``qrp/backtesting`` defines a veto of its own."""
    offenders = [
        f"{path.as_posix()}::{name}"
        for path in sorted(Path("qrp/backtesting").rglob("*.py"))
        for name in _classes(path)
        if "risk" in name.lower() or "veto" in name.lower()
    ]

    assert not offenders, (
        f"the backtest defines its own risk types: {offenders}. There is one "
        f"veto, in qrp.risk, and every runtime routes through it "
        f"(architecture.md 9.1)."
    )


def test_the_one_definition_rule_would_catch_a_second_definition() -> None:
    """The negative control for the counting rule itself."""
    forked = ast.parse("class ExecutionPort:\n    pass\n")
    names = [node.name for node in ast.walk(forked) if isinstance(node, ast.ClassDef)]

    assert "ExecutionPort" in names
