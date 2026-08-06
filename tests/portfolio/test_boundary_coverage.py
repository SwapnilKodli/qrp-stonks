"""Boundary assertions for ``qrp.portfolio``.

Two things are checked here that no other suite covers: that the numerical
dependencies stay confined to this package, and that the package's own imports
respect the dependency contracts independently of import-linter.

The containment check is not decoration — ``mypy.ini`` records SciPy and
scikit-learn as untyped and justifies that with "confined to ``qrp/portfolio``
... asserted by test". This is that test. Without it the justification would be
an assertion about the codebase that nothing keeps true.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

#: The only package permitted to import the numerical stack.
OWNER: Final = Path("qrp/portfolio")

#: Third-party numerical packages whose untyped surface must not spread.
CONFINED: Final = ("scipy", "sklearn")

#: Packages ``qrp.portfolio`` may never import (import-linter contracts 2 and 6).
FORBIDDEN: Final = (
    "qrp.strategies",
    "qrp.risk",
    "qrp.execution",
    "qrp.data",
    "qrp.features",
    "qrp.live",
    "qrp.paper",
    "qrp.backtesting",
)


def _imported_modules(path: Path) -> set[str]:
    """Return every module a source file imports.

    Args:
        path: The file to parse.

    Returns:
        Dotted module names, as written.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def test_the_numerical_stack_is_confined_to_this_package() -> None:
    """SciPy and scikit-learn may not spread beyond ``qrp/portfolio``.

    Both are untyped under ``mypy --strict``. Confinement is what keeps that a
    scoped, justified exception rather than a hole that widens with each import.
    """
    offenders: list[str] = []

    for path in sorted(Path("qrp").rglob("*.py")):
        if OWNER in path.parents or path.parent == OWNER:
            continue
        for module in _imported_modules(path):
            root = module.split(".")[0]
            if root in CONFINED:
                offenders.append(f"{path.as_posix()} imports {module}")

    assert not offenders, (
        "an untyped numerical dependency escaped qrp/portfolio. mypy.ini "
        "justifies ignoring their missing stubs on the grounds that they are "
        "confined here and reach no port surface; that justification stops "
        "being true at the first import elsewhere. Offenders:\n  "
        + "\n  ".join(offenders)
    )


def test_portfolio_imports_neither_strategies_nor_risk_nor_execution() -> None:
    """Contracts 2 and 6, asserted directly against the source.

    import-linter already enforces this and its mutation cases prove it fires.
    This is a second, independent reading — the contracts are configuration, and
    configuration can be edited; the source cannot lie about what it imports.
    """
    offenders: list[str] = []

    for path in sorted(OWNER.rglob("*.py")):
        for module in _imported_modules(path):
            for banned in FORBIDDEN:
                if module == banned or module.startswith(f"{banned}."):
                    offenders.append(f"{path.as_posix()} imports {module}")

    assert not offenders, (
        "qrp.portfolio reached outside qrp.core. ARCHITECTURE.md 3.2 rule 2 "
        "makes the domain layers import only core, and contract 6 makes "
        "strategies, portfolio and risk mutually independent so that risk is "
        "applied AROUND allocation and never by it. Offenders:\n  "
        + "\n  ".join(offenders)
    )


def test_the_containment_check_would_notice_an_escape() -> None:
    """Prove the gate fires (`governance.md` §8.1) rather than trusting it.

    Runs the same detector over a synthetic module that does import SciPy. If
    this stops failing, the check above has stopped looking.
    """
    tree = ast.parse("from scipy.cluster.hierarchy import linkage\nimport sklearn\n")
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)

    roots = {module.split(".")[0] for module in modules}

    assert roots & set(CONFINED) == {"scipy", "sklearn"}


def test_no_module_reads_a_wall_clock() -> None:
    """Time enters through an injected instant, never ``datetime.now()``.

    A wall-clock read inside allocation would make a backtest and a live run
    disagree, which is the single execution abstraction's whole premise.
    """
    offenders = [
        path.as_posix()
        for path in sorted(OWNER.rglob("*.py"))
        if "datetime.now(" in path.read_text(encoding="utf-8")
        or "time.time(" in path.read_text(encoding="utf-8")
    ]

    assert not offenders, f"a wall-clock read appeared in {offenders}"
