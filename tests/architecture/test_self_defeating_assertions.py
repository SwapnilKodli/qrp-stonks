"""Class A, mechanised: a test that asserts a token's absence and contains it.

**This defect has occurred three times.** Each time the test failed on its own
assertion string rather than on the property it meant to check:

1. M5.1 — an assertion that a module's source did not contain a forbidden token,
   whose failure message quoted the token.
2. M-PERF.1 — ``assert "--benchmark-only" not in source`` inside a file whose own
   source contained ``"--benchmark-only"``.
3. M-GATE.2 — grepping the dormant guards for ``EXEMPT`` and matching the
   no-order guard's own error text, *"do not add an exemption"*.

`CLAUDE.md` records the lesson. **A note in `CLAUDE.md` is conventional**, and
`governance.md` §8.0's central distinction is between a discipline that is
mechanical and one that is merely conventional. This makes it mechanical.

The shape it detects
--------------------

A test that reads a file's raw text and asserts a literal is *not* in it, where
that same literal appears in the test's own module. Such a test can only pass by
accident — if it ever inspects its own file, or a file that quotes it, it fails
for a reason that has nothing to do with the property.

**The fix is always the same**: inspect structure — an AST, a signature, a set of
module constants — rather than source text.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
TESTS_ROOT: Final = REPO_ROOT / "tests"

#: Calls that read a file's raw text.
#:
#: ``read`` is deliberately NOT here. The first version included it and produced
#: two false positives immediately: a test asserting a column name is absent from
#: a DataFrame (``store.read(...)``) and one asserting a key is absent from a
#: JSON fixture. Neither reads PYTHON SOURCE, and neither is self-defeating —
#: the file being read is not the file making the claim. Narrowing to source
#: reads is what makes the checker about this defect rather than about the word
#: "read".
_TEXT_READERS: Final = frozenset({"read_text", "getsource"})


@dataclass(frozen=True, slots=True)
class Finding:
    """One test that asserts a token's absence while containing it.

    Attributes:
        module: Repository-relative path.
        test: The test function's name.
        token: The literal asserted absent, which the module also contains.
        line: Where the assertion sits.
    """

    module: str
    test: str
    token: str
    line: int

    def rendered(self) -> str:
        """Render for a report.

        Returns:
            A one-line description.
        """
        return (
            f"  {self.module}:{self.line} {self.test}() asserts {self.token!r} is "
            f"absent, but this module contains that literal"
        )


def _absence_assertions(tree: ast.AST) -> list[tuple[str, int]]:
    """Collect string literals asserted to be absent from something.

    Matches ``assert X not in Y`` where ``X`` is a string constant.

    Args:
        tree: A parsed module or function.

    Returns:
        Pairs of literal and line number.
    """
    found: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assert):
            continue
        for comparison in ast.walk(node.test):
            if not isinstance(comparison, ast.Compare):
                continue
            if not any(isinstance(op, ast.NotIn) for op in comparison.ops):
                continue
            if isinstance(comparison.left, ast.Constant) and isinstance(
                comparison.left.value, str
            ):
                found.append((comparison.left.value, comparison.lineno))
    return found


def _reads_python_source(tree: ast.AST) -> bool:
    """Report whether a function reads Python source text.

    Requires both a text-reading call AND evidence the target is Python: either
    ``__file__`` or a literal ending ``.py``. A test reading a JSON fixture makes
    no claim about code and cannot be defeated by its own assertion string.

    Args:
        tree: A parsed function.

    Returns:
        True if it reads Python source.
    """
    reads = any(
        isinstance(node, ast.Attribute) and node.attr in _TEXT_READERS
        for node in ast.walk(tree)
    )
    if not reads:
        return False

    targets_python = any(
        (isinstance(node, ast.Name) and node.id == "__file__")
        or (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and node.value.endswith(".py")
        )
        for node in ast.walk(tree)
    )
    return targets_python


def _reads_own_source(tree: ast.AST) -> bool:
    """Report whether a function reads the module it is defined in.

    ``__file__`` resolves to the test's own source, so any literal in the
    assertion is necessarily in the text being searched. That makes the failure
    provable rather than probable.

    Args:
        tree: A parsed function.

    Returns:
        True if it reads ``__file__``.
    """
    return any(
        isinstance(node, ast.Name) and node.id == "__file__" for node in ast.walk(tree)
    )


def _display(path: Path) -> str:
    """Render a path for a report, tolerating one outside the repository.

    Scratch fixtures live under pytest's tmp_path, which is not a subpath of the
    repository -- and ``relative_to`` raises rather than falling back.

    Args:
        path: The module.

    Returns:
        A repository-relative path where possible, else the name.
    """
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.name


def scan(path: Path) -> list[Finding]:
    """Find self-defeating absence assertions in one test module.

    A finding requires all three: the test reads raw source text, it asserts a
    string literal is absent, and that literal appears elsewhere in this module.
    The third condition is what makes it *self*-defeating rather than merely a
    text-based check.

    Args:
        path: A test module.

    Returns:
        Every finding, in source order.
    """
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text, filename=str(path))
    findings: list[Finding] = []

    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or not node.name.startswith("test"):
            continue
        if not _reads_python_source(node):
            continue
        for token, line in _absence_assertions(node):
            # Two conditions, and both matter.
            #
            # The read must target PYTHON SOURCE -- checked above. A test reading
            # a JSON fixture or a DataFrame's columns is not making a claim about
            # code, so its assertion string cannot defeat it.
            #
            # And the literal must appear somewhere OTHER than the assertion that
            # names it: a docstring saying "there is no relax method" beside
            # `assert "relax" not in source` is the shape, and counting
            # occurrences is the cheapest way to ask.
            # Reading __file__ is the PROVABLE case: the assertion's own literal
            # is in the file being read, by construction, so the test cannot
            # pass. No heuristic needed and no count threshold applies -- this is
            # exactly the M-PERF.1 instance.
            #
            # Reading another .py file is the probable case: presence depends on
            # that file's contents, which is not statically decidable, so the
            # occurrence count stands in for it.
            provable = _reads_own_source(node)
            probable = len(token) >= 4 and text.count(token) > 1
            if provable or probable:
                findings.append(
                    Finding(
                        module=_display(path),
                        test=node.name,
                        token=token,
                        line=line,
                    )
                )
    return findings


def scan_tree(root: Path = TESTS_ROOT) -> list[Finding]:
    """Scan every test module.

    Args:
        root: Tests root.

    Returns:
        Every finding across the suite.
    """
    return [
        finding for path in sorted(root.rglob("test_*.py")) for finding in scan(path)
    ]


# --- the three historical instances, reproduced ------------------------------

#: M-PERF.1. The assertion string IS the token. This is the exact line that was
#: written and immediately failed.
_INSTANCE_BENCHMARK = '''"""Fixture."""

from pathlib import Path


def test_no_budget_check_runs_in_the_default_suite() -> None:
    """The opt-in claim."""
    source = Path(__file__).read_text(encoding="utf-8")

    assert "--benchmark-only" not in source
'''

#: M-GATE.2. Grepping for EXEMPT matched the guard's own error text.
_INSTANCE_EXEMPT = '''"""Fixture."""

from pathlib import Path


def test_neither_guard_consults_an_exemption_list() -> None:
    """No EXEMPT mechanism exists."""
    source = Path("guard.py").read_text(encoding="utf-8")

    assert "EXEMPT" not in source.upper()
'''

#: M5.1. A module asserting a forbidden token is absent from its own source.
_INSTANCE_RELAX = '''"""Fixture."""

from pathlib import Path


def test_there_is_no_relax_method() -> None:
    """The word relax must not appear."""
    source = Path("lifecycle.py").read_text(encoding="utf-8")

    assert "relax" not in source
'''

#: The correct shape: inspect structure, not text. Must NOT be flagged.
_CONTROL_STRUCTURAL = '''"""Fixture."""

import inspect


def test_there_is_no_relax_method() -> None:
    """Inspect the surface, not the source."""
    import lifecycle

    names = {name for name, _ in inspect.getmembers(lifecycle.Criteria)}

    assert "relax" not in names
'''


def test_class_a_catches_the_benchmark_instance(tmp_path: Path) -> None:
    """Historical instance 2 (M-PERF.1), verbatim.

    Args:
        tmp_path: Scratch tree.
    """
    module = tmp_path / "test_probe.py"
    module.write_text(_INSTANCE_BENCHMARK, encoding="utf-8")

    findings = scan(module)

    assert findings
    assert findings[0].token == "--benchmark-only"


def test_class_a_catches_the_exempt_instance(tmp_path: Path) -> None:
    """Historical instance 3 (M-GATE.2), verbatim.

    Args:
        tmp_path: Scratch tree.
    """
    module = tmp_path / "test_probe.py"
    module.write_text(_INSTANCE_EXEMPT, encoding="utf-8")

    findings = scan(module)

    assert findings
    assert findings[0].token == "EXEMPT"


def test_class_a_catches_the_relax_instance(tmp_path: Path) -> None:
    """Historical instance 1 (M5.1), reproduced.

    Args:
        tmp_path: Scratch tree.
    """
    module = tmp_path / "test_probe.py"
    module.write_text(_INSTANCE_RELAX, encoding="utf-8")

    findings = scan(module)

    assert findings
    assert findings[0].token == "relax"


def test_class_a_does_not_flag_a_structural_check(tmp_path: Path) -> None:
    """The negative control. A checker that flags everything proves nothing.

    Inspecting a set of member names is the correct shape and must pass.

    Args:
        tmp_path: Scratch tree.
    """
    module = tmp_path / "test_probe.py"
    module.write_text(_CONTROL_STRUCTURAL, encoding="utf-8")

    assert scan(module) == []


def test_class_a_does_not_flag_a_single_occurrence(tmp_path: Path) -> None:
    """A text check whose token appears only in the assertion is not self-defeating.

    It is still a text check, and still weaker than a structural one — but it can
    pass, and this checker is about the ones that cannot.

    Args:
        tmp_path: Scratch tree.
    """
    module = tmp_path / "test_probe.py"
    module.write_text(
        '"""F."""\n\nfrom pathlib import Path\n\n\n'
        "def test_x() -> None:\n"
        '    """D."""\n'
        '    source = Path("a.py").read_text(encoding="utf-8")\n\n'
        '    assert "zzqq" not in source\n',
        encoding="utf-8",
    )

    assert scan(module) == []


# --- the live suite ----------------------------------------------------------


def test_the_current_suite_has_no_self_defeating_assertion() -> None:
    """The whole point: mechanised, so a fourth occurrence fails rather than ships.

    Anything written this session is in scope too — the checker was run against
    its own milestone's output before this was committed.
    """
    findings = scan_tree()

    assert not findings, (
        "a test asserts a token's absence while its own module contains that "
        "token. Such a test can only pass by accident. Inspect structure -- an "
        "AST, a signature, a set of member names -- rather than source text. "
        "This has now happened three times; the fourth is here:\n"
        + "\n".join(f.rendered() for f in findings)
    )


def test_the_scanner_has_modules_to_scan() -> None:
    """Guard the guard. Class B applied to the Class A checker itself.

    A scanner over zero modules reports a clean sweep of nothing, which is
    exactly the vacuous pass this milestone also mechanises.
    """
    modules = list(TESTS_ROOT.rglob("test_*.py"))

    assert len(modules) > 50, (
        f"the Class A scanner found {len(modules)} test modules. A clean result "
        f"over an empty scan is not a clean result."
    )
