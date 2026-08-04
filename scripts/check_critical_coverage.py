"""Enforce branch-coverage floors on the paths GOVERNANCE.md §8.2 names critical.

§8.2 claims "genuine 100% coverage on critical paths". Until this script existed
that claim was convention, not enforcement: ``pytest-cov`` was installed but no
threshold was configured anywhere, so a regression on money arithmetic or the
order FSM would have been noticed late or not at all. The ADR-0019 audit recorded
the gap; this closes it.

**Why per-path floors and not a repository-wide number.** A blanket
``fail_under=100`` produces coverage theatre: it pressures contributors toward
assertion-free tests that execute lines without checking anything, and it makes
the number the goal rather than the protection. `CONTRIBUTING.md` §17 already
takes the position that coverage is a floor and a gap-finder, never a KPI —
Inozemtseva & Holmes (ICSE 2014) found coverage only weakly predicts suite
effectiveness once suite size is controlled for. So the floors here are narrow
and each one is justified by a prior commitment in the project record.

**Every floor below is a MEASURED value, pinned where it was found.** None was
lowered to make this pass, and none was raised to force work — both would be
`GOVERNANCE.md` §8.8 violations committed by the very script meant to enforce it.

Usage:
    uv run pytest --cov=qrp --cov-branch --cov-report=json:coverage.json
    uv run python scripts/check_critical_coverage.py [--report coverage.json]

Exit status:
    0  every critical path meets its floor.
    1  a path regressed below its floor.
    2  the report is missing or a critical path matched no files at all.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPORT = REPO_ROOT / "coverage.json"


@dataclass(frozen=True)
class CriticalPath:
    """One path held to a coverage floor.

    Attributes:
        prefix: Repository-relative path, forward-slashed. A directory prefix
            matches every file beneath it; a ``.py`` suffix matches one file.
        floor: Minimum ``percent_covered`` (statements and branches together).
        rationale: Where the commitment comes from. A floor without a source is
            an arbitrary number, and arbitrary numbers get argued away.
    """

    prefix: str
    floor: float
    rationale: str


# Derived from explicit prior commitments in the record, not invented here:
#   ADR-0009      "qrp/core reaches 100%"
#   ADR-0010      "the kernel at 100% branch coverage"
#   ADR-0015      the transport "exercised hermetically and at 100% branch coverage"
#   docs/data_cleaning.md §254  "Branch coverage is 100% on qrp/data/validation
#                                and qrp/data/cleaning"
#   governance-review §7        "money arithmetic, enum branches, comparison/
#                                division paths"
# plus the four knowability-critical modules GOVERNANCE.md §8.2 governs by name:
# rate limiting, dissemination derivation, vintage resolution, knowability.
CRITICAL_PATHS = (
    CriticalPath(
        "qrp/core/", 100.0, "ADR-0009, ADR-0010: the kernel at 100% branch coverage"
    ),
    CriticalPath(
        "qrp/data/validation/", 100.0, "docs/data_cleaning.md: the leakage guard"
    ),
    CriticalPath(
        "qrp/data/cleaning/", 100.0, "docs/data_cleaning.md: non-destructive cleaning"
    ),
    CriticalPath(
        "qrp/data/realtime/", 100.0, "ADR-0015: transport exercised hermetically"
    ),
    CriticalPath(
        "qrp/intelligence/sources.py", 100.0, "the shared rate-limited source layer"
    ),
    CriticalPath(
        "qrp/intelligence/filings/dissemination.py",
        100.0,
        "dissemination derivation — decides available_ts, so it decides leakage",
    ),
    CriticalPath(
        "qrp/intelligence/filings/client.py",
        98.0,
        "MEASURED at 98.22%, pinned at the measured level. The only uncovered "
        "lines (148, 154, 160) are the live urllib transport, which §8.4 forbids "
        "the default suite from exercising. Two disciplines are in genuine "
        "tension here; the floor records that rather than hiding it. Raising this "
        "to 100 would require either a live network call or a fake that proves "
        "nothing about the real transport.",
    ),
    CriticalPath(
        "qrp/intelligence/macro/vintages.py", 100.0, "ALFRED vintage resolution"
    ),
    CriticalPath(
        "qrp/intelligence/news/knowability.py", 100.0, "the knowability model"
    ),
)


def _normalise(path: str) -> str:
    """Return a forward-slashed repository-relative path.

    Args:
        path: A path key from ``coverage.json``, possibly Windows-separated.

    Returns:
        The same path with forward slashes.
    """
    return path.replace("\\", "/")


def _matches(file_path: str, prefix: str) -> bool:
    """Report whether a measured file falls under a critical path.

    Args:
        file_path: Normalised path of a measured file.
        prefix: The critical path's prefix.

    Returns:
        True if the file is the prefix or lies beneath it.
    """
    return file_path == prefix or file_path.startswith(prefix)


def load_report(path: Path) -> dict[str, float]:
    """Read per-file coverage percentages from a coverage JSON report.

    Args:
        path: Path to ``coverage.json``.

    Returns:
        Normalised file path mapped to its ``percent_covered``.

    Raises:
        FileNotFoundError: If the report does not exist.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        _normalise(name): float(entry["summary"]["percent_covered"])
        for name, entry in data["files"].items()
    }


