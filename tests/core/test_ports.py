"""Architecture tests for the kernel: purity, and ports without implementations.

Two properties are asserted here that no type checker can express.

**The kernel is pure.** ``qrp.core`` imports nothing internal and nothing outside
the standard library, performs no I/O, reads no clock and draws no randomness. A
domain object that reads the wall clock is nondeterministic and behaves
differently in a backtest than in production — the research-to-production skew the
architecture exists to prevent (ARCHITECTURE.md 1.2, 8.3).

**Ports carry no implementation.** They are Hexagonal seams. A body that crept
into a Protocol would be domain logic living where adapters are supposed to plug
in, and it would silently become the default behaviour for every adapter.
"""

from __future__ import annotations

import ast
import inspect
from decimal import Decimal
from pathlib import Path
from typing import get_type_hints

import pytest

from qrp.core import ports
from qrp.core.exceptions import InvariantViolationError

CORE_DIR = Path(__file__).resolve().parents[2] / "qrp" / "core"
CORE_MODULES = sorted(CORE_DIR.rglob("*.py"))

# Standard-library modules that would put I/O, nondeterminism or host state into
# the kernel. `datetime` is absent deliberately: the kernel needs the type, and
# the calls that read a clock are banned separately below.
BANNED_IMPORTS = frozenset(
    {
        "asyncio",
        "http",
        "io",
        "os",
        "pathlib",
        "random",
        "requests",
        "secrets",
        "shutil",
        "socket",
        "sqlite3",
        "subprocess",
        "threading",
        "time",
        "urllib",
        "uuid",
    }
)

# Attribute calls that read ambient state rather than taking it as an argument.
BANNED_CALLS = frozenset({"now", "utcnow", "today", "uuid4", "uuid1", "seed"})

BANNED_BUILTIN_CALLS = frozenset({"open", "input", "eval", "exec"})


def _module_id(path: Path) -> str:
    """Render a core module path for use as a test id.

    Args:
        path: Absolute path to a module under ``qrp/core``.

    Returns:
        The path relative to the repository root, or the bare filename if it
        lies outside — ``relative_to`` raises rather than falling back, and a
        crash while building a TEST ID takes the whole collection with it.
    """
    try:
        return str(path.relative_to(CORE_DIR.parents[1]))
    except ValueError:
        return path.name


@pytest.mark.parametrize("module_path", CORE_MODULES, ids=_module_id)
def test_core_module_imports_nothing_internal(module_path: Path) -> None:
    """No module in the kernel may import another ``qrp`` package.

    This is import-linter contract 1 asserted directly against the source, so it
    holds even for a module import-linter's graph builder cannot reach.
    """
    tree = ast.parse(module_path.read_text(encoding="utf-8"), filename=str(module_path))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("qrp.") or node.module.startswith(
                "qrp.core"
            ), f"{module_path.name} imports {node.module}; core must import nothing"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("qrp.") or alias.name.startswith(
                    "qrp.core"
                ), f"{module_path.name} imports {alias.name}"


@pytest.mark.parametrize("module_path", CORE_MODULES, ids=_module_id)
def test_core_module_imports_no_io_capable_library(module_path: Path) -> None:
    """The kernel depends on nothing that could touch the outside world."""
    tree = ast.parse(module_path.read_text(encoding="utf-8"), filename=str(module_path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
        elif isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)

    offending = imported & BANNED_IMPORTS
    assert not offending, (
        f"{module_path.name} imports {sorted(offending)}. qrp.core is I/O-free and "
        f"deterministic; time enters through the Clock port."
    )


@pytest.mark.parametrize("module_path", CORE_MODULES, ids=_module_id)
def test_core_module_reads_no_ambient_state(module_path: Path) -> None:
    """No wall-clock read, no randomness, no file access anywhere in the kernel."""
    tree = ast.parse(module_path.read_text(encoding="utf-8"), filename=str(module_path))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute):
            assert func.attr not in BANNED_CALLS, (
                f"{module_path.name} calls .{func.attr}(); the kernel is "
                f"deterministic and reads no ambient state"
            )
        elif isinstance(func, ast.Name):
            assert func.id not in BANNED_BUILTIN_CALLS, (
                f"{module_path.name} calls {func.id}(); the kernel performs no I/O"
            )


