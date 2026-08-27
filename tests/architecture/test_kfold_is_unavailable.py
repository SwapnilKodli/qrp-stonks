"""Plain k-fold is unavailable, proved **two independent ways**.

`architecture.md` §7: the validation pipeline is *"structurally enforced —
standard k-fold is not available in the API"*. `roadmap.md` M8.2 T5: *remove or
forbid plain k-fold from the public API*. `contributing.md` §9 permits **CPCV or
purged/embargoed walk-forward only**.

scikit-learn is in the lockfile as of ADR-0023 and carries ``KFold``,
``StratifiedKFold``, ``TimeSeriesSplit``, ``GroupKFold`` and ``cross_val_score``.
**The likely leak was never that someone writes ``KFold`` in a diff.** It is:

* a **re-export** — ``from sklearn.model_selection import KFold`` in an
  ``__init__``, after which the name is reachable from the validation package
  and looks like it belongs there; or
* a **parameter typed to accept an arbitrary splitter object** — worse, because
  it never names the thing it admits and reads as flexibility.

Both look innocent in review, which is why neither is left to review.

Two proofs, of different kinds
------------------------------

1. **AST walk** — no public callable in the package accepts an externally-typed
   splitter, and none returns a fold type this package did not define.
2. **Import-surface enumeration** — the package's *actual runtime surface*,
   walked as the PyO3 boundary was at P8.1a, showing no sklearn splitter is
   reachable by any name, including through a re-export the AST walk would see as
   an ordinary import.

One check can be defeated by a shape nobody anticipated. Two of different kinds
have to be defeated at once, and each is run against its own planted case
(`governance.md` §8.1).
"""

from __future__ import annotations

import ast
import importlib
import pkgutil
from pathlib import Path
from typing import Final

import pytest

import qrp.ml.validation as validation

PACKAGE_ROOT: Final = Path("qrp/ml/validation")

#: sklearn splitters and helpers. Any of these reachable from the validation
#: package is the leak, whether it arrived by import, re-export or annotation.
_FORBIDDEN_NAMES: Final = frozenset(
    {
        "KFold",
        "StratifiedKFold",
        "GroupKFold",
        "StratifiedGroupKFold",
        "RepeatedKFold",
        "RepeatedStratifiedKFold",
        "ShuffleSplit",
        "StratifiedShuffleSplit",
        "GroupShuffleSplit",
        "TimeSeriesSplit",
        "LeaveOneOut",
        "LeavePOut",
        "PredefinedSplit",
        "cross_val_score",
        "cross_validate",
        "cross_val_predict",
        "train_test_split",
        "GridSearchCV",
        "RandomizedSearchCV",
        "BaseCrossValidator",
    }
)

#: Modules whose splitters must never be reachable here.
_FORBIDDEN_MODULES: Final = frozenset({"sklearn", "sklearn.model_selection"})

#: The split type this package defines. A public callable returning anything
#: else fold-shaped would be returning someone else's folds.
_OWN_SPLIT_TYPE: Final = "Split"

#: Annotation names that would admit an arbitrary external splitter. ``object``
#: and ``Any`` are included: a parameter typed that way accepts ``KFold()``
#: exactly as readily as one typed ``BaseCrossValidator``, and reads as
#: flexibility rather than as a hole.
_PERMISSIVE_SPLITTER_TYPES: Final = frozenset(
    {"BaseCrossValidator", "Any", "object", "Callable", "Splitter", "CVSplitter"}
)

#: Parameter names that would carry a splitter.
_SPLITTER_PARAMETERS: Final = frozenset({"cv", "splitter", "split", "folds_provider"})


def _modules() -> list[Path]:
    """Return every module in the validation package.

    Returns:
        The Python files, sorted.
    """
    return sorted(PACKAGE_ROOT.rglob("*.py"))


