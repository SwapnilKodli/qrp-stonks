"""Tree-wide invariants that held by habit rather than by enforcement.

M-AUDIT.1 mapped every recorded defect to the mechanism that would catch a
recurrence. Two came back *"holds today, but nothing asserts it"* — which is
`governance.md` §8.0's distinction between a mechanical discipline and a merely
conventional one, and §8.1's point that a rule nothing can fail is not enforced.

Both were cheap. Both are closed here.
"""

from __future__ import annotations

import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: An LMDB URI being handed to a store, rather than merely mentioned.
#:
#: Matched per LINE and paired with ``uri=``, not by extracting the URI itself. A
#: first attempt extracted it with ``lmdb://[^"'\s]*`` and reported both real
#: fixtures unbounded: the URIs are f-strings and the interpolation
#: ``{tmp_path / 'arctic'}`` contains a space, so the match stopped at
#: ``lmdb://{tmp_path`` and never reached the ``?map_size=`` that follows.
#:
#: Requiring ``uri=`` also excludes the two places an LMDB URI legitimately
#: appears without opening anything: the redaction test's argument, and the
#: docstring above.
_LMDB_SCHEME: Final = "lmdb://"
_STORE_ARGUMENT: Final = "uri="

#: The helper that builds a bounded URI, and the constant it interpolates.
_BOUNDED_MARKERS: Final = ("map_size", "LMDB_MAP_SIZE")


def tracked_paths() -> list[str]:
    """Return every path git tracks.

    Returns:
        Repository-relative paths, forward-slashed.

    Raises:
        RuntimeError: If git cannot be read. A hygiene check that silently
            examines nothing is the vacuous pass this project has fixed three
            times (see tests/architecture/test_vacuity_sweep.py).
    """
    finished = subprocess.run(
        ["git", "ls-files"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if finished.returncode != 0:
        raise RuntimeError(f"git ls-files failed: {finished.stderr.strip()}")

    paths = [line.strip() for line in finished.stdout.splitlines() if line.strip()]
    if not paths:
        raise RuntimeError("git tracks no files; refusing to report a clean tree")
    return paths


def case_collisions(paths: list[str]) -> dict[str, list[str]]:
    """Group tracked paths that differ only by case.

    Args:
        paths: Tracked paths.

    Returns:
        Lower-cased path mapped to the two-or-more real paths sharing it.
    """
    grouped: dict[str, list[str]] = defaultdict(list)
    for path in paths:
        grouped[path.lower()].append(path)
    return {key: sorted(group) for key, group in grouped.items() if len(group) > 1}


def test_no_two_tracked_paths_differ_only_by_case() -> None:
    """Defect 25: a case-only collision destroys one file on Windows and macOS.

    Writing `governance.md` beside an existing ``governance.md`` would have
    overwritten the 37KB review that justified it — silently, because a
    case-insensitive filesystem treats them as one path while git treats them as
    two. The near-miss was caught by looking; nothing asserted it.
    """
    collisions = case_collisions(tracked_paths())

    assert not collisions, (
        "these tracked paths differ only by case and collide on any "
        "case-insensitive filesystem, where checking out one silently "
        "overwrites the other:\n  "
        + "\n  ".join(" <-> ".join(group) for group in collisions.values())
    )


def test_the_case_check_has_paths_to_check() -> None:
    """Class B. A collision sweep over an empty list finds no collisions."""
    assert len(tracked_paths()) > 100


def test_the_case_check_detects_a_collision() -> None:
    """The positive control: the detector must actually detect.

    Asserted against a constructed list rather than by writing colliding files —
    on this very filesystem, creating both would destroy one, which is the defect
    itself.
    """
    collisions = case_collisions(["docs/governance.md", "docs/governance.md", "a.py"])

    assert list(collisions.values()) == [["docs/governance.md", "docs/governance.md"]]


def test_every_lmdb_uri_in_the_test_tree_bounds_its_map() -> None:
    """Defect 19: LMDB preallocates its map, non-sparsely on Windows.

    Roughly 40 unbounded stores exhausted the disk. ``tests/data/historical/
    conftest.py`` fixed it with an explicit ``map_size``, and the full suite
    passing has been the only evidence since — which is evidence that today's
    fixtures are bounded, not that tomorrow's would be.
    """
    unbounded = [
        f"{path.relative_to(REPO_ROOT).as_posix()}:{number} {line.strip()}"
        for path in sorted((REPO_ROOT / "tests").rglob("*.py"))
        for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        )
        if _LMDB_SCHEME in line
        and _STORE_ARGUMENT in line
        and not any(marker in line for marker in _BOUNDED_MARKERS)
    ]

    assert not unbounded, (
        "these LMDB URIs set no map_size. LMDB preallocates its whole map and "
        "the allocation is not sparse on Windows, so unbounded fixtures "
        "exhausted this developer's disk at suite scale. Build the URI with "
        "tests/data/historical/conftest.py::lmdb_uri:\n  " + "\n  ".join(unbounded)
    )


def test_the_lmdb_scan_finds_the_stores_it_is_checking() -> None:
    """Class B again: a sweep that matches nothing reports every store bounded.

    Three fixtures open an LMDB store today — historical, macro and news. If this
    count falls to zero the scan has stopped seeing them and the check above is
    vacuous, whatever it reports.
    """
    matched = [
        f"{path.relative_to(REPO_ROOT).as_posix()}:{number}"
        for path in sorted((REPO_ROOT / "tests").rglob("*.py"))
        for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        )
        if _LMDB_SCHEME in line and _STORE_ARGUMENT in line
    ]

    assert len(matched) >= 2, f"the LMDB scan matched {matched}"
