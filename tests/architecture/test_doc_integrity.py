"""Documentation integrity, and proof each audit fires on known-bad input.

Two documentation defects were caught here by hand and none by a gate:
``docs/strategy_framework.md`` shipped orphaned from the mkdocs nav at M5.1, and
a coverage comment claimed four floors were pinned when three were.

`governance.md` §8.1 applies to a documentation audit exactly as it does to an
import contract: an audit that has only ever reported OK has not been shown to
detect anything. Each of the four classes is mutated here and observed failing.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from check_doc_integrity import (
    DECLARED_ABSENT,
    RESERVED_NUMBERS,
    adr_files,
    adr_problems,
    dead_references,
    docs_on_disk,
    nav_entries,
    orphaned_docs,
    referenced_paths,
    status_disagreements,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


# --- the audits pass today --------------------------------------------------


def test_no_documentation_file_is_orphaned_from_the_nav() -> None:
    """The M5.1 defect, now checked rather than noticed.

    `mkdocs --strict` reports an unlisted page at INFO level, which is how the
    original orphan survived a strict build.
    """
    unlisted, _ = orphaned_docs()

    assert unlisted == [], (
        f"these documents exist but are unreachable from the nav: {unlisted}"
    )


def test_no_nav_entry_points_at_a_missing_file() -> None:
    """The other direction. A nav entry with no file is a broken link on the site."""
    _, dangling = orphaned_docs()

    assert dangling == []


def test_every_referenced_path_resolves() -> None:
    """A constitution naming a file that does not exist is an unfollowable rule."""
    assert dead_references() == []


def test_the_adr_register_is_internally_consistent() -> None:
    """Index against disk both ways, reserved numbers, and the next-free claim."""
    assert adr_problems() == []


def test_no_derived_document_disagrees_with_an_adr_header() -> None:
    """`governance.md` §8.7: the record wins, the summary gets corrected."""
    assert status_disagreements() == []


# --- guard the guards -------------------------------------------------------


def test_the_audits_have_something_to_examine() -> None:
    """An audit over an empty set reports a clean sweep of nothing."""
    assert len(docs_on_disk()) > 20
    assert len(nav_entries()) > 20
    assert len(referenced_paths()) > 20
    assert len(adr_files()) > 15


def test_every_declared_absence_carries_a_substantive_reason() -> None:
    """'Not on disk' is not a reason; the declaration must say why."""
    thin = sorted(path for path, why in DECLARED_ABSENT.items() if len(why) < 60)

    assert not thin, f"declared absences with no substantive reason: {thin}"


def test_declared_absences_are_still_absent() -> None:
    """A declaration for a file that now exists is stale permission.

    It would silently excuse the *next* dead reference at the same path.
    """
    now_present = sorted(
        path
        for path in DECLARED_ABSENT
        if (REPO_ROOT / path).exists() and "NNNN" not in path
    )

    assert not now_present, (
        f"these paths are declared absent but now exist: {now_present}. Remove "
        f"the declaration so the audit checks them again."
    )


def test_the_reserved_adr_numbers_are_still_unused() -> None:
    """`governance.md` §7.6 forbids reuse. 0003 is ArcticDB licensing, not layout."""
    on_disk = set(adr_files())

    assert on_disk.isdisjoint(RESERVED_NUMBERS)


# --- each audit observed firing ---------------------------------------------


def test_the_link_audit_fires_on_a_broken_inline_link(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """MUTATION 0: the reach gap M-GATE.4 closed.

    M-AUDIT.1 introduced ``[0021](0021-graph-projection-in-sql.md)`` into the
    shortlist. Every audit in this script reported OK, because
    ``_PATH_IN_CODE_SPAN`` matches only backtick spans and a Markdown link is
    not one. Only ``mkdocs build --strict`` caught it.

    Args:
        monkeypatch: Redirects the scanned source list.
        tmp_path: Scratch tree.
    """
    import check_doc_integrity

    page = tmp_path / "page.md"
    page.write_text(
        "[0021](0021-graph-projection-in-sql.md) and [ok](page.md)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_doc_integrity, "markdown_link_sources", lambda: [page])

    assert check_doc_integrity.dead_markdown_links() == [
        f"{page.name} -> 0021-graph-projection-in-sql.md"
    ]


def test_a_link_inside_a_code_span_is_not_a_link(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The negative control, and it caught a real over-report.

    ``docs/gate_coverage.md`` illustrates the defect by quoting a broken link
    inside backticks. mkdocs does not resolve that, and neither may this — an
    audit that flags its own documentation gets ignored.

    Args:
        monkeypatch: Redirects the scanned source list.
        tmp_path: Scratch tree.
    """
    import check_doc_integrity

    page = tmp_path / "page.md"
    page.write_text(
        "Illustration: `[0021](0021-nowhere.md)` was invisible.\n\n"
        "```\n[fenced](also-nowhere.md)\n```\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_doc_integrity, "markdown_link_sources", lambda: [page])

    assert check_doc_integrity.dead_markdown_links() == []


def test_the_orphan_audit_fires_on_an_unlisted_document(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MUTATION 1: a document exists and is not in the nav.

    Args:
        monkeypatch: Restores the nav reader.
    """
    import check_doc_integrity

    real = nav_entries()
    monkeypatch.setattr(
        check_doc_integrity, "nav_entries", lambda: real - {"performance.md"}
    )

    unlisted, _ = check_doc_integrity.orphaned_docs()

    assert "performance.md" in unlisted


def test_the_orphan_audit_fires_on_a_dangling_nav_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MUTATION 2: the nav points at a file that does not exist.

    Args:
        monkeypatch: Restores the nav reader.
    """
    import check_doc_integrity

    real = nav_entries()
    monkeypatch.setattr(
        check_doc_integrity, "nav_entries", lambda: real | {"never_written.md"}
    )

    _, dangling = check_doc_integrity.orphaned_docs()

    assert "never_written.md" in dangling


def test_the_reference_audit_fires_on_a_dangling_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MUTATION 3: a constitution cites a file that does not exist.

    Args:
        monkeypatch: Restores the reference reader.
    """
    import check_doc_integrity

    real = referenced_paths()
    monkeypatch.setattr(
        check_doc_integrity,
        "referenced_paths",
        lambda: {**real, "qrp/does_not_exist.py": {"skill.md"}},
    )

    dead = check_doc_integrity.dead_references()

    assert any("qrp/does_not_exist.py" in entry for entry in dead)
    assert any("skill.md" in entry for entry in dead)


def test_the_status_audit_fires_on_a_disagreement(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """MUTATION 4: the index says Accepted where the ADR says Proposed.

    ADR-0024 is `Proposed` and blocks the sizing pipeline. An index claiming it
    was accepted is exactly the drifted summary `governance.md` §8.7 warns about
    — and the one most likely to be acted on.

    Args:
        monkeypatch: Restores the index reader.
        tmp_path: pytest temporary directory.
    """
    import check_doc_integrity

    real_index = (REPO_ROOT / "docs" / "adr" / "README.md").read_text(encoding="utf-8")
    # Repointed at ADR-0026 on 2026-08-12. The fixture previously mutated
    # ADR-0024's row, which the M-GOV.1 sitting ratified to **Accepted** -- so
    # the mutation matched nothing and the probe silently stopped probing. The
    # `mutated != real_index` guard below is what caught that, and it is the
    # reason this test is repointed rather than deleted. Any record still
    # `Proposed` in the index works; 0026 is held pending a green CI run.
    mutated = real_index.replace(
        "| [0026](0026-cold-clone-verification-harness.md) | Move §8.0's 8.5 row "
        "from Partial to Enforced | **4** | **Proposed** — held |",
        "| [0026](0026-cold-clone-verification-harness.md) | Move §8.0's 8.5 row "
        "from Partial to Enforced | **4** | **Accepted** |",
    )
    assert mutated != real_index, "the fixture no longer mutates the index row"

    forged = tmp_path / "README.md"
    forged.write_text(mutated, encoding="utf-8")
    monkeypatch.setattr(check_doc_integrity, "ADR_DIR", tmp_path)
    monkeypatch.setattr(
        check_doc_integrity, "adr_files", lambda: {"0026": _held_record()}
    )

    problems = check_doc_integrity.status_disagreements()

    assert any("0026" in entry for entry in problems), problems
    assert any("The ADR wins" in entry for entry in problems)


def _held_record() -> Path:
    """Return the path of a record still open in the index.

    The mutation forges an index that claims this record is Accepted while its
    own header says Proposed, so the audit must side with the header. Any
    still-open record works; ADR-0026 is held pending a green CI run.

    Returns:
        The record the status mutation is asserted against.
    """
    return REPO_ROOT / "docs" / "adr" / "0026-cold-clone-verification-harness.md"