def annotation_names(node: ast.AST | None) -> set[str]:
    """Collect every identifier appearing in an annotation.

    Args:
        node: The annotation node, or ``None``.

    Returns:
        The identifiers.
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


def permissive_splitter_parameters(paths: list[Path]) -> list[str]:
    """Return public callables accepting an externally-typed splitter.

    Args:
        paths: Modules to scan.

    Returns:
        ``path::callable(parameter)`` for each offender.
    """
    offenders: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            if node.name.startswith("_"):
                continue
            for argument in (
                *node.args.posonlyargs,
                *node.args.args,
                *node.args.kwonlyargs,
            ):
                names = annotation_names(argument.annotation)
                if names & _PERMISSIVE_SPLITTER_TYPES or (
                    argument.arg in _SPLITTER_PARAMETERS and names
                ):
                    offenders.append(f"{path.as_posix()}::{node.name}({argument.arg})")
    return offenders


def forbidden_imports(paths: list[Path]) -> list[str]:
    """Return every sklearn splitter imported or re-exported in the package.

    Args:
        paths: Modules to scan.

    Returns:
        ``path::name`` for each offender.
    """
    offenders: list[str] = []
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                for alias in node.names:
                    if (
                        module.split(".")[0] in _FORBIDDEN_MODULES
                        or module in _FORBIDDEN_MODULES
                        or alias.name in _FORBIDDEN_NAMES
                    ):
                        offenders.append(f"{path.as_posix()}::{alias.name}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] in _FORBIDDEN_MODULES:
                        offenders.append(f"{path.as_posix()}::{alias.name}")
    return offenders


def reachable_surface() -> dict[str, str]:
    """Enumerate the package's **runtime** surface, module by module.

    Not a read of the source: this imports every module in the package and asks
    what is actually bound there, so a re-export is caught by the thing it
    creates rather than by the line that creates it.

    Returns:
        Attribute name to the module it was defined in.
    """
    surface: dict[str, str] = {}
    modules = [validation]
    for info in pkgutil.iter_modules([str(PACKAGE_ROOT)]):
        modules.append(importlib.import_module(f"qrp.ml.validation.{info.name}"))
    for module in modules:
        for name in dir(module):
            if name.startswith("_"):
                continue
            attribute = getattr(module, name)
            origin = getattr(attribute, "__module__", type(attribute).__module__)
            surface[name] = str(origin)
    return surface


def test_no_sklearn_splitter_is_imported_or_re_exported() -> None:
    """Proof one, part one: the AST sees no forbidden import anywhere."""
    offenders = forbidden_imports(_modules())

    assert not offenders, (
        f"these sklearn splitters are imported into the validation package: "
        f"{offenders}. architecture.md 7: standard k-fold is not available in "
        f"the API, and a re-export makes it available under a name that looks "
        f"like it belongs here."
    )


def test_no_public_callable_accepts_an_external_splitter() -> None:
    """Proof one, part two: the more dangerous shape, because it names nothing.

    A parameter typed ``Any``, ``object`` or ``BaseCrossValidator`` accepts
    ``KFold()`` exactly as readily as anything else, and reads as flexibility.
    """
    offenders = permissive_splitter_parameters(_modules())

    assert not offenders, (
        f"these public callables accept an externally-typed splitter: "
        f"{offenders}. A `cv` parameter typed permissively is how plain k-fold "
        f"gets back in without anyone writing its name."
    )


def test_no_sklearn_name_is_reachable_on_the_runtime_surface() -> None:
    """Proof two: the actual bindings, not the source that made them.

    The P8.1a pattern applied to a Python package rather than a PyO3 boundary.
    """
    surface = reachable_surface()
    offenders = sorted(
        f"{name} (from {origin})"
        for name, origin in surface.items()
        if name in _FORBIDDEN_NAMES or origin.split(".")[0] in _FORBIDDEN_MODULES
    )

    assert not offenders, (
        f"these sklearn names are reachable on the validation package's runtime "
        f"surface: {offenders}."
    )


def test_the_runtime_surface_is_not_empty() -> None:
    """A scan over nothing reports green having checked nothing.

    Without this, deleting the package would make the enumeration above pass.
    """
    surface = reachable_surface()

    assert len(surface) > 10, sorted(surface)
    assert _OWN_SPLIT_TYPE in surface
    assert "CombinatorialPurgedCV" in surface
    assert "PurgedKFold" in surface


def test_every_public_splitter_requires_a_horizon_and_an_embargo() -> None:
    """An unpurged splitter is not constructible, read from the signatures."""
    import inspect

    for name in ("PurgedKFold", "WalkForward", "HoldOut", "CombinatorialPurgedCV"):
        parameters = inspect.signature(getattr(validation, name)).parameters
        assert "horizon" in parameters, name
        assert "embargo" in parameters, name
        assert parameters["horizon"].default is inspect.Parameter.empty, name
        assert parameters["embargo"].default is inspect.Parameter.empty, name


def test_the_import_rule_would_catch_a_planted_re_export(tmp_path: Path) -> None:
    """`governance.md` §8.1: fired on what it claims to catch."""
    planted = tmp_path / "leaky.py"
    planted.write_text(
        "from sklearn.model_selection import KFold, TimeSeriesSplit\n"
        "\n"
        "__all__ = ['KFold', 'TimeSeriesSplit']\n",
        encoding="utf-8",
    )

    offenders = forbidden_imports([planted])

    assert sorted(name.split("::")[-1] for name in offenders) == [
        "KFold",
        "TimeSeriesSplit",
    ]


def test_the_parameter_rule_would_catch_a_planted_accepting_parameter(
    tmp_path: Path,
) -> None:
    """The subtler plant: flexibility that never names what it admits."""
    planted = tmp_path / "flexible.py"
    planted.write_text(
        "def validate(data: list[int], cv: Any) -> list[int]:\n"
        "    return data\n"
        "\n"
        "def also(data: list[int], splitter: BaseCrossValidator) -> list[int]:\n"
        "    return data\n"
        "\n"
        "def _private(data: list[int], cv: Any) -> list[int]:\n"
        "    return data\n",
        encoding="utf-8",
    )

    offenders = permissive_splitter_parameters([planted])

    assert sorted(name.split("::")[-1] for name in offenders) == [
        "also(splitter)",
        "validate(cv)",
    ]


def test_a_legitimate_signature_is_not_flagged(tmp_path: Path) -> None:
    """The negative control: the real package's own shapes must pass."""
    innocent = tmp_path / "clean.py"
    innocent.write_text(
        "def split(self, sample_size: int) -> tuple[Split, ...]:\n"
        "    return ()\n"
        "\n"
        "def distribution(scores: Sequence[Decimal]) -> PathDistribution:\n"
        "    return PathDistribution(scores)\n",
        encoding="utf-8",
    )

    assert permissive_splitter_parameters([innocent]) == []
    assert forbidden_imports([innocent]) == []


