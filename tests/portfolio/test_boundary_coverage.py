"""Boundary assertions for ``qrp.portfolio``.

Two things are checked here that no other suite covers: that the numerical
dependencies stay confined to this package, and that the package's own imports
respect the dependency contracts independently of import-linter.

The containment check is not decoration — ``mypy.ini`` records SciPy and
scikit-learn as untyped and justifies that partly on containment. This is the
test that keeps the containment half true; without it the justification would be
an assertion about the codebase that nothing enforces.

It used to name one owner, and M-BASELINE.1 made that false: `qrp/ml` needs the
same linear estimators for the parsimonious baseline. This gate fired on the
import, which is the gate working. Widening it was the ruling, but a widened
containment claim is a weaker one, so the invariant it was always proxying — no
untyped numerical type reaches a public surface — is now checked directly in
``tests/architecture/test_untyped_numerics_stay_off_surfaces.py`` rather than
inferred from how many packages hold the import.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

#: The packages permitted to import the numerical stack. ``qrp/ml`` joined at
#: M-BASELINE.1: skill.md 6 makes complex ML conditional on beating a
#: parsimonious baseline, and the three linear families that baseline is made of
#: live in scikit-learn. Widening this list weakens it, which is why the
#: invariant it stands in for is now checked directly -- see
#: ``tests/architecture/test_untyped_numerics_stay_off_surfaces.py``.
OWNERS: Final = (Path("qrp/portfolio"), Path("qrp/ml"))

#: The package whose own dependency contracts are asserted below. Widening
#: ``OWNERS`` deliberately did not widen this: contracts 2 and 6 are about
#: ``qrp.portfolio``, and ``qrp.ml`` sits at a different layer.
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


def test_the_numerical_stack_is_confined_to_its_owners() -> None:
    """SciPy and scikit-learn may not spread beyond ``OWNERS``.

    Both are untyped under ``mypy --strict``. Confinement bounds WHICH packages
    may import them. It does not bound what escapes one, which is the property
    that actually protects callers and is checked in
    ``tests/architecture/test_untyped_numerics_stay_off_surfaces.py``.
    """
    offenders: list[str] = []

    for path in sorted(Path("qrp").rglob("*.py")):
        if any(owner in path.parents or path.parent == owner for owner in OWNERS):
            continue
        for module in _imported_modules(path):
            root = module.split(".")[0]
            if root in CONFINED:
                offenders.append(f"{path.as_posix()} imports {module}")

    assert not offenders, (
        "an untyped numerical dependency escaped its owning packages. mypy.ini "
        "justifies ignoring their missing stubs on the grounds that they are "
        "confined to qrp/portfolio and qrp/ml and reach no public surface; the "
        "first half stops being true at the first import elsewhere. Adding a "
        "third owner is a decision to take deliberately, not a way to make this "
        "green. Offenders:\n  " + "\n  ".join(offenders)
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
        "qrp.portfolio reached outside qrp.core. architecture.md 3.2 rule 2 "
        "makes the domain layers import only core, and contract 6 makes "
        "strategies, portfolio and risk mutually independent so that risk is "
        "applied AROUND allocation and never by it. Offenders:\n  "
        + "\n  ".join(offenders)
    )


def test_the_containment_check_would_notice_an_escape(tmp_path: Path) -> None:
    """Prove the gate fires (`governance.md` §8.1) rather than trusting it.

    Runs ``_imported_modules`` -- the detector the check above runs, not a copy
    of it -- over a synthetic module outside ``OWNERS`` that imports both. The
    first version of this probe re-parsed the source inline and asserted against
    its own walk, which proved the fixture and the copy agreed and nothing about
    the gate.

    Args:
        tmp_path: pytest temporary directory.
    """
    planted = tmp_path / "escapee.py"
    planted.write_text(
        "from scipy.cluster.hierarchy import linkage\nimport sklearn\n",
        encoding="utf-8",
    )

    roots = {module.split(".")[0] for module in _imported_modules(planted)}

    assert roots & set(CONFINED) == {"scipy", "sklearn"}
    assert not any(
        owner in planted.parents or planted.parent == owner for owner in OWNERS
    ), "the planted module must sit outside OWNERS or the skip would swallow it"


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
