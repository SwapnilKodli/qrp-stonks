"""The `relative_to` class, mechanised: a repo-relative path with no fallback.

**This defect has occurred four times**, and on at least three of them it sat in
a branch that only runs when something is already wrong:

1. ``check_gate_parity._read`` — ``raise FileNotFoundError(f"{path.relative_to(
   REPO_ROOT)}…")``. The check crashed while REPORTING the site it could not read.
2. M-AUDIT.1's Class A checker — building a ``Finding`` for a module under
   ``tmp_path``, which is not a subpath of the repository.
3. ``render_defect_map.main`` — the success message, whenever the destination is
   redirected.
4. ``check_contract_pin._load_pin`` — ``raise FileNotFoundError`` again, found by
   the very test written to prove the missing-pin refusal works.

`pathlib` makes this easy to get wrong: ``relative_to`` **raises** ``ValueError``
for a path outside the base rather than returning anything. So the failure lands
in the least-exercised code in the repository — a gate's reporting path — where
it converts a legible finding into a traceback. In CI a traceback reads as a
broken tool, gets retried, or gets dismissed as flakiness. It does not read as
*"the check is telling you something"*.

Three occurrences triggered mechanisation for the self-defeating assertion string
(`tests/architecture/test_self_defeating_assertions.py`). This is at four.

The rule
--------

A ``x.relative_to(base)`` call is **safe** when either:

* it sits inside a ``try`` whose handler catches ``ValueError``; or
* ``x`` is the loop variable of a ``for`` over ``base.glob(...)``,
  ``base.rglob(...)`` or ``base.iterdir()`` — then ``x`` is under ``base`` by
  construction and no fallback is reachable.

Anything else — a function parameter, a module constant, a value from an
arbitrary call — can be handed a path outside the base, and must carry the
fallback idiom from ``check_doc_integrity._named``.

**The negative control matters.** The Class A checker's first version flagged two
innocent tests because its reader set was too broad, and a checker that flags
everything gets switched off. ``check_doc_integrity.docs_on_disk`` computes
``path.relative_to(DOCS)`` over ``DOCS.rglob("*.md")`` and must stay unflagged.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: Iteration that guarantees membership under the base being subtracted.
_CONSTRUCTIVE: Final = frozenset({"glob", "rglob", "iterdir", "walk"})


@dataclass(frozen=True, slots=True)
class Finding:
    """One unguarded repo-relative path computation.

    Attributes:
        module: Repository-relative path, or the bare name if outside.
        function: The enclosing function.
        line: Where the call sits.
        expression: The call, as source.
    """

    module: str
    function: str
    line: int
    expression: str

    def rendered(self) -> str:
        """Render for a report.

        Returns:
            A one-line description.
        """
        return (
            f"  {self.module}:{self.line} in {self.function}() — "
            f"{self.expression} has no fallback for a path outside the base"
        )


def _display(path: Path) -> str:
    """Render a path, tolerating one outside the repository.

    The very idiom this module exists to require, applied to itself: the scanner
    is run over fixture trees under ``tmp_path``.

    Args:
        path: Any path.

    Returns:
        A repository-relative path where possible, else the bare name.
    """
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.name


def _guarded_by_try(tree: ast.AST, node: ast.expr) -> bool:
    """Report whether a node sits inside a ``try`` catching ``ValueError``.

    Args:
        tree: The enclosing module.
        node: The call.

    Returns:
        True if a ValueError handler covers it.
    """
    for candidate in ast.walk(tree):
        if not isinstance(candidate, ast.Try):
            continue
        covered = any(
            body.lineno <= node.lineno <= (body.end_lineno or body.lineno)
            for body in candidate.body
        )
        if not covered:
            continue
        for handler in candidate.handlers:
            names = (
                [handler.type]
                if isinstance(handler.type, ast.Name | ast.Attribute)
                else getattr(handler.type, "elts", [])
            )
            if any(ast.unparse(name).endswith("ValueError") for name in names):
                return True
    return False


def _constructive_bases(tree: ast.AST) -> dict[str, set[str]]:
    """Map each ``for`` target to the bases it is guaranteed to sit under.

    ``for p in DOCS.rglob("*.md")`` binds ``p`` to a path under ``DOCS``, so
    ``p.relative_to(DOCS)`` cannot raise.

    Args:
        tree: The module.

    Returns:
        Loop-variable name to the set of base expressions.
    """
    bound: dict[str, set[str]] = {}

    def record(target: ast.expr, iterable: ast.expr) -> None:
        if not isinstance(target, ast.Name):
            return
        for inner in ast.walk(iterable):
            if (
                isinstance(inner, ast.Call)
                and isinstance(inner.func, ast.Attribute)
                and inner.func.attr in _CONSTRUCTIVE
            ):
                bound.setdefault(target.id, set()).add(ast.unparse(inner.func.value))

    for node in ast.walk(tree):
        if isinstance(node, ast.For):
            record(node.target, node.iter)
        # Comprehensions are not ast.For, and the first version of this scanner
        # missed them -- which flagged its OWN negative control, because
        # check_doc_integrity.docs_on_disk is a set comprehension.
        elif isinstance(
            node, ast.ListComp | ast.SetComp | ast.DictComp | ast.GeneratorExp
        ):
            for generator in node.generators:
                record(generator.target, generator.iter)
    return bound


def _aliases(tree: ast.AST) -> dict[str, str]:
    """Map simple ``name = <expr>`` bindings to their source text.

    Without this the scanner reported two false positives: both dormant guards
    write ``base = root / "qrp" / package`` and then ``path.relative_to(root)``
    over ``base.rglob("*.py")``. That is safe by construction, and only the
    intermediate name hid it.

    Args:
        tree: The module.

    Returns:
        Name to the unparsed right-hand side.
    """
    bound: dict[str, str] = {}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        ):
            bound[node.targets[0].id] = ast.unparse(node.value)
        # `NAME: Final = expr` is an AnnAssign, not an Assign, and this house
        # annotates every module constant that way. Missing it meant every
        # repo-rooted constant looked opaque to the scanner.
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.value is not None
        ):
            bound[node.target.id] = ast.unparse(node.value)
    return bound


def _under(glob_base: str, base: str) -> bool:
    """Report whether globbing ``glob_base`` yields paths under ``base``.

    Two shapes, both principled and both real in this tree:

    * ``base / "sub"`` is under ``base`` — so ``(REPO_ROOT / "tests").rglob(...)``
      is safe against ``relative_to(REPO_ROOT)``.
    * ``X`` is under ``X.parents[n]`` — so ``CORE_DIR.rglob(...)`` is safe
      against ``relative_to(CORE_DIR.parents[1])``.

    Args:
        glob_base: The expression that was globbed.
        base: The expression passed to ``relative_to``.

    Returns:
        True when membership is guaranteed by construction.
    """
    left, right = glob_base.strip("()"), base.strip("()")
    if left == right:
        return True
    if left.startswith(f"{right} /") or left.startswith(f"{right}/"):
        return True
    return right.startswith(f"{left}.parents")


def _scope(tree: ast.AST, node: ast.expr) -> ast.AST:
    """Return the innermost function containing a node, else the module.

    Args:
        tree: The module.
        node: The call.

    Returns:
        The subtree whose bindings are in scope.
    """
    best: ast.AST = tree
    span: int | None = None
    for candidate in ast.walk(tree):
        if not isinstance(candidate, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        end = candidate.end_lineno or candidate.lineno
        if candidate.lineno <= node.lineno <= end:
            width = end - candidate.lineno
            if span is None or width < span:
                best, span = candidate, width
    return best


def _enclosing(tree: ast.AST, node: ast.expr) -> str:
    """Name the function containing a node.

    Args:
        tree: The module.
        node: The call.

    Returns:
        The innermost function name, or ``<module>``.
    """
    best, span = "<module>", None
    for candidate in ast.walk(tree):
        if not isinstance(candidate, ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        end = candidate.end_lineno or candidate.lineno
        if candidate.lineno <= node.lineno <= end:
            width = end - candidate.lineno
            if span is None or width < span:
                best, span = candidate.name, width
    return best


def scan(path: Path) -> list[Finding]:
    """Find unguarded repo-relative path computations in one module.

    Args:
        path: A Python module.

    Returns:
        Findings, in source order.
    """
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text, filename=str(path))
    findings: list[Finding] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not isinstance(node.func, ast.Attribute) or node.func.attr != "relative_to":
            continue
        if not node.args:
            continue

        # `constructive` is scoped to the ENCLOSING FUNCTION. A module-wide map
        # let a safe `for path in X.glob(...)` in one function mark every other
        # function's `path` safe, and that silently hid a real finding in
        # check_tier_gating.main. A checker that under-reports is worse than one
        # that over-reports: nobody goes looking for what it did not say.
        #
        # `aliases` is deliberately NOT scoped the same way. A module-level
        # constant IS in scope inside every function, and scoping it out produced
        # a false positive on the first module written after M-GATE.6:
        # `PRODUCTION = REPO_ROOT / "qrp"` at module level, then
        # `path.relative_to(REPO_ROOT)` over `PRODUCTION.rglob(...)` inside a
        # function. That is safe by construction and the scanner could not see
        # it. The leak this scoping prevents is loop TARGETS, not constants.
        scope = _scope(tree, node)
        constructive = _constructive_bases(scope)
        aliases = _aliases(tree) | _aliases(scope)

        receiver = ast.unparse(node.func.value)
        base = ast.unparse(node.args[0])
        globbed = constructive.get(receiver, set())
        expanded = {aliases.get(g, g) for g in globbed} | globbed
        if any(_under(g, base) for g in expanded):
            continue
        if _guarded_by_try(tree, node):
            continue

        findings.append(
            Finding(
                module=_display(path),
                function=_enclosing(tree, node),
                line=node.lineno,
                expression=ast.unparse(node),
            )
        )
    return findings


def scan_tree(*roots: Path) -> list[Finding]:
    """Scan every module under the given roots.

    Args:
        *roots: Directories to walk.

    Returns:
        Every finding.
    """
    return [
        finding
        for root in roots
        for path in sorted(root.rglob("*.py"))
        if "__pycache__" not in path.parts
        for finding in scan(path)
    ]


# --- the four historical instances, reproduced -------------------------------

#: 1. check_gate_parity._read. A raise, with the path interpolated.
_INSTANCE_PARITY = '''"""Fixture."""

from pathlib import Path

REPO_ROOT = Path("/repo")


def _read(path: Path) -> str:
    """Read a site file."""
    if not path.exists():
        raise FileNotFoundError(
            f"{path.relative_to(REPO_ROOT).as_posix()} is missing; refusing."
        )
    return path.read_text(encoding="utf-8")
'''

#: 2. The Class A checker, building a Finding for a module under tmp_path.
_INSTANCE_CLASS_A = '''"""Fixture."""

from pathlib import Path

REPO_ROOT = Path("/repo")


def scan(path: Path) -> list[str]:
    """Scan one module."""
    return [f"{path.relative_to(REPO_ROOT).as_posix()}:1 finding"]
'''

#: 3. render_defect_map.main, reporting where it wrote.
_INSTANCE_RENDER = '''"""Fixture."""

import sys
from pathlib import Path

REPO_ROOT = Path("/repo")
DOCUMENT = REPO_ROOT / "docs" / "map.md"


def main() -> int:
    """Write the document."""
    DOCUMENT.write_text("x", encoding="utf-8")
    sys.stdout.write(f"wrote {DOCUMENT.relative_to(REPO_ROOT).as_posix()}\\n")
    return 0
'''

#: 4. check_contract_pin._load_pin. A raise again, found by its own test.
_INSTANCE_PIN = '''"""Fixture."""

from pathlib import Path

REPO_ROOT = Path("/repo")
PIN = REPO_ROOT / "pin.json"


def _load_pin() -> str:
    """Read the pin."""
    if not PIN.exists():
        raise FileNotFoundError(
            f"{PIN.relative_to(REPO_ROOT).as_posix()} is missing."
        )
    return PIN.read_text(encoding="utf-8")
'''

#: The correct shapes. NEITHER may be flagged.
_CONTROL_SAFE = '''"""Fixture."""

from pathlib import Path

REPO_ROOT = Path("/repo")
DOCS = REPO_ROOT / "docs"


def docs_on_disk() -> set[str]:
    """Constructive: every path came from rglob over the base."""
    return {path.relative_to(DOCS).as_posix() for path in DOCS.rglob("*.md")}


def named(path: Path) -> str:
    """Guarded: the fallback idiom."""
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.name
'''


def _write(tmp_path: Path, name: str, source: str) -> Path:
    """Write a fixture module.

    Args:
        tmp_path: Scratch tree.
        name: File name.
        source: Its contents.

    Returns:
        The written path.
    """
    module = tmp_path / name
    module.write_text(source, encoding="utf-8")
    return module


def test_catches_the_parity_read_instance(tmp_path: Path) -> None:
    """Historical instance 1, verbatim.

    Args:
        tmp_path: Scratch tree.
    """
    findings = scan(_write(tmp_path, "parity.py", _INSTANCE_PARITY))

    assert [f.function for f in findings] == ["_read"]


def test_catches_the_class_a_scanner_instance(tmp_path: Path) -> None:
    """Historical instance 2.

    Args:
        tmp_path: Scratch tree.
    """
    findings = scan(_write(tmp_path, "classa.py", _INSTANCE_CLASS_A))

    assert [f.function for f in findings] == ["scan"]


def test_catches_the_render_defect_map_instance(tmp_path: Path) -> None:
    """Historical instance 3.

    Args:
        tmp_path: Scratch tree.
    """
    findings = scan(_write(tmp_path, "render.py", _INSTANCE_RENDER))

    assert [f.function for f in findings] == ["main"]


def test_catches_the_contract_pin_instance(tmp_path: Path) -> None:
    """Historical instance 4.

    Args:
        tmp_path: Scratch tree.
    """
    findings = scan(_write(tmp_path, "pin.py", _INSTANCE_PIN))

    assert [f.function for f in findings] == ["_load_pin"]


def test_does_not_flag_the_safe_shapes(tmp_path: Path) -> None:
    """The negative control, and it is the point.

    A checker that flags everything gets switched off. Both shapes here are
    correct: one is constructive, one carries the fallback.

    Args:
        tmp_path: Scratch tree.
    """
    assert scan(_write(tmp_path, "safe.py", _CONTROL_SAFE)) == []


def test_the_scanner_has_modules_to_scan() -> None:
    """Class B. A clean sweep of nothing is not a clean sweep."""
    modules = [
        path
        for root in (REPO_ROOT / "scripts", REPO_ROOT / "tests")
        for path in root.rglob("*.py")
        if "__pycache__" not in path.parts
    ]

    assert len(modules) > 60


def test_the_current_tree_has_no_unguarded_relative_path() -> None:
    """The whole point: mechanised, so a fifth occurrence fails rather than ships.

    Anything written this session is in scope too.
    """
    findings = scan_tree(REPO_ROOT / "scripts", REPO_ROOT / "tests")

    assert not findings, (
        "`Path.relative_to` RAISES ValueError for a path outside the base, and "
        "these calls have no fallback. This has now happened four times, three "
        "of them inside a branch that only runs when something is already "
        "wrong -- where a traceback replaces the finding the gate was trying to "
        "report. Use the fallback idiom from check_doc_integrity._named:\n\n"
        "    try:\n"
        "        named = path.relative_to(REPO_ROOT).as_posix()\n"
        "    except ValueError:\n"
        "        named = path.name\n\n" + "\n".join(f.rendered() for f in findings)
    )