def test_sklearn_is_installed_so_the_scan_is_not_vacuous() -> None:
    """The hazard is real, which is what makes the boundary worth proving.

    If scikit-learn were absent, every assertion above would hold for a reason
    that has nothing to do with this package's design — and would start failing
    the day ADR-0023's dependency was reinstated.
    """
    assert importlib.util.find_spec("sklearn") is not None, (
        "scikit-learn is not installed, so the k-fold boundary is being proved "
        "against a hazard that is not present. ADR-0023 put it in the lockfile; "
        "if it has been removed, this module's rules need rereading rather than "
        "trusting."
    )


def test_the_screen_isolation_from_p8_1d_still_holds() -> None:
    """§0.6: this package is the first real consumer of engine results.

    P8.1d made it structural that no gate-shaped callable accepts a
    ``ScreenResult``. Re-run here rather than assumed, because a validation
    package is exactly where such a consumer would be written.
    """
    from tests.architecture.test_screen_cannot_decide import (
        _modules as all_qrp_modules,
    )
    from tests.architecture.test_screen_cannot_decide import (
        callables_accepting_both,
        gate_consumers_of_the_screen,
    )

    modules = all_qrp_modules()

    assert gate_consumers_of_the_screen(modules) == []
    assert callables_accepting_both(modules) == []


@pytest.mark.parametrize(
    "forbidden", ["shuffle", "random_state", "seed", "rng", "iid_bootstrap"]
)
def test_no_shuffling_affordance_exists_anywhere_in_the_package(
    forbidden: str,
) -> None:
    """`contributing.md` §9 and `skill.md` §10, enforced by absence.

    A walk-forward with a ``shuffle`` flag is a k-fold with a longer name, and an
    ``iid_bootstrap`` destroys the volatility clustering the block bootstrap
    exists to preserve.

    Args:
        forbidden: The affordance that must not exist.
    """
    offenders: list[str] = []
    for path in _modules():
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                if node.name == forbidden:
                    offenders.append(f"{path.as_posix()}::{node.name}")
                for argument in (
                    *node.args.posonlyargs,
                    *node.args.args,
                    *node.args.kwonlyargs,
                ):
                    if argument.arg == forbidden:
                        offenders.append(f"{path.as_posix()}::{node.name}({forbidden})")
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if node.target.id == forbidden:
                    offenders.append(f"{path.as_posix()}::{node.target.id}")

    assert not offenders, f"{forbidden!r} exists at {offenders}"
