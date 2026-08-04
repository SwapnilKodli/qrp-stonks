"""Tier-gating check: a boundary change must carry a ratified Tier 3+ ADR.

GOVERNANCE.md 10 names *autonomy creep* — Tier 1-2 silently absorbing Tier 3
work — as the first failure mode of the tier-based model, with the tripwire "a
module-tree, dependency-contract, schema or ``as_of`` change ships with no linked
Tier 3 ADR". This script is that tripwire's mechanical half.

The rule it enforces:

    If a change touches any BOUNDARY path, the same change must add or modify an
    ADR under ``docs/adr/`` declaring ``Tier: 3`` or ``Tier: 4`` **and**
    ``Status: Accepted``.

``Accepted`` is required, not merely present, because GOVERNANCE.md 7.2 holds
that Tier 3-4 records need Founder ratification *before code depends on them*. A
``Proposed`` ADR is a request, not a licence — landing the boundary change beside
it would make the ratification retroactive, which is the failure the tier model
exists to prevent.

What this script deliberately does NOT do: block on CI-workflow edits. Gate
removal is caught by ``tests/architecture/test_gate_integrity.py``, which is the
right instrument. Requiring an ADR for every CI tweak would rebuild the approval
ceremony GOVERNANCE.md 3 discards.

Usage:
    uv run python scripts/check_tier_gating.py [--base <ref>]

Exit status:
    0  no boundary path touched, or a ratified Tier 3+ ADR accompanies it.
    1  boundary path touched with no such ADR.
    2  the base ref could not be resolved (reported, never silently passed).
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# Paths whose modification is a boundary change by definition (GOVERNANCE.md 4.2:
# "a boundary change is never below Tier 3, however few lines it touches").
BOUNDARY_PREFIXES = ("qrp/core/",)
BOUNDARY_FILES = frozenset(
    {
        ".importlinter",  # the dependency contracts themselves
        "skill.md",  # research constitution
        "skill_extension.md",
        "architecture.md",  # engineering blueprint and its invariants
        "architecture_extension.md",
        "governance.md",  # this model's own constitution (Tier 4)
        "tech_stack.md",  # Primary/core technology selection
    }
)

ADR_FILENAME = re.compile(r"^docs/adr/\d{4}-[a-z0-9-]+\.md$")

_TIER_PATTERN = re.compile(r"^-?\s*\*{0,2}Tier:?\*{0,2}:?\s*(\d)", re.MULTILINE)
_STATUS_PATTERN = re.compile(r"^-?\s*\*{0,2}Status:?\*{0,2}:?\s*(\w+)", re.MULTILINE)

# --- the reversal-cost field (GOVERNANCE.md 8.8) -----------------------------
#
# What this can and cannot check, stated plainly so the enforcement is not
# overclaimed a second time: it CANNOT verify that a number is true. Nothing
# short of performing the reversal could. What it CAN verify is that a number is
# PRESENT, STRUCTURED, and not hand-waved -- which is exactly the failure the
# record contains. ADR-0004 asserted "298 imports"; the measured cost was 8 lines
# in 5 files, an overstatement of ~37x that gated the decision as expensive for
# ten milestones. A structured field would not have caught the wrong number, but
# it would have forced the author to write a countable claim instead of a
# rhetorical one, and a countable claim invites the check that found the truth.
#
# Required form, on one line:
#     - **Reversal-Cost:** files=<int|UNMEASURED>, lines=<int|UNMEASURED> — <reason>
# The reason is mandatory whenever either value is UNMEASURED.

# The body continues onto any following indented lines, so a field wrapped for
# readability is read whole. Matching only the first line would let a field whose
# counts wrapped onto line two fail for a formatting reason rather than a
# substantive one -- a false positive is as corrosive to a gate's authority as a
# false negative.
_REVERSAL_PATTERN = re.compile(
    r"^-?\s*\*{0,2}Reversal-Cost:?\*{0,2}:?\s*(?P<body>.+(?:\n[ \t]+\S.*)*)",
    re.MULTILINE,
)
_FILES_PATTERN = re.compile(r"\bfiles\s*=\s*(\d+|UNMEASURED)\b")
_LINES_PATTERN = re.compile(r"\blines\s*=\s*(\d+|UNMEASURED)\b")

#: Words that stand in for a measurement without being one. Their presence in a
#: reversal-cost field with no counts is the hand-wave this check exists to
#: reject. "every import in the codebase" is quoted from ADR-0004's own text.
_HAND_WAVE_WORDS = (
    "significant",
    "substantial",
    "considerable",
    "minimal",
    "trivial",
    "large",
    "small",
    "extensive",
    "every import",
    "the whole codebase",
    "hard to say",
    "unclear",
    "tbd",
)

#: Minimum length of the reason accompanying an UNMEASURED value. Short enough
#: not to encourage padding, long enough to exclude "n/a", "todo" and "later".
_MIN_REASON_LENGTH = 20


def _run_git(args: list[str]) -> tuple[int, str]:
    """Run a git command inside the repository.

    Args:
        args: Arguments following ``git``.

    Returns:
        The exit status and stripped stdout.
    """
    proc = subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, proc.stdout.strip()


def resolve_base(requested: str | None) -> str | None:
    """Find a usable diff base.

    Args:
        requested: An explicit ref, or ``None`` to try the usual candidates.

    Returns:
        A resolvable ref, or ``None`` if none of the candidates exist.
    """
    candidates = [requested] if requested else ["origin/main", "main", "HEAD~1"]
    for candidate in candidates:
        if (
            candidate
            and _run_git(["rev-parse", "--verify", "--quiet", candidate])[0] == 0
        ):
            return candidate
    return None


def changed_files(base: str) -> list[str]:
    """List repository-relative paths changed since ``base``.

    Args:
        base: A resolvable git ref.

    Returns:
        Changed paths, forward-slashed, in git's order.
    """
    _, output = _run_git(["diff", "--name-only", f"{base}...HEAD"])
    tracked = [line.strip() for line in output.splitlines() if line.strip()]

    # Include the working tree too, so the check is usable locally before the
    # commit exists. Untracked files are listed explicitly: `git diff` cannot see
    # them, and a NEW boundary file — a fresh constitution, a new qrp/core module
    # — is precisely the case this check must not miss. Omitting them made the
    # first local run of this script report OK while governance.md sat uncommitted
    # beside it.
    _, dirty = _run_git(["diff", "--name-only", "HEAD"])
    _, staged = _run_git(["diff", "--name-only", "--cached"])
    _, untracked = _run_git(["ls-files", "--others", "--exclude-standard"])
    for extra in (dirty, staged, untracked):
        tracked.extend(line.strip() for line in extra.splitlines() if line.strip())

    return sorted(set(tracked))


def boundary_paths(paths: list[str]) -> list[str]:
    """Select the boundary-changing paths from a changed-file list.

    Args:
        paths: Repository-relative changed paths.

    Returns:
        The subset that constitutes a boundary change.
    """
    return [
        path
        for path in paths
        if path in BOUNDARY_FILES or path.startswith(BOUNDARY_PREFIXES)
    ]


def ratified_tier3_adrs(paths: list[str]) -> list[str]:
    """Select changed ADRs that are Tier 3+ and already ratified.

    Args:
        paths: Repository-relative changed paths.

    Returns:
        Paths of ADRs declaring Tier 3 or 4 with ``Status: Accepted``.
    """
    ratified: list[str] = []
    for path in paths:
        if not ADR_FILENAME.match(path):
            continue
        source = REPO_ROOT / path
        if not source.exists():
            continue
        text = source.read_text(encoding="utf-8")

        tier_match = _TIER_PATTERN.search(text)
        status_match = _STATUS_PATTERN.search(text)
        if tier_match is None or status_match is None:
            continue
        if (
            int(tier_match.group(1)) >= 3
            and status_match.group(1).lower() == "accepted"
        ):
            ratified.append(path)
    return ratified


def validate_reversal_cost(text: str) -> str | None:
    """Check one ADR's reversal-cost field.

    Args:
        text: Full ADR source.

    Returns:
        An error message, or ``None`` if the field is well formed.
    """
    match = _REVERSAL_PATTERN.search(text)
    if match is None:
        return (
            "no `Reversal-Cost:` field. GOVERNANCE.md 7.5 requires a measured "
            "reversal cost on every Tier 3+ record. Add a line of the form:\n"
            "        - **Reversal-Cost:** files=12, lines=340\n"
            "      or, if it genuinely has not been measured:\n"
            "        - **Reversal-Cost:** files=UNMEASURED, lines=UNMEASURED — "
            "<why not, and what would close it>"
        )

    body = " ".join(match.group("body").split())
    files_match = _FILES_PATTERN.search(body)
    lines_match = _LINES_PATTERN.search(body)

    if files_match is None or lines_match is None:
        lowered = body.lower()
        hand_waved = [word for word in _HAND_WAVE_WORDS if word in lowered]
        detail = (
            f" It reads {body!r}, which uses {hand_waved} in place of a count."
            if hand_waved
            else f" It reads {body!r}."
        )
        return (
            "the `Reversal-Cost:` field carries no `files=` and `lines=` counts."
            + detail
            + " A countable claim is required; a rhetorical one is what ADR-0004 "
            "made when it asserted 298 imports against a measured 8 lines."
        )

    values = (files_match.group(1), lines_match.group(1))
    if "UNMEASURED" in values:
        reason = _FILES_PATTERN.sub("", _LINES_PATTERN.sub("", body))
        reason = reason.strip(" ,—-:·").strip()
        if len(reason) < _MIN_REASON_LENGTH:
            return (
                f"the `Reversal-Cost:` field marks a value UNMEASURED but gives "
                f"no substantive reason (got {reason!r}). An unmeasured cost is "
                f"acceptable and honest; an unexplained one is not."
            )

    return None


def tier3_plus_adrs() -> list[Path]:
    """List every Tier 3 or Tier 4 ADR on disk.

    Returns:
        Paths, sorted.
    """
    found: list[Path] = []
    for path in sorted((REPO_ROOT / "docs" / "adr").glob("[0-9][0-9][0-9][0-9]-*.md")):
        tier_match = _TIER_PATTERN.search(path.read_text(encoding="utf-8"))
        if tier_match is not None and int(tier_match.group(1)) >= 3:
            found.append(path)
    return found


def main() -> int:
    """Run the tier-gating check.

    Returns:
        A process exit status.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=None, help="git ref to diff against")
    arguments = parser.parse_args()

    base = resolve_base(arguments.base)
    if base is None:
        sys.stderr.write(
            "check_tier_gating: could not resolve a diff base "
            f"(tried {arguments.base or 'origin/main, main, HEAD~1'}). "
            "Refusing to pass silently — a check that cannot see the diff "
            "proves nothing (GOVERNANCE.md 8.3).\n"
        )
        return 2

    # Phase 1: every Tier 3+ ADR carries a structured reversal cost. Checked on
    # every run, not only when the diff touches one — a field deleted later is a
    # regression the diff-scoped check would miss.
    cost_failures = [
        f"  {path.relative_to(REPO_ROOT).as_posix()}: {problem}"
        for path in tier3_plus_adrs()
        if (problem := validate_reversal_cost(path.read_text(encoding="utf-8")))
    ]
    if cost_failures:
        sys.stderr.write(
            "check_tier_gating: TIER 3+ ADR WITHOUT A STRUCTURED REVERSAL COST.\n\n"
            + "\n".join(cost_failures)
            + "\n\nThis check cannot verify a number is TRUE — only that it is "
            "present, structured, and not hand-waved (GOVERNANCE.md 8.8).\n"
        )
        return 1

    # Phase 2: a boundary change carries a ratified Tier 3+ ADR.
    paths = changed_files(base)
    boundaries = boundary_paths(paths)
    if not boundaries:
        sys.stdout.write(f"check_tier_gating: no boundary path touched vs {base}. OK\n")
        return 0

    ratified = ratified_tier3_adrs(paths)
    if ratified:
        sys.stdout.write(
            f"check_tier_gating: boundary change to {boundaries} is carried by "
            f"{ratified}. OK\n"
        )
        return 0

    sys.stderr.write(
        "check_tier_gating: BOUNDARY CHANGE WITHOUT A RATIFIED TIER 3+ ADR.\n\n"
        f"  boundary paths touched: {boundaries}\n"
        f"  base: {base}\n\n"
        "GOVERNANCE.md 4.2: a boundary change is never below Tier 3, however "
        "few lines it touches. GOVERNANCE.md 7.2: a Tier 3-4 record requires "
        "Founder ratification BEFORE code depends on it.\n\n"
        "Add an ADR under docs/adr/ carrying both:\n"
        "  - **Tier:** 3   (or 4)\n"
        "  - **Status:** Accepted\n\n"
        "If the ADR exists but is still Proposed, the change is not ready to "
        "land — that is the check working, not a false positive.\n"
    )
    return 1


if __name__ == "__main__":
    sys.exit(main())