def _declared_ports() -> list[type]:
    """Collect every Protocol exported from ``qrp.core.ports``.

    Returns:
        The exported Protocol classes.
    """
    exported = [getattr(ports, name) for name in ports.__all__]
    # `_is_protocol` is the marker `typing` sets on Protocol subclasses. Reading it
    # avoids `issubclass(obj, Protocol)`, which is a runtime error for
    # non-runtime-checkable Protocols.
    return [
        obj
        for obj in exported
        if inspect.isclass(obj) and getattr(obj, "_is_protocol", False)
    ]


PORT_CLASSES = _declared_ports()


def test_ports_are_exported() -> None:
    """The ports package exports the Protocols the platform will implement."""
    assert len(PORT_CLASSES) >= 20


@pytest.mark.parametrize("port", PORT_CLASSES, ids=lambda p: p.__name__)
def test_port_methods_have_no_implementation(port: type) -> None:
    """Every port method body is a docstring and ``...`` — nothing executable.

    A body here would become the silent default for every adapter that forgets to
    override it, which is how a stub reaches production.
    """
    for name, member in inspect.getmembers(port, inspect.isfunction):
        if name.startswith("_"):
            continue
        body = ast.parse(inspect.getsource(member).strip()).body[0]
        assert isinstance(body, ast.FunctionDef)
        statements = [
            node
            for node in body.body
            if not (
                isinstance(node, ast.Expr)
                and isinstance(node.value, ast.Constant)
                and (node.value.value is Ellipsis or isinstance(node.value.value, str))
            )
        ]
        assert not statements, (
            f"{port.__name__}.{name} has an executable body. Ports are Hexagonal "
            f"seams: declaration only, implemented by adapters from the outside."
        )


@pytest.mark.parametrize("port", PORT_CLASSES, ids=lambda p: p.__name__)
def test_port_methods_are_fully_annotated(port: type) -> None:
    """Every parameter and return type is annotated.

    An unannotated port is a contract nobody can check at the boundary where the
    platform meets a vendor.
    """
    for name, member in inspect.getmembers(port, inspect.isfunction):
        if name.startswith("_"):
            continue
        hints = get_type_hints(member)
        signature = inspect.signature(member)
        for parameter in signature.parameters:
            if parameter == "self":
                continue
            assert parameter in hints, (
                f"{port.__name__}.{name}({parameter}) unannotated"
            )
        assert "return" in hints, f"{port.__name__}.{name} has no return annotation"


# --- The as-of law ----------------------------------------------------------

# Ports whose reads are historical or projected and therefore must be as-of.
AS_OF_METHODS = [
    (ports.MarketDataPort, "history"),
    (ports.HistoricalDataPort, "read"),
    (ports.HistoricalDataPort, "universe_asof"),
    (ports.HistoricalDataPort, "corporate_actions_asof"),
    (ports.DataValidationPort, "validate"),
    (ports.FeaturePort, "compute"),
    (ports.SignalPort, "resolve"),
    (ports.PortfolioConstructorPort, "target_weights"),
    (ports.ModelPort, "predict"),
    (ports.IntelligencePort, "artifacts_asof"),
    (ports.EntityResolverPort, "resolve"),
    (ports.KnowledgeGraphPort, "neighbors_asof"),
    (ports.KnowledgeGraphPort, "paths_asof"),
    (ports.EdgeLogPort, "replay_asof"),
    (ports.ResearchMemoryPort, "recall"),
    (ports.EvidenceStorePort, "evidence_for"),
]


