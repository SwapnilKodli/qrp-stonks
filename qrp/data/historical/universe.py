"""Survivorship-free universe reconstruction from membership history.

Membership is an **append-only assert/retract history**, never a mutable list of
current members (contributing.md 11). That distinction is the whole point: a
current-members list cannot answer "who was in the index on this date in 2019",
because the names that have since delisted are simply gone from it.

Reconstructing from history keeps delisted and renamed symbols visible at the
dates they were tradable. Backtesting a universe that contains only today's
survivors is survivorship bias — the second bias `skill.md` §11 names, and one
that flatters every result it touches, because the companies that failed are the
ones missing.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from qrp.core.event import Timestamp, require_utc
from qrp.core.instrument import InstrumentId


class MembershipAction(StrEnum):
    """Whether an event adds a symbol to a universe or removes it."""

    ASSERT = "assert"
    RETRACT = "retract"


@dataclass(frozen=True, slots=True, kw_only=True)
class MembershipEvent:
    """One append-only change to universe membership.

    Never deleted and never edited. A delisting is a ``RETRACT`` event appended
    after the ``ASSERT``, so a read as-of a date before the retraction still sees
    the symbol.

    Attributes:
        instrument_id: The instrument whose membership changed.
        action: Whether the symbol joined or left.
        event_ts: When the change took effect in the world.
        available_ts: When the platform could first have known of it. An index
            reconstitution is **announced before it takes effect**, so this
            routinely precedes ``event_ts``. That ordering is normal, not a leak:
            knowability is guarded by ``available_ts <= asof`` and effectiveness
            separately by ``event_ts <= asof``, and neither requires the two to be
            ordered relative to each other.
        tx_ts: When the platform recorded it.
    """

    instrument_id: InstrumentId
    action: MembershipAction
    event_ts: Timestamp
    available_ts: Timestamp
    tx_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate that every timestamp is timezone-aware UTC."""
        require_utc(self.event_ts, "event_ts")
        require_utc(self.available_ts, "available_ts")
        require_utc(self.tx_ts, "tx_ts")


def reconstruct_universe(
    events: Iterable[MembershipEvent], asof: Timestamp
) -> tuple[InstrumentId, ...]:
    """Rebuild universe membership as it stood at a decision instant.

    Applies both temporal legs. An event counts only if it was **knowable** by
    ``asof`` (``available_ts <= asof``) *and* had **taken effect** by then
    (``event_ts <= asof``). Both are required: an index change announced before it
    happens is knowable but not yet effective, and a change effective before it was
    published is effective but not yet knowable.

    Args:
        events: The full append-only membership history, in any order.
        asof: The decision instant. Mandatory; there is no default.

    Returns:
        The instrument identifiers that were members at ``asof``, sorted for
        deterministic ordering. Includes names that have since delisted.
    """
    require_utc(asof, "asof")
    applicable = sorted(
        (
            event
            for event in events
            if event.available_ts <= asof and event.event_ts <= asof
        ),
        key=lambda event: (event.event_ts, event.tx_ts),
    )

    members: set[InstrumentId] = set()
    for event in applicable:
        if event.action is MembershipAction.ASSERT:
            members.add(event.instrument_id)
        else:
            members.discard(event.instrument_id)
    return tuple(sorted(members))


def members_at(
    events: Sequence[MembershipEvent], asof: Timestamp
) -> tuple[InstrumentId, ...]:
    """Alias of :func:`reconstruct_universe` taking a concrete sequence.

    Args:
        events: The membership history.
        asof: The decision instant. Mandatory; there is no default.

    Returns:
        The members at ``asof``.
    """
    return reconstruct_universe(events, asof)
