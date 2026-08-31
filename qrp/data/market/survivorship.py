"""The survivorship mark, and the universe that must carry one either way.

FX and crypto have **no corporate actions**, so the backwards-adjustment
look-ahead that dominates equity survivorship does not exist here: a reference
rate is as-fixed and no factor is ever applied to it retroactively.

**Survivorship narrows. It does not vanish.** The ECB has discontinued reference
currencies — ADR-0045 records twelve with history and no current quote, `RUB`
last fixed 2022-03-01 — and exchanges delist trading pairs. A universe built from
*currently quoted* instruments is survivorship-affected even when the underlying
file is complete, because the defect is in how the universe was derived, not in
the source.

Why a type and not a boolean
----------------------------

:class:`~qrp.ml.baselines.UncountedSearch` is the precedent and the reasoning
carries over exactly. There is **no clean variant** of this mark and no
``affected: bool`` field: a boolean is settable by a consumer, and a consumer who
can set it to ``False`` will. The mark either exists on a universe or it does
not, and the only way to get one without it is to build the universe from
history, which is what makes it survivorship-free in the first place.

:class:`Universe` therefore makes ``survivorship`` **mandatory and
undroppable** — no default. A caller cannot construct one without stating which
kind it is, and `tests/architecture/test_survivorship_mark_travels.py` asserts no
result type in the tree can hold a ``Universe`` while quietly failing to carry the
mark forward.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from qrp.core.event import Timestamp
from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import InstrumentId


@dataclass(frozen=True, slots=True)
class SurvivorshipAffected:
    """The mark: this universe omits instruments that once existed.

    Attributes:
        source: Which feed the universe came from, so a reader can tell whether
            the omission is the source's or the derivation's.
        observed_at: The decision instant the universe was built for.
        omitted: The instruments known to be missing, where they can be named.
            Naming them is what separates this from a disclaimer -- a mark that
            says "some names may be missing" trains a reader to skip it.
        reason: Why the universe is affected, in the author's words. Non-blank.

    Raises:
        InvariantViolationError: If the reason is blank. An unexplained mark is
            a docstring with extra steps.
    """

    source: str
    observed_at: Timestamp
    omitted: tuple[InstrumentId, ...]
    reason: str

    def __post_init__(self) -> None:
        """Refuse a mark that explains nothing.

        Raises:
            InvariantViolationError: If the reason is blank.
        """
        if not self.reason.strip():
            raise InvariantViolationError(
                "a survivorship mark carries no reason. skill.md 11 names "
                "survivorship as one of the two biases that flatter every "
                "result they touch, and a mark that does not say why is the "
                "silence it exists to break."
            )
        if not self.source.strip():
            raise InvariantViolationError("a survivorship mark names its source")


@dataclass(frozen=True, slots=True)
class Universe:
    """A set of instruments as at an instant, and how it was derived.

    Attributes:
        instruments: The members.
        asof: The decision instant.
        survivorship: The mark, or ``None`` when the universe was reconstructed
            from history and is survivorship-free. **Mandatory and without a
            default**: either default decides for the caller, and the direction
            that flatters is the one a default would silently pick.
    """

    instruments: tuple[InstrumentId, ...]
    asof: Timestamp
    survivorship: SurvivorshipAffected | None

    @property
    def is_survivorship_free(self) -> bool:
        """Whether this universe carries no survivorship mark.

        Returns:
            True when the universe was reconstructed from history.
        """
        return self.survivorship is None


def from_history(instruments: Sequence[InstrumentId], asof: Timestamp) -> Universe:
    """Build a survivorship-free universe from reconstructed history.

    Unmarked, and legitimately so: an instrument that has since stopped being
    quoted still has rows before its last observation, so it appears at any
    ``asof`` before that date.

    Args:
        instruments: The members, reconstructed from history.
        asof: The decision instant.

    Returns:
        The universe, with no mark.
    """
    return Universe(instruments=tuple(instruments), asof=asof, survivorship=None)


def from_current_quotes(
    instruments: Sequence[InstrumentId],
    asof: Timestamp,
    *,
    source: str,
    discontinued: Mapping[str, datetime],
) -> Universe:
    """Build a universe from currently quoted names, marked as affected.

    **The only way to obtain this universe is marked.** There is no unmarked
    constructor for it, which is the structural form of "a universe built from
    current quotes is survivorship-affected" — the alternative, a flag the caller
    sets honestly, is the affordance this repository removes rather than tests
    for.

    Args:
        instruments: The currently quoted members.
        asof: The decision instant.
        source: The feed.
        discontinued: Instruments known to have stopped, to their last
            observation date. Named in the mark rather than summarised.

    Returns:
        The universe, marked.
    """
    omitted = tuple(
        InstrumentId(code) for code in sorted(discontinued) if code not in instruments
    )
    return Universe(
        instruments=tuple(instruments),
        asof=asof,
        survivorship=SurvivorshipAffected(
            source=source,
            observed_at=asof,
            omitted=omitted,
            reason=(
                f"built from currently quoted instruments rather than from "
                f"reconstructed history, so {len(omitted)} instrument(s) that "
                f"were quoted before {asof.isoformat()} and are not quoted now "
                f"are absent. Backtesting this universe measures only the "
                f"survivors, which flatters every result it touches "
                f"(skill.md 11)."
            ),
        ),
    )
