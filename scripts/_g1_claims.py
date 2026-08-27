"""Ruling G1's claim form: the one way a boundary file changes without an ADR.

``governance.md`` 4.2.1 (ruling G1, ratified 2026-08-12 by the Founder, Tier 4)

clause 3:



    A change that strictly *strengthens* a gate, or corrects a constitution's

    statement of fact to match measured reality, is Tier 2 and self-accepts --

    provided the strengthening is demonstrated. File class does not escalate it.

    ``BOUNDARY_FILES`` remains the mechanism that *detects* a boundary edit; it

    is not the thing that decides its tier.



``scripts/check_tier_gating.py`` had no way to express that. It demanded a

ratified Tier 3+ ADR for EVERY edit to a boundary file, which made the gate

STRICTER THAN THE RATIFIED POLICY -- the deadlock ADR-0025 identified and G1

dissolved. This module is the missing half.



**It is conformance, not a weakening.** The gate is being brought into line with

a Tier 4 ruling that already exists. Nothing here lowers a bar; it makes a bar

the Founder already set reachable by the route the Founder already named.



WHY THIS IS NOT A BYPASS

========================



A claim authorises THE EXACT LINES IT QUOTES and nothing else, and only when

those lines carry the same normative force before and after. Two checks do the

work together, and neither is sufficient alone:



**Diff exactness** (:func:`require_diff_is_declared`). Every removed line in the

boundary file must appear as a declared ``Was:``, every added line as a declared

``Now:``, and every declared pair must be used. A diff touching one undeclared

line is refused. The claim IS the diff, restated where a reader will find it.



**Normative invariance** (:func:`require_normative_invariance`). For each pair,

the multiset of normative tokens must be identical. A rule, a threshold, a tier

or a delegation boundary cannot change without moving one of those tokens, so no

rule change can wear a correction's clothes. Measured against real cases::



    "is Tier 4"           -> "is Tier 2"          {tier 4} vs {tier 2}   REFUSED

    "They MUST stay"      -> "They MAY stay"      {must}   vs {may}      REFUSED

    "never below Tier 3"  -> "below Tier 3"       {never,tier 3} vs {tier 3} REFUSED

    "writes no alias"     -> "may write an alias" {} vs {may}            REFUSED

    "(activates in P12.6)"-> "(activated at M12.A U3)"  {} vs {}         ACCEPTED



**A reversion test is required** and must exist on disk. G1's demonstration

standard is that a change is *"observed to fail on the input it newly catches,

and observed to pass on a negative control"*. For a correction of fact the

analogue is a test that fails when the correction is reverted.



**A measurement is required.** G1: *"A correction of fact is demonstrated by

citing the measurement that makes the old text false -- not by asserting that it

is."*

"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[1]


#: Where claims live. One file per claim, named like an ADR so the two read as

#: the same kind of record.

CLAIMS_DIRECTORY: Final = "docs/g1"


CLAIM_FILENAME: Final = re.compile(r"^docs/g1/\d{4}-[a-z0-9-]+\.md$")


_FILE_FIELD: Final = re.compile(r"\*{0,2}File\*{0,2}\s*:\s*\*{0,2}\s*([^\n*]+)")

_TEST_FIELD: Final = re.compile(
    r"\*{0,2}Reversion-Test\*{0,2}\s*:\s*\*{0,2}\s*([^\n*]+)"
)

_MEASUREMENT_FIELD: Final = re.compile(
    r"\*{0,2}Measurement\*{0,2}\s*:\s*\*{0,2}\s*(.+?)(?=\n\n|\n##)", re.DOTALL
)


#: One correction: the exact line before, and the exact line after. Fenced in

#: backticks so leading and trailing whitespace survives a Markdown renderer.

#:

#: The fence is ONE OR TWO backticks, with a backreference so the closing fence

#: matches the opening one. Two are not a stylistic option: a constitution line

#: quoting a filename contains backticks of its own, and Markdown requires a

#: longer fence around it. A single-backtick-only pattern silently failed to

#: match exactly such a line, and the gate refused the claim as undeclared --

#: correctly, but for a parsing reason rather than a substantive one.

_WAS: Final = re.compile(
    r"^-\s*\*{0,2}Was:?\*{0,2}:?\s*(`{1,2})(.*?)\1\s*$", re.MULTILINE
)

_NOW: Final = re.compile(
    r"^-\s*\*{0,2}Now:?\*{0,2}:?\s*(`{1,2})(.*?)\1\s*$", re.MULTILINE
)


#: The shortest measurement that can carry a citation. Long enough to exclude

#: "measured", "see above" and "it is obvious".

MINIMUM_MEASUREMENT: Final = 80


#: Words and phrases carrying normative force. If the multiset differs between a

#: Was and its Now, the change is not a correction of fact: it alters what is

#: required, permitted or forbidden, which clause 1 governs and clause 3 does not

#: reach.

_NORMATIVE: Final = re.compile(
    r"\b(?:must\s+not|must|shall\s+not|shall|may\s+not|may|cannot|can\s+not|"
    r"never|always|required|forbidden|prohibited|permitted|non-delegable|"
    r"tier\s*[1-4])\b",
    re.IGNORECASE,
)


class ClaimError(RuntimeError):
    """A G1 claim does not meet clause 3's bounds."""


