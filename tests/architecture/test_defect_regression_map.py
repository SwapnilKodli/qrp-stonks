"""The defect map, kept honest.

`contributing.md` §17 requires a regression test with every fix. The map in
:mod:`tests.architecture.defect_map` records whether that held for every defect
in the project's record — and a map is only worth committing if something stops
it drifting.

**A stale mapping is a summary that lies**, and §8.7's lesson is that trusting a
summary instead of the source is how the truth gets missed. The shortlist wrongly
calling ADR-0017 unmeasured was exactly that, and it is defect 23 in the very map
this module guards.

So: every defect has a row, every row has a bucket, every ``COVERED`` row names a
test that **exists and is collected**, and no field is blank.
"""

from __future__ import annotations

import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Final

import pytest

from .defect_map import DEFECTS, Bucket, Defect, Source

REPO_ROOT: Final = Path(__file__).resolve().parents[2]


def _collected_node_ids() -> set[str]:
    """Return every test node id pytest currently collects.

    Collected in a subprocess: importing the whole suite in-process would need
    every conftest to be re-entrant, and a partial collection would silently
    shrink the set a ``COVERED`` claim is checked against.

    Returns:
        Node ids, forward-slashed.
    """
    finished = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "--no-header"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    return {
        line.strip().replace("\\", "/").split("[")[0]
        for line in finished.stdout.splitlines()
        if "::" in line
    }


@pytest.fixture(scope="module")
def collected() -> set[str]:
    """Collect the suite once for the whole module.

    Returns:
        Every collected node id.
    """
    return _collected_node_ids()


# --- the map is complete and well formed ------------------------------------


def test_the_map_is_not_empty() -> None:
    """Class B applied to this module: a map over nothing proves nothing."""
    assert len(DEFECTS) >= 40, (
        f"the defect map holds {len(DEFECTS)} rows. The written record alone "
        f"carries 30, and six sessions added more."
    )


def test_defect_numbers_are_unique_and_contiguous() -> None:
    """A gap means a defect was dropped; a duplicate means one was overwritten."""
    numbers = [defect.number for defect in DEFECTS]

    assert numbers == sorted(numbers)
    assert len(numbers) == len(set(numbers))
    assert numbers == list(range(1, len(numbers) + 1))


def test_every_row_has_a_bucket_and_evidence() -> None:
    """A row asserting coverage without naming a test is not a finding."""
    for defect in DEFECTS:
        assert isinstance(defect.bucket, Bucket), defect.number
        assert defect.evidence.strip(), defect.number
        assert defect.summary.strip(), defect.number


def test_a_row_with_blank_evidence_is_unconstructible() -> None:
    """Not a convention — the type refuses it."""
    with pytest.raises(ValueError, match="evidence is blank"):
        Defect(
            999,
            "a defect",
            "a mechanism",
            Bucket.COVERED,
            "   ",
            Source.RECORD,
        )


def test_the_written_record_contributed_thirty_rows() -> None:
    """`STONKS.md` §7 was READ, not reconstructed, and its count is pinned.

    If the written record grows, this fails and the map must be re-read rather
    than assumed current — §8.7.
    """
    from_record = [d for d in DEFECTS if d.source is Source.RECORD]

    assert len(from_record) == 30
    assert [d.number for d in from_record] == list(range(1, 31))


# --- COVERED rows name tests that exist -------------------------------------


def test_every_covered_row_names_a_collected_test(collected: set[str]) -> None:
    """The meta-test's whole point.

    A ``COVERED`` claim citing a test that does not exist, or exists and is not
    collected, is worse than an admitted gap: it reads as protection.

    Args:
        collected: Every collected node id.
    """
    missing: list[str] = []
    for defect in DEFECTS:
        if defect.bucket is not Bucket.COVERED:
            continue
        for candidate in _cited_node_ids(defect.evidence):
            if candidate not in collected:
                missing.append(f"defect {defect.number} cites {candidate}")

    assert not missing, (
        "these COVERED rows cite tests that are not collected:\n  "
        + "\n  ".join(missing)
    )


def _cited_node_ids(evidence: str) -> list[str]:
    """Extract ``path::name`` citations from an evidence string.

    Evidence is prose that may wrap across lines, so the citation is rebuilt by
    stripping whitespace rather than matched with a line-anchored pattern.

    Args:
        evidence: The row's evidence.

    Returns:
        Every node id cited, without parametrisation.
    """
    joined = " ".join(evidence.split())
    found: list[str] = []
    for chunk in joined.replace(",", " ").split():
        cleaned = chunk.strip("().,;")
        if "::" in cleaned and cleaned.endswith(tuple("abcdefghijklmnopqrstuvwxyz]")):
            found.append(cleaned.split("[")[0])
    return found


def test_every_citation_is_fully_qualified() -> None:
    """An abbreviated citation cannot be resolved, so it cannot be checked.

    The first run of this module caught one: defect 33's second citation was
    written as a bare ``::test_name`` continuation of the path above it. It read
    fine and resolved to nothing.
    """
    unqualified = [
        f"defect {defect.number} cites {node}"
        for defect in DEFECTS
        for node in _cited_node_ids(defect.evidence)
        if not node.split("::")[0].endswith(".py")
    ]

    assert not unqualified, (
        "these citations name no file, so nothing verifies them:\n  "
        + "\n  ".join(unqualified)
    )


