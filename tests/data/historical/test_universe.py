"""Survivorship-free universe reconstruction.

Survivorship bias is the second bias `skill.md` §11 names, and it flatters every
result it touches: the companies that failed are precisely the ones missing from a
current-members list, so a backtest run against one only ever trades the winners.

Reconstructing from an append-only assert/retract history is what makes a past
universe answerable at all. The fixtures below include a delisting and a symbol
change, because those are the two ways a name leaves a naive membership table.
"""

from __future__ import annotations

from qrp.core.instrument import InstrumentId
from qrp.data.historical import (
    ArcticHistoricalStore,
    MembershipAction,
    MembershipEvent,
    reconstruct_universe,
)
from tests.data.historical.conftest import day

SURVIVOR = InstrumentId("BBG000SURVIVE")
DELISTED = InstrumentId("BBG000GONE00")
OLD_NAME = InstrumentId("BBG000OLDSYM")
NEW_NAME = InstrumentId("BBG000NEWSYM")


def _event(
    instrument_id: InstrumentId, action: MembershipAction, when: int
) -> MembershipEvent:
    """Build a membership event knowable the day it takes effect.

    Args:
        instrument_id: The instrument.
        action: Assert or retract.
        when: Day offset from the epoch.

    Returns:
        The event.
    """
    return MembershipEvent(
        instrument_id=instrument_id,
        action=action,
        event_ts=day(when),
        available_ts=day(when),
        tx_ts=day(when),
    )


HISTORY = [
    _event(SURVIVOR, MembershipAction.ASSERT, 0),
    _event(DELISTED, MembershipAction.ASSERT, 0),
    _event(DELISTED, MembershipAction.RETRACT, 10),
    # A symbol change is a retract of the old identifier and an assert of the new.
    _event(OLD_NAME, MembershipAction.ASSERT, 0),
    _event(OLD_NAME, MembershipAction.RETRACT, 20),
    _event(NEW_NAME, MembershipAction.ASSERT, 20),
]


def test_delisted_name_is_present_before_its_delisting() -> None:
    """**The survivorship test.** A name that has since died was a member then.

    A store that only knows today's survivors cannot return ``DELISTED`` here, and
    a backtest built on it would never have traded the company that failed.
    """
    assert DELISTED in reconstruct_universe(HISTORY, day(5))


def test_delisted_name_is_absent_after_its_delisting() -> None:
    """The retraction takes effect at its own event time."""
    assert DELISTED not in reconstruct_universe(HISTORY, day(15))


def test_symbol_change_swaps_identifiers_at_the_right_instant() -> None:
    """Before the change the old identifier is a member; after, the new one is."""
    before = reconstruct_universe(HISTORY, day(15))
    after = reconstruct_universe(HISTORY, day(25))

    assert OLD_NAME in before
    assert NEW_NAME not in before
    assert OLD_NAME not in after
    assert NEW_NAME in after


def test_membership_is_deterministic() -> None:
    """Repeated reconstruction returns identical, sorted output."""
    first = reconstruct_universe(HISTORY, day(5))
    second = reconstruct_universe(list(reversed(HISTORY)), day(5))

    assert first == second == tuple(sorted(first))


def test_an_event_not_yet_knowable_is_ignored() -> None:
    """An index change announced after ``asof`` does not apply.

    Reconstitutions are published in advance, so knowability and effectiveness
    genuinely differ; both must bound the reconstruction.
    """
    late_news = MembershipEvent(
        instrument_id=InstrumentId("BBG000SECRET"),
        action=MembershipAction.ASSERT,
        event_ts=day(1),
        available_ts=day(30),
        tx_ts=day(30),
    )

    assert InstrumentId("BBG000SECRET") not in reconstruct_universe(
        [*HISTORY, late_news], day(5)
    )


def test_an_announced_but_not_yet_effective_change_is_ignored() -> None:
    """A change knowable but not yet in force does not apply either."""
    announced = MembershipEvent(
        instrument_id=InstrumentId("BBG000FUTURE"),
        action=MembershipAction.ASSERT,
        event_ts=day(40),
        available_ts=day(1),
        tx_ts=day(1),
    )

    assert InstrumentId("BBG000FUTURE") not in reconstruct_universe(
        [*HISTORY, announced], day(5)
    )
    assert InstrumentId("BBG000FUTURE") in reconstruct_universe(
        [*HISTORY, announced], day(45)
    )


def test_a_change_announced_before_it_takes_effect_is_valid() -> None:
    """Announcement may precede the effective date, and that is not a leak.

    An index reconstitution is published *before* it happens. Rejecting
    ``available_ts < event_ts`` here — as the price path correctly does for
    observations — would refuse exactly the data this store exists to hold.
    Knowability is still guarded, by ``available_ts <= asof``, which does not
    require the two timestamps to be ordered.
    """
    announced_ahead = MembershipEvent(
        instrument_id=SURVIVOR,
        action=MembershipAction.ASSERT,
        event_ts=day(10),
        available_ts=day(1),
        tx_ts=day(1),
    )

    assert announced_ahead.available_ts < announced_ahead.event_ts
    assert reconstruct_universe([announced_ahead], day(5)) == ()
    assert reconstruct_universe([announced_ahead], day(11)) == (SURVIVOR,)


def test_empty_history_yields_an_empty_universe() -> None:
    """No history means no members, not an error."""
    assert reconstruct_universe([], day(5)) == ()


# --- through the store ------------------------------------------------------


def test_store_round_trips_membership(store: ArcticHistoricalStore) -> None:
    """Membership survives the storage round trip with its temporal columns."""
    store.write_membership(HISTORY)

    assert DELISTED in store.universe_asof(day(5))
    assert DELISTED not in store.universe_asof(day(15))


def test_store_universe_is_empty_before_any_membership(
    store: ArcticHistoricalStore,
) -> None:
    """An unpopulated store reports an empty universe rather than failing."""
    assert store.universe_asof(day(5)) == ()
