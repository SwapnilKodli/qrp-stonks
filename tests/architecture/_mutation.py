"""Private harness for import-contract mutation testing.

This module copies the package tree to a scratch location, injects a forbidden
import, runs ``lint-imports`` against the copy, and parses the result so that a
test can assert **which named contract** was reported broken.

Why per-contract assertion matters. During roadmap.md P0 M0.1 verification, a
single injected import (``qrp.strategies -> qrp.risk``) broke four contracts at
once. A test asserting only "the exit code was non-zero" would therefore pass even
if the contract nominally responsible for that edge enforced nothing — which is
exactly the defect that motivated this suite: contracts 2 and 5 were originally
authored with ``:`` (which *permits* sibling imports) where ``|`` (independent)
was meant, and both reported ``KEPT`` while enforcing nothing.

Design constraints:
    - The real working tree is never mutated. Every mutation is applied to a copy
      under pytest's ``tmp_path``.
    - ``lint-imports`` runs in a subprocess so that the copied ``qrp`` package is
      imported fresh. Running in-process would resolve ``qrp`` from the already
      imported real package in ``sys.modules`` and silently check the wrong tree.
    - Parsing is strict. An unrecognised report raises rather than returning an
      empty mapping; a parser that degraded to "no contracts found" would
      reproduce the false-green failure this suite exists to eliminate.

This is a private helper module (leading underscore), not a test module and not a
``utils`` package (contributing.md 23).
"""

from __future__ import annotations

import configparser
import dataclasses
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_DIR_NAME = "qrp"
CONFIG_FILE_NAME = ".importlinter"

KEPT = "KEPT"
BROKEN = "BROKEN"

_CONTRACT_SECTION_PREFIX = "importlinter:contract:"
_SUMMARY_PATTERN = re.compile(
    r"Contracts:\s+(?P<kept>\d+)\s+kept,\s+(?P<broken>\d+)\s+broken\."
)

# lint-imports renders through rich, which wraps at the console width. A wide
# COLUMNS reduces wrapping; the parser normalises whitespace regardless, so
# correctness does not depend on this value.
_WIDE_CONSOLE_COLUMNS = "1000"


class LintImportsReportError(RuntimeError):
    """Raised when a ``lint-imports`` report cannot be parsed with confidence.

    Raising is deliberate. Returning an empty or partial mapping would let a
    mutation test pass while proving nothing.
    """


@dataclasses.dataclass(frozen=True)
class LintReport:
    """A parsed ``lint-imports`` run.

    Attributes:
        exit_code: Process exit status; non-zero when any contract is broken.
        statuses: Contract name mapped to ``KEPT`` or ``BROKEN``.
        kept_count: Contract count reported kept in the summary line.
        broken_count: Contract count reported broken in the summary line.
        output: Combined stdout and stderr, retained for assertion messages.
    """

    exit_code: int
    statuses: Mapping[str, str]
    kept_count: int
    broken_count: int
    output: str


@dataclasses.dataclass(frozen=True)
class MutationCase:
    """One forbidden-edge mutation and the contract that must catch it.

    Attributes:
        rule: The architecture.md 3.2 rule number this edge violates.
        edges: ``(source_package, imported_module)`` pairs to inject, where
            ``source_package`` is a dotted path beneath ``qrp``.
        contract_id: Identifier of the contract that must report BROKEN.
        summary: Short human description used as the pytest parameter id.
    """

    rule: int
    edges: tuple[tuple[str, str], ...]
    contract_id: str
    summary: str


def read_contract_names(config_path: Path | None = None) -> dict[str, str]:
    """Map each contract identifier in ``.importlinter`` to its rendered name.

    Args:
        config_path: Contract file to read. Defaults to the repository's.

    Returns:
        Contract identifier mapped to the ``name`` reported by ``lint-imports``.

    Raises:
        LintImportsReportError: If the file declares no contracts.
    """
    path = config_path or (REPO_ROOT / CONFIG_FILE_NAME)
    parser = configparser.ConfigParser()
    parser.read(path, encoding="utf-8")

    names = {
        section[len(_CONTRACT_SECTION_PREFIX) :]: parser[section]["name"]
        for section in parser.sections()
        if section.startswith(_CONTRACT_SECTION_PREFIX)
    }
    if not names:
        raise LintImportsReportError(f"no contracts declared in {path}")
    return names


def copy_tree(destination: Path) -> Path:
    """Copy the package tree and its contract file into a scratch directory.

    Args:
        destination: Directory to populate, typically pytest's ``tmp_path``.

    Returns:
        The scratch directory containing ``qrp/`` and ``.importlinter``.
    """
    shutil.copytree(
        REPO_ROOT / PACKAGE_DIR_NAME,
        destination / PACKAGE_DIR_NAME,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyd", "*.so"),
    )
    shutil.copyfile(REPO_ROOT / CONFIG_FILE_NAME, destination / CONFIG_FILE_NAME)
    return destination


