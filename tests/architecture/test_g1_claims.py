"""Standing gate: ruling G1's claim route is bounded to corrections of fact.

`governance.md` §4.2.1 clause 3 makes a correction of a constitution's statement
of fact Tier 2 and self-accepting, and says file class does not escalate it.
`scripts/check_tier_gating.py` had no way to express that, which left it stricter
than the ratified policy — the deadlock ADR-0025 identified and G1 dissolved.

**This module is the reason that route is safe to have.** Adding a way for a
boundary file to change without an ADR is only defensible if the way is narrow,
so every bound is exercised here in both directions: observed refusing what it
must refuse, and observed accepting what it must not block.

The bound that does the real work is :func:`require_normative_invariance`. Diff
exactness alone is not enough — an author who honestly quotes every changed line
can still be changing a rule. Normative invariance is what separates *"this
sentence was factually wrong"* from *"this sentence said something else."*
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Final

import check_tier_gating
import pytest
from _g1_claims import (
    Claim,
    ClaimError,
    Correction,
    normative_tokens,
    parse,
    require_diff_is_declared,
    require_normative_invariance,
    require_reversion_test,
)

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: The claim that corrects governance.md 9.3. Asserted to exist and to pass every
#: bound, so this gate is exercised against a REAL claim rather than only against
#: fixtures written to pass.
REAL_CLAIM: Final = "docs/g1/0001-governance-9-3-activation-points.md"

#: A fragment of the text the correction removed. Used to LOCATE the correcting
#: commit by content rather than by a branch pointer, so these tests keep
#: measuring the same thing as history moves.
FALSE_TEXT: Final = "activates in P12.6"

#: The claim whose addition marks the citation-case correction. Used to find
#: that change by content rather than by a branch pointer.
CITATION_CLAIM: Final = "docs/g1/0004-governance-citation-case.md"

DEFAULT_CORRECTIONS: Final = (
    "- **Was:** `activates in P12.6`\n- **Now:** `activated at M12.A`\n"
)

MEASUREMENT: Final = (
    "The guard's candidate_count() went from 0 to 63 at M12.A U2 and it was then "
    "observed failing on a planted learning-plane alias write and passing on the "
    "real tree, which is the measurement that makes the old text false."
)


def claim_text(
    *,
    target: str = "governance.md",
    test: str = "tests/architecture/test_activation_points_are_factual.py",
    measurement: str = MEASUREMENT,
    corrections: str = DEFAULT_CORRECTIONS,
) -> str:
    """Build a claim document with one part replaceable.

    Args:
        target: The boundary file the claim names.
        test: The reversion test it cites.
        measurement: The citation.
        corrections: The corrections block.

    Returns:
        The claim source.
    """
    return (
        "# G1-0001: a title\n\n"
        f"- **Ruling:** governance.md 4.2.1 clause 3\n"
        f"- **File:** {target}\n"
        f"- **Reversion-Test:** {test}\n"
        f"- **Measurement:** {measurement}\n\n"
        "## Corrections\n\n" + corrections
    )


# --- the real claim -----------------------------------------------------------


def test_the_real_claim_parses_and_meets_every_bound() -> None:
    """The control, and the non-vacuity check for this whole module.

    Fixtures written to pass prove that the parser accepts what it was written
    to accept. This asserts the bounds hold for the claim that actually
    authorises a change to a constitution.
    """
    source = REPO_ROOT / REAL_CLAIM
    assert source.exists(), (
        f"{REAL_CLAIM} is gone. Either the G1 route is no longer used -- in which "
        f"case this gate has no real subject and should say so -- or the claim "
        f"was deleted while the correction it authorises still stands."
    )

    claim = parse(REAL_CLAIM, source.read_text(encoding="utf-8"))

    assert claim.target == "governance.md"
    assert claim.corrections
    require_reversion_test(claim)
    require_normative_invariance(claim)


# --- the parser refuses an incomplete claim -----------------------------------


@pytest.mark.parametrize("field", ["File", "Reversion-Test", "Measurement"])
def test_a_missing_field_is_refused(field: str) -> None:
    """Every claim names its file, its reversion test and its measurement."""
    text = claim_text().replace(f"- **{field}:**", "- **Removed:**")

    with pytest.raises(ClaimError, match=f"no `{field}:` field"):
        parse("docs/g1/0001-x.md", text)


def test_a_measurement_too_short_to_be_a_citation_is_refused() -> None:
    """G1: demonstrated by CITING the measurement, not by asserting it."""
    with pytest.raises(ClaimError, match="below"):
        parse("docs/g1/0001-x.md", claim_text(measurement="it was measured"))


def test_a_claim_with_no_corrections_is_refused() -> None:
    """A claim that names no lines authorises the whole file."""
    with pytest.raises(ClaimError, match="declares no corrections"):
        parse("docs/g1/0001-x.md", claim_text(corrections="Nothing here.\n"))


def test_an_unmatched_correction_half_is_refused() -> None:
    """Each correction is a pair; a lone half cannot be checked against a diff."""
    with pytest.raises(ClaimError, match="line"):
        parse(
            "docs/g1/0001-x.md",
            claim_text(corrections="- **Was:** `a`\n- **Was:** `b`\n- **Now:** `c`\n"),
        )


def test_a_double_backtick_fence_is_read() -> None:
    """A quoted constitution line may itself contain backticks.

    Markdown then requires a longer fence. A single-backtick-only pattern failed
    to match exactly such a line when this gate was first run against the real
    claim, and refused it as undeclared -- correctly by its own rule, but for a
    parsing reason rather than a substantive one.
    """
    claim = parse(
        "docs/g1/0001-x.md",
        claim_text(
            corrections=(
                "- **Was:** ``guard these lines and are``\n"
                "- **Now:** ``guard these lines. Both were``\n"
            )
        ),
    )

    assert claim.corrections == (
        Correction(was="guard these lines and are", now="guard these lines. Both were"),
    )


# --- the reversion test must exist --------------------------------------------


def test_a_claim_citing_a_test_that_does_not_exist_is_refused() -> None:
    """A claim citing a test nobody wrote demonstrates nothing."""
    claim = parse("docs/g1/0001-x.md", claim_text(test="tests/nowhere/test_absent.py"))

    with pytest.raises(ClaimError, match="does not exist"):
        require_reversion_test(claim)


# --- normative invariance: the bound that stops a rule change -----------------


def invariant(was: str, now: str) -> Claim:
    """Build a one-correction claim.

    Args:
        was: The line as it stood.
        now: The line as it stands.

    Returns:
        The claim.
    """
    return Claim(
        path="docs/g1/0001-x.md",
        target="governance.md",
        reversion_test="tests/architecture/test_g1_claims.py",
        measurement=MEASUREMENT,
        corrections=(Correction(was=was, now=now),),
    )


@pytest.mark.parametrize(
    ("was", "now"),
    [
        ("(activates in P12.6);", "(**activated at M12.A U3**);"),
        ("Engine (activates in P7.1).", "Engine (**activated at P8.1c**)."),
        ("guard these lines and are", "guard these lines. Both were"),
        ("the code they guard exists:", "their code existed, and both are now live:"),
    ],
    ids=["anti-deployment", "no-order", "tense-1", "tense-2"],
)
def test_a_correction_of_fact_is_accepted(was: str, now: str) -> None:
    """The four real corrections. Without these the gate would block its own use."""
    require_normative_invariance(invariant(was, now))


@pytest.mark.parametrize(
    ("was", "now"),
    [
        ("removing a discipline is Tier 4.", "removing a discipline is Tier 2."),
        ("They must stay collected.", "They may stay collected."),
        ("is never below Tier 3, however", "is below Tier 3, however"),
        ("the learning plane writes no alias.", "the learning plane may write one."),
        ("promotion is non-delegable.", "promotion is delegable."),
    ],
    ids=["tier", "must-to-may", "drop-never", "add-permission", "drop-non-delegable"],
)
def test_a_rule_change_dressed_as_a_correction_is_refused(was: str, now: str) -> None:
    """The bound that matters, in five shapes.

    Each of these is a change to what is required, permitted or forbidden. Each
    would pass diff exactness if honestly declared — which is exactly why diff
    exactness alone is not enough.
    """
    with pytest.raises(ClaimError, match="changes normative force"):
        require_normative_invariance(invariant(was, now))


def test_the_token_set_is_case_insensitive_and_whitespace_normalised() -> None:
    """`MUST NOT` and `must  not` are the same obligation."""
    assert normative_tokens("It MUST  NOT happen") == normative_tokens(
        "it must not happen"
    )


# --- diff exactness -----------------------------------------------------------


def test_an_undeclared_removed_line_is_refused() -> None:
    """The claim IS the diff. A line it did not quote is not authorised."""
    claim = invariant("old text", "new text")

    with pytest.raises(ClaimError, match="does not declare 1 removed"):
        require_diff_is_declared(claim, ["old text", "something else"], ["new text"])


def test_an_undeclared_added_line_is_refused() -> None:
    """The same rule on the other side of the diff."""
    claim = invariant("old text", "new text")

    with pytest.raises(ClaimError, match="does not declare 1 added"):
        require_diff_is_declared(claim, ["old text"], ["new text", "smuggled in"])


def test_a_declared_correction_the_diff_does_not_make_is_refused() -> None:
    """A claim quoting lines it did not change is not a record of what happened."""
    claim = invariant("old text", "new text")

    with pytest.raises(ClaimError, match="the diff does not make"):
        require_diff_is_declared(claim, [], [])


def test_an_exactly_declared_diff_is_accepted() -> None:
    """The negative control, without which the legal route would be blocked.

    A check that refused every diff would satisfy the three tests above while
    making the G1 route unusable for the correction it exists to carry.
    """
    claim = invariant("old text", "new text")

    require_diff_is_declared(claim, ["old text"], ["new text"])


# --- the gate's own phase 3, against the real repository ----------------------


def correction_base() -> str:
    """Return the commit immediately before §9.3 was corrected.

    **Not ``main``.** These tests originally diffed against ``main``, which
    passed only while ``main`` sat behind the branch carrying the correction.
    P12.4 merged, ``main`` caught up, the diff became empty, and the tests began
    failing — measured at P12.C U4.5.

    A test whose meaning changes as a branch pointer moves is not measuring a
    fixed property. So the base is found by CONTENT: the commit that removed the
    false text, then its parent. That is stable under any history which still
    contains the correction, and it fails loudly rather than vacuously if the
    correction is ever dropped.

    Returns:
        A resolvable git ref.
    """
    found = subprocess.run(
        ["git", "log", "--format=%H", "-1", "-S", FALSE_TEXT, "--", "governance.md"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()

    assert found, (
        f"no commit in history introduces or removes {FALSE_TEXT!r} in "
        f"governance.md. The correction G1 claim 0001 rests on cannot be located, "
        f"so this suite cannot show the diff reader reading anything."
    )
    return f"{found}^"


def test_boundary_diff_reads_the_real_correction() -> None:
    """The diff reader, exercised on the change that actually happened.

    ``check_tier_gating`` compares a claim against the diff, so a diff reader
    that returned nothing would make diff exactness vacuous -- every claim would
    pass, having been checked against an empty change.
    """
    removed, added = check_tier_gating.boundary_diff(correction_base(), "governance.md")

    # Asserted as CONTAINMENT, not equality. The diff from the correction's base
    # to the working tree grows every time governance.md is legitimately amended
    # again -- M-CI.2's citation-case fix added seventeen more lines, and an
    # equality assertion turned red on a change that was entirely correct. What
    # this test is for is that the reader reads; pinning a total made it a
    # tripwire for unrelated work.
    vacuous = (
        "the diff reader returned nothing for the commit that corrected 9.3. "
        "Diff exactness would then be vacuous -- every claim would pass, having "
        "been checked against an empty change."
    )
    assert removed, vacuous
    assert added, vacuous
    assert any("activates in P12.6" in line for line in removed)
    assert any("activated at M12.A U3" in line for line in added)


def test_boundary_diff_of_an_untouched_file_is_empty() -> None:
    """The negative control for the diff reader.

    One that reported changes everywhere would make every claim fail rather than
    every claim pass -- the opposite failure, equally invisible.
    """
    # A file nothing has touched since the correction's base. skill.md and the
    # ADR index are both invalid subjects now -- M-CI.2's citation sweep reached
    # them -- which is itself the lesson: a control pinned to a file that later
    # changes for unrelated reasons stops being a control.
    removed, added = check_tier_gating.boundary_diff(
        correction_base(), "docs/cost_model.md"
    )

    assert (removed, added) == ([], [])


def test_the_real_claim_is_discovered_among_changed_paths() -> None:
    """Only files under docs/g1/ matching the filename rule are claims."""
    found = check_tier_gating.g1_claims([REAL_CLAIM, "governance.md", "README.md"])

    assert [claim.path for claim in found] == [REAL_CLAIM]


def test_a_path_that_looks_like_a_claim_but_is_absent_is_skipped() -> None:
    """A deleted claim cannot authorise anything, and must not crash the gate.

    A check that raised while REPORTING would replace the finding with a
    traceback -- the failure-path class ``CLAUDE.md`` records at four
    occurrences.
    """
    assert check_tier_gating.g1_claims(["docs/g1/9999-not-here.md"]) == []


def citation_claim_base() -> str:
    """Return the commit before the citation-case claims were added.

    **Derived by content, and merge-independent.** The obvious version of this
    test diffed the working tree against ``main`` — which works exactly until the
    change is merged, at which point there is no change and the test asserts over
    nothing. M-CI.2's second CI run failed on precisely that: green locally on an
    unmerged branch, red the moment ``main`` contained it.

    That is the same class as diffing against a branch pointer, one step removed.
    So the base is found by asking git which commit ADDED the claim, then taking
    its parent — an answer that does not change when history moves.

    Returns:
        A resolvable git ref.

    Raises:
        AssertionError: If the claim cannot be located in history.
    """
    found = subprocess.run(
        [
            "git",
            "log",
            "--diff-filter=A",
            "--format=%H",
            "--",
            CITATION_CLAIM,
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    ).stdout.split()

    assert found, (
        f"no commit in history adds {CITATION_CLAIM}. The G1 route's end-to-end "
        f"subject cannot be located, so this suite cannot show a claim "
        f"authorising anything."
    )
    return f"{found[0]}^"


def test_the_real_claim_authorises_the_real_boundary_change() -> None:
    """End to end, against the change the citation-case claims were written for.

    Three things this test learned the hard way.

    **The claims are discovered, not named.** A boundary file may be corrected
    more than once — ``governance.md`` carries 0001 for the §9.3 activation
    points and 0004 for the citation case — so naming one asserted that a claim
    already merged authorises a change it says nothing about.

    **The base is derived by content**, per :func:`citation_claim_base`.

    **Scoped to boundary FILES.** ``BOUNDARY_PREFIXES`` also makes every edit
    under ``qrp/core/`` a boundary change, and a claim declares a single
    ``File:``, so the route cannot express one over a directory. That gap is real
    and recorded in ``docs/g1_claims.md``.
    """
    base = citation_claim_base()
    changed = check_tier_gating.changed_files(base)
    claims = [path for path in changed if path.startswith("docs/g1/")]
    assert claims, "no G1 claim in the change; this test has no subject."

    targeted = sorted(
        {
            claim.target
            for claim in check_tier_gating.g1_claims(claims)
            if claim.target in check_tier_gating.BOUNDARY_FILES
        }
    )
    assert "governance.md" in targeted

    authorised = check_tier_gating.claims_authorise(base, targeted, changed)

    assert authorised, "the G1 route refused a change it should carry."
    assert authorised == sorted(authorised)


def test_no_claim_at_all_falls_through_rather_than_authorising() -> None:
    """Absence of a claim is not a refusal here; it is the ADR path's job.

    Returning an empty list lets ``main`` fall through to its existing message,
    which names the ADR requirement. Raising would replace that guidance with a
    G1 message for a change that never mentioned G1.
    """
    assert (
        check_tier_gating.claims_authorise(correction_base(), ["governance.md"], [])
        == []
    )


def test_a_claim_does_not_extend_to_a_second_boundary_file() -> None:
    """One claim, one file.

    Otherwise a correction to one constitution would carry an unrelated edit to
    another, on the strength of a measurement that says nothing about it.
    """
    with pytest.raises(ClaimError, match="carry none"):
        check_tier_gating.claims_authorise(
            correction_base(),
            ["governance.md", "skill.md"],
            [REAL_CLAIM, "governance.md", "skill.md"],
        )