def normative_tokens(text: str) -> list[str]:
    """Return the normative tokens in a line, normalised and sorted.

    Args:
        text: The line.



    Returns:
        Lower-cased tokens with internal whitespace collapsed, sorted so two

        lines are compared as multisets rather than as sequences.

    """
    return sorted(" ".join(match.split()).lower() for match in _NORMATIVE.findall(text))


def _unfence(quoted: str) -> str:
    """Undo Markdown's code-span padding.

    CommonMark: *"if the resulting string both begins and ends with a space
    character, but does not consist entirely of space characters, a single space
    character is removed from the front and back."* That padding is not optional
    for a constitution line which itself STARTS or ENDS with a backtick --
    without it the fence is ambiguous and the renderer swallows the backtick.

    Implemented here because a claim quotes text verbatim and is compared against
    a diff verbatim. M-CI.2 U2 hit it on a governance.md line beginning with a
    backticked filename: the claim was correct, the parser was returning the
    padding along with it, and the gate reported a declared line as undeclared.

    Args:
        quoted: The text captured between the fences.

    Returns:
        The line as it appears in the file.
    """
    if (
        len(quoted) >= 2
        and quoted.startswith(" ")
        and quoted.endswith(" ")
        and quoted.strip()
    ):
        return quoted[1:-1]
    return quoted


@dataclass(frozen=True, slots=True)
class Correction:
    """One exact line replacement.

    Attributes:
        was: The line as it stood.

        now: The line as it stands.

    """

    was: str

    now: str


@dataclass(frozen=True, slots=True)
class Claim:
    """A parsed G1 claim.

    Attributes:
        path: The claim file, repository-relative.

        target: The boundary file it authorises an edit to.

        reversion_test: The test that must fail if the correction is reverted.

        measurement: The citation that makes the old text false.

        corrections: Every declared line replacement.

    """

    path: str

    target: str

    reversion_test: str

    measurement: str

    corrections: tuple[Correction, ...]


def parse(path: str, text: str) -> Claim:
    """Read a claim, refusing one that omits any required field.

    Args:
        path: The claim file, repository-relative.

        text: Its contents.



    Returns:
        The parsed claim.



    Raises:
        ClaimError: If a field is missing, the measurement is too short to be a

            citation, or no correction is declared.

    """
    fields: dict[str, str] = {}

    for name, pattern in (
        ("File", _FILE_FIELD),
        ("Reversion-Test", _TEST_FIELD),
        ("Measurement", _MEASUREMENT_FIELD),
    ):
        match = pattern.search(text)

        if match is None:
            raise ClaimError(
                f"{path} declares no `{name}:` field. Every G1 claim names the "
                f"boundary file it authorises, the test that fails if the "
                f"correction is reverted, and the measurement that makes the old "
                f"text false (governance.md 4.2.1)."
            )

        fields[name] = " ".join(match.group(1).split())

    if len(fields["Measurement"]) < MINIMUM_MEASUREMENT:
        raise ClaimError(
            f"{path}'s `Measurement:` field is {len(fields['Measurement'])} "
            f"characters, below {MINIMUM_MEASUREMENT}. G1: a correction of fact "
            f"is demonstrated by CITING the measurement that makes the old text "
            f"false, not by asserting that it is."
        )

    was = [_unfence(match.group(2)) for match in _WAS.finditer(text)]

    now = [_unfence(match.group(2)) for match in _NOW.finditer(text)]

    if not was:
        raise ClaimError(
            f"{path} declares no corrections. A claim that authorises an edit "
            f"without saying which lines it changes authorises the whole file, "
            f"which is the bypass this form exists to prevent."
        )

    if len(was) != len(now):
        raise ClaimError(
            f"{path} declares {len(was)} `Was:` line(s) and {len(now)} `Now:` "
            f"line(s). Each correction is a pair; an unmatched half cannot be "
            f"checked against the diff."
        )

    return Claim(
        path=path,
        target=fields["File"],
        reversion_test=fields["Reversion-Test"],
        measurement=fields["Measurement"],
        corrections=tuple(
            Correction(was=old, now=new) for old, new in zip(was, now, strict=True)
        ),
    )


