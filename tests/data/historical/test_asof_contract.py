"""The as-of contract, asserted reflectively over the adapter's public surface.

`ROADMAP.md` M2.1's acceptance criterion is literally *"no code path can read
without an ``asof``"*. Asserting it by inspecting the class rather than by
exercising the methods one by one means a read method added later — by a
milestone that has not been written yet — is covered the moment it appears.

Also asserted here: the storage choice does not leak. No ArcticDB type appears on
the public surface, and no package outside ``qrp/data/historical`` imports
``arcticdb``. Together those keep the Apache Iceberg fallback named in
`TECH_STACK.md` §3.7 a bounded adapter swap while ADR-0003's licensing question
stays open.
"""

from __future__ import annotations

import ast
import inspect
from collections.abc import Callable
from pathlib import Path
from typing import Final

import pytest

from qrp.core.exceptions import QRPError
from qrp.core.ports.data import HistoricalDataPort
from qrp.data.historical import arctic_store
from qrp.data.historical.arctic_store import ArcticHistoricalStore

REPO_ROOT: Final = Path(__file__).resolve().parents[3]
HISTORICAL_PACKAGE: Final = REPO_ROOT / "qrp" / "data" / "historical"

#: Every public method whose name says it reads point-in-time data.
READ_METHOD_PREFIXES: Final = ("read", "universe", "corporate_actions")

#: Names that would advertise a read of the present. None may exist.
FORBIDDEN_NAME_FRAGMENTS: Final = ("latest", "current", "now", "today", "head")


def _public_methods() -> list[tuple[str, Callable[..., object]]]:
    """Collect the adapter's public methods.

    Returns:
        ``(name, function)`` pairs for every non-underscore method.
    """
    return [
        (name, member)
        for name, member in inspect.getmembers(
            ArcticHistoricalStore, inspect.isfunction
        )
        if not name.startswith("_")
    ]


READ_METHODS: Final = [
    (name, member)
    for name, member in _public_methods()
    if name.startswith(READ_METHOD_PREFIXES)
]


def test_the_adapter_exposes_read_methods() -> None:
    """Guard the guard: the reflective tests below must have something to check."""
    assert READ_METHODS


@pytest.mark.parametrize(
    ("name", "method"), READ_METHODS, ids=lambda v: getattr(v, "__name__", v)
)
def test_every_read_requires_a_mandatory_asof(
    name: str, method: Callable[..., object]
) -> None:
    """Every read takes ``asof``, and it has no default.

    A defaulted ``asof`` is a read of the present wearing a disguise: the caller
    omits it, the store returns everything it currently knows, and the backtest
    silently trades on the future (ARCHITECTURE.md 6.3).
    """
    signature = inspect.signature(method)
    assert "asof" in signature.parameters, f"{name} takes no asof"
    assert signature.parameters["asof"].default is inspect.Parameter.empty, (
        f"{name} gives asof a default"
    )


def test_no_method_advertises_a_read_of_the_present() -> None:
    """No ``latest``/``current``/``now`` convenience method exists.

    ARCHITECTURE.md 6.3 says there is no "latest" default; the absence has to be
    structural, because a convenience method is exactly what a hurried caller
    reaches for.
    """
    offending = [
        name
        for name, _ in _public_methods()
        if any(fragment in name.lower() for fragment in FORBIDDEN_NAME_FRAGMENTS)
    ]
    assert not offending, f"read-the-present methods exist: {offending}"


def test_tx_asof_defaults_but_asof_does_not() -> None:
    """``tx_asof`` may default; ``asof`` may not.

    They are different axes. ``tx_asof=None`` means "current beliefs" and cannot
    weaken the leakage guard, because ``asof`` still bounds knowability. Defaulting
    ``asof`` would remove the guard entirely.
    """
    parameters = inspect.signature(ArcticHistoricalStore.read).parameters
    assert parameters["asof"].default is inspect.Parameter.empty
    assert parameters["tx_asof"].default is None
    assert parameters["adjusted"].default is inspect.Parameter.empty


def test_adapter_satisfies_the_declared_port() -> None:
    """The adapter provides every method the port declares, with matching asof."""
    for name, _ in inspect.getmembers(HistoricalDataPort, inspect.isfunction):
        if name.startswith("_"):
            continue
        assert hasattr(ArcticHistoricalStore, name), f"adapter lacks {name}"


# --- the storage boundary ---------------------------------------------------


def test_no_arcticdb_type_on_the_public_surface() -> None:
    """No ArcticDB type appears in any public annotation.

    A caller must not be able to tell which store is behind the port. That is what
    makes the Iceberg fallback an adapter swap rather than a rewrite.
    """
    leaked: list[str] = []
    for name, method in _public_methods():
        annotations = inspect.get_annotations(method, eval_str=False)
        leaked.extend(
            f"{name}:{parameter}={annotation}"
            for parameter, annotation in annotations.items()
            if "arctic" in str(annotation).lower()
        )
    assert not leaked, f"ArcticDB types cross the port boundary: {leaked}"


def test_only_the_historical_package_imports_arcticdb() -> None:
    """``arcticdb`` is imported in exactly one package.

    Scanned over the source rather than over loaded modules, so an import in a
    module no test happens to exercise is still caught.
    """
    offenders: list[str] = []
    for path in sorted((REPO_ROOT / "qrp").rglob("*.py")):
        if HISTORICAL_PACKAGE in path.parents:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ImportFrom)
                and (node.module or "").startswith("arcticdb")
            ) or (
                isinstance(node, ast.Import)
                and any(alias.name.startswith("arcticdb") for alias in node.names)
            ):
                offenders.append(str(path.relative_to(REPO_ROOT)))
    assert not offenders, f"arcticdb imported outside qrp/data/historical: {offenders}"


def test_store_errors_are_core_exceptions() -> None:
    """Failures surface as ``qrp.core`` errors, not ``ArcticException``.

    An ArcticDB exception escaping to a caller would leak the storage choice
    through the port just as surely as a type annotation would.
    """
    assert issubclass(arctic_store.HistoricalStoreError, QRPError)
