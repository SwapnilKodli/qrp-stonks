"""Probes that cannot fail: the family M-AUDIT.1's Class A is one case of.

The unifying property: **the assertion's outcome is decided by the test's own
construction, not by the behaviour under test.** Six instances across three
sessions:

===  ===================================  =====================================
 #   Instance                              Why it could not fail
===  ===================================  =====================================
 1   the cp1252 test (M-AUDIT.1)           cp1252 decodes box-drawing bytes to
                                           mojibake without raising
 2   ``isinstance(..., str)`` (M-AUDIT.1)  always true under ``text=True``
 3   the renderer CLI's second assertion   asserted the replacement it had just
                                           inserted
 4   the ``co_names`` check (M-GATE.4)     an import appears as its full dotted
                                           string, so the bare name is absent
 5   ``setattr(mod, "COVERAGE_JSON", …)``  real name is ``DEFAULT_REPORT``
 6   ``setattr(mod, "UV_LOCK", …)``        real name is ``PYTHON_LOCK``
===  ===================================  =====================================

Instances 5 and 6 are the sharpest version of the risk. They did not merely fail
to catch a defect — they **manufactured two**, as apparent "wrong verdict"
findings that were artefacts of the probe. An unfailable probe can report
failure as confidently as success.

What is shipped here, and what is not
-------------------------------------

Two rules, each proved against its instance **and** given a negative control that
stays unflagged. Class A already covers the assertion-string sub-case and is not
duplicated.

A third rule — redundant ``isinstance`` against a type the annotation already
guarantees, instance 2 — is **reported as undetectable rather than shipped**.
Measured, not assumed: ``mypy --strict --warn-unreachable`` and
``--enable-error-code redundant-expr`` were both run against a reproduction of
that exact shape and neither flagged it, because an ``assert isinstance`` is a
narrowing construct mypy tolerates by design. A bespoke rule would have to
resolve a dataclass field's annotation through an attribute access, and a rule
that resolves types badly reports confident nonsense. `governance.md` §8.6:
record it, do not resolve it by assumption.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
TESTS_ROOT: Final = REPO_ROOT / "tests"
SCRIPTS_ROOT: Final = REPO_ROOT / "scripts"

#: `monkeypatch.setattr` RAISES on a missing attribute by default, which is the
#: language doing the right thing. These are the two forms where it does not:
#: the builtin, and the explicit opt-out.
_OPT_OUT: Final = "raising"


@dataclass(frozen=True, slots=True)
class Finding:
    """One probe whose assertion cannot fail.

    Attributes:
        module: Repository-relative path, or the bare name if outside.
        function: The enclosing test.
        line: Where it sits.
        rule: Which rule fired.
        detail: What makes it unfailable.
    """

    module: str
    function: str
    line: int
    rule: str
    detail: str

    def rendered(self) -> str:
        """Render for a report.

        Returns:
            A one-line description.
        """
        return (
            f"  {self.module}:{self.line} {self.function}() [{self.rule}] {self.detail}"
        )


def _display(path: Path) -> str:
    """Render a path, tolerating one outside the repository.

    Args:
        path: The module.

    Returns:
        A repository-relative path where possible, else the bare name.
    """
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.name


def _enclosing(tree: ast.AST, node: ast.expr) -> str:
    """Name the innermost function containing a node.

    Args:
        tree: The module.
        node: The call or comparison.

    Returns:
        The function name, or ``<module>``.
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


# --- rule 1: the phantom patch -----------------------------------------------