def require_reversion_test(claim: Claim, root: Path = REPO_ROOT) -> None:
    """Refuse a claim whose reversion test does not exist.

    G1's demonstration standard, made machine-checkable. A claim naming a test

    nobody wrote demonstrates nothing, and the gap is invisible because the claim

    reads exactly like one that named a real test.



    Args:
        claim: The claim.

        root: Repository root.



    Raises:
        ClaimError: If the named test is absent.

    """
    if not (root / claim.reversion_test).exists():
        raise ClaimError(
            f"{claim.path} names a reversion test that does not exist: "
            f"{claim.reversion_test}. G1 requires the change to be DEMONSTRATED; "
            f"a claim citing a test nobody wrote demonstrates nothing and reads "
            f"exactly like one that did."
        )


def require_normative_invariance(claim: Claim) -> None:
    """Refuse a correction that changes what is required, permitted or forbidden.

    This is the check that stops a rule change wearing a correction's clothes. A

    tier, a threshold, a modal verb or a delegation boundary cannot move without

    moving a normative token.



    Args:
        claim: The claim.



    Raises:
        ClaimError: If any pair's normative tokens differ.

    """
    for index, correction in enumerate(claim.corrections, start=1):
        before = normative_tokens(correction.was)

        after = normative_tokens(correction.now)

        if before != after:
            raise ClaimError(
                f"{claim.path} correction {index} changes normative force, so it "
                f"is not a correction of fact:\n"
                f"    was: {correction.was!r}  -> {before}\n"
                f"    now: {correction.now!r}  -> {after}\n\n"
                f"governance.md 4.2.1 clause 3 reaches a constitution's statement "
                f"of FACT. A change that adds, removes or alters a rule, a "
                f"threshold, a tier or a delegation boundary is clause 1's, and "
                f"clause 1 keeps it at Tier 3 or above."
            )


def require_diff_is_declared(
    claim: Claim, removed: list[str], added: list[str]
) -> None:
    """Refuse a diff that touches a line the claim did not quote.

    The claim IS the diff. Anything else authorises the whole file on the

    strength of one quoted correction, which is the bypass this form exists to

    prevent.



    Args:
        claim: The claim.

        removed: Lines removed from the boundary file, without the ``-`` marker.

        added: Lines added, without the ``+`` marker.



    Raises:
        ClaimError: If a changed line is undeclared, or a declared pair is unused.

    """
    declared_was = [correction.was for correction in claim.corrections]

    declared_now = [correction.now for correction in claim.corrections]

    for label, actual, declared in (
        ("removed", removed, declared_was),
        ("added", added, declared_now),
    ):
        undeclared = sorted(set(actual) - set(declared))

        if undeclared:
            raise ClaimError(
                f"{claim.path} does not declare {len(undeclared)} {label} "
                f"line(s):\n"
                + "\n".join(f"    {line!r}" for line in undeclared)
                + "\n\nA G1 claim authorises the exact lines it quotes and "
                "nothing else. Quote every changed line, or land the rest "
                "under a ratified Tier 3+ ADR."
            )

    unused = sorted(set(declared_was) - set(removed))

    if unused:
        raise ClaimError(
            f"{claim.path} declares {len(unused)} correction(s) the diff does not "
            f"make:\n" + "\n".join(f"    {line!r}" for line in unused) + "\n\n"
            "A claim that quotes lines it did not change is not a record of what "
            "happened, and the next reader cannot tell which half is true."
        )
