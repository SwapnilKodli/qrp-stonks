"""The tier parser, and proof that it fires on every input it is meant to refuse.

`GOVERNANCE.md` §8.1: a gate must be **observed to fail on a known-bad input**
before it is trusted. This suite is that observation for
``scripts/check_tier_gating.py``'s header parsing.

The two defects it locks down were both found in the field, and both belong to
the project's most-repeated class — *a gate reporting green while measuring the
wrong thing*:

- **Prose matched.** ADR-0023's sentence ``**Tier 3 or 4** *and* …`` matched
  before its header, classifying a Tier 2 record as Tier 3.
- **A declaration form was invisible.** The inline
  ``**Status: Accepted** · **Tier: 3**`` form used by ADR-0013, ADR-0015 and
  ADR-0017 never matched, so two Tier 3 records sat outside the reversal-cost
  check entirely.

Every fixture here is written inline. **None is placed in ``docs/adr/``** — a
deliberately malformed record in the real register would be indistinguishable
from a real one to every other reader of that directory.
"""

from __future__ import annotations

import pytest
from check_tier_gating import (
    adr_header,
    parse_status,
    parse_tier,
    validate_reversal_cost,
)

#: The header form ADR-0010 uses, and the one the error message recommends.
LIST_FORM = """# ADR-9001: A record in the list form

- **Status:** Accepted
- **Tier:** 2 (`GOVERNANCE.md` §4.2)
- **Date:** 2026-08-07

## Context

Body text.
"""

#: The inline form ADR-0013, ADR-0015 and ADR-0017 use. Invisible to the old
#: parser, which anchored `Tier` to the start of a line.
INLINE_FORM = """# ADR-9002: A record in the inline form

**Status: Accepted** · **Tier: 3** (`GOVERNANCE.md` §4.2)

- **Reversal-Cost:** files=2, lines=6 — measured with git diff --numstat.

## Context

Body text.
"""


# --- both declaration forms are read --------------------------------------


def test_the_list_form_is_read() -> None:
    """`- **Tier:** 2`, the form ADR-0010 uses."""
    assert parse_tier(LIST_FORM) == 2
    assert parse_status(LIST_FORM) == "accepted"


def test_the_inline_form_is_read() -> None:
    """`**Status: X** · **Tier: N**` — the form that used to be invisible.

    This is the regression that matters most. ADR-0013 and ADR-0017 both declare
    Tier 3 this way and were absent from the reversal-cost check because of it.
    """
    assert parse_tier(INLINE_FORM) == 3
    assert parse_status(INLINE_FORM) == "accepted"


# --- SV-2: the ADR-0023 case ------------------------------------------------


#: ADR-0023's *exact original shape*, and the reproduction matters.
#:
#: The two defects are really one compound defect, which is easy to get wrong:
#: prose only won **because the inline header form was unreadable**. With a
#: list-form header the old parser matched it first and prose never got a look
#: in. So this fixture must declare its tier inline — writing it in the list form
#: produces a test that passes under the old parser too, and therefore locks
#: down nothing. (That mistake was made first, and caught by running the old
#: parser against the fixture instead of assuming.)
PROSE_MENTIONS_ANOTHER_TIER = """# ADR-9003: A tier 2 record that discusses higher tiers

**Status: Accepted** · **Tier: 2** (`GOVERNANCE.md` §4.2)

## Note on the boundary gate

`scripts/check_tier_gating.py` lists `tech_stack.md` in `BOUNDARY_FILES`, so any
edit to it requires an accompanying ADR declaring
**Tier 3 or 4** *and* `Status: Accepted`, which means Founder ratification.
"""


def test_prose_naming_another_tier_does_not_reclassify_the_record() -> None:
    """The ADR-0023 defect, locked down.

    The body says "Tier 3 or 4"; the header says Tier 2. The header wins, because
    the header is where a record declares what it *is*.
    """
    assert parse_tier(PROSE_MENTIONS_ANOTHER_TIER) == 2


