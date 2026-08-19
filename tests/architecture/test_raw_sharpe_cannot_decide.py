"""Raw Sharpe reaches no verdict, and no screen result reaches a gate.

Two guarantees, proved the same way and for the same reason.

**One — `skill.md` §11:** *"Report DSR, not raw Sharpe, for any strategy selected
from many trials."* A preference stated in a document is a preference; a
preference with no way to express the alternative is a guarantee. So
:class:`~qrp.optimization.returns.SharpeDiagnostic` has no ordering, nothing in
:mod:`qrp.optimization.gates` accepts one, and no verdict type carries one. The
number is still computed and still reported — through
:attr:`~qrp.optimization.metrics.DeflatedSharpe.observed_sharpe`, which is where
`skill.md` §13's panel gets it. What is removed is the path from it to a decision.

**Two — `architecture.md` §8.1:** the event-driven engine is *"the only engine
whose results feed DSR/PBO gates"*. P8.2 reported that ``qrp.ml.validation`` sits
below ``backtesting`` in contract 2 and so could not express that at the type
level. :mod:`qrp.optimization` sits **above** both, so it can, and this module
checks that it does.

What the provenance rules do and do not establish
--------------------------------------------------

Stated precisely, because a provenance claim that overreaches is worse than none.

* **Established.** ``qrp.backtesting.screen`` is imported nowhere in
  :mod:`qrp.optimization`, so the screen's result type has **no name** there to be
  passed under; the one constructor of the series every metric reads calls
  :func:`~qrp.backtesting.golden.require_event_driven`, which refuses it by
  ``isinstance``; and no screen type is reachable on the package's runtime
  surface. The realistic failure — someone runs the fast screen because it is
  quick, and hands the result to a gate — is closed.
* **Not established.** A caller who hand-constructs a
  :class:`~qrp.optimization.returns.NetReturnSeries` from invented numbers.
  Nothing in Python prevents that. It is worth separating from the failure this
  *does* prevent: there is no boolean to flip and no ``trusted=True``, so forging
  provenance means forging the data, and the defences there are the golden master
  and the trial chain rather than the type system.

Every rule below is run against a **planted** violation, because a rule that has
only ever seen clean code is a rule nobody has seen work (`governance.md` §8.1).
"""

from __future__ import annotations

import ast
import importlib
import pkgutil
from pathlib import Path
from typing import Final

import qrp.optimization
from qrp.backtesting.screen import ScreenResult
from qrp.optimization import GateOutcome, GoNoGo, SharpeDiagnostic
from tests.architecture.test_screen_cannot_decide import (
    annotation_names,
    parameter_types,
)

OPTIMIZATION_ROOT: Final = Path("qrp/optimization")

#: The undeflated Sharpe's type. Nothing may read it as a decision.
_DIAGNOSTIC_TYPE: Final = SharpeDiagnostic.__name__

#: The verdict types. Reached from the classes themselves rather than written as
#: literals, so renaming one breaks this module instead of silently emptying it.
_VERDICT_TYPES: Final = frozenset({GoNoGo.__name__, GateOutcome.__name__})

#: The triage tier's package. Not imported by name anywhere below: the check is
#: on the import graph, and naming the module here is how the check knows what to
#: look for, not how it acquires it.
_SCREEN_MODULE: Final = "qrp.backtesting.screen"

#: The provenance seam every series constructor must pass through.
_PROVENANCE_CALL: Final = "require_event_driven"

#: The series type whose construction the seam guards.
_SERIES_TYPE: Final = "NetReturnSeries"


def modules() -> list[Path]:
    """Return every module of the optimization package.

    Returns:
        The modules, sorted.
    """
    return sorted(OPTIMIZATION_ROOT.rglob("*.py"))


def _functions(path: Path) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Return every function defined in a module.

    Args:
        path: The module.

    Returns:
        The function definitions.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    ]


def sharpe_to_verdict(paths: list[Path]) -> list[str]:
    """Return callables that take the raw diagnostic and return a verdict.

    **This is the rule.** A function with both in its signature is the path from
    an undeflated number to a decision, whatever it is called.

    Args:
        paths: The modules to scan.

    Returns:
        ``path::function`` for each offender, sorted.
    """
    offenders: list[str] = []
    for path in paths:
        for node in _functions(path):
            returns = annotation_names(node.returns)
            if returns & _VERDICT_TYPES and _DIAGNOSTIC_TYPE in parameter_types(node):
                offenders.append(f"{path.as_posix()}::{node.name}")
    return sorted(offenders)


