"""Standing gate: an untyped numerical type never reaches a public surface.

`mypy.ini` exempts SciPy and scikit-learn from ``--strict`` because neither
ships a ``py.typed`` marker. That exemption is defensible only while the untyped
types stay *inside* the packages permitted to import them. The moment one
appears in a public signature, every caller in the repository is typing against
``Any`` -- and ``--strict`` is silently off along that call path, which is the
condition the exemption was written to avoid rather than to create.

Until M-BASELINE.1 the justification proxied that invariant with a containment
claim: "confined to ``qrp/portfolio``". It was true only by the accident of
there being one such package, and `qrp/ml/baselines.py` made it false. The
containment gate fired, correctly. Widening the exemption to name a second
package is only honest if the property the claim was standing in for is checked
directly, so this module checks it directly.

The two gates are complementary and neither subsumes the other. Containment
(`tests/portfolio/test_boundary_coverage.py`) bounds **which packages may
import** an untyped dependency. This bounds **what may escape one**, which is
the half that actually protects callers -- and it would keep protecting them if
containment were widened again.

Every probe below runs :func:`escapes`, the same function the real scan runs.
A planted case that re-implements the detector proves only that the fixture and
the copy agree.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: Third-party roots that `mypy.ini` exempts from ``--strict``.
CONFINED: Final = frozenset({"scipy", "sklearn"})


def _confined_bindings(tree: ast.Module) -> frozenset[str]:
    """Return every local name bound to a confined package.

    Args:
        tree: The parsed module.

    Returns:
        The names, as they are usable in an annotation in this module.
    """
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in CONFINED:
                    names.add(alias.asname or root)
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module
            and node.module.split(".")[0] in CONFINED
        ):
            names.update(alias.asname or alias.name for alias in node.names)
    return frozenset(names)


def _referenced(expression: ast.expr) -> set[str]:
    """Return every bare name an expression mentions.

    String annotations are re-parsed, so a postponed annotation cannot hide a
    type from this walk by being spelled as a literal.

    Args:
        expression: The annotation or assigned value.

    Returns:
        The names.
    """
    found: set[str] = set()
    for node in ast.walk(expression):
        if isinstance(node, ast.Name):
            found.add(node.id)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            try:
                found |= _referenced(ast.parse(node.value, mode="eval").body)
            except SyntaxError:
                continue
    return found


def _is_public(name: str) -> bool:
    """Whether a name forms part of a module public surface.

    Dunders count: ``__init__`` is as much a surface as any other constructor.

    Args:
        name: The identifier.

    Returns:
        True if callers outside the module may reach it.
    """
    return not name.startswith("_") or (name.startswith("__") and name.endswith("__"))


def _surfaces(body: list[ast.stmt], prefix: str = "") -> Iterator[tuple[str, ast.expr]]:
    """Yield every public annotation site in a statement list.

    A nested function body is deliberately not descended into: a type used
    inside a function is an implementation detail, which is precisely the usage
    this gate must keep permitted.

    Args:
        body: Statements to inspect.
        prefix: Dotted path of the enclosing class, for the offender label.

    Yields:
        The site label and the expression that must not name a confined type.
    """
    for node in body:
        if isinstance(node, ast.ClassDef):
            if _is_public(node.name):
                yield from _surfaces(node.body, f"{prefix}{node.name}.")
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            if not _is_public(node.name):
                continue
            arguments = node.args
            for argument in (
                *arguments.posonlyargs,
                *arguments.args,
                *arguments.kwonlyargs,
                arguments.vararg,
                arguments.kwarg,
            ):
                if argument is not None and argument.annotation is not None:
                    yield (
                        f"{prefix}{node.name}(param {argument.arg})",
                        argument.annotation,
                    )
            if node.returns is not None:
                yield f"{prefix}{node.name}(return)", node.returns
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and _is_public(node.target.id):
                yield f"{prefix}{node.target.id}", node.annotation
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and _is_public(target.id):
                    yield f"{prefix}{target.id} (alias)", node.value


def escapes(source: str) -> tuple[str, ...]:
    """Return every public surface in one module that names a confined type.

    Args:
        source: Python source.

    Returns:
        Offender labels, empty when the module is clean.
    """
    tree = ast.parse(source)
    bound = _confined_bindings(tree)
    if not bound:
        return ()
    return tuple(
        f"{label} names {', '.join(sorted(hit))}"
        for label, expression in _surfaces(tree.body)
        if (hit := _referenced(expression) & bound)
    )


# --- the gate proper ---------------------------------------------------------


def test_no_public_surface_in_qrp_exposes_an_untyped_numeric() -> None:
    """The invariant `mypy.ini` exemption rests on."""
    offenders: list[str] = []
    for path in sorted((REPO_ROOT / "qrp").rglob("*.py")):
        offenders.extend(
            f"{path.relative_to(REPO_ROOT).as_posix()}: {offender}"
            for offender in escapes(path.read_text(encoding="utf-8"))
        )

    assert not offenders, (
        "an untyped numerical type reached a public surface. `mypy.ini` waives "
        "--strict for SciPy and scikit-learn because neither ships py.typed; "
        "that waiver holds only while the types stay inside the packages that "
        "import them. On this surface every caller is now typing against Any. "
        "Offenders:\n  " + "\n  ".join(offenders)
    )


def test_the_scan_reaches_modules_that_import_a_confined_package() -> None:
    """Non-vacuity. A scan finding no imports would pass while looking nowhere.

    This is the check that separates "nothing escapes" from "nothing was
    examined" -- the failure mode this repository has shipped eight times.
    """
    importers = [
        path.relative_to(REPO_ROOT).as_posix()
        for path in sorted((REPO_ROOT / "qrp").rglob("*.py"))
        if _confined_bindings(ast.parse(path.read_text(encoding="utf-8")))
    ]

    assert len(importers) >= 3, (
        f"only {importers} import a confined package. Either the numerical "
        f"stack left the tree -- in which case the `mypy.ini` exemption should "
        f"go with it -- or this scan is looking in the wrong place."
    )


# --- it fires: every way a type can reach a surface --------------------------

_IMPORT: Final = "from sklearn.linear_model import Ridge\n"


def test_a_return_annotation_is_caught() -> None:
    """PROBE 1a. The most direct escape."""
    assert escapes(_IMPORT + "def fit() -> Ridge: ...\n")


def test_a_parameter_annotation_is_caught() -> None:
    """PROBE 1b. Inbound is as leaky as outbound."""
    assert escapes(_IMPORT + "def score(model: Ridge) -> float: ...\n")


def test_a_postponed_string_annotation_is_caught() -> None:
    """PROBE 1c. Quoting a type must not hide it from the walk."""
    assert escapes(_IMPORT + 'def fit() -> "Ridge": ...\n')


def test_a_public_dataclass_field_is_caught() -> None:
    """PROBE 1d. A field is a surface; ``FittedBaseline`` is why this matters."""
    assert escapes(_IMPORT + "class Result:\n    model: Ridge\n")


def test_a_public_alias_is_caught() -> None:
    """PROBE 1e. Re-exporting under a local name defeats an annotation-only walk.

    Without this, ``Estimator = Ridge`` would let any package import
    ``qrp.ml.baselines.Estimator`` and annotate with it while importing no
    confined package itself -- passing containment, and passing a check that
    looked only at annotations.
    """
    assert escapes(_IMPORT + "Estimator = Ridge\n")


def test_an_aliased_module_import_is_caught() -> None:
    """PROBE 1f. ``import sklearn as sk`` binds a different name."""
    assert escapes("import sklearn as sk\ndef fit() -> sk.base.BaseEstimator: ...\n")


# --- it does not fire on the usage the exemption exists to permit ------------


def test_use_inside_a_function_body_is_not_a_surface() -> None:
    """The negative control that carries the weight.

    This is exactly what `qrp/ml/baselines.py` does: construct an estimator,
    read its coefficients, convert to ``Decimal``, and let it die at the end of
    the call. A gate that flagged this would forbid the dependency outright
    rather than bound it, and would be worked around rather than obeyed.
    """
    source = _IMPORT + (
        "def fit(rows: list[float]) -> tuple[float, ...]:\n"
        "    model = Ridge(alpha=1.0)\n"
        "    model.fit([[r] for r in rows], rows)\n"
        "    return tuple(float(c) for c in model.coef_)\n"
    )

    assert escapes(source) == ()


def test_a_private_helper_may_be_annotated() -> None:
    """A module-internal signature is not a surface callers can reach."""
    assert escapes(_IMPORT + "def _configure(model: Ridge) -> Ridge: ...\n") == ()


def test_a_method_on_a_private_class_may_be_annotated() -> None:
    """Privacy is inherited from the enclosing scope, not judged leaf by leaf."""
    source = _IMPORT + "class _Box:\n    def hold(self, model: Ridge) -> None: ...\n"

    assert escapes(source) == ()


def test_a_module_importing_nothing_confined_is_clean() -> None:
    """The detector must not flag an unrelated name that happens to collide."""
    assert escapes("Ridge = 3\ndef fit() -> int: ...\n") == ()