def test_the_old_parser_really_did_misclassify_this_fixture() -> None:
    """Prove the fixture reproduces the defect (`GOVERNANCE.md` §8.1).

    Without this, a fixture that the *old* parser also handled correctly would
    make the test above pass while locking down nothing — a probe that has never
    been observed to fail is not a probe. The old pattern is reproduced verbatim
    rather than imported, because the point is that it no longer exists.
    """
    import re

    old_pattern = re.compile(r"^-?\s*\*{0,2}Tier:?\*{0,2}:?\s*(\d)", re.MULTILINE)

    old_result = old_pattern.search(PROSE_MENTIONS_ANOTHER_TIER)

    assert old_result is not None
    assert old_result.group(1) == "3", (
        "the fixture no longer reproduces the ADR-0023 defect. Prose won only "
        "because the inline header form was unreadable; if this fixture were "
        "rewritten in the list form the old parser would read the header "
        "correctly and the regression test above would prove nothing."
    )
    assert parse_tier(PROSE_MENTIONS_ANOTHER_TIER) == 2


def test_the_prose_mention_really_is_outside_the_header() -> None:
    """Guard the guard: the prose really is outside the header block.

    If the fixture's prose ever moved into the header, the test above would pass
    for the wrong reason and prove nothing.
    """
    header = adr_header(PROSE_MENTIONS_ANOTHER_TIER)

    assert "Tier 3 or 4" not in header
    assert "Tier 3 or 4" in PROSE_MENTIONS_ANOTHER_TIER


def test_a_tier_without_a_colon_is_not_a_declaration() -> None:
    """Even inside the header, prose is prose. A declared field spells `Tier:`."""
    prose_in_header = """# ADR-9004: No declaration

This record explains why a Tier 4 act is non-delegable.

## Context
"""
    assert parse_tier(prose_in_header) is None


# --- ambiguity fails loudly rather than being guessed at --------------------


def test_two_different_tiers_in_the_header_is_an_error() -> None:
    """A record that cannot say what tier it is has not been thought through.

    Taking the first match would silently favour whichever was typed higher up,
    which is precisely the guessing this parser exists to remove.
    """
    contradictory = """# ADR-9005: Contradictory

- **Status:** Proposed
- **Tier:** 3
- **Tier:** 4

## Context
"""
    with pytest.raises(ValueError, match="more than one tier"):
        parse_tier(contradictory)


def test_the_same_tier_declared_twice_is_not_ambiguous() -> None:
    """Repetition is untidy, not contradictory, and must not fail the run."""
    repeated = """# ADR-9006: Repeated

- **Status:** Accepted
- **Tier:** 3
- **Tier:** 3

## Context
"""
    assert parse_tier(repeated) == 3


def test_a_missing_tier_is_reported_as_none_not_as_tier_one() -> None:
    """A missing tier is absence, never a safe default.

    Defaulting to 1 is what let two Tier 3 records escape the reversal-cost
    check: the parser returned nothing and the caller quietly skipped them.
    """
    untiered = """# ADR-9007: No tier

- **Status:** Accepted

## Context
"""
    assert parse_tier(untiered) is None


# --- the reversal-cost field is header-scoped too ---------------------------


def test_a_prose_example_of_the_field_does_not_satisfy_the_check() -> None:
    """ADR-0020 and ADR-0025 both *discuss* this field at length.

    A worked example in the body must not stand in for a declaration the record
    never made — the same defect as the tier, one field over.
    """
    discusses_but_does_not_declare = """# ADR-9008: Discusses the field

- **Status:** Proposed
- **Tier:** 4

## What the check requires

Every Tier 3+ record must carry a line of the form:

- **Reversal-Cost:** files=12, lines=340 — measured with git diff --numstat.
"""
    header = adr_header(discusses_but_does_not_declare)

    assert validate_reversal_cost(header) is not None
    assert validate_reversal_cost(discusses_but_does_not_declare) is None, (
        "reading the whole document accepts the prose example, which is exactly "
        "why the caller must pass the header"
    )


def test_a_declared_reversal_cost_in_the_header_is_accepted() -> None:
    """The positive case, so the test above is not passing vacuously."""
    assert validate_reversal_cost(adr_header(INLINE_FORM)) is None


# --- SV-3: known-bad inputs, each observed to fail --------------------------


def test_a_tier_three_record_with_no_reversal_cost_is_refused() -> None:
    """GOVERNANCE.md 7.5 — the field is mandatory at Tier 3 and above."""
    missing = """# ADR-9009: No cost

- **Status:** Proposed
- **Tier:** 3

## Context
"""
    problem = validate_reversal_cost(adr_header(missing))

    assert problem is not None
    assert "no `Reversal-Cost:` field" in problem