def verdict_fields_holding_the_diagnostic(paths: list[Path]) -> list[str]:
    """Return verdict-type fields annotated with the raw diagnostic.

    The other half of the same leak: a function that does not take one, on a type
    that carries one, is the same reachability by a different route.

    Args:
        paths: The modules to scan.

    Returns:
        ``path::Class.field`` for each offender, sorted.
    """
    offenders: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef) or node.name not in _VERDICT_TYPES:
                continue
            for statement in node.body:
                if isinstance(statement, ast.AnnAssign) and _DIAGNOSTIC_TYPE in (
                    annotation_names(statement.annotation)
                ):
                    offenders.append(
                        f"{path.as_posix()}::{node.name}."
                        f"{ast.unparse(statement.target)}"
                    )
    return sorted(offenders)


def screen_importers(paths: list[Path]) -> list[str]:
    """Return modules importing anything from the triage tier.

    Args:
        paths: The modules to scan.

    Returns:
        ``path::imported`` for each offender, sorted.
    """
    offenders: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == _SCREEN_MODULE:
                offenders.extend(
                    f"{path.as_posix()}::{alias.name}" for alias in node.names
                )
            elif isinstance(node, ast.Import):
                offenders.extend(
                    f"{path.as_posix()}::{alias.name}"
                    for alias in node.names
                    if alias.name == _SCREEN_MODULE
                )
    return sorted(offenders)


def unguarded_series_constructors(paths: list[Path]) -> list[str]:
    """Return callables returning the series type without the provenance check.

    A second constructor that skipped :func:`require_event_driven` would reopen
    the seam without touching the one that closes it.

    Args:
        paths: The modules to scan.

    Returns:
        ``path::function`` for each offender, sorted.
    """
    offenders: list[str] = []
    for path in paths:
        for node in _functions(path):
            if _SERIES_TYPE not in annotation_names(node.returns):
                continue
            calls = {
                child.func.id
                for child in ast.walk(node)
                if isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
            }
            if _PROVENANCE_CALL not in calls:
                offenders.append(f"{path.as_posix()}::{node.name}")
    return sorted(offenders)


def reachable_surface() -> dict[str, str]:
    """Return every public name bound in the package, with its defining module.

    The import-surface enumeration, walked as P8.2's sklearn boundary was: a
    re-export is caught by the binding it creates rather than by the line that
    creates it.

    Returns:
        Name to defining module, for every public attribute of every module.
    """
    surface: dict[str, str] = {}
    package = qrp.optimization
    for info in pkgutil.walk_packages(package.__path__, f"{package.__name__}."):
        module = importlib.import_module(info.name)
        for name in dir(module):
            if name.startswith("_"):
                continue
            value = getattr(module, name)
            origin = getattr(value, "__module__", type(value).__module__)
            surface[name] = origin
    for name in dir(package):
        if not name.startswith("_"):
            value = getattr(package, name)
            surface[name] = getattr(value, "__module__", type(value).__module__)
    return surface


def _plant(tmp_path: Path, name: str, source: str) -> Path:
    """Write a module containing a deliberate violation.

    Args:
        tmp_path: Where to write it.
        name: The file name.
        source: The module source.

    Returns:
        The written path.
    """
    path = tmp_path / name
    path.write_text(source, encoding="utf-8")
    return path


def test_no_callable_takes_a_raw_sharpe_and_returns_a_verdict() -> None:
    """Rule one, over the real package."""
    offenders = sharpe_to_verdict(modules())

    assert not offenders, (
        f"these callables accept an undeflated Sharpe and return a verdict: "
        f"{offenders}. skill.md 11 requires the deflated ratio for anything "
        f"selected from many trials, and a signature that admits the raw one is "
        f"the path that requirement exists to remove."
    )


def test_the_rule_fires_on_a_planted_consumer(tmp_path: Path) -> None:
    """Rule one, observed refusing.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    planted = _plant(
        tmp_path,
        "planted_consumer.py",
        "def decide(sharpe: SharpeDiagnostic) -> GoNoGo:\n"
        "    return GoNoGo()\n"
        "\n"
        "def also(value: SharpeDiagnostic, level: Decimal) -> GateOutcome:\n"
        "    return GateOutcome()\n",
    )

    offenders = sharpe_to_verdict([planted])

    assert len(offenders) == 2
    assert any(name.endswith("::decide") for name in offenders)
    assert any(name.endswith("::also") for name in offenders)


def test_no_verdict_type_carries_a_raw_sharpe() -> None:
    """Rule two, over the real package."""
    offenders = verdict_fields_holding_the_diagnostic(modules())

    assert not offenders, (
        f"these verdict fields hold an undeflated Sharpe: {offenders}. A type "
        f"that carries one hands it to every consumer of the verdict, which is "
        f"the same reachability by a different route."
    )


def test_the_field_rule_fires_on_a_planted_field(tmp_path: Path) -> None:
    """Rule two, observed refusing.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    planted = _plant(
        tmp_path,
        "planted_field.py",
        "@dataclass\n"
        "class GoNoGo:\n"
        "    raw: SharpeDiagnostic\n"
        "    universe: TrialUniverse\n",
    )

    offenders = verdict_fields_holding_the_diagnostic([planted])

    assert offenders == [f"{planted.as_posix()}::GoNoGo.raw"]


