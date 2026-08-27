"""Standing gate: every citation of a constitution resolves on a case-sensitive disk.

The defect this exists to make unrepeatable
-------------------------------------------

The first CI run this repository ever executed (M-CI.1, run 33057577883) failed
four jobs, and the largest cause was one that **could not fail on the machine it
was written on**. Every constitution is lower-case on disk; roughly 1,650
citations across 317 tracked files spelled them upper-case. NTFS resolves both.
ext4 resolves neither, so `check_doc_integrity` reported five constitutions as
*"referenced paths that do not exist"* and twelve tests died on
``FileNotFoundError``.

A developer on Windows could not have found this by running the suite. That is
the defining property of the class, and it is why this is a gate rather than a
one-time cleanup: the next citation typed in the wrong case must fail on the
machine that types it.

How the check works, and why not ``Path.exists``
------------------------------------------------

``Path.exists()`` on an upper-cased constitution name returns **True** on
Windows. Asking the filesystem is therefore useless here — it is the very thing
that hid the defect. (The upper-case spelling is not written out anywhere in this
module, including in prose: this gate scans tracked files, and it would otherwise
become the first thing its own scan flags.)
:func:`resolves_case_sensitively` instead walks each path component and asks
whether the name appears **exactly** in its parent's directory listing, which is
the same answer ext4 would give.

The upper-case forms are derived with ``.upper()`` rather than written out.
``CLAUDE.md``'s gotchas record that a test whose assertion string contains the
token it asserts absent cannot pass; spelling them literally would make this
module its own first offender.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: The documents whose citations this gate polices, spelled as they are on disk.
#: These names ARE the canonical case — determined by the filesystem, not by
#: preference, and asserted against it below.
CONSTITUTIONS: Final = (
    "architecture.md",
    "architecture_extension.md",
    "contributing.md",
    "governance.md",
    "roadmap.md",
    "skill.md",
    "skill_extension.md",
    "tech_stack.md",
)

#: File types whose contents are scanned. Markdown carries prose citations that
#: ``check_doc_integrity`` resolves; Python carries both prose citations and real
#: path constructions, and it was the latter that raised ``FileNotFoundError``.
SCANNED_SUFFIXES: Final = frozenset({".md", ".py", ".yml", ".yaml", ".toml", ".ini"})

#: The one exempt directory, and the reason is structural rather than convenient.
#:
#: A G1 claim under ``governance.md`` §4.2.1 quotes **the exact line it corrects**,
#: before and after. For the citation-case claims that means every ``Was:`` field
#: holds a miscased spelling on purpose — it is the evidence that the correction
#: happened, and `scripts/_g1_claims.py` compares it against the diff character
#: for character. Rewriting it would destroy the record and break the check that
#: authorises the correction.
#:
#: So a claim is not a citation. It is a **quotation of one**, and the two are
#: opposites: the quotation exists so the citation does not.
#:
#: Scoped to this directory and no other. ``test_the_exemption_does_not_extend
#: _beyond_claims`` asserts a miscitation one directory away still fires.
EXEMPT_DIRECTORIES: Final = ("docs/g1/",)

#: Any spelling of a constitution's name, in any case.
#:
#: The dot may be **regex-escaped**. A citation inside a ``pytest.raises(match=)``
#: pattern is written with a backslash before the dot, and M-CI.2's first sweep --
#: which replaced the literal spelling -- walked straight past one, leaving a test
#: matching a message the source no longer emits. A citation is a citation whether
#: or not the author escaped it for a regex.
_CITATION: Final = re.compile(
    r"\b(" + "|".join(name[:-3] for name in CONSTITUTIONS) + r")\\?\.md\b",
    re.IGNORECASE,
)


def tracked_files(root: Path = REPO_ROOT) -> list[Path]:
    """Return the tracked files this gate scans.

    Tracked only: an untracked scratch file is not part of the repository and a
    gate that failed on one would be failing on something CI never sees.

    Args:
        root: Repository root.

    Returns:
        Absolute paths, sorted.
    """
    listed = subprocess.run(
        ["git", "ls-files"],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    ).stdout.split()
    return sorted(
        path
        for name in listed
        if (path := root / name).suffix in SCANNED_SUFFIXES
        and path.exists()
        and not name.startswith(EXEMPT_DIRECTORIES)
    )


def resolves_case_sensitively(name: str, root: Path = REPO_ROOT) -> bool:
    """Return whether a name exists with exactly this spelling.

    **Not ``Path.exists``.** On a case-insensitive filesystem that returns
    ``True`` for a name the repository does not contain, which is precisely how
    1,650 wrong citations survived to the first CI run.

    Args:
        name: The bare filename.
        root: Directory to look in.

    Returns:
        ``True`` if a directory entry matches character for character.
    """
    return name in {entry.name for entry in root.iterdir()}


def _named(path: Path, root: Path) -> str:
    """Render a path for a report, tolerating one outside the base.

    ``relative_to`` RAISES for a path outside its base rather than falling back,
    and a gate that crashes while REPORTING a finding replaces the finding with a
    traceback. Same idiom as ``check_doc_integrity._named``; M-GATE.6 mechanised
    the class after its fourth occurrence, and this module was the fifth until
    ``tests/architecture/test_relative_path_fallbacks.py`` caught it — on the
    same run that caught three other defects in this milestone's own work.

    Args:
        path: The file.
        root: The tree being scanned.

    Returns:
        A relative path where possible, else the bare name.
    """
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def scan(root: Path = REPO_ROOT) -> dict[str, list[str]]:
    """Find every citation whose case does not match the file on disk.

    Args:
        root: Tree to scan. Parameterised so a planted fixture is scanned by the
            SAME code path the real tree is.

    Returns:
        A mapping of repository-relative path to the miscased spellings found.
    """
    # Compared on the NAME STEM rather than the whole match, because the match may
    # carry a regex-escaping backslash before the dot. Keying a lookup on the raw
    # match raised KeyError on the first escaped citation this gate met — a gate
    # that crashes while reporting is the failure-path class all over again.
    canonical = {name[:-3].lower(): name[:-3] for name in CONSTITUTIONS}
    offenders: dict[str, list[str]] = {}
    for path in tracked_files(root):
        found = sorted(
            {
                match.group(0)
                for match in _CITATION.finditer(path.read_text(encoding="utf-8"))
                if match.group(1) != canonical[match.group(1).lower()]
            }
        )
        if found:
            offenders[_named(path, root)] = found
    return offenders


def candidate_count(root: Path = REPO_ROOT) -> int:
    """Return how many citations this gate actually inspects.

    A gate over an empty scope passes VACUOUSLY — green having checked nothing
    (`governance.md` §8.1).

    Args:
        root: Tree to scan.

    Returns:
        The number of citations in scope.
    """
    return sum(
        len(_CITATION.findall(path.read_text(encoding="utf-8")))
        for path in tracked_files(root)
    )


def test_the_canonical_case_is_the_one_on_disk() -> None:
    """The names above are asserted against the filesystem, not chosen.

    If a constitution is ever renamed, this fails before the citation scan does
    — which is the right order, because the scan's whole premise is that these
    eight names are what the filesystem holds.
    """
    missing = [name for name in CONSTITUTIONS if not resolves_case_sensitively(name)]

    assert missing == [], (
        f"these are cited as canonical but do not exist with that exact "
        f"spelling: {missing}. The canonical case is whatever the filesystem "
        f"holds; update this tuple from `ls`, not from preference."
    )


def test_every_citation_matches_the_file_on_disk() -> None:
    """The gate proper."""
    count = candidate_count()
    assert count > 100, (
        f"this gate inspected {count} citations. The repository cites its "
        f"constitutions thousands of times, so a count this low means the scan "
        f"is looking in the wrong place rather than that the tree is clean."
    )

    offenders = scan()

    assert not offenders, (
        f"{sum(len(v) for v in offenders.values())} miscased citation(s) across "
        f"{len(offenders)} file(s): {dict(list(offenders.items())[:5])}. These "
        f"resolve on a case-insensitive filesystem and on no other. The first CI "
        f"run failed four jobs on exactly this, and no local run on Windows can "
        f"reproduce it — which is why the check lives here."
    )


def test_the_gate_fires_on_a_planted_miscitation(tmp_path: Path) -> None:
    """Observed refusing, on a fixture built with the wrong case.

    The wrong spelling is derived with ``.upper()`` rather than written out, so
    this module does not become the first thing its own scan flags.
    """
    (tmp_path / "governance.md").write_text("real", encoding="utf-8")
    miscased = "governance.md".upper()
    planted = tmp_path / "cites.md"
    planted.write_text(
        f"See {miscased} section 9 for the red lines.\n", encoding="utf-8"
    )
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)

    assert scan(tmp_path) == {"cites.md": [miscased]}


def test_the_gate_passes_on_a_correctly_cased_citation(tmp_path: Path) -> None:
    """The negative control, without which every citation would be an offence."""
    (tmp_path / "governance.md").write_text("real", encoding="utf-8")
    planted = tmp_path / "cites.md"
    planted.write_text("See governance.md section 9.\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)

    assert scan(tmp_path) == {}


def test_path_exists_is_not_what_this_gate_asks(tmp_path: Path) -> None:
    """The reason the check walks directory entries instead.

    On Windows ``Path.exists()`` answers ``True`` for a name the directory does
    not contain. Asserted here so the next author can see why the obvious
    implementation was rejected — and on Linux this simply confirms the two
    agree.
    """
    (tmp_path / "governance.md").write_text("real", encoding="utf-8")
    miscased = "governance.md".upper()

    assert resolves_case_sensitively("governance.md", tmp_path) is True
    assert resolves_case_sensitively(miscased, tmp_path) is False


def test_the_exemption_does_not_extend_beyond_claims(tmp_path: Path) -> None:
    """``docs/g1/`` is exempt; one directory away is not.

    An exemption nobody bounds becomes the hole the gate was built to close. The
    fixture below places the same miscitation in both places and asserts exactly
    one of them is reported.
    """
    (tmp_path / "governance.md").write_text("real", encoding="utf-8")
    miscased = "governance.md".upper()
    for directory in ("docs/g1", "docs/adr"):
        target = tmp_path / directory
        target.mkdir(parents=True)
        (target / "record.md").write_text(
            f"- **Was:** `{miscased}`\n", encoding="utf-8"
        )
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)

    assert scan(tmp_path) == {"docs/adr/record.md": [miscased]}


def test_a_claim_may_quote_the_spelling_it_corrects(tmp_path: Path) -> None:
    """The reason the exemption exists, asserted rather than asserted-about.

    A claim's ``Was:`` field holds the miscased line **on purpose**, and
    ``scripts/_g1_claims.py`` compares it against the diff character for
    character. If this gate rewrote it, the claim would stop authorising the
    correction it exists to authorise.
    """
    (tmp_path / "governance.md").write_text("real", encoding="utf-8")
    claims = tmp_path / "docs" / "g1"
    claims.mkdir(parents=True)
    (claims / "0001-x.md").write_text(
        f"- **Was:** `see {'governance.md'.upper()} 9`\n"
        "- **Now:** `see governance.md 9`\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)

    assert scan(tmp_path) == {}
