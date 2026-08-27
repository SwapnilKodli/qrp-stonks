"""Tier-gating check: a boundary change must carry a ratified Tier 3+ ADR.

governance.md 10 names *autonomy creep* — Tier 1-2 silently absorbing Tier 3
work — as the first failure mode of the tier-based model, with the tripwire "a
module-tree, dependency-contract, schema or ``as_of`` change ships with no linked
Tier 3 ADR". This script is that tripwire's mechanical half.

The rule it enforces:

    If a change touches any BOUNDARY path, the same change must add or modify an
    ADR under ``docs/adr/`` declaring ``Tier: 3`` or ``Tier: 4`` **and**
    ``Status: Accepted``.

``Accepted`` is required, not merely present, because governance.md 7.2 holds
that Tier 3-4 records need Founder ratification *before code depends on them*. A
``Proposed`` ADR is a request, not a licence — landing the boundary change beside
it would make the ratification retroactive, which is the failure the tier model
exists to prevent.

Where a tier is read from
-------------------------

**Only from an ADR's header block** — the region before its first ``##`` heading
— and only from a field spelling ``Tier:`` with a colon. Both declaration forms
in the register are accepted::

    - **Tier:** 3
    **Status: Accepted** · **Tier: 3**

A tier mentioned in prose is not a declaration, and a header declaring two
different tiers **fails the run** rather than being guessed at. A record with no
tier fails too, unless it is listed in ``_UNTIERED_ADRS`` with a reason.

This is stricter than it looks, and M-GATE.1 made it so after two defects of the
project's most-repeated class — a gate reporting green while measuring the wrong
thing. The comment above ``_TIER_FIELD`` records both in full; the short version
is that the old pattern could not read the inline form, so ADR-0013 and ADR-0017
were absent from every check keyed on tier, and prose won by default.

What this script deliberately does NOT do: block on CI-workflow edits. Gate
removal is caught by ``tests/architecture/test_gate_integrity.py``, which is the
right instrument. Requiring an ADR for every CI tweak would rebuild the approval
ceremony governance.md 3 discards.

Ruling G1 and the claim route
-----------------------------

``BOUNDARY_FILES`` is path-scoped, so any edit to a constitution reaches this
check. For a long time that meant any edit needed a ratified Tier 3+ record --
and ADR-0025 identified the deadlock that produces: a Tier 2 correction cannot
record itself in a boundary file.

**ADR-0025 is Resolved.** governance.md 4.2.1 (ruling G1, ratified 2026-08-12,
Tier 4) says a change that strictly strengthens a gate, or corrects a
constitution's statement of fact to match measured reality, is Tier 2 and
self-accepts, and that file class does not escalate it. This script had no way to
express that, which left it STRICTER THAN THE RATIFIED POLICY.

Phase 3 is the missing half. A boundary edit may instead carry a **G1 claim**
under ``docs/g1/``, which authorises the exact lines it quotes and nothing else --
see :mod:`scripts._g1_claims` for the four bounds and why together they cannot be
used to land a rule change. ``BOUNDARY_FILES`` still detects every boundary edit;
what changed is that detection no longer implies one and only one route.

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

from _g1_claims import (
    CLAIM_FILENAME,
    Claim,
    ClaimError,
    parse,
    require_diff_is_declared,
    require_normative_invariance,
    require_reversion_test,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

# Paths whose modification is a boundary change by definition (governance.md 4.2:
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

#: The same shape as ADR_FILENAME, applied to a bare filename for on-disk scans.
#: Kept in step with it deliberately: the two used to disagree, so a decision
#: brief (`0012-DECISION-BRIEF.md`, excluded by the lower-case class) was scanned
#: by one path and ignored by the other.
_ADR_BASENAME = re.compile(r"^\d{4}-[a-z0-9-]+\.md$")

# --- header-scoped field parsing (governance.md 8.1) -------------------------
#
# WHY THE HEADER, AND WHY A COLON IS REQUIRED.
#
# These patterns used to run over the WHOLE ADR with re.MULTILINE and take the
# first match. Two defects followed, both of the project's most-repeated class --
# a gate reporting green while measuring the wrong thing:
#
#   1. PROSE MATCHED. ADR-0023's own sentence "**Tier 3 or 4** *and* ..." matched
#      before its header did, so a Tier 2 record classified as Tier 3. Found at
#      M6.1a, worked around in the ADR rather than here.
#
#   2. A DECLARATION FORM WAS INVISIBLE. The old pattern anchored `Tier` to the
#      start of a line, so the inline form used by ADR-0013, ADR-0015 and
#      ADR-0017 -- `**Status: Accepted** · **Tier: 3**` -- never matched at all.
#      Both Tier 3 records were therefore ABSENT from the reversal-cost check and
#      from the set that can authorise a boundary change. They happen to carry
#      well-formed fields, so nothing was broken; the gate simply was not looking.
#
# The fix is scope plus shape. Scope: only the header block, the region before
# the first `##` heading, where a record declares what it IS rather than
# discussing what tiers mean. Shape: a declared field always spells `Tier:` with
# a colon, and prose ("Tier 3 or 4") does not -- so the colon is required and
# both the list form and the inline form are accepted.

#: Start of the first section heading; everything before it is the header block.
_SECTION_HEADING = re.compile(r"^## ", re.MULTILINE)

#: A declared `Tier:` field. Matches `- **Tier:** 3` and `**Tier: 3**` alike.
#: The colon is mandatory, which is what excludes prose.
_TIER_FIELD = re.compile(r"\*{0,2}Tier\*{0,2}\s*:\s*\*{0,2}\s*(\d)")

#: A declared `Status:` field, in either form.
_STATUS_FIELD = re.compile(r"\*{0,2}Status\*{0,2}\s*:\s*\*{0,2}\s*(\w+)")

# --- the declared boundary scope (M-GATE.12 U1) ------------------------------
#
# WHY A NEW FIELD RATHER THAN READING THE RECORD'S PROSE.
#
# Phase 2 used to accept ANY ratified Tier 3+ ADR present in the diff. M-CI.2's
# citation sweep touched 22 of them, and the gate reported a boundary change to
# five constitutions as "carried by" records that say nothing about it. That is
# green-while-measuring-nothing -- the project's most-repeated defect -- in the
# gate that guards the constitutions.
#
# Prose cannot be the test. EVERY ADR cites a constitution: ADR-0021 amends
# architecture.md and names it, but ADR-0030 forbids spending and names
# tech_stack.md just as often. A rule keyed on "mentions the path" would be
# satisfied by almost every record in the register, which is the situation it is
# meant to fix.
#
# So the record must DECLARE its scope. `Boundary:` lists the exact paths the
# ADR authorises a change to, and it cannot be satisfied incidentally because:
#
#   - it is read only from the HEADER block, like `Tier:` -- prose is not a
#     declaration;
#   - it names exact paths, so an author types the path being changed;
#   - no mechanical sweep -- a citation fix, a reformat, a rename -- adds a
#     header field to a record;
#   - the ADR must also be ratified, so declaring a boundary is a
#     Founder-visible act rather than an author's.
#
# No existing record carries the field. That is deliberate: the strengthening
# takes effect immediately and no boundary change rides on a record that never
# claimed to authorise one.
_BOUNDARY_FIELD = re.compile(r"\*{0,2}Boundary\*{0,2}\s*:\s*\*{0,2}\s*([^\n]+)")

#: ADRs that legitimately declare no tier, with the reason. ADR-0001 predates the
#: tier model entirely -- it is the P0 architecture baseline, and tiers arrived
#: with ADR-0018. Assigning it one retroactively would be a governance act, not a
#: parsing fix, so it is exempted here where the exemption is visible rather than
#: silently tolerated by a parser that returns None.
#:
#: This list is the only way an ADR may lack a tier. Adding to it is a deliberate,
#: reviewable act; forgetting a tier is not.
_UNTIERED_ADRS = frozenset({"0001-architecture-baseline.md"})

# --- the reversal-cost field (governance.md 8.8) -----------------------------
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


def adr_header(text: str) -> str:
    """Return an ADR's header block — everything before the first ``##`` heading.

    This is where a record declares what it *is*. Everything after it is
    argument, and argument is allowed to discuss tiers without being one.

    Args:
        text: Full ADR source.

    Returns:
        The header block, or the whole text if the record has no sections.
    """
    match = _SECTION_HEADING.search(text)
    return text[: match.start()] if match else text


def parse_tier(text: str) -> int | None:
    """Return the tier an ADR declares in its header.

    Args:
        text: Full ADR source.

    Returns:
        The declared tier, or ``None`` if the header declares none.

    Raises:
        ValueError: If the header declares two different tiers. Guessing between
            them is exactly the behaviour this parser exists to remove — a record
            that cannot say what tier it is has not been thought through, and
            picking the first would silently favour whichever was typed higher up.
    """
    header = adr_header(text)
    tiers = {int(match.group(1)) for match in _TIER_FIELD.finditer(header)}
    if len(tiers) > 1:
        raise ValueError(
            f"declares more than one tier in its header: {sorted(tiers)}. A "
            f"record has exactly one tier (governance.md 4.2). Resolve the "
            f"header rather than leaving the gate to choose."
        )
    return tiers.pop() if tiers else None


def parse_status(text: str) -> str | None:
    """Return the status an ADR declares in its header.

    Args:
        text: Full ADR source.

    Returns:
        The declared status lower-cased, or ``None`` if the header declares none.
    """
    match = _STATUS_FIELD.search(adr_header(text))
    return match.group(1).lower() if match else None


def _run_git(args: list[str]) -> tuple[int, str]:
    """Run a git command inside the repository.

    Args:
        args: Arguments following ``git``.

    Returns:
        The exit status and stripped stdout.
    """
    # encoding is pinned rather than left to the platform. `text=True` alone
    # decodes with locale.getpreferredencoding(), which is cp1252 on Windows --
    # and this repository's prose is full of em dashes. boundary_diff() then
    # compared a mangled line against a G1 claim's UTF-8 quotation and reported
    # the line as undeclared. It worked for the first claim only because those
    # lines happened to be pure ASCII. Measured at M-CI.2 U2, on the first
    # correction whose text was not.
    proc = subprocess.run(
        ["git", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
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


def parse_boundary(text: str) -> frozenset[str]:
    """Return the boundary paths an ADR declares it authorises.

    Read from the header block only. A path mentioned in the argument is a
    citation; a path in the header is a claim of scope.

    Args:
        text: Full ADR source.

    Returns:
        The declared paths, stripped of markdown emphasis and backticks. Empty
        when the record declares none, which is every record written before
        M-GATE.12 and every record that does not authorise a boundary change.
    """
    match = _BOUNDARY_FIELD.search(adr_header(text))
    if match is None:
        return frozenset()
    return frozenset(
        cleaned
        for entry in match.group(1).split(",")
        if (cleaned := entry.strip().strip("`*").strip())
    )


def authorises(declared: frozenset[str], path: str) -> bool:
    """Return whether a declared scope covers one boundary path.

    A declaration ending in ``/`` is a directory prefix, which is how a record
    authorises a change spanning a package -- ``BOUNDARY_PREFIXES`` names
    directories, so a scope that could only name files could not carry them.

    Args:
        declared: The paths an ADR declares.
        path: The boundary path under test.

    Returns:
        Whether the scope covers it.
    """
    return any(
        path == entry or (entry.endswith("/") and path.startswith(entry))
        for entry in declared
    )


def ratified_tier3_adrs(paths: list[str]) -> list[str]:
    """Select changed ADRs that are Tier 3+, ratified, and declare a scope.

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

        try:
            tier = parse_tier(text)
        except ValueError:
            # An ambiguous header cannot authorise anything. Phase 0 reports it
            # with the reason and fails the run; skipping here means the boundary
            # change is refused rather than carried by a record nobody can read.
            continue
        if tier is not None and tier >= 3 and parse_status(text) == "accepted":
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
            "no `Reversal-Cost:` field. governance.md 7.5 requires a measured "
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


