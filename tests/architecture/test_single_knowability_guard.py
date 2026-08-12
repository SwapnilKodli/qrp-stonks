"""One guard, one definition site — asserted mechanically, not by convention.

This is the guarantee ADR-0013 exists to protect, and its Context states the
failure in the terms that make a second implementation unacceptable:

    The failure mode of a duplicated guard is **silent**. A second
    implementation that disagrees with the first about a boundary case — ``<``
    versus ``<=``, a null, a differently-named time zone — does not raise. The
    backtest still runs; it just trades on information nobody had, and every
    downstream number stays plausible.

That is not hypothetical. P2.2 already found one: Polars refused to compare two
aware datetimes whose zones were named differently and produced an opaque
``SchemaError`` instead of a leakage verdict.

**A move is exactly when a duplicate appears** — someone leaves the old module
behind "just in case", or writes a small local copy rather than reaching for the
new import. This module makes that mechanical rather than conventional.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

import pytest

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
PRODUCTION: Final = REPO_ROOT / "qrp"

#: The guard's whole public surface. Each must be defined in exactly one module.
GUARD_NAMES: Final = (
    "AVAILABLE_TS_COLUMN",
    "assert_knowable_at",
    "filter_to_knowable",
    "require_knowable_at_write",
)

#: Where all four are expected to live, after ROADMAP.md P2.5.
EXPECTED_HOME: Final = "qrp/knowability/guard.py"


def definition_sites(name: str) -> list[str]:
    """Find every production module that *defines* a name at module level.

    An ``import`` is not a definition, so a package ``__init__`` re-exporting its
    own module does not count — that is ordinary packaging. What counts is a
    second ``def`` or a second assignment, which is the duplicate this module
    exists to forbid.

    Args:
        name: The function or constant.

    Returns:
        Repository-relative paths, in sorted order.
    """
    found: list[str] = []
    for path in sorted(PRODUCTION.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in tree.body:
            defines = (
                (
                    isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
                    and node.name == name
                )
                or (
                    isinstance(node, ast.Assign)
                    and any(
                        isinstance(t, ast.Name) and t.id == name for t in node.targets
                    )
                )
                or (
                    isinstance(node, ast.AnnAssign)
                    and isinstance(node.target, ast.Name)
                    and node.target.id == name
                )
            )
            if defines:
                found.append(path.relative_to(REPO_ROOT).as_posix())
                break
    return found


@pytest.mark.parametrize("name", GUARD_NAMES)
def test_each_guard_name_has_exactly_one_definition(name: str) -> None:
    """SV-4. One definition site per name, and it is the new home.

    Args:
        name: The function or constant under test.
    """
    sites = definition_sites(name)

    assert sites == [EXPECTED_HOME], (
        f"{name} is defined in {sites}. ADR-0013 exists because a second "
        f"implementation of this guard fails SILENTLY: it disagrees about a "
        f"boundary case, nothing raises, and the backtest trades on information "
        f"nobody had. There must be exactly one."
    )


def test_the_scan_would_notice_a_duplicate(tmp_path: Path) -> None:
    """The negative control, and it is the load-bearing half.

    A checker that reports one site because it only ever looks in one place
    proves nothing. This gives the scanner a real second definition and requires
    it to find both.

    Args:
        tmp_path: Scratch tree.
    """
    duplicate = PRODUCTION / "data" / "_m25_duplicate_probe.py"
    duplicate.write_text(
        '"""TEMPORARY probe. Removed by the test that writes it."""\n\n'
        "AVAILABLE_TS_COLUMN = 'available_ts'\n\n\n"
        "def filter_to_knowable(frame: object, asof: object) -> object:\n"
        '    """A second implementation, which is the thing being forbidden."""\n'
        "    return frame\n",
        encoding="utf-8",
    )
    try:
        column_sites = definition_sites("AVAILABLE_TS_COLUMN")
        filter_sites = definition_sites("filter_to_knowable")
    finally:
        duplicate.unlink(missing_ok=True)

    assert len(column_sites) == 2, column_sites
    assert len(filter_sites) == 2, filter_sites
    assert "qrp/data/_m25_duplicate_probe.py" in column_sites


def test_the_scan_examines_the_production_tree() -> None:
    """Class B. A duplicate hunt over an empty tree finds no duplicates."""
    modules = [p for p in PRODUCTION.rglob("*.py") if "__pycache__" not in p.parts]

    assert len(modules) > 100, f"the scan covers {len(modules)} modules"


def test_the_old_module_is_gone_from_disk() -> None:
    """T7.3, at the filesystem rather than the import system.

    A file left behind is a duplicate waiting to be imported, whether or not
    anything imports it today.
    """
    assert not (PRODUCTION / "data" / "validation" / "leakage.py").exists()
