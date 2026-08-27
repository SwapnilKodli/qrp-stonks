"""Standing gate: no historical read may resolve without an ``asof``.

``CLAUDE.md``'s standing invariant, verbatim:

    **No "latest" read exists.** Every historical, intelligence and
    knowledge-graph read takes an ``asof``, and ``asof`` is identical to
    ``decision_ts``.

``skill.md`` 17 is where it comes from: a backtest that reads the *current* state
of a belief is judging a March decision against knowledge acquired in June. The
damage is silent — the code runs, the numbers look plausible, and the strategy
is overfit to information it could not have had.

Why this is a gate and not a review note
-----------------------------------------

The invariant is easy to hold while writing a module and easy to lose in the next
one. A single convenience method — ``latest()``, or ``recall(subject)`` with
``asof`` defaulted to ``now()`` — reintroduces it, reads as helpful, and is
invisible in a diff that adds a default argument.

**A default is the specific hazard.** A missing parameter fails loudly at the
call site; a defaulted one silently answers a different question from the one
asked. So this gate does not merely require an ``asof`` parameter to exist — it
requires that it **cannot be omitted**.

Scope
-----

Every module in ``qrp/research_memory`` and ``qrp/learning``, which are the
packages P12.C gave a durable store. It is deliberately narrow: it claims nothing
about packages whose reads are not yet written, and a gate that overclaimed here
would be the same defect as one reporting green while measuring something else.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: Packages holding as-of reads today. Narrow on purpose.
SCOPED_PACKAGES: Final = ("research_memory", "learning")

#: The parameter that makes a read answerable.
ASOF: Final = "asof"

#: A function containing one of these is reading stored history.
_READ_MARKERS: Final = ("SELECT ", "select ")


def scoped_sources(root: Path = REPO_ROOT) -> tuple[Path, ...]:
    """Return every module in scope.

    Args:
        root: Tree to scan. Parameterised so a planted fixture is walked by the
            SAME code the real tree is.

    Returns:
        Module paths.
    """
    return tuple(
        path
        for package in SCOPED_PACKAGES
        for path in sorted((root / "qrp" / package).rglob("*.py"))
    )


def _is_a_read(node: ast.FunctionDef) -> bool:
    """Return whether a function reads stored history.

    Detected by the SQL it contains rather than by its name: a read called
    ``fetch``, ``get`` or ``load`` would slip a name-based rule, and the query is
    the thing that actually touches history.

    Args:
        node: The function.

    Returns:
        ``True`` if it issues a SELECT.
    """
    return any(
        isinstance(child, ast.Constant)
        and isinstance(child.value, str)
        and any(marker in child.value for marker in _READ_MARKERS)
        for child in ast.walk(node)
    )


def _asof_defect(node: ast.FunctionDef) -> str | None:
    """Return why a read's ``asof`` is unsound, or ``None`` if it is sound.

    Args:
        node: The function.

    Returns:
        A description of the defect.
    """
    arguments = node.args
    positional = [*arguments.posonlyargs, *arguments.args]
    names = [argument.arg for argument in positional] + [
        argument.arg for argument in arguments.kwonlyargs
    ]

    if ASOF not in names:
        return f"{node.name}() reads stored history with no {ASOF} parameter"

    # A default on a positional parameter is held in `defaults`, right-aligned.
    defaulted = {
        argument.arg
        for argument, default in zip(
            positional[len(positional) - len(arguments.defaults) :],
            arguments.defaults,
            strict=True,
        )
        if default is not None
    } | {
        argument.arg
        for argument, default in zip(
            arguments.kwonlyargs, arguments.kw_defaults, strict=True
        )
        if default is not None
    }

    if ASOF in defaulted:
        return (
            f"{node.name}() gives {ASOF} a default. A missing parameter fails "
            f"loudly at the call site; a defaulted one silently answers a "
            f"different question from the one asked"
        )
    return None


def latest_reads_in(root: Path = REPO_ROOT) -> dict[str, list[str]]:
    """Find every historical read that can resolve without an ``asof``.

    Args:
        root: Tree to scan.

    Returns:
        A mapping of module name to the defects found.
    """
    offenders: dict[str, list[str]] = {}
    for path in scoped_sources(root):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        defects = [
            defect
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and _is_a_read(node)
            for defect in [_asof_defect(node)]
            if defect is not None
        ]
        if defects:
            offenders[path.name] = defects
    return offenders


def candidate_count(root: Path = REPO_ROOT) -> int:
    """Return how many historical reads this gate actually inspects.

    A gate over an empty scope passes vacuously — it reports green having checked
    nothing, which is indistinguishable from success (``governance.md`` 8.1).

    Args:
        root: Tree to scan.

    Returns:
        The number of reads in scope.
    """
    total = 0
    for path in scoped_sources(root):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        total += sum(
            1
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef) and _is_a_read(node)
        )
    return total


def test_no_historical_read_resolves_without_an_asof() -> None:
    """The invariant, asserted rather than remembered."""
    count = candidate_count()
    assert count > 0, (
        f"this gate inspected {count} historical reads. A guard over an empty "
        f"scope reports green having checked nothing. If the stores have moved, "
        f"the scan is looking in the wrong place."
    )

    offenders = latest_reads_in()

    assert not offenders, (
        f"a historical read can resolve without an asof: {offenders}. CLAUDE.md: "
        f"no 'latest' read exists — every historical read takes an asof, and "
        f"asof is identical to decision_ts. A read of the CURRENT state judges a "
        f"past decision against knowledge it could not have had, and the damage "
        f"is silent (skill.md 17)."
    )


def _plant(tmp_path: Path, package: str, source: str) -> Path:
    """Write a fixture module inside a fake package tree.

    Args:
        tmp_path: The fixture root.
        package: Which scoped package to plant it in.
        source: Module source.

    Returns:
        The fixture root, ready to pass as ``root``.
    """
    directory = tmp_path / "qrp" / package
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "planted.py").write_text(source, encoding="utf-8")
    return tmp_path


def test_the_gate_fires_on_a_read_with_no_asof(tmp_path: Path) -> None:
    """Observe it failing, rather than trusting that it would."""
    root = _plant(
        tmp_path,
        "research_memory",
        "def recall(subject):\n"
        "    return execute('SELECT kind FROM research_memory WHERE s = %s')\n",
    )

    assert latest_reads_in(root) == {
        "planted.py": ["recall() reads stored history with no asof parameter"]
    }


def test_the_gate_fires_on_a_defaulted_asof(tmp_path: Path) -> None:
    """The subtler half, and the one a diff hides.

    A default reads as a convenience and is invisible in review, but it turns
    every call site that omits it into a latest-read.
    """
    root = _plant(
        tmp_path,
        "research_memory",
        "def recall(subject, asof=None):\n"
        "    return execute('SELECT kind FROM research_memory')\n",
    )

    defects = latest_reads_in(root)["planted.py"]

    assert len(defects) == 1
    assert "gives asof a default" in defects[0]


def test_the_gate_passes_on_a_mandatory_asof(tmp_path: Path) -> None:
    """The negative control a demonstration requires (ruling G1).

    Without this, a gate that flagged every read would satisfy both tests above.
    """
    root = _plant(
        tmp_path,
        "research_memory",
        "def recall(subject, asof):\n"
        "    return execute('SELECT kind FROM research_memory')\n",
    )

    assert latest_reads_in(root) == {}


def test_the_gate_ignores_a_function_that_reads_nothing(tmp_path: Path) -> None:
    """A second control: it must not demand an asof of every function.

    A gate that required one everywhere would flag constructors, validators and
    digest helpers — and a checker that flags everything gets switched off.
    """
    root = _plant(
        tmp_path,
        "learning",
        "def digest(finding):\n    return sha256(finding).hexdigest()\n",
    )

    assert latest_reads_in(root) == {}