def adr_files() -> list[Path]:
    """List every ADR on disk, by the same filename rule the diff path uses.

    Returns:
        Paths, sorted.
    """
    directory = REPO_ROOT / "docs" / "adr"
    return sorted(
        path for path in directory.glob("*.md") if _ADR_BASENAME.match(path.name)
    )


def undeclared_tiers() -> list[str]:
    """Report ADRs whose header declares no tier, or two different ones.

    A missing tier is **not** treated as Tier 1. That default is what let two
    Tier 3 records sit outside the reversal-cost check for ten milestones: the
    old parser could not read their declaration form, returned ``None``, and the
    caller quietly skipped them.

    Returns:
        One message per offending ADR; empty if every record declares exactly one.
    """
    problems: list[str] = []
    for path in adr_files():
        try:
            tier = parse_tier(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            problems.append(f"  {path.name}: {exc}")
            continue
        if tier is None and path.name not in _UNTIERED_ADRS:
            problems.append(
                f"  {path.name}: header declares no `Tier:` field. Every ADR "
                f"carries its tier (governance.md 7.5). A record the parser "
                f"cannot tier is a record no gate can enforce against."
            )
    return problems


def tier3_plus_adrs() -> list[Path]:
    """List every Tier 3 or Tier 4 ADR on disk.

    Returns:
        Paths, sorted.
    """
    found: list[Path] = []
    for path in adr_files():
        try:
            tier = parse_tier(path.read_text(encoding="utf-8"))
        except ValueError:
            continue  # reported by undeclared_tiers(), which fails the run first
        if tier is not None and tier >= 3:
            found.append(path)
    return found


def _named(path: Path) -> str:
    """Render a path for a message, tolerating one outside the repository.

    ``relative_to`` RAISES for a path outside the base rather than falling back,
    and a check that crashes while REPORTING a finding replaces the finding with
    a traceback. Same fallback as ``check_doc_integrity._named``; M-GATE.6
    mechanised the class after its fourth occurrence.

    Args:
        path: The file.

    Returns:
        A repository-relative path where possible, else the bare name.
    """
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.name


def boundary_diff(base: str, path: str) -> tuple[list[str], list[str]]:
    """Return the lines removed from and added to one file since ``base``.

    Diffs base against the WORKING TREE rather than against HEAD, so the check
    is usable locally before the commit exists -- the same reason
    :func:`changed_files` consults the working tree for names.

    Args:
        base: A resolvable git ref.
        path: Repository-relative file to diff.

    Returns:
        Removed lines and added lines, each without its marker.
    """
    _, output = _run_git(["diff", "--unified=0", base, "--", path])
    removed: list[str] = []
    added: list[str] = []
    for line in output.splitlines():
        if line.startswith(("---", "+++")):
            continue
        if line.startswith("-"):
            removed.append(line[1:])
        elif line.startswith("+"):
            added.append(line[1:])
    return removed, added


def g1_claims(paths: list[str]) -> list[Claim]:
    """Parse every G1 claim among the changed paths.

    Args:
        paths: Repository-relative changed paths.

    Returns:
        The parsed claims.

    Raises:
        ClaimError: If a claim is malformed. Malformed is REFUSED rather than
            skipped: a claim the parser cannot read authorises nothing, and
            skipping it would land the boundary edit with no record at all.
    """
    found: list[Claim] = []
    for path in paths:
        if not CLAIM_FILENAME.match(path):
            continue
        source = REPO_ROOT / path
        if not source.exists():
            continue
        found.append(parse(path, source.read_text(encoding="utf-8")))
    return found


def claims_authorise(base: str, boundaries: list[str], paths: list[str]) -> list[str]:
    """Check that G1 claims cover every boundary path touched.

    Args:
        base: A resolvable git ref.
        boundaries: The boundary paths this change touches.
        paths: Every changed path, searched for claims.

    Returns:
        The claim paths that authorise the change, or an empty list if none is
        present at all.

    Raises:
        ClaimError: If a boundary path carries no claim, or a claim fails any of
            clause 3's bounds.
    """
    claims = g1_claims(paths)
    if not claims:
        return []

    # Grouped, then the HIGHEST-NUMBERED claim per target authorises.
    #
    # A boundary file may be corrected more than once, by different claims in
    # different milestones. `governance.md` carries claim 0001 for the 9.3
    # activation points and claim 0004 for the citation case, and a plain
    # dict comprehension silently kept whichever came last -- then refused the
    # change because that claim did not declare the other's lines.
    #
    # An older claim's corrections are already applied and therefore absent from
    # this diff, so requiring their union to match would fail on the very
    # corrections that already succeeded. The claim that authorises a change is
    # the one written for it, which is the newest; the older ones remain in
    # docs/g1/ as the record of what they authorised at the time.
    by_target: dict[str, Claim] = {}
    for claim in sorted(claims, key=lambda entry: entry.path):
        by_target[claim.target] = claim

    # A claim's `File:` may name a DIRECTORY PREFIX, and this is the half
    # M-CI.2 found missing. `BOUNDARY_PREFIXES` makes every edit under
    # `qrp/core/` a boundary change; a claim that could only name a file could
    # carry none of them, and the citation sweep touched nineteen such modules.
    #
    # Widening the form to a prefix is CONFORMANCE, not a weakening -- the same
    # argument P12.4 U3 made for the route itself. Ruling G1 already makes a
    # correction of fact Tier 2 "regardless of file class"; the form implemented
    # only the file half, so it could not express what the ruling permits. The
    # bounds are untouched: every changed line is still quoted, and every pair is
    # still normative-invariant.
    #
    # The longest matching prefix wins, so `qrp/core/ports/` beats `qrp/core/`
    # and a claim can be scoped as narrowly as its author wants.
    def carrier(path: str) -> Claim | None:
        exact = by_target.get(path)
        if exact is not None:
            return exact
        prefixes = [
            target
            for target in by_target
            if target.endswith("/") and path.startswith(target)
        ]
        if not prefixes:
            return None
        return by_target[max(prefixes, key=len)]

    carried = {path: carrier(path) for path in boundaries}
    uncovered = [path for path, found in carried.items() if found is None]
    if uncovered:
        raise ClaimError(
            f"G1 claim(s) present but {uncovered} carry none. A claim authorises "
            f"the file it names, or the directory it names when the `File:` ends "
            f"in a slash; it does not extend to an unrelated boundary path edited "
            f"in the same change."
        )

    # Diff exactness is checked ONCE PER CLAIM over the union of the paths it
    # carries, not once per path. A prefix claim's corrections span many files,
    # and checking it against one file at a time would report every correction
    # belonging to a sibling as "declared but the diff does not make it".
    grouped: dict[str, list[str]] = {}
    for path, carrying in carried.items():
        if carrying is not None:
            grouped.setdefault(carrying.path, []).append(path)

    for claim_path, covered in grouped.items():
        claim = next(entry for entry in claims if entry.path == claim_path)
        require_reversion_test(claim)
        require_normative_invariance(claim)
        removed: list[str] = []
        added: list[str] = []
        for path in sorted(covered):
            file_removed, file_added = boundary_diff(base, path)
            removed.extend(file_removed)
            added.extend(file_added)
        require_diff_is_declared(claim, removed, added)

    return sorted(grouped)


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
            "proves nothing (governance.md 8.3).\n"
        )
        return 2

    # Phase 0: every ADR declares exactly one tier, in its header. This runs
    # first because every later phase reads a tier: a record the parser cannot
    # classify is silently exempt from the reversal-cost check and cannot
    # authorise a boundary change, and both failures are invisible.
    tier_problems = undeclared_tiers()
    if tier_problems:
        sys.stderr.write(
            "check_tier_gating: ADR TIER CANNOT BE READ FROM THE HEADER.\n\n"
            + "\n".join(tier_problems)
            + "\n\nDeclare the tier in the header block, before the first `##` "
            "section, in either accepted form:\n"
            "        - **Tier:** 3\n"
            "        **Status: Accepted** · **Tier: 3**\n"
            "A tier mentioned only in prose is not a declaration (governance.md "
            "7.5).\n"
        )
        return 1

    # Phase 1: every Tier 3+ ADR carries a structured reversal cost. Checked on
    # every run, not only when the diff touches one — a field deleted later is a
    # regression the diff-scoped check would miss.
    #
    # Read from the header for the same reason the tier is: ADR-0020 and ADR-0025
    # both DISCUSS this field at length, and a prose example of the required form
    # would otherwise satisfy the check for a record that never declared one.
    cost_failures = [
        f"  {_named(path)}: {problem}"
        for path in tier3_plus_adrs()
        if (
            problem := validate_reversal_cost(
                adr_header(path.read_text(encoding="utf-8"))
            )
        )
    ]
    if cost_failures:
        sys.stderr.write(
            "check_tier_gating: TIER 3+ ADR WITHOUT A STRUCTURED REVERSAL COST.\n\n"
            + "\n".join(cost_failures)
            + "\n\nThis check cannot verify a number is TRUE — only that it is "
            "present, structured, and not hand-waved (governance.md 8.8).\n"
        )
        return 1

    # Phase 2: a boundary change carries a ratified Tier 3+ ADR.
    paths = changed_files(base)
    boundaries = boundary_paths(paths)
    if not boundaries:
        sys.stdout.write(f"check_tier_gating: no boundary path touched vs {base}. OK\n")
        return 0

    # Phase 2: a ratified Tier 3+ ADR that DECLARES the path it carries.
    #
    # Presence in the diff is not enough and never was. M-CI.2's citation sweep
    # touched 22 ratified records and this gate reported a change to five
    # constitutions as carried by all of them -- green while measuring nothing,
    # in the gate that guards the constitutions. See `_BOUNDARY_FIELD` for why
    # the record must declare its scope and why prose cannot be the test.
    ratified = ratified_tier3_adrs(paths)
    carrying = {
        path: sorted(
            adr
            for adr in ratified
            if authorises(
                parse_boundary((REPO_ROOT / adr).read_text(encoding="utf-8")), path
            )
        )
        for path in boundaries
    }
    if all(carrying.values()):
        sys.stdout.write(
            f"check_tier_gating: boundary change to {boundaries} is carried by "
            f"declared-scope ADR(s) "
            f"{sorted({adr for found in carrying.values() for adr in found})}. OK\n"
        )
        return 0
    undeclared = sorted(path for path, found in carrying.items() if not found)
    if ratified:
        sys.stderr.write(
            "check_tier_gating: RATIFIED ADR PRESENT BUT IT DECLARES NO SCOPE "
            "FOR THIS CHANGE.\n\n"
            f"  boundary paths with no declaring record: {undeclared}\n"
            f"  ratified Tier 3+ ADRs in the change:     {ratified}\n\n"
            "An ADR carries a boundary change only when its header declares the "
            "path:\n\n"
            "  - **Boundary:** architecture.md, qrp/core/\n\n"
            "Being edited in the same commit is not authorisation. A mechanical "
            "sweep\ntouches records that say nothing about the change, and "
            "before M-GATE.12 this\ngate accepted exactly that.\n"
        )
        return 1

    # Phase 3: governance.md 4.2.1 clause 3. A correction of a constitution's
    # statement of FACT is Tier 2 and self-accepts, and file class does not
    # escalate it. A claim authorises the exact lines it quotes and nothing else;
    # scripts/_g1_claims.py holds the four bounds and why together they cannot be
    # used to land a rule change.
    try:
        authorised = claims_authorise(base, boundaries, paths)
    except ClaimError as exc:
        sys.stderr.write(
            f"check_tier_gating: G1 CLAIM REFUSED.\n\n{exc}\n\n"
            "governance.md 4.2.1 clause 3 reaches a correction of FACT, "
            "demonstrated. Anything else needs a ratified Tier 3+ ADR.\n"
        )
        return 1
    if authorised:
        sys.stdout.write(
            f"check_tier_gating: boundary change to {boundaries} is carried by "
            f"G1 claim(s) {authorised} under governance.md 4.2.1 clause 3. OK\n"
        )
        return 0

    sys.stderr.write(
        "check_tier_gating: BOUNDARY CHANGE WITHOUT A RATIFIED TIER 3+ ADR.\n\n"
        f"  boundary paths touched: {boundaries}\n"
        f"  base: {base}\n\n"
        "governance.md 4.2: a boundary change is never below Tier 3, however "
        "few lines it touches. governance.md 7.2: a Tier 3-4 record requires "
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
