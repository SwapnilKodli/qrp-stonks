"""Standing gate: a survivorship mark travels as far as the result does.

`skill.md` §11 names survivorship as one of the two biases that **flatter every
result they touch**, because the instruments that failed are the ones missing. A
mark that stops at the universe and does not reach the number computed from it
protects nobody: the number is what gets read, quoted and acted on.

So this walks the tree for **result types built from a universe** and asserts each
one carries the mark forward. It is the same shape as
`tests/architecture/test_baseline_comparison_is_required.py`: the carrier type
cannot be built wrongly, but nothing in a type system stops a *new* type holding
a universe with no mark beside it, and that half is this walk.

Both directions are proved. The walk runs over the real tree, and over planted
sources — one that drops the mark and must be caught, one that carries it and
must not be.
"""

from __future__ import annotations

import ast
import dataclasses
from pathlib import Path
from typing import Final

from qrp.data.market.survivorship import SurvivorshipAffected, Universe

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: The annotation naming a universe. A type holding one is a type computed from
#: a set of instruments, and therefore a type a survivorship mark must reach.
UNIVERSE_ANNOTATION: Final = "Universe"

#: Annotations that count as carrying the mark forward.
MARK_ANNOTATIONS: Final = frozenset(
    {"SurvivorshipAffected", "SurvivorshipAffected | None"}
)


def _annotation(node: ast.expr) -> str:
    """Render an annotation back to source text.

    Args:
        node: The annotation node.

    Returns:
        The source form.
    """
    return ast.unparse(node)


def offenders(source: str) -> tuple[str, ...]:
    """Return dataclasses holding a universe without carrying the mark.

    Args:
        source: Python source.

    Returns:
        Offending class names.

    Raises:
        SyntaxError: If the source does not parse.
    """
    tree = ast.parse(source)
    found: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name.startswith("_"):
            continue
        annotations = [
            _annotation(item.annotation)
            for item in node.body
            if isinstance(item, ast.AnnAssign) and item.annotation is not None
        ]
        holds_universe = any(
            text == UNIVERSE_ANNOTATION or text.endswith(f".{UNIVERSE_ANNOTATION}")
            for text in annotations
        )
        if not holds_universe:
            continue
        carries_mark = any(text in MARK_ANNOTATIONS for text in annotations)
        if not carries_mark:
            found.append(node.name)
    return tuple(found)


# --- the gate proper ---------------------------------------------------------


def test_no_result_type_holds_a_universe_without_carrying_the_mark() -> None:
    """The walk, over the real tree."""
    flagged: list[str] = []
    for path in sorted((REPO_ROOT / "qrp").rglob("*.py")):
        # The carrier itself holds the mark as `SurvivorshipAffected | None`,
        # which is what carrying it looks like; it is not exempt, it passes.
        for name in offenders(path.read_text(encoding="utf-8")):
            flagged.append(f"{path.relative_to(REPO_ROOT).as_posix()}: {name}")

    assert not flagged, (
        "a type holds a Universe and does not carry a survivorship mark beside "
        "it. skill.md 11 makes survivorship one of the two biases that flatter "
        "every result they touch, so a mark that stops at the universe and does "
        "not reach the number computed from it protects nobody. Add a "
        "`SurvivorshipAffected | None` field. Offenders:\n  " + "\n  ".join(flagged)
    )


def test_the_mark_is_mandatory_and_has_no_default() -> None:
    """A default would decide for the caller, in the direction that flatters."""
    field = next(f for f in dataclasses.fields(Universe) if f.name == "survivorship")

    assert field.default is dataclasses.MISSING
    assert field.default_factory is dataclasses.MISSING


def test_there_is_no_clean_variant_of_the_mark() -> None:
    """U4.3. No `affected: bool`, no `SurvivorshipClean`, nothing settable.

    `UncountedSearch` is the precedent: a type with one meaning cannot be set to
    claim the opposite, whereas a boolean can and eventually is.
    """
    names = {f.name for f in dataclasses.fields(SurvivorshipAffected)}

    assert "affected" not in names
    assert not any(
        field.type is bool or field.type == "bool"
        for field in dataclasses.fields(SurvivorshipAffected)
    ), "a boolean on this type is a consumer-settable claim of the opposite"


# --- it fires, and it does not overfire --------------------------------------


PLANTED_DROPS_THE_MARK: Final = """
from dataclasses import dataclass
from qrp.data.market.survivorship import Universe


@dataclass(frozen=True)
class BacktestResult:
    universe: Universe
    sharpe: float
"""

PLANTED_CARRIES_THE_MARK: Final = """
from dataclasses import dataclass
from qrp.data.market.survivorship import SurvivorshipAffected, Universe


@dataclass(frozen=True)
class BacktestResult:
    universe: Universe
    survivorship: SurvivorshipAffected | None
    sharpe: float
"""


def test_the_walk_catches_a_result_that_drops_the_mark() -> None:
    """PROBE. A plausible result type, silently unmarked."""
    assert offenders(PLANTED_DROPS_THE_MARK) == ("BacktestResult",)


def test_the_walk_does_not_flag_a_result_that_carries_it() -> None:
    """The negative control. A gate that flags everything proves nothing."""
    assert offenders(PLANTED_CARRIES_THE_MARK) == ()


def test_a_type_holding_no_universe_is_not_flagged() -> None:
    """The walk must not become 'every dataclass needs a survivorship field'."""
    unrelated = (
        "from dataclasses import dataclass\n\n\n"
        "@dataclass\nclass Unrelated:\n    value: int\n"
    )

    assert offenders(unrelated) == ()


# --- the behaviour the mark describes ----------------------------------------


def test_a_universe_from_history_is_unmarked_and_says_so() -> None:
    """Unmarked legitimately: history retains the instruments that stopped."""
    from datetime import UTC, datetime

    from qrp.core.instrument import InstrumentId
    from qrp.data.market.survivorship import from_history

    universe = from_history(
        [InstrumentId("USD"), InstrumentId("RUB")], datetime(2026, 8, 20, tzinfo=UTC)
    )

    assert universe.is_survivorship_free
    assert universe.survivorship is None


def test_a_universe_from_current_quotes_cannot_be_obtained_unmarked() -> None:
    """The structural half: there is no unmarked constructor for this path."""
    from datetime import UTC, datetime

    from qrp.core.instrument import InstrumentId
    from qrp.data.market.survivorship import from_current_quotes

    universe = from_current_quotes(
        [InstrumentId("USD")],
        datetime(2026, 8, 20, tzinfo=UTC),
        source="ECB euro reference rates",
        discontinued={"RUB": datetime(2022, 3, 1, tzinfo=UTC)},
    )

    assert not universe.is_survivorship_free
    assert universe.survivorship is not None
    assert InstrumentId("RUB") in universe.survivorship.omitted
    assert "flatters" in universe.survivorship.reason