def test_at_least_one_covered_row_is_actually_checked(collected: set[str]) -> None:
    """Guard the guard against an empty citation set.

    If the parser extracted nothing, the check above would pass over an empty
    set — the vacuous pass, one layer up.

    Args:
        collected: Every collected node id.
    """
    cited = [
        node
        for defect in DEFECTS
        if defect.bucket is Bucket.COVERED
        for node in _cited_node_ids(defect.evidence)
    ]

    assert len(cited) >= 20, (
        f"the citation parser extracted {len(cited)} node ids from "
        f"{sum(1 for d in DEFECTS if d.bucket is Bucket.COVERED)} COVERED rows. "
        f"A parser that finds nothing makes the coverage check vacuous."
    )
    assert set(cited) <= collected


# --- the buckets say something ----------------------------------------------


def test_the_published_document_matches_the_map() -> None:
    """`docs/defect_regression_map.md` is generated, so it must not drift.

    Enforced here rather than as a `--check` stage in CI: the renderer is not a
    gate over the codebase, and adding a CI job would also require a matching
    cold-clone stage and `CLAUDE.md` entry to satisfy gate parity. A test under
    the existing pytest gate holds the same property with none of that.
    """
    from render_defect_map import DOCUMENT, render

    assert DOCUMENT.read_text(encoding="utf-8") == render(), (
        "docs/defect_regression_map.md no longer matches "
        "tests/architecture/defect_map.py. A published summary that has stopped "
        "matching its source is defect 23 in that very map. Regenerate:\n\n"
        "    uv run python scripts/render_defect_map.py"
    )


def test_the_renderer_reports_a_stale_document(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``--check`` must fail on drift rather than quietly rewriting it.

    Args:
        tmp_path: Scratch tree.
        monkeypatch: Redirects the output path away from the real document.
    """
    import render_defect_map

    stale = tmp_path / "defect_regression_map.md"
    stale.write_text("# something else\n", encoding="utf-8")
    monkeypatch.setattr(render_defect_map, "DOCUMENT", stale)
    monkeypatch.setattr(sys, "argv", ["render_defect_map.py", "--check"])

    assert render_defect_map.main() == 1


def test_the_renderer_accepts_a_document_it_just_wrote(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Write then check must agree, or ``--check`` can never pass in CI.

    Args:
        tmp_path: Scratch tree.
        monkeypatch: Redirects the output path away from the real document.
    """
    import render_defect_map

    target = tmp_path / "defect_regression_map.md"
    monkeypatch.setattr(render_defect_map, "DOCUMENT", target)

    monkeypatch.setattr(sys, "argv", ["render_defect_map.py"])
    assert render_defect_map.main() == 0

    monkeypatch.setattr(sys, "argv", ["render_defect_map.py", "--check"])
    assert render_defect_map.main() == 0


def test_a_missing_document_is_stale_not_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A document that does not exist must not read as up to date.

    Args:
        tmp_path: Scratch tree.
        monkeypatch: Redirects the output path away from the real document.
    """
    import render_defect_map

    monkeypatch.setattr(render_defect_map, "DOCUMENT", tmp_path / "nowhere.md")
    monkeypatch.setattr(sys, "argv", ["render_defect_map.py", "--check"])

    assert render_defect_map.main() == 1


def test_a_pipe_in_evidence_cannot_break_the_table() -> None:
    """Defect 1's evidence names ``strategies|portfolio|risk``, pipes and all.

    An unescaped pipe splits a Markdown row into extra columns, so the table
    renders wrong for every row below it.
    """
    from render_defect_map import _escape, render

    assert _escape("a | b") == r"a \| b"

    piped = [d for d in DEFECTS if "|" in d.evidence or "|" in d.summary]
    assert piped, "no row carries a pipe, so this check proves nothing"

    # Only the defect table: the summary table above it has three columns, and a
    # first cell that is a defect number is what distinguishes them.
    defect_rows = [
        row
        for row in render().splitlines()
        if row.startswith("| ") and row.split("|")[1].strip().isdigit()
    ]

    assert len(defect_rows) == len(DEFECTS)
    for row in defect_rows:
        unescaped = row.count("|") - row.count(r"\|")
        assert unescaped == 6, f"row has {unescaped} columns: {row[:90]}"


def test_bucket_counts_are_reported() -> None:
    """Every bucket is used, or the classification collapsed to one answer."""
    counts = Counter(defect.bucket for defect in DEFECTS)

    assert counts[Bucket.COVERED] > 20
    assert counts[Bucket.NOT_MECHANISABLE] > 0, (
        "no defect is classified unmechanisable, which would mean every "
        "specification and estimate defect had a test. governance.md 8.0 records "
        "four of nine disciplines as unmechanisable in principle."
    )


def test_the_red_line_guard_defect_names_how_it_was_closed() -> None:
    """Defect 38 was the map's one expensive gap. It is now closed.

    This test used to assert the opposite — that 38 stayed ``GAP_EXPENSIVE`` and
    must not be *quietly* bucketed as covered. That was right while nothing had
    been done: changing what a red-line guard asserts was above Tier 2 until
    ruling G1 made a demonstrated strengthening delegable.

    The concern the old assertion protected is unchanged, so it is kept in the
    only form that still means anything: a COVERED row here must **name the
    record and the demonstration**, not merely claim the bucket. A row that said
    "covered" and cited nothing would be exactly the quiet re-bucketing the
    original test existed to prevent.
    """
    substring = next(d for d in DEFECTS if d.number == 38)

    assert substring.bucket is Bucket.COVERED
    assert "ADR-0028" in substring.evidence
    assert "test_structural_port_discovery" in substring.evidence
    assert "require_non_vacuous still refuses" in substring.evidence


def test_gaps_state_why_they_are_gaps() -> None:
    """An unexplained gap is indistinguishable from an oversight."""
    for defect in DEFECTS:
        if defect.bucket in (Bucket.GAP_CHEAP, Bucket.GAP_EXPENSIVE):
            assert len(defect.evidence) > 40, defect.number