def _imported_modules(tree: ast.AST) -> dict[str, str]:
    """Map each locally-bound name to the module it imports.

    Only ``import X`` and ``import X as Y`` bind a *module* object that can be
    patched by attribute. ``from X import y`` binds the value, and patching that
    name is a different act this rule does not judge.

    Args:
        tree: The module.

    Returns:
        Local name to dotted module path.
    """
    bound: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound[alias.asname or alias.name.split(".")[0]] = alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                bound[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return bound


def _module_source(dotted: str) -> Path | None:
    """Locate a module's source inside this repository.

    Deliberately repository-local. A third-party module's attribute set is not
    this rule's business, and resolving one would mean importing it.

    Args:
        dotted: Dotted module path.

    Returns:
        Its path, or None if it is not a repository module.
    """
    parts = dotted.split(".")
    candidates = [
        REPO_ROOT.joinpath(*parts).with_suffix(".py"),
        SCRIPTS_ROOT / f"{parts[-1]}.py",
    ]
    return next((c for c in candidates if c.is_file()), None)


def _module_level_names(path: Path) -> set[str]:
    """Collect every name a module defines at module level.

    Args:
        path: The module's source.

    Returns:
        Assigned, defined, imported and annotated names.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names.update(
                target.id for target in node.targets if isinstance(target, ast.Name)
            )
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, ast.Import | ast.ImportFrom):
            names.update(
                alias.asname or alias.name.split(".")[0] for alias in node.names
            )
    return names


def _is_unraising_patch(node: ast.Call) -> bool:
    """Report whether a call patches without the missing-attribute guard.

    Args:
        node: The call.

    Returns:
        True for ``setattr(...)`` or ``...setattr(..., raising=False)``.
    """
    if isinstance(node.func, ast.Name) and node.func.id == "setattr":
        return True
    if isinstance(node.func, ast.Attribute) and node.func.attr == "setattr":
        return any(
            keyword.arg == _OPT_OUT
            and isinstance(keyword.value, ast.Constant)
            and keyword.value.value is False
            for keyword in node.keywords
        )
    return False


def phantom_patches(path: Path) -> list[Finding]:
    """Find patches onto an attribute the target module does not define.

    ``setattr`` on a missing name **silently succeeds**. The patched module then
    runs against its real state and the probe reports on nothing — which is how
    two false "wrong verdict" findings were nearly filed at M-GATE.6.

    Args:
        path: A module to scan.

    Returns:
        Findings, in source order.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    imported = _imported_modules(tree)
    findings: list[Finding] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not _is_unraising_patch(node):
            continue
        if len(node.args) < 2:
            continue
        target, attribute = node.args[0], node.args[1]
        if not isinstance(target, ast.Name) or not isinstance(attribute, ast.Constant):
            continue
        if not isinstance(attribute.value, str):
            continue

        dotted = imported.get(target.id)
        source = _module_source(dotted) if dotted else None
        if source is None:
            continue
        if attribute.value in _module_level_names(source):
            continue

        findings.append(
            Finding(
                module=_display(path),
                function=_enclosing(tree, node),
                line=node.lineno,
                rule="phantom-patch",
                detail=(
                    f"{target.id} does not define {attribute.value!r}; the patch "
                    f"silently succeeds and the module runs against its real state"
                ),
            )
        )
    return findings


# --- rule 2: asserting the substitution you just made ------------------------


def self_substitutions(path: Path) -> list[Finding]:
    """Find ``assert <lit> in <expr>.replace(<any>, <lit>)``.

    Instance 3's exact shape. The needle *is* the replacement, so the assertion
    tests ``str.replace`` rather than the code under test.

    The negative control is the same expression with a different needle:
    ``assert "x" in s.replace("y", "z")`` can genuinely fail and is not flagged.

    Args:
        path: A module to scan.

    Returns:
        Findings, in source order.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    findings: list[Finding] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        for comparison in ast.walk(node.test):
            if not isinstance(comparison, ast.Compare):
                continue
            if not any(isinstance(op, ast.In) for op in comparison.ops):
                continue
            needle = comparison.left
            if not isinstance(needle, ast.Constant) or not isinstance(
                needle.value, str
            ):
                continue
            for haystack in comparison.comparators:
                if not _replaces_with(haystack, needle.value):
                    continue
                findings.append(
                    Finding(
                        module=_display(path),
                        function=_enclosing(tree, node.test),
                        line=comparison.lineno,
                        rule="self-substitution",
                        detail=(
                            f"asserts {needle.value!r} is present in an "
                            f"expression that just substituted {needle.value!r} in"
                        ),
                    )
                )
    return findings


def _replaces_with(node: ast.expr, literal: str) -> bool:
    """Report whether an expression ends in ``.replace(_, literal)``.

    Args:
        node: The haystack expression.
        literal: The asserted needle.

    Returns:
        True if the needle is the substitution's replacement.
    """
    for inner in ast.walk(node):
        if (
            isinstance(inner, ast.Call)
            and isinstance(inner.func, ast.Attribute)
            and inner.func.attr == "replace"
            and len(inner.args) >= 2
            and isinstance(inner.args[1], ast.Constant)
            and inner.args[1].value == literal
        ):
            return True
    return False


def scan(path: Path) -> list[Finding]:
    """Run every shipped rule over one module.

    Args:
        path: The module.

    Returns:
        Every finding.
    """
    return phantom_patches(path) + self_substitutions(path)


def scan_tree(*roots: Path) -> list[Finding]:
    """Run every rule over every module beneath the given roots.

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


# --- instance 5/6: the phantom patch, reproduced -----------------------------

#: M-GATE.6, verbatim in shape. The real constant is `DEFAULT_REPORT`, so this
#: patch no-ops and check_critical_coverage reads the real coverage.json.
_INSTANCE_PHANTOM = '''"""Fixture."""

import check_critical_coverage


def test_probe() -> None:
    """Redirect the report."""
    setattr(check_critical_coverage, "COVERAGE_JSON", "/tmp/gone.json")
    assert check_critical_coverage.main() == 2
'''

#: The same shape with the REAL constant. Must not be flagged.
_CONTROL_REAL_ATTRIBUTE = '''"""Fixture."""

import check_critical_coverage


def test_probe() -> None:
    """Redirect the report."""
    setattr(check_critical_coverage, "DEFAULT_REPORT", "/tmp/gone.json")
    assert check_critical_coverage.main() == 2
'''

#: Assigning an attribute on an OBJECT, not a module — tests/core/conftest.py's
#: `set_attribute`, which exists to prove frozen values refuse assignment. The
#: rule must not touch it.
_CONTROL_OBJECT_SETATTR = '''"""Fixture."""


def set_attribute(target: object, name: str, value: object) -> None:
    """Assign by name, to prove a frozen value refuses it."""
    setattr(target, name, value)
'''

#: monkeypatch.setattr RAISES on a missing attribute by default. Not a finding —
#: the language already refuses it.
_CONTROL_RAISING_MONKEYPATCH = '''"""Fixture."""

import check_critical_coverage
import pytest


def test_probe(monkeypatch: pytest.MonkeyPatch) -> None:
    """Redirect the report."""
    monkeypatch.setattr(check_critical_coverage, "COVERAGE_JSON", "/tmp/gone.json")
'''


# --- instance 3: asserting your own substitution -----------------------------

_INSTANCE_SUBSTITUTION = r'''"""Fixture."""

ROWS = ["a|b", "c"]


def test_probe() -> None:
    """A pipe must be escaped."""
    assert r"\|" in next(row for row in ROWS if "|" in row).replace("|", r"\|")
'''

_CONTROL_DIFFERENT_NEEDLE = '''"""Fixture."""

ROWS = ["a|b", "c"]


def test_probe() -> None:
    """A genuine check: the needle is not what was substituted in."""
    assert "z" in next(row for row in ROWS if "|" in row).replace("|", "y")
'''


def _write(tmp_path: Path, name: str, source: str) -> Path:
    """Write a fixture module.

    Args:
        tmp_path: Scratch tree.
        name: File name.
        source: Contents.

    Returns:
        The written path.
    """
    module = tmp_path / name
    module.write_text(source, encoding="utf-8")
    return module


def test_rule_one_catches_the_phantom_patch(tmp_path: Path) -> None:
    """Instances 5 and 6, reproduced.

    Args:
        tmp_path: Scratch tree.
    """
    findings = phantom_patches(_write(tmp_path, "p.py", _INSTANCE_PHANTOM))

    assert len(findings) == 1
    assert "COVERAGE_JSON" in findings[0].detail


def test_rule_one_does_not_flag_a_real_attribute(tmp_path: Path) -> None:
    """The negative control. DEFAULT_REPORT exists, so the patch works.

    Args:
        tmp_path: Scratch tree.
    """
    assert phantom_patches(_write(tmp_path, "c1.py", _CONTROL_REAL_ATTRIBUTE)) == []


def test_rule_one_does_not_flag_setattr_on_an_object(tmp_path: Path) -> None:
    """The second control, taken from the real tree.

    ``tests/core/conftest.py::set_attribute`` exists to prove frozen value
    objects refuse assignment. Flagging it would make the rule about the word
    ``setattr`` rather than about patching a module that lacks the name.

    Args:
        tmp_path: Scratch tree.
    """
    assert phantom_patches(_write(tmp_path, "c2.py", _CONTROL_OBJECT_SETATTR)) == []


def test_rule_one_does_not_flag_a_raising_monkeypatch(tmp_path: Path) -> None:
    """The third control. pytest already refuses this one.

    Args:
        tmp_path: Scratch tree.
    """
    assert (
        phantom_patches(_write(tmp_path, "c3.py", _CONTROL_RAISING_MONKEYPATCH)) == []
    )


def test_rule_two_catches_the_self_substitution(tmp_path: Path) -> None:
    """Instance 3, reproduced.

    Args:
        tmp_path: Scratch tree.
    """
    findings = self_substitutions(_write(tmp_path, "s.py", _INSTANCE_SUBSTITUTION))

    assert len(findings) == 1
    assert findings[0].rule == "self-substitution"


def test_rule_two_does_not_flag_a_different_needle(tmp_path: Path) -> None:
    """The negative control. This assertion can genuinely fail.

    Args:
        tmp_path: Scratch tree.
    """
    assert (
        self_substitutions(_write(tmp_path, "c4.py", _CONTROL_DIFFERENT_NEEDLE)) == []
    )


def test_the_scanner_has_modules_to_scan() -> None:
    """Class B. A clean sweep of nothing is not a clean sweep."""
    modules = [
        path
        for root in (TESTS_ROOT, SCRIPTS_ROOT)
        for path in root.rglob("*.py")
        if "__pycache__" not in path.parts
    ]

    assert len(modules) > 60


def test_the_current_suite_has_no_unfailable_probe() -> None:
    """The whole point: mechanised, so a seventh occurrence fails rather than ships.

    Anything written this session is in scope too.
    """
    findings = scan_tree(TESTS_ROOT, SCRIPTS_ROOT)

    assert not findings, (
        "these probes cannot fail: their assertions are decided by the test's "
        "own construction rather than by the behaviour under test. An unfailable "
        "probe does not merely miss defects -- at M-GATE.6 two of them nearly "
        "MANUFACTURED findings.\n" + "\n".join(f.rendered() for f in findings)
    )