def evaluate(
    measured: dict[str, float],
) -> tuple[list[str], list[str]]:
    """Check every critical path against its floor.

    Args:
        measured: Per-file coverage percentages.

    Returns:
        A pair of (failure messages, unmatched-path messages).
    """
    failures: list[str] = []
    unmatched: list[str] = []

    for critical in CRITICAL_PATHS:
        hits = {
            name: percent
            for name, percent in measured.items()
            if _matches(name, critical.prefix)
        }
        if not hits:
            unmatched.append(
                f"  {critical.prefix} matched NO measured file. Either the path "
                f"was renamed or moved, or coverage no longer measures it — in "
                f"both cases this floor silently stopped guarding anything."
            )
            continue

        for name, percent in sorted(hits.items()):
            if percent + 1e-9 < critical.floor:
                failures.append(
                    f"  {name}: {percent:.2f}% < {critical.floor:.2f}% floor\n"
                    f"      ({critical.rationale})"
                )

    return failures, unmatched


def main() -> int:
    """Run the critical-path coverage check.

    Returns:
        A process exit status.
    """
    parser = argparse.ArgumentParser(
        description="Enforce critical-path coverage floors."
    )
    parser.add_argument(
        "--report", default=str(DEFAULT_REPORT), help="coverage JSON path"
    )
    arguments = parser.parse_args()

    report = Path(arguments.report)
    if not report.exists():
        sys.stderr.write(
            f"check_critical_coverage: no coverage report at {report}.\n"
            "Run: uv run pytest --cov=qrp --cov-branch "
            "--cov-report=json:coverage.json\n"
            "Refusing to pass without data — a check that measured nothing "
            "proves nothing (GOVERNANCE.md 8.3).\n"
        )
        return 2

    measured = load_report(report)
    failures, unmatched = evaluate(measured)

    if unmatched:
        sys.stderr.write(
            "check_critical_coverage: CRITICAL PATH NO LONGER MEASURED.\n\n"
            + "\n".join(unmatched)
            + "\n"
        )
        return 2

    if failures:
        sys.stderr.write(
            "check_critical_coverage: CRITICAL-PATH COVERAGE REGRESSED.\n\n"
            + "\n".join(failures)
            + "\n\nGOVERNANCE.md 8.2 holds these paths at a measured floor. The "
            "floors are pinned where coverage was measured, not aspirational, so "
            "a failure here means a real regression -- add the test rather than "
            "lowering the floor. Lowering it is a Tier 4 act (GOVERNANCE.md "
            "8.10), never a fix.\n"
        )
        return 1

    sys.stdout.write(
        f"check_critical_coverage: {len(CRITICAL_PATHS)} critical paths meet "
        f"their measured floors. OK\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
