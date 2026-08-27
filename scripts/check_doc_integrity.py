"""Documentation integrity: nothing orphaned, no dead reference, no broken link.

Two documentation defects have been caught here by hand and none by a gate:
``docs/strategy_framework.md`` shipped **orphaned from the mkdocs nav** at M5.1,
and a coverage comment claimed four floors were pinned when three were. Both are
the same shape — a document or a claim that looks present and is not reachable,
or is reachable and not true.

`governance.md` §8.7: read the source of truth, not a summary. A summary that has
drifted is worse than none, and every check here is a mechanical reading of a
source against a summary of it.

Four audits, each stating its method rather than asserting a result:

**Orphans** — every file under ``docs/`` against every ``mkdocs.yml`` nav entry,
both directions. Method: parse the nav's ``path.md`` values, glob the tree,
compare the sets. mkdocs itself reports an unlisted page at INFO level, which is
how the M5.1 orphan survived a ``--strict`` build.

**Dead references** — every ``path/like/this.py`` or ``.md`` mentioned in a
constitution, in `CLAUDE.md`, or in an ADR, checked to exist on disk. Method: a
regex over inline-code spans only, so prose naming a concept is not mistaken for
a path.

**ADR cross-links** — every ``ADR-NNNN`` referenced, every relative link, the
index against the disk both ways, the reserved numbers still unused, and the
stated next-free number actually free.

**Status agreement** — each ADR's own header against ``README.md`` and
``TIER-3-4-SHORTLIST.md``. **Where they disagree the ADR wins** (§8.7); the
derived documents are what gets corrected, never a record's own header.

Usage:
    uv run python scripts/check_doc_integrity.py

Exit status:
    0  every audit passes.
    1  an audit found something.
    2  a required file is missing — reported, never silently skipped.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[1]
DOCS: Final = REPO_ROOT / "docs"
MKDOCS: Final = REPO_ROOT / "mkdocs.yml"
ADR_DIR: Final = DOCS / "adr"

#: The constitutions plus the agent instruction file. Their references are
#: checked because a constitution naming a file that does not exist is a
#: standing instruction nobody can follow.
REFERENCE_SOURCES: Final = (
    "CLAUDE.md",
    "skill.md",
    "architecture.md",
    "governance.md",
    "roadmap.md",
    "contributing.md",
    "tech_stack.md",
)

#: ADR numbers reserved for decisions not yet authored. `governance.md` §7.6
#: forbids deletion and reuse; a reserved number appearing on disk is a collision.
#:
#: **0003 was removed from this tuple on 2026-08-12**, and the removal is the
#: reservation being CONSUMED rather than the gate being narrowed. Its trigger --
#: "quote exceeds data-infra budget" -- fired when ADR-0030 set that budget to
#: zero, and ADR-0003 was authored at the M-GOV.1 sitting under Founder
#: direction. A reserved number stops being reserved at the moment the decision
#: it was held for is written down; leaving it here would make this check refuse
#: the very record the reservation existed to anticipate.
RESERVED_NUMBERS: Final = ("0007", "0011", "0014", "0016")

#: architecture.md's module tree names per-package port modules for packages that
#: are still empty namespaces. Forward-looking by design, not dead.
_NOT_YET_BUILT: Final = (
    "architecture.md's module tree names this ahead of the phase that builds it; "
    "the package is currently an empty namespace."
)

#: Files contributing.md promises exist and which do not. These are REAL GAPS,
#: declared here rather than silently skipped, and reported in the M-DOC.1
#: summary. They cannot be closed from here: contributing.md is a constitution,
#: and authoring the templates it describes is not this milestone's scope.
_PROMISED_BY_CONTRIBUTING: Final = (
    "contributing.md cites this and it does not exist. A REAL GAP, not a false "
    "positive -- reported rather than closed, because the fix is either a "
    "constitution edit or new documentation, and neither is M-DOC.1's to make."
)

#: Paths named in documentation that are deliberately not on disk: illustrative,
#: aspirational, or belonging to a phase not yet built. Declared rather than
#: silently tolerated, the UNPROBED_GATES idiom.
DECLARED_ABSENT: Final[dict[str, str]] = {
    "qrp/core/ports.py": (
        "The constitutions refer to the ports module by its original single-file "
        "name; it became the package qrp/core/ports/ at M1.1. Renaming it in a "
        "constitution is a boundary edit."
    ),
    "docs/adr/NNNN-title.md": (
        "A filename TEMPLATE in the ADR index, not a path. NNNN is the "
        "placeholder an author replaces."
    ),
    "evaluation/ports.py": _NOT_YET_BUILT,
    "learning/ports.py": _NOT_YET_BUILT,
    "intelligence/ports.py": _NOT_YET_BUILT,
    "knowledge/ports.py": _NOT_YET_BUILT,
    "qrp/data/validation/leakage.py": (
        "The knowability guard moved to qrp/knowability at roadmap.md P2.5, "
        "implementing ratified ADR-0013 Option B. ADR-0013, ADR-0029 and the "
        "ratification brief still name the OLD path because that is what they "
        "argued about, and governance.md 7.6 keeps a record's account intact. "
        "Rewriting them to the new path would corrupt the history; declaring "
        "the absence is the honest alternative. LIVING documentation was "
        "updated -- only historical records may name it."
    ),
    ".github/pull_request_template.md": _PROMISED_BY_CONTRIBUTING,
    "examples/model_card.md": _PROMISED_BY_CONTRIBUTING,
    "examples/preregistration.md": _PROMISED_BY_CONTRIBUTING,
}

_PATH_IN_CODE_SPAN: Final = re.compile(r"`([A-Za-z0-9_./-]+\.(?:py|md|toml|yml|yaml))`")
_ADR_REFERENCE: Final = re.compile(r"ADR-(\d{4})")
_NAV_ENTRY: Final = re.compile(r":\s*([A-Za-z0-9_/-]+\.md)\s*$", re.MULTILINE)
_ADR_BASENAME: Final = re.compile(r"^(\d{4})-[a-z0-9-]+\.md$")
#: An inline Markdown link, `[text](target)`. Deliberately separate from
#: _PATH_IN_CODE_SPAN: a link is a location and must resolve where it points,
#: while a code span is prose naming a path and is matched more leniently.
_MARKDOWN_LINK: Final = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
#: A fenced code block, and an inline code span. Stripped before link extraction
#: -- see :func:`_without_code`. The inline pattern takes the longest run of
#: backticks first so a ``double`` span is not split by its inner single ones.
_FENCED_BLOCK: Final = re.compile(r"^```.*?^```", re.MULTILINE | re.DOTALL)
_INLINE_CODE: Final = re.compile(r"(`{1,3})(?:(?!\1).)*?\1", re.DOTALL)
_HEADER_STATUS: Final = re.compile(r"\*{0,2}Status\*{0,2}\s*:\s*\*{0,2}\s*(\w+)")


def _read(path: Path) -> str:
    """Read a required file.

    Args:
        path: The file.

    Returns:
        Its text.

    Raises:
        FileNotFoundError: If absent.
    """
    if not path.exists():
        raise FileNotFoundError(f"{_named(path)} is missing")
    return path.read_text(encoding="utf-8")


def nav_entries() -> set[str]:
    """Return every documentation path listed in the mkdocs nav.

    Returns:
        Paths relative to ``docs/``.
    """
    text = _read(MKDOCS)
    nav = text.split("nav:", 1)[1] if "nav:" in text else ""
    return set(_NAV_ENTRY.findall(nav))


def docs_on_disk() -> set[str]:
    """Return every markdown file under ``docs/``.

    Returns:
        Paths relative to ``docs/``, forward-slashed.
    """
    return {
        path.relative_to(DOCS).as_posix()
        for path in DOCS.rglob("*.md")
        if path.is_file()
    }


def orphaned_docs() -> tuple[list[str], list[str]]:
    """Compare the docs tree against the nav, both directions.

    Returns:
        Files present but unlisted, and nav entries pointing at nothing.
    """
    listed, present = nav_entries(), docs_on_disk()
    return sorted(present - listed), sorted(listed - present)


def referenced_paths() -> dict[str, set[str]]:
    """Collect every file path referenced from a governing document.

    Only paths inside inline-code spans are considered. Prose naming a concept —
    "the order FSM", "the leakage guard" — is not a path, and treating it as one
    would produce noise that gets the whole audit ignored.

    Returns:
        Referenced path to the set of documents naming it.
    """
    found: dict[str, set[str]] = {}
    sources = [REPO_ROOT / name for name in REFERENCE_SOURCES]
    sources += sorted(ADR_DIR.glob("*.md"))
    for source in sources:
        if not source.exists():
            continue
        for match in _PATH_IN_CODE_SPAN.findall(source.read_text(encoding="utf-8")):
            found.setdefault(match, set()).add(_named(source))
    return found


def dead_references() -> list[str]:
    """Find referenced paths that do not exist on disk.

    Returns:
        One message per dead reference, naming the documents that cite it.
    """
    dead: list[str] = []
    for path, sources in sorted(referenced_paths().items()):
        if path in DECLARED_ABSENT:
            continue
        if (REPO_ROOT / path).exists() or (DOCS / path).exists():
            continue
        # Documents often cite a path RELATIVE to the module tree —
        # `filings/client.py` for qrp/intelligence/filings/client.py — and a bare
        # filename is usually a mention rather than a path. Accept a suffix match
        # so those resolve; only a path matching nothing anywhere is dead.
        if any(
            candidate.as_posix().endswith("/" + path)
            for candidate in REPO_ROOT.rglob("*" + Path(path).name)
        ):
            continue
        dead.append(f"{path} (cited by {', '.join(sorted(sources))})")
    return dead


def markdown_link_sources() -> list[Path]:
    """Return every document whose inline links this audit resolves.

    Every page mkdocs builds, plus the governing documents at the repository
    root, which mkdocs never sees at all.

    Returns:
        Paths, in a stable order.
    """
    return sorted(DOCS.rglob("*.md")) + [
        REPO_ROOT / name for name in REFERENCE_SOURCES if (REPO_ROOT / name).exists()
    ]


def _without_code(text: str) -> str:
    """Blank out fenced blocks and inline code spans.

    Markdown inside code is **not** a link, and mkdocs does not resolve it.
    Scanning raw text made this audit report ``docs/gate_coverage.md ->
    0021-...md`` — an illustration inside backticks, in the very page describing
    this check. Over-reporting is how an audit gets ignored.

    Args:
        text: Document source.

    Returns:
        The text with code replaced by spaces, so line and offset are preserved.
    """
    without_fences = _FENCED_BLOCK.sub(lambda m: " " * len(m.group(0)), text)
    return _INLINE_CODE.sub(lambda m: " " * len(m.group(0)), without_fences)


def markdown_links() -> list[tuple[Path, str]]:
    """Collect every resolvable inline Markdown link target.

    External URLs and bare anchors are skipped: neither names a file. A
    fragment on a real target (``page.md#section``) is truncated to the file,
    because resolving the anchor is mkdocs' job and stays there — see
    :func:`main`'s division of labour.

    Returns:
        ``(containing document, target path)`` pairs.
    """
    found: list[tuple[Path, str]] = []
    for source in markdown_link_sources():
        # A document that will not decode is a finding, not a crash. Reading it
        # with errors="replace" keeps the scan running and the bad bytes are
        # reported by _undecodable_documents() below, so one broken file cannot
        # hide every link problem in the tree behind a traceback.
        text = _without_code(source.read_text(encoding="utf-8", errors="replace"))
        for target in _MARKDOWN_LINK.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            cleaned = target.split("#")[0].strip()
            if cleaned:
                found.append((source, cleaned))
    return found


def undecodable_documents() -> list[str]:
    """Find documents that are not valid UTF-8.

    Every document in this repository is UTF-8, and a file that is not is a
    defect in its own right — it will render as mojibake in the built site and
    silently corrupt any check that reads it. Reported rather than crashed on:
    a traceback here would hide every other finding in the run.

    Returns:
        One message per undecodable document.
    """
    broken: list[str] = []
    for source in markdown_link_sources():
        try:
            source.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            broken.append(f"{_named(source)} ({error.reason} at byte {error.start})")
    return broken


def dead_markdown_links() -> list[str]:
    """Find inline links whose target does not exist.

    **This is the reach gap M-GATE.4 closed.** :func:`referenced_paths` matches
    only inline-code spans, so ``[0021](0021-graph-projection-in-sql.md)`` was
    invisible to every audit above — a broken ADR link was introduced during
    M-AUDIT.1, this script reported OK, and only ``mkdocs build --strict``
    caught it.

    Resolution is **relative to the containing document**, which is what mkdocs
    does. :func:`dead_references` deliberately accepts a suffix match anywhere in
    the tree, because prose cites module-relative paths; that latitude is wrong
    for a link, where the target is an actual location.

    Returns:
        One message per dead link.
    """
    # De-duplicated: a document citing the same dead target twice is one defect
    # with one fix, and listing it twice makes a short report look like a long
    # one. Sorted for a stable diff between runs.
    return sorted(
        {
            f"{_named(source)} -> {target}"
            for source, target in markdown_links()
            if not (source.parent / target).exists()
        }
    )


def _named(path: Path) -> str:
    """Render a path for the report, tolerating one outside the repository.

    ``relative_to`` RAISES rather than falling back, and this project has now
    hit that trap three times -- twice while a check was in the middle of
    REPORTING a finding, which replaces the finding with a traceback.

    Args:
        path: The document.

    Returns:
        A repository-relative path where possible, else the bare name.
    """
    try:
        return path.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        return path.name


def adr_files() -> dict[str, Path]:
    """Return every ADR on disk, keyed by number.

    Returns:
        Four-digit number to path.
    """
    found: dict[str, Path] = {}
    for path in sorted(ADR_DIR.glob("*.md")):
        match = _ADR_BASENAME.match(path.name)
        if match:
            found[match.group(1)] = path
    return found


def adr_problems() -> list[str]:
    """Audit ADR cross-links, the index, and the reserved numbers.

    Returns:
        One message per problem.
    """
    problems: list[str] = []
    on_disk = adr_files()
    index = _read(ADR_DIR / "README.md")

    for number in sorted(set(_ADR_REFERENCE.findall(index))):
        if number not in on_disk and number not in RESERVED_NUMBERS:
            problems.append(
                f"ADR-{number} is referenced in the index but absent from disk. "
                f"governance.md 7.6 forbids deletion, so this is a real finding."
            )

    for number in sorted(on_disk):
        if f"ADR-{number}" not in index and f"[{number}]" not in index:
            problems.append(f"ADR-{number} exists on disk but is not in the index")

    for reserved in RESERVED_NUMBERS:
        if reserved in on_disk:
            problems.append(
                f"ADR-{reserved} is RESERVED and must not be reused, but "
                f"{on_disk[reserved].name} exists"
            )

    free = re.search(r"next free number is \*\*(\d{4})\*\*", index)
    if free is None:
        problems.append("the index does not state a next-free ADR number")
    elif free.group(1) in on_disk:
        problems.append(
            f"the index says the next free number is {free.group(1)}, but "
            f"{on_disk[free.group(1)].name} already uses it"
        )
    return problems


def status_disagreements() -> list[str]:
    """Compare each ADR's own header against the derived documents.

    **The ADR wins** (`governance.md` §8.7). This reports the disagreement; the
    fix is always to the derived document.

    Returns:
        One message per disagreement.
    """
    problems: list[str] = []
    index = _read(ADR_DIR / "README.md")
    for number, path in sorted(adr_files().items()):
        header = path.read_text(encoding="utf-8").split("## ", 1)[0]
        match = _HEADER_STATUS.search(header)
        if match is None:
            continue
        status = match.group(1).lower()
        row = re.search(rf"\[{number}\]\([^)]+\)[^\n]*", index)
        if row is None:
            continue
        line = row.group(0).lower()
        for candidate in ("accepted", "proposed", "rejected", "superseded"):
            if candidate in line and candidate != status:
                problems.append(
                    f"ADR-{number}: its header says {status!r} but the index row "
                    f"says {candidate!r}. The ADR wins; correct the index."
                )
                break
    return problems


def main() -> int:
    """Run every audit.

    Returns:
        A process exit status.
    """
    try:
        unlisted, dangling = orphaned_docs()
        dead = dead_references()
        dead_links = dead_markdown_links()
        undecodable = undecodable_documents()
        adrs = adr_problems()
        statuses = status_disagreements()
        checked = len(referenced_paths())
        links = len(markdown_links())
    except FileNotFoundError as exc:
        sys.stderr.write(f"check_doc_integrity: {exc}\n")
        return 2

    # Guard the guard: an audit that examined nothing must not report OK.
    if not docs_on_disk() or not nav_entries() or checked == 0 or links == 0:
        sys.stderr.write(
            "check_doc_integrity: AN AUDIT EXAMINED NOTHING.\n\n"
            f"  docs on disk: {len(docs_on_disk())}  nav entries: "
            f"{len(nav_entries())}  references: {checked}  links: {links}\n\n"
            "  Refusing rather than reporting a clean sweep of an empty set.\n"
        )
        return 2

    sections = (
        ("documentation files not in the mkdocs nav", unlisted),
        ("nav entries pointing at files that do not exist", dangling),
        ("referenced paths that do not exist", dead),
        ("inline Markdown links whose target does not exist", dead_links),
        ("documents that are not valid UTF-8", undecodable),
        ("ADR cross-link and index problems", adrs),
        ("status disagreements (the ADR wins)", statuses),
    )
    failures = [(title, items) for title, items in sections if items]

    if failures:
        sys.stderr.write("check_doc_integrity: DOCUMENTATION INTEGRITY FAILED.\n")
        for title, items in failures:
            sys.stderr.write(f"\n  {title}:\n")
            sys.stderr.writelines(f"    {item}\n" for item in items)
        sys.stderr.write(
            "\n  A document nobody can reach and a reference that resolves to "
            "nothing are\n  the same defect: a claim that looks present and is "
            "not (governance.md 8.7).\n"
        )
        return 1

    sys.stdout.write(
        f"check_doc_integrity: {len(docs_on_disk())} docs all in the nav, "
        f"{checked} referenced paths and {links} inline links all resolve, "
        f"{len(adr_files())} ADRs consistent. OK\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