def test_the_diagnostic_has_no_ordering_and_no_truthiness() -> None:
    """The affordance is absent, not merely unused."""
    for name in ("__lt__", "__le__", "__gt__", "__ge__"):
        assert getattr(SharpeDiagnostic, name, None) is getattr(object, name, None)
    for name in ("__float__", "__int__", "__index__", "passes", "evaluate", "verdict"):
        assert not hasattr(SharpeDiagnostic, name)


def test_the_optimization_package_never_imports_the_screen() -> None:
    """The provenance rule: the triage type has no name to be passed under."""
    offenders = screen_importers(modules())

    assert not offenders, (
        f"these import the triage tier into the go/no-go package: {offenders}. "
        f"ARCHITECTURE.md 8.1 makes the event-driven engine the only one whose "
        f"results feed a DSR or PBO gate, and a name that exists is a name that "
        f"gets annotated."
    )


def test_the_import_rule_fires_on_a_planted_import(tmp_path: Path) -> None:
    """The provenance rule, observed refusing.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    planted = _plant(
        tmp_path,
        "planted_import.py",
        f"from {_SCREEN_MODULE} import ScreenResult, screen\nimport {_SCREEN_MODULE}\n",
    )

    offenders = screen_importers([planted])

    assert len(offenders) == 3
    assert any(name.endswith("::screen") for name in offenders)


def test_every_series_constructor_passes_through_the_provenance_seam() -> None:
    """A second constructor skipping the check would reopen what the first closed."""
    offenders = unguarded_series_constructors(modules())

    assert not offenders, (
        f"these build the series a metric reads without checking which tier "
        f"produced it: {offenders}. The check lives in one place so it cannot be "
        f"bypassed by adding a second place."
    )


def test_the_seam_rule_fires_on_a_planted_constructor(tmp_path: Path) -> None:
    """The seam rule, observed refusing.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    planted = _plant(
        tmp_path,
        "planted_constructor.py",
        "def quick(gross: Sequence[Decimal], run: object) -> NetReturnSeries:\n"
        "    return NetReturnSeries(values=tuple(gross), cost_drag=Decimal(0),\n"
        "                           events_delivered=len(gross))\n",
    )

    offenders = unguarded_series_constructors([planted])

    assert offenders == [f"{planted.as_posix()}::quick"]


def test_the_guarded_constructor_is_not_flagged() -> None:
    """The negative control: the rule must not fire on the code that complies.

    Without this, a rule that flagged everything would pass the planted case and
    fail the real package for the wrong reason — and the real-package assertion
    above would look like evidence.
    """
    seam_users = [
        node.name
        for path in modules()
        for node in _functions(path)
        if _SERIES_TYPE in annotation_names(node.returns)
    ]

    assert seam_users == ["net_of_cost"]


def test_no_screen_type_is_reachable_on_the_runtime_surface() -> None:
    """The binding-level proof, independent of the import-line proof."""
    surface = reachable_surface()
    offenders = sorted(
        f"{name} (from {origin})"
        for name, origin in surface.items()
        if origin == _SCREEN_MODULE
    )

    assert not offenders, (
        f"these names in the go/no-go package resolve to the triage tier: "
        f"{offenders}. An import-line scan is defeated by a re-export chain; this "
        f"reads the bindings that actually exist."
    )
    assert len(surface) > 20


def test_the_scan_is_not_vacuous() -> None:
    """The hazard is present, so absence is a result rather than a tautology.

    A boundary proved against a type that does not exist proves nothing, which is
    the vacuous-pass shape this repository has shipped before.
    """
    assert modules(), "the optimization package has no modules to scan"
    assert ScreenResult.__module__ == _SCREEN_MODULE
    assert GoNoGo.__name__ in _VERDICT_TYPES
    assert GateOutcome.__name__ in _VERDICT_TYPES
    assert _DIAGNOSTIC_TYPE == "SharpeDiagnostic"