def inject_imports(tree: Path, edges: Iterable[tuple[str, str]]) -> None:
    """Append a forbidden import to each source package's ``__init__.py``.

    Args:
        tree: Scratch directory produced by :func:`copy_tree`.
        edges: ``(source_package, imported_module)`` dotted-path pairs.

    Raises:
        FileNotFoundError: If a source package has no ``__init__.py``, which
            would mean the mutation silently did nothing.
    """
    for source_package, imported_module in edges:
        relative = Path(*source_package.split(".")) / "__init__.py"
        init_file = tree / PACKAGE_DIR_NAME / relative
        if not init_file.is_file():
            raise FileNotFoundError(f"cannot mutate missing package: {init_file}")
        with init_file.open("a", encoding="utf-8") as handle:
            handle.write(f"\nimport {imported_module}\n")


def parse_report(output: str, exit_code: int, known_names: Sequence[str]) -> LintReport:
    """Parse a ``lint-imports`` report into per-contract statuses.

    Whitespace is normalised before matching because rich wraps long contract
    names across lines at the console width.

    Args:
        output: Combined stdout and stderr from the run.
        exit_code: Process exit status.
        known_names: Contract names expected to appear, from ``.importlinter``.

    Returns:
        The parsed report.

    Raises:
        LintImportsReportError: If the summary line is absent, or if the number
            of contracts matched does not equal the summary's own totals.
    """
    normalised = " ".join(output.split())
    summary = _SUMMARY_PATTERN.search(normalised)
    if summary is None:
        raise LintImportsReportError(
            "no 'Contracts: N kept, M broken.' summary line in lint-imports output; "
            f"refusing to report an empty result. Output was:\n{output}"
        )

    kept_count = int(summary.group("kept"))
    broken_count = int(summary.group("broken"))
    statuses = _match_statuses(normalised, known_names)

    if len(statuses) != kept_count + broken_count:
        raise LintImportsReportError(
            f"parsed {len(statuses)} contract results but the summary reports "
            f"{kept_count + broken_count}. The report format has changed or a "
            f"contract name is unrecognised. Output was:\n{output}"
        )
    return LintReport(
        exit_code=exit_code,
        statuses=statuses,
        kept_count=kept_count,
        broken_count=broken_count,
        output=output,
    )


def run_lint_imports(tree: Path, known_names: Sequence[str]) -> LintReport:
    """Run ``lint-imports`` against a copied tree and parse the result.

    Args:
        tree: Scratch directory produced by :func:`copy_tree`.
        known_names: Contract names expected to appear, from ``.importlinter``.

    Returns:
        The parsed report.
    """
    # lint-imports prints a box-drawing banner that is not representable in the
    # Windows default code page, so the encoding is pinned rather than inherited.
    # `errors="replace"` affects only that decorative banner; the contract lines
    # are ASCII, and parse_report still cross-checks its matches against the
    # summary totals, so a mangled byte cannot produce a false pass.
    completed = subprocess.run(
        [_lint_imports_executable(), "--no-cache"],
        capture_output=True,
        cwd=tree,
        env=_subprocess_env(tree),
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return parse_report(
        output=completed.stdout + completed.stderr,
        exit_code=completed.returncode,
        known_names=known_names,
    )


def _match_statuses(normalised: str, known_names: Sequence[str]) -> dict[str, str]:
    """Locate each known contract name followed by its status token.

    Args:
        normalised: Whitespace-collapsed report text.
        known_names: Contract names to look for.

    Returns:
        Contract name mapped to ``KEPT`` or ``BROKEN``, omitting names that were
        not checked in this run.
    """
    statuses: dict[str, str] = {}
    for name in known_names:
        collapsed = " ".join(name.split())
        if f"{collapsed} {KEPT}" in normalised:
            statuses[name] = KEPT
        elif f"{collapsed} {BROKEN}" in normalised:
            statuses[name] = BROKEN
    return statuses


def _lint_imports_executable() -> str:
    """Locate the ``lint-imports`` console script for the running interpreter.

    The script directory beside ``sys.executable`` is preferred over ``PATH`` so
    that the subprocess uses the same environment as the test session, whether
    pytest was launched via ``uv run`` or by invoking the venv binary directly.

    Returns:
        Absolute path to the executable.

    Raises:
        LintImportsReportError: If it cannot be found, rather than falling back
            to a differently-configured interpreter.
    """
    script_dir = Path(sys.executable).parent
    candidates = (
        script_dir / "lint-imports.exe",
        script_dir / "lint-imports",
        script_dir / "Scripts" / "lint-imports.exe",
        script_dir / "bin" / "lint-imports",
    )
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    found = shutil.which("lint-imports")
    if found is None:
        raise LintImportsReportError(
            f"lint-imports not found beside {sys.executable} or on PATH; "
            f"run the suite via `uv run pytest`"
        )
    return found


def _subprocess_env(tree: Path) -> dict[str, str]:
    """Build a deterministic environment for the ``lint-imports`` subprocess.

    Ambient configuration that could change the outcome is stripped, so a run is
    reproducible on a developer machine and in CI alike.

    Args:
        tree: Scratch directory that must be importable.

    Returns:
        The environment mapping.
    """
    env = dict(os.environ)
    env["PYTHONPATH"] = str(tree)
    env["COLUMNS"] = _WIDE_CONSOLE_COLUMNS
    env["NO_COLOR"] = "1"
    env["TERM"] = "dumb"
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("PYTHONDONTWRITEBYTECODE", None)
    return env