@pytest.mark.parametrize(
    "hand_wave", ["significant", "substantial", "every import", "TBD", "minimal"]
)
def test_a_hand_waved_reversal_cost_is_refused(hand_wave: str) -> None:
    """The ADR-0004 failure: a rhetorical claim in place of a countable one.

    Args:
        hand_wave: A word GOVERNANCE.md 8.8 rejects by name.
    """
    waved = f"""# ADR-9010: Hand-waved

- **Status:** Proposed
- **Tier:** 4
- **Reversal-Cost:** {hand_wave} — reversing this would touch a lot.

## Context
"""
    problem = validate_reversal_cost(adr_header(waved))

    assert problem is not None
    assert "no `files=` and `lines=` counts" in problem


def test_an_unmeasured_cost_without_a_reason_is_refused() -> None:
    """UNMEASURED is honest; unexplained is not."""
    bare = """# ADR-9011: Unexplained

- **Status:** Proposed
- **Tier:** 4
- **Reversal-Cost:** files=UNMEASURED, lines=UNMEASURED — n/a

## Context
"""
    problem = validate_reversal_cost(adr_header(bare))

    assert problem is not None
    assert "no substantive reason" in problem


# --- the real register stays clean ------------------------------------------


def test_every_real_adr_declares_exactly_one_tier() -> None:
    """The register itself satisfies the parser, with one recorded exemption."""
    from check_tier_gating import undeclared_tiers

    assert undeclared_tiers() == []


def test_the_previously_invisible_tier_three_records_are_now_checked() -> None:
    """ADR-0013 and ADR-0017 must be inside the reversal-cost set.

    Both declare Tier 3 in the inline form. Before this fix neither appeared, so
    the field they happen to carry was never enforced — if one had been deleted,
    no gate would have noticed.
    """
    from check_tier_gating import tier3_plus_adrs

    names = {path.name for path in tier3_plus_adrs()}

    assert "0013-leakage-guard-placement.md" in names
    assert "0017-postgres-age-pgvector-image.md" in names


# --- what counts as a boundary ----------------------------------------------
#
# boundary_paths() is the function that decides whether the gate engages at all.
# It is pure, so there is no excuse for it being exercised only through a full
# script run — and ADR-0025 asks the Founder to change exactly what it governs,
# which is easier to reason about with its current behaviour pinned.


def test_a_constitution_is_a_boundary_path() -> None:
    """Every file in BOUNDARY_FILES engages the gate."""
    from check_tier_gating import BOUNDARY_FILES, boundary_paths

    for name in sorted(BOUNDARY_FILES):
        assert boundary_paths([name]) == [name]


def test_anything_under_qrp_core_is_a_boundary_path() -> None:
    """The kernel is gated by prefix, not by an enumerated file list."""
    from check_tier_gating import boundary_paths

    assert boundary_paths(["qrp/core/order.py"]) == ["qrp/core/order.py"]
    assert boundary_paths(["qrp/core/ports/research.py"]) == [
        "qrp/core/ports/research.py"
    ]


def test_ordinary_source_is_not_a_boundary_path() -> None:
    """The gate must stay quiet on the changes that make up most milestones."""
    from check_tier_gating import boundary_paths

    assert boundary_paths(["qrp/portfolio/hrp.py", "tests/portfolio/test_hrp.py"]) == []


def test_this_script_is_not_itself_a_boundary_path() -> None:
    """The bootstrap check, pinned.

    If `scripts/check_tier_gating.py` were ever added to BOUNDARY_FILES, fixing
    the gate would require a ratified ADR that the broken gate must approve.
    That is a bootstrap trap, and it should fail here rather than be discovered
    by someone trying to repair a gate that will not let them.
    """
    from check_tier_gating import boundary_paths

    assert boundary_paths(["scripts/check_tier_gating.py"]) == []


def test_boundary_files_membership_is_unchanged() -> None:
    """ADR-0025 asks the Founder to decide this list's scope; until then it is fixed.

    Pinned so that narrowing it — which would be a loosening, and Tier 4 under
    GOVERNANCE.md 8.10 — cannot happen quietly as a side effect of another change.
    """
    from check_tier_gating import BOUNDARY_FILES, BOUNDARY_PREFIXES

    assert BOUNDARY_PREFIXES == ("qrp/core/",)
    assert (
        frozenset(
            {
                ".importlinter",
                "architecture.md",
                "architecture_extension.md",
                "governance.md",
                "skill.md",
                "skill_extension.md",
                "tech_stack.md",
            }
        )
        == BOUNDARY_FILES
    )


