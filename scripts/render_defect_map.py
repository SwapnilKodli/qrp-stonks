"""Render the defect regression map to Markdown.

The map lives in ``tests/architecture/defect_map.py`` as data, because a
meta-test keeps it honest and prose cannot be asserted against. This renders the
table for `docs/defect_regression_map.md`, so the document and the enforcement
read from one source instead of two that drift.

`governance.md` §8.7 is the reason: the shortlist claiming `tech_stack.md` §3.5
was unblocked was a summary that had stopped matching its source, and a
hand-maintained copy of a 45-row table is that failure waiting to happen.

Usage:
    uv run python scripts/render_defect_map.py            # write the document
    uv run python scripts/render_defect_map.py --check    # fail if it is stale

Exit status:
    0  the document matches the data.
    1  ``--check`` and the document is stale.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.architecture.defect_map import DEFECTS, Bucket, Defect, Source

REPO_ROOT: Final = Path(__file__).resolve().parents[1]
DOCUMENT: Final = REPO_ROOT / "docs" / "defect_regression_map.md"

#: Rendered marker per bucket. The distinction that matters to a reader scanning
#: the table is covered-versus-not, so the two gap buckets stay visually distinct
#: from the two that are answers rather than debts.
_MARKER: Final[dict[Bucket, str]] = {
    Bucket.COVERED: "covered",
    Bucket.STRUCTURAL: "**structural**",
    Bucket.GAP_CHEAP: "**GAP** (cheap)",
    Bucket.GAP_EXPENSIVE: "**GAP** (expensive)",
    Bucket.NOT_MECHANISABLE: "*not mechanisable*",
}

_PREAMBLE: Final = """# The defect regression map

`contributing.md` §17: *"Every bug fix ships with a regression test that fails
before the fix. No exceptions."*

That rule was written mid-build. The defects found **before** it, and every
defect caught in a *specification* rather than in code, were never audited
against it. This is that audit.

!!! info "This page is generated"
    The map is data — `tests/architecture/defect_map.py` — so a meta-test can
    keep it honest. Regenerate with `uv run python scripts/render_defect_map.py`.
    `tests/architecture/test_defect_regression_map.py` asserts every row has a
    bucket, every *covered* row names a test that **exists and is collected**,
    and no field is blank.

## What the audit found

"""

_BUCKETS_PROSE: Final = """
**Some defects are not mechanisable, and saying so is the correct answer.** An
ADR whose reversal cost was 77% wrong, a cost estimate overstated 37x, a
benchmark that settled a technology choice — those were caught by reading and by
reasoning. `governance.md` §8.0 already records four of the nine disciplines as
*"unmechanisable in principle, not merely unimplemented"*. A row marked *not
mechanisable* with a reason is a real result; a manufactured test to fill it
would not be.

## What the audit changed

Three claims of coverage did not survive being measured, and one gate was found
green while blind to the defect it was built for:

- **The contract mutation gate missed its own founding defect.** Every
  sibling-independence case joined a *different* sibling group, so inverting the
  `|` delimiter on `strategies|portfolio|risk` — the exact P0 M0.1 defect —
  left all 26 cases passing. Two cases were added and observed to fail under
  that inversion.
- **LMDB map bounds** (defect 19), **case-only path collisions** (defect 25) and
  **undecodable tool output** (defect 43) held by habit. Each now has a test,
  each observed failing first.

## The map

"""

_SOURCE_NOTE: Final = """
## Sources

Defects 1-30 were **read** from the written record. Defects 31-45 are
reconstructed from this project's own commits and reports across M-GATE.1,
M-CI.1, M-SEC.1, M-GATE.3, M-PERF.1, M-DOC.1, M-GATE.2 and M3.0 — the written
record predates them.

## The one gap left open

Defect 38 — the no-order guard discovers order paths by **raw substring match**
over source text, so a module could satisfy the risk half by mentioning
`RiskPort` in a comment. Changing that changes what the guard asserts, which is
Tier 4 under `governance.md` §8.10. It is recorded, not fixed.
"""


def _escape(text: str) -> str:
    """Escape a cell so a pipe in prose cannot break the table.

    Args:
        text: Cell content.

    Returns:
        Table-safe text on one line.
    """
    return " ".join(text.split()).replace("|", r"\|")


def _row(defect: Defect) -> str:
    """Render one defect.

    Args:
        defect: The defect.

    Returns:
        A Markdown table row.
    """
    return (
        f"| {defect.number} | {_escape(defect.summary)} "
        f"| {_escape(defect.caught_by)} | {_MARKER[defect.bucket]} "
        f"| {_escape(defect.evidence)} |"
    )


def render() -> str:
    """Render the whole document.

    Returns:
        Markdown.
    """
    counts = Counter(defect.bucket for defect in DEFECTS)
    from_record = sum(1 for d in DEFECTS if d.source is Source.RECORD)

    summary = [
        f"**{len(DEFECTS)} recorded defects**, {from_record} read from the written "
        f"record and {len(DEFECTS) - from_record} reconstructed from commits.",
        "",
        "| Outcome | Count |",
        "|---|---|",
    ]
    summary += [
        f"| {_MARKER[bucket]} | {counts[bucket]} |"
        for bucket in Bucket
        if counts[bucket]
    ]

    table = [
        "| # | Defect | Originally caught by | Recurrence | Evidence |",
        "|---|---|---|---|---|",
    ]
    table += [_row(defect) for defect in DEFECTS]

    return (
        _PREAMBLE
        + "\n".join(summary)
        + "\n"
        + _BUCKETS_PROSE
        + "\n".join(table)
        + "\n"
        + _SOURCE_NOTE
    )


def main() -> int:
    """Write or verify the document.

    Returns:
        A process exit status.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail if the document is stale rather than rewriting it",
    )
    arguments = parser.parse_args()

    rendered = render()
    if arguments.check:
        current = DOCUMENT.read_text(encoding="utf-8") if DOCUMENT.exists() else ""
        if current != rendered:
            sys.stderr.write(
                "\nrender_defect_map: docs/defect_regression_map.md is STALE.\n\n"
                "  The map in tests/architecture/defect_map.py has changed and "
                "the\n  document no longer matches it. Regenerate:\n\n"
                "    uv run python scripts/render_defect_map.py\n"
            )
            return 1
        return 0

    DOCUMENT.write_text(rendered, encoding="utf-8")
    # `relative_to` RAISES for a path outside the repository rather than falling
    # back, so reporting the write would crash whenever the destination is
    # redirected -- which is how the tests exercise this path. The same
    # `relative_to` trap already cost this project a crash while REPORTING a
    # finding; see check_gate_parity._read.
    try:
        written = DOCUMENT.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        written = DOCUMENT.as_posix()
    sys.stdout.write(f"wrote {written}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