@pytest.mark.parametrize(
    ("port", "method_name"), AS_OF_METHODS, ids=lambda v: getattr(v, "__name__", v)
)
def test_as_of_reads_require_a_mandatory_asof(port: type, method_name: str) -> None:
    """``asof`` is present and has no default on every historical read.

    A default would let a caller omit it and silently read the present, which is
    exactly the "latest" read ARCHITECTURE.md 6.3 forbids. ``asof`` is bound to
    ``decision_ts``; the two are the same instant under two names.
    """
    signature = inspect.signature(getattr(port, method_name))
    assert "asof" in signature.parameters, (
        f"{port.__name__}.{method_name} takes no asof; every historical read must"
    )
    assert signature.parameters["asof"].default is inspect.Parameter.empty, (
        f"{port.__name__}.{method_name} gives asof a default. A defaulted asof is a "
        f"latest read wearing a disguise (ARCHITECTURE.md 6.3)."
    )


def test_knowledge_graph_port_exposes_no_latest_read() -> None:
    """The graph has no "latest" method by design (ARCHITECTURE.md 20).

    A supply-chain edge disclosed in a 10-K becomes knowable at dissemination
    time, not at its period of report, so a "current neighbours" call would import
    the future into a backtest.
    """
    method_names = {
        name
        for name, _ in inspect.getmembers(ports.KnowledgeGraphPort, inspect.isfunction)
        if not name.startswith("_")
    }
    assert method_names == {"neighbors_asof", "paths_asof"}
    for name in method_names:
        assert name.endswith("_asof")


def test_execution_port_has_no_path_specific_variant() -> None:
    """One execution abstraction, not one per environment.

    A ``submit_live``/``submit_backtest`` split is precisely the
    research-to-production skew the single abstraction prevents (skill.md 16;
    ARCHITECTURE.md 5.2, 5.3).
    """
    method_names = {
        name
        for name, _ in inspect.getmembers(ports.ExecutionPort, inspect.isfunction)
        if not name.startswith("_")
    }
    assert method_names == {"submit", "cancel"}


def test_no_port_offers_a_promotion_or_deployment_method() -> None:
    """The learning plane may propose but never dispose (skill.md Core Axiom 6).

    Nothing in the port surface lets research-side code promote a model, move a
    registry alias, or deploy. Promotion is legal only through the Governance Gate
    (ARCHITECTURE.md 18.2).
    """
    forbidden = {"promote", "deploy", "set_alias", "set_champion", "transition_stage"}
    for port in PORT_CLASSES:
        names = {
            name
            for name, _ in inspect.getmembers(port, inspect.isfunction)
            if not name.startswith("_")
        }
        offending = names & forbidden
        assert not offending, f"{port.__name__} exposes {sorted(offending)}"


def test_risk_decision_cannot_veto_without_a_reason() -> None:
    """An unexplained veto cannot be reviewed, appealed, or audited."""
    with pytest.raises(InvariantViolationError, match="reason"):
        ports.RiskDecision(verdict=ports.RiskVerdict.VETOED)


def test_risk_decision_approval_is_explicit() -> None:
    """Approval is a value, never the absence of a veto."""
    decision = ports.RiskDecision(verdict=ports.RiskVerdict.APPROVED)
    assert decision.is_approved


def test_drift_signal_defaults_to_early_warning() -> None:
    """A detector output is advisory by default, not by the caller's choice."""
    signal = ports.DriftSignal(detector="adwin", statistic=Decimal("0.3"))
    assert signal.is_early_warning
    assert signal.reasons == ()


def test_drift_signal_cannot_claim_deployment_authority() -> None:
    """Detectors advise; they never deploy (ARCHITECTURE.md 21.2)."""
    with pytest.raises(InvariantViolationError, match="is_early_warning"):
        ports.DriftSignal(
            detector="adwin", statistic=Decimal("0.3"), is_early_warning=False
        )