def test_an_adr_without_sections_still_yields_a_header() -> None:
    """A record with no `##` heading is all header, not no header."""
    from check_tier_gating import adr_header

    text = "# ADR-9012: Stub\n\n- **Tier:** 2\n"

    assert adr_header(text) == text


def test_adr_files_excludes_documents_that_are_not_adrs() -> None:
    """`0012-DECISION-BRIEF.md` is a brief, not a record, and declares no tier.

    The on-disk scan and the diff-path check used to disagree about this, so one
    scanned it and the other ignored it.
    """
    from check_tier_gating import adr_files

    names = {path.name for path in adr_files()}

    assert "0012-DECISION-BRIEF.md" not in names
    assert "0012-postgres-driver-and-migrations.md" in names


# --- the git plumbing and main(), exercised rather than assumed --------------
#
# M-CI.1 recorded this half of the script as uncovered, on the grounds that it
# runs on every commit and cannot be unit-tested without building throwaway
# repositories. That was half right: the read-only paths -- resolving a base ref,
# listing changed files, and the whole main() flow -- run harmlessly against the
# real repository and were simply never called from a test.
#
# They are called now, because the floor is measured under branch coverage and a
# floor that cannot be met is not a floor.


def test_resolve_base_finds_a_real_ref() -> None:
    """The script refuses to pass when it cannot see a diff; prove it can."""
    from check_tier_gating import resolve_base

    assert resolve_base("HEAD") == "HEAD"


def test_resolve_base_returns_none_for_an_unresolvable_ref() -> None:
    """A missing base is reported, never silently treated as an empty diff."""
    from check_tier_gating import resolve_base

    assert resolve_base("refs/heads/definitely-not-a-branch-9f3a2b") is None


def test_resolve_base_falls_back_through_the_candidates() -> None:
    """With no explicit ref it tries origin/main, then main, then HEAD~1."""
    from check_tier_gating import resolve_base

    assert resolve_base(None) is not None


def test_changed_files_returns_repo_relative_forward_slashed_paths() -> None:
    """Boundary matching is exact-string, so a backslash would silently miss."""
    from check_tier_gating import changed_files

    for path in changed_files("HEAD"):
        assert "\\" not in path, f"{path!r} is not forward-slashed"


def test_changed_files_sees_untracked_files() -> None:
    """The defect this list was extended for.

    `git diff` cannot see an untracked file, and a NEW boundary file -- a fresh
    constitution, a new qrp/core module -- is precisely the case the check must
    not miss. The first local run reported OK while governance.md sat
    uncommitted beside it.
    """
    import subprocess

    from check_tier_gating import REPO_ROOT, changed_files

    probe = REPO_ROOT / "untracked_probe_9f3a2b.tmp"
    probe.write_text("probe\n", encoding="utf-8")
    try:
        # Confirm git really does consider it untracked, so the assertion below
        # is testing the script rather than a stale working tree.
        listed = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        assert probe.name in listed

        assert any(probe.name in path for path in changed_files("HEAD"))
    finally:
        probe.unlink()


def test_main_runs_to_completion_against_the_real_repository() -> None:
    """The whole flow: phase 0 tiers, phase 1 reversal costs, phase 2 boundaries.

    Exercised against the real register, which is the input it will always have.
    """
    import sys

    from check_tier_gating import main

    argv = sys.argv
    sys.argv = ["check_tier_gating.py", "--base", "HEAD"]
    try:
        assert main() == 0
    finally:
        sys.argv = argv


def test_main_refuses_an_unresolvable_base_rather_than_passing() -> None:
    """A check that cannot see the diff proves nothing, so it exits 2.

    GOVERNANCE.md 8.3: report the actual result, never a claim of success.
    """
    import sys

    from check_tier_gating import main

    argv = sys.argv
    sys.argv = ["check_tier_gating.py", "--base", "refs/heads/nope-9f3a2b"]
    try:
        assert main() == 2
    finally:
        sys.argv = argv
