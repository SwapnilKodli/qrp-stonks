"""The event engine's exposed surface, enumerated — and no wall clock anywhere.

`architecture.md` §8.3: the engine physically delivers data in time order and
**there is no API to peek forward**. `skill.md` §11: an event-driven architecture
is what makes look-ahead *structurally* impossible, as opposed to tested-for.

Two guarantees are asserted here, both by enumeration rather than by calling a
handful of methods — the M6.1a MVO pattern, adapted to the PyO3 boundary:

1. **No forward-peek affordance exists on the exposed surface.** Not a `peek`,
   not an index, and **not a count of what is still queued** — a count is
   information about the future even without its contents.
2. **Nothing in the crate reads a wall clock.** The core purity scan already
   forbids that in ``qrp/core``; this extends the same guarantee across the FFI
   boundary, where a Python-side scan cannot see.

The enumeration reads the **runtime** surface via ``dir()`` on the compiled
extension, so it describes what a caller can actually reach rather than what the
Rust source appears to expose. The stub file is then compared against it, so a
drift between the two fails here instead of silently mistyping the boundary.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Final

import pytest

from qrp import _event_engine

CRATE_ROOT: Final = Path("rust/event_engine")
STUB: Final = Path("qrp/_event_engine.pyi")

#: Join separator, named so it survives the source rewriting these tests do.
NEWLINE: Final = chr(10)

#: Everything a caller may reach on ``EventEngine``. Written out in full rather
#: than filtered, so adding a method fails here and has to be argued for.
EXPECTED_ENGINE_SURFACE: Final = frozenset({"submit", "now", "delivered", "started"})

#: Everything a caller may reach on ``DeliveredEvent``.
EXPECTED_EVENT_SURFACE: Final = frozenset(
    {"event_ts", "available_ts", "kind", "payload", "delivery_sequence", "canonical"}
)

#: Names that would hand a caller the future, in whole or in part. ``__len__``
#: and ``__getitem__`` are included because a length is a count of what is still
#: coming and an index reaches past the head of the queue.
_FORWARD_PEEK_NAMES: Final = frozenset(
    {
        "peek",
        "peek_next",
        "lookahead",
        "look_ahead",
        "remaining",
        "remaining_count",
        "pending",
        "queued",
        "queue_length",
        "size",
        "is_empty",
        "has_next",
        "upcoming",
        "future",
        "events",
        "__len__",
        "__getitem__",
        "__reversed__",
        "__contains__",
    }
)

#: Wall-clock reads. Any of these in the crate would be a second clock.
_WALL_CLOCK_PATTERNS: Final = (
    r"\bSystemTime\b",
    r"\bInstant\b",
    r"\bstd::time\b",
    r"\buse\s+std::time",
    r"\bchrono\b",
    r"\bUNIX_EPOCH\b",
    r"\belapsed\s*\(",
)


def _public(names: object) -> set[str]:
    """Return the non-dunder public names of an object.

    Args:
        names: The object to inspect.

    Returns:
        Public attribute names.
    """
    return {name for name in dir(names) if not name.startswith("_")}


def _rust_sources() -> list[Path]:
    """Return every Rust source file in the crate.

    Returns:
        The ``.rs`` files, sorted.
    """
    return sorted(CRATE_ROOT.rglob("*.rs"))


def strip_comments(source: str) -> list[tuple[int, str]]:
    """Return the crate's CODE lines, with every comment blanked.

    **This is the whole point of the function.** The first draft of the
    wall-clock scan read raw lines and fired on this module's own documentation,
    which merely *names* ``SystemTime`` and ``std::time`` while reading no clock
    at all. That is defect #7's shape — a check keyed on a token's appearance
    rather than on the thing the token names — and the same trap ADR-0028
    removed from the no-order guard.

    Line numbers are preserved so an offender is still reportable at its real
    position.

    Args:
        source: Rust source text.

    Returns:
        ``(line_number, code_only_text)`` for every line.
    """
    lines: list[tuple[int, str]] = []
    in_block = False
    for index, raw in enumerate(source.splitlines(), 1):
        line = raw
        if in_block:
            closed = line.find("*/")
            if closed == -1:
                lines.append((index, ""))
                continue
            line = line[closed + 2 :]
            in_block = False
        opened = line.find("/*")
        if opened != -1:
            in_block = "*/" not in line[opened + 2 :]
            line = (
                line[:opened]
                if in_block
                else line[:opened] + line[line.index("*/", opened) + 2 :]
            )
        marker = line.find("//")
        if marker != -1:
            line = line[:marker]
        lines.append((index, line))
    return lines


def test_the_engine_surface_is_exactly_what_is_expected() -> None:
    """SV-1: the full exposed surface, enumerated from the running extension."""
    assert _public(_event_engine.EventEngine) == EXPECTED_ENGINE_SURFACE


def test_the_delivered_event_surface_is_exactly_what_is_expected() -> None:
    """A delivered event carries its own content and nothing about the queue."""
    assert _public(_event_engine.DeliveredEvent) == EXPECTED_EVENT_SURFACE


def test_the_module_exposes_only_the_engine_the_event_and_a_version() -> None:
    """Nothing else crosses the boundary."""
    assert _public(_event_engine) == {"EventEngine", "DeliveredEvent", "version"}


@pytest.mark.parametrize(
    "exposed", [_event_engine.EventEngine, _event_engine.DeliveredEvent]
)
def test_no_forward_peek_affordance_exists(exposed: type) -> None:
    """Including dunders, because ``__len__`` is a count of the future.

    Args:
        exposed: The class under inspection.
    """
    reachable = set(dir(exposed))

    assert not reachable & _FORWARD_PEEK_NAMES, sorted(reachable & _FORWARD_PEEK_NAMES)


def test_the_expected_surface_itself_contains_no_forward_peek() -> None:
    """The declared expectation cannot quietly authorise one.

    Without this, widening ``EXPECTED_ENGINE_SURFACE`` to admit a ``remaining``
    would make the enumeration pass while the guarantee was gone — the shape of a
    self-defeating assertion.
    """
    declared = EXPECTED_ENGINE_SURFACE | EXPECTED_EVENT_SURFACE

    assert not declared & _FORWARD_PEEK_NAMES


def test_the_engine_is_an_iterator_and_that_is_the_only_exhaustion_signal() -> None:
    """``StopIteration`` is learned by having consumed everything, not by asking."""
    reachable = set(dir(_event_engine.EventEngine))

    assert "__iter__" in reachable
    assert "__next__" in reachable
    assert "__len__" not in reachable


def test_the_forward_peek_rule_would_catch_one() -> None:
    """`governance.md` §8.1: the gate fires on what it claims to catch."""

    class Leaky:
        """A stand-in engine that answers how much future is left."""

        def submit(self) -> None:
            """Push an event."""

        def remaining(self) -> int:
            """Return how many events are still queued.

            Returns:
                A count of the future.
            """
            return 0

    assert set(dir(Leaky)) & _FORWARD_PEEK_NAMES == {"remaining"}


@pytest.mark.parametrize("pattern", _WALL_CLOCK_PATTERNS)
def test_no_wall_clock_read_exists_anywhere_in_the_crate(pattern: str) -> None:
    """One clock. The engine's event time is the only time in the crate.

    Args:
        pattern: A wall-clock idiom that must not appear.
    """
    offenders = [
        f"{path}:{index}"
        for path in _rust_sources()
        for index, line in strip_comments(path.read_text(encoding="utf-8"))
        if re.search(pattern, line)
    ]

    assert not offenders, (
        f"wall-clock read {pattern!r} found at {offenders}. architecture.md 8.3 "
        f"gives the engine a SINGLE monotonic event clock; a second time source "
        f"makes a replay depend on when it was run."
    )


def test_the_crate_denies_unsafe_code() -> None:
    """`contributing.md` §7.3 and §0.5: ``unsafe`` needs an ADR, and there is none."""
    lib = CRATE_ROOT / "src" / "lib.rs"
    code = {
        path: NEWLINE.join(
            line for _, line in strip_comments(path.read_text(encoding="utf-8"))
        )
        for path in _rust_sources()
    }

    assert "#![deny(unsafe_code)]" in code[lib]
    assert not [path for path, text in code.items() if "unsafe {" in text]


def test_no_panicking_shortcut_exists_in_non_test_rust() -> None:
    """A panic across the FFI boundary is a process risk, not a test failure.

    The ``#[cfg(test)]`` module is excluded: a test that cannot assert is not a
    test, and the workspace lints already deny these in library code. This
    asserts the same thing at the file level, so a future ``#[allow]`` would not
    silently re-admit them.
    """
    lib = NEWLINE.join(
        line
        for _, line in strip_comments(
            (CRATE_ROOT / "src" / "lib.rs").read_text(encoding="utf-8")
        )
    )
    library_half = lib.split("#[cfg(test)]")[0]
    offenders = [
        token
        for token in ("unwrap()", "expect(", "panic!", "unreachable!", "todo!")
        if token in library_half
    ]

    assert not offenders, f"panicking shortcuts in non-test Rust: {offenders}"


def test_no_clippy_allow_silences_a_lint() -> None:
    """`contributing.md` §13: fix the cause, never silence the tool."""
    offenders = [
        f"{path}:{index}"
        for path in _rust_sources()
        for index, line in strip_comments(path.read_text(encoding="utf-8"))
        if "#[allow(" in line or "#![allow(" in line
    ]

    assert not offenders, f"clippy suppressions found at {offenders}"


def test_the_stubs_match_the_runtime_surface() -> None:
    """The FFI contract written down, kept in step with the thing it describes.

    ``mypy --strict`` cannot see inside a compiled extension, so the stub is the
    only type information the boundary has. A stub that has drifted is worse than
    no stub: it type-checks a shape that does not exist.
    """
    tree = ast.parse(STUB.read_text(encoding="utf-8"))
    declared: dict[str, set[str]] = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            declared[node.name] = {
                member.name
                for member in node.body
                if isinstance(member, ast.FunctionDef)
                and not member.name.startswith("_")
            }

    assert declared["EventEngine"] == EXPECTED_ENGINE_SURFACE
    assert declared["DeliveredEvent"] == EXPECTED_EVENT_SURFACE


def test_the_total_order_carries_no_arrival_information() -> None:
    """The tie-break comparator reads content fields only.

    Read from the source: the four ``.cmp``/``then_with`` terms in ``Ord for
    QueuedEvent`` name ``event_ts``, ``available_ts``, ``kind`` and ``payload``.
    An insertion index appearing among them would make the delivered stream a
    function of submission order — the M6.1a HRP defect.
    """
    lib = (CRATE_ROOT / "src" / "lib.rs").read_text(encoding="utf-8")
    block = re.search(r"impl Ord for QueuedEvent \{(.*?)\n\}", lib, flags=re.DOTALL)

    assert block is not None
    named = set(re.findall(r"self\.(\w+)", block.group(1)))

    assert named == {"event_ts", "available_ts", "kind", "payload"}


def test_the_queued_event_struct_has_no_arrival_field() -> None:
    """There is nowhere for an insertion index to live, which is the guarantee."""
    lib = (CRATE_ROOT / "src" / "lib.rs").read_text(encoding="utf-8")
    block = re.search(r"struct QueuedEvent \{(.*?)\n\}", lib, flags=re.DOTALL)

    assert block is not None
    fields = set(re.findall(r"^\s{4}(\w+):", block.group(1), flags=re.MULTILINE))

    assert fields == {"event_ts", "available_ts", "kind", "payload"}


def test_the_comment_stripper_is_what_makes_the_scan_honest() -> None:
    """The scan's own negative control, and the reason it exists.

    A raw-line scan fires on this module's documentation, which names every
    wall-clock idiom while reading none of them. The stripper must blank a
    comment, keep a code line, and preserve line numbers so an offender is still
    reportable where it actually is.
    """
    source = "\n".join(
        [
            "//! doc naming SystemTime and std::time",
            "use std::cmp::Ordering;",
            "let a = 1; // trailing Instant",
            "/* block",
            "   SystemTime inside",
            "*/ let b = 2;",
        ]
    )

    stripped = strip_comments(source)

    assert [index for index, _ in stripped] == [1, 2, 3, 4, 5, 6]
    assert stripped[0][1].strip() == ""
    assert stripped[1][1] == "use std::cmp::Ordering;"
    assert stripped[2][1].strip() == "let a = 1;"
    assert stripped[4][1].strip() == ""
    assert stripped[5][1].strip() == "let b = 2;"
    assert not any(re.search(r"\bSystemTime\b", line) for _, line in stripped)


def test_the_wall_clock_rule_would_catch_a_real_read() -> None:
    """`governance.md` §8.1: fired on a synthesised offender, not only on clean code."""
    offending = strip_comments("let started = SystemTime::now();")

    assert [
        index for index, line in offending if re.search(r"\bSystemTime\b", line)
    ] == [1]
