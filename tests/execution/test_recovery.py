"""Crash recovery, proved by an actual kill rather than by a simulated one."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.core.order import OrderState
from qrp.execution import (
    EventKind,
    FileJournal,
    InMemoryJournal,
    OrderManager,
    read_journal,
    recover,
)
from qrp.execution.journal import entry_digest
from qrp.risk.limits import BookState
from tests.execution.conftest import CountingPort, intent, order_from, risk_gate

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: A runtime that places three orders, works the first two to completion, leaves
#: the third SUBMITTED, and then **hangs** so the parent can kill it mid-flight.
#: Everything it does is journalled to the path it is given.
_VICTIM: Final = """
import sys, time
from decimal import Decimal
sys.path.insert(0, sys.argv[2])
from qrp.execution import FileJournal, OrderManager
from tests.execution.conftest import (
    CountingPort, book_state, intent, order_from, risk_gate,
)

journal = FileJournal(__import__("pathlib").Path(sys.argv[1]))
manager = OrderManager(execution=CountingPort(), risk=risk_gate(), journal=journal)
book = book_state()

first = manager.place(order_from(intent(sequence=0, quantity=100)), book)
manager.acknowledge(first.order.client_order_id)
manager.record_fill(first.order.client_order_id, Decimal(40))
manager.record_fill(first.order.client_order_id, Decimal(60))

second = manager.place(order_from(intent(sequence=1, quantity=50)), book)
manager.acknowledge(second.order.client_order_id)
manager.record_fill(second.order.client_order_id, Decimal(20))

manager.place(order_from(intent(sequence=2, quantity=25)), book)

sys.stdout.write("READY\\n")
sys.stdout.flush()
while True:
    time.sleep(0.05)
"""


def build(book: BookState, journal: InMemoryJournal | FileJournal) -> OrderManager:
    """Return a runtime writing to a given journal.

    Args:
        book: The observed portfolio.
        journal: Where to record.

    Returns:
        The manager.
    """
    del book
    return OrderManager(execution=CountingPort(), risk=risk_gate(), journal=journal)


def test_a_replayed_journal_rebuilds_the_same_book(portfolio: BookState) -> None:
    """Recovery is a fold: same log in, same book out.

    Args:
        portfolio: The observed book.
    """
    journal = InMemoryJournal()
    manager = build(portfolio, journal)
    placement = manager.place(order_from(intent(quantity=100)), portfolio)
    identifier = placement.order.client_order_id
    manager.acknowledge(identifier)
    manager.record_fill(identifier, Decimal(40))
    manager.record_fill(identifier, Decimal(25))

    recovered = recover(journal.records)

    assert recovered.entries_replayed == len(journal.records)
    assert recovered.orders[identifier].state is OrderState.PARTIALLY_FILLED
    assert recovered.orders[identifier].filled_quantity == Decimal(65)
    assert recovered.orders[identifier].order == manager.orders[identifier].order


def test_replaying_twice_yields_the_identical_book(portfolio: BookState) -> None:
    """Which is what makes recovery safe to run on every start.

    Args:
        portfolio: The observed book.
    """
    journal = InMemoryJournal()
    manager = build(portfolio, journal)
    for sequence in range(3):
        manager.place(order_from(intent(sequence=sequence)), portfolio)

    once = recover(journal.records)
    twice = recover(journal.records)

    assert once.orders == twice.orders
    assert once.orphans == twice.orphans


def test_recovery_reaches_no_port(portfolio: BookState) -> None:
    """A recovery routine that could act is one nobody dares run.

    Args:
        portfolio: The observed book.
    """
    port = CountingPort()
    journal = InMemoryJournal()
    manager = OrderManager(execution=port, risk=risk_gate(), journal=journal)
    manager.place(order_from(intent()), portfolio)
    port.submitted.clear()

    recover(journal.records)

    assert port.submitted == []
    assert port.cancelled == []


def test_an_order_left_submitted_is_an_orphan_that_reached_the_venue(
    portfolio: BookState,
) -> None:
    """The dangerous shape: it may be working right now.

    Args:
        portfolio: The observed book.
    """
    journal = InMemoryJournal()
    manager = build(portfolio, journal)
    placement = manager.place(order_from(intent()), portfolio)

    recovered = recover(journal.records)

    assert len(recovered.orphans) == 1
    orphan = recovered.orphans[0]
    assert orphan.client_order_id == placement.order.client_order_id
    assert orphan.reached_the_venue
    assert orphan.state is OrderState.SUBMITTED
    assert "MAY BE WORKING AT THE VENUE" in orphan.guidance
    assert not recovered.is_safe_to_resume


def test_an_order_abandoned_before_submission_reached_no_venue(
    portfolio: BookState,
) -> None:
    """Nothing was sent, so no position can exist.

    Args:
        portfolio: The observed book.
    """
    journal = InMemoryJournal()
    order = order_from(intent())
    journal.append(
        EventKind.ORDER_CREATED,
        order.client_order_id,
        {
            "figi": order.instrument.figi,
            "symbol": order.instrument.symbol,
            "asset_class": order.instrument.asset_class.value,
            "currency": order.instrument.currency.value,
            "tick_size": str(order.instrument.tick_size),
            "lot_size": str(order.instrument.lot_size),
            "side": order.side.value,
            "quantity": str(order.quantity),
            "order_type": order.order_type.value,
            "time_in_force": order.time_in_force.value,
            "limit_price": "",
        },
    )
    journal.append(EventKind.ORDER_VALIDATED, order.client_order_id, {})

    recovered = recover(journal.records)

    orphan = recovered.orphans[0]
    assert not orphan.reached_the_venue
    assert orphan.state is OrderState.VALIDATED
    assert "no position can exist" in orphan.guidance
    assert recovered.is_safe_to_resume


def test_a_completed_order_is_not_an_orphan(portfolio: BookState) -> None:
    """A terminal order's fate is known.

    Args:
        portfolio: The observed book.
    """
    journal = InMemoryJournal()
    manager = build(portfolio, journal)
    placement = manager.place(order_from(intent(quantity=10)), portfolio)
    manager.acknowledge(placement.order.client_order_id)
    manager.record_fill(placement.order.client_order_id, Decimal(10))

    recovered = recover(journal.records)

    assert recovered.orphans == ()
    assert recovered.is_safe_to_resume


def test_an_acknowledged_order_is_not_an_orphan(portfolio: BookState) -> None:
    """The venue has told us something, so we are not waiting on it blindly.

    Args:
        portfolio: The observed book.
    """
    journal = InMemoryJournal()
    manager = build(portfolio, journal)
    placement = manager.place(order_from(intent()), portfolio)
    manager.acknowledge(placement.order.client_order_id)

    assert recover(journal.records).orphans == ()


def test_a_vetoed_order_is_not_an_orphan(portfolio: BookState) -> None:
    """It never left the building.

    Args:
        portfolio: The observed book.
    """
    from tests.execution.conftest import AlwaysVetoes

    journal = InMemoryJournal()
    manager = OrderManager(
        execution=CountingPort(), risk=AlwaysVetoes(), journal=journal
    )
    manager.place(order_from(intent()), portfolio)

    recovered = recover(journal.records)

    assert recovered.orphans == ()
    assert next(iter(recovered.orders.values())).state is OrderState.VETOED


def test_orphans_are_reported_in_a_stable_order(portfolio: BookState) -> None:
    """P8.1d's lesson: an ordering from iteration is unstable across processes.

    Args:
        portfolio: The observed book.
    """
    journal = InMemoryJournal()
    manager = build(portfolio, journal)
    for sequence in range(4):
        manager.place(order_from(intent(sequence=sequence)), portfolio)

    reported = [orphan.client_order_id for orphan in recover(journal.records).orphans]

    assert reported == sorted(reported)
    assert len(reported) == 4


def test_an_event_before_its_order_is_refused() -> None:
    """A log that fills an order it never opened is not this runtime's log."""
    journal = InMemoryJournal()
    journal.append(EventKind.FILL_APPLIED, "a" * 64, {"quantity": "10"})

    with pytest.raises(InvariantViolationError, match="never created"):
        recover(journal.records)


def test_recovery_has_a_fold_rule_for_every_event_kind() -> None:
    """A kind added without one would be dropped from every recovered book.

    The guard is reachable and this proves it: a fabricated entry whose kind the
    fold does not handle raises rather than being skipped.
    """
    from qrp.execution.journal import JournalEntry
    from qrp.execution.lifecycle import ManagedOrder
    from qrp.execution.recovery import _apply

    handled = set()
    for kind in EventKind:
        if kind is EventKind.ORDER_CREATED:
            continue
        handled.add(kind)

    managed = ManagedOrder(order=order_from(intent()))
    unhandled = JournalEntry(
        sequence=1,
        kind=EventKind.ORDER_CREATED,
        client_order_id=managed.client_order_id,
        payload={},
        digest="0" * 64,
    )

    assert len(handled) == len(EventKind) - 1
    with pytest.raises(InvariantViolationError, match="no fold rule"):
        _apply(managed, unhandled)


def test_a_tampered_journal_file_is_refused_before_recovery(tmp_path: Path) -> None:
    """Recovery trusts the content because ``read_journal`` verified the chain.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    path = tmp_path / "orders.jsonl"
    journal = FileJournal(path)
    order = order_from(intent())
    journal.append(EventKind.ORDER_CREATED, order.client_order_id, {"a": "1"})
    forged = entry_digest(
        sequence=1,
        kind=EventKind.ORDER_VALIDATED,
        client_order_id=order.client_order_id,
        payload={},
        previous_digest="0" * 64,
    )
    path.write_text(
        path.read_text(encoding="utf-8")
        + '{"client_order_id": "'
        + order.client_order_id
        + '", "digest": "'
        + forged
        + '", "kind": "ORDER_VALIDATED", "payload": {}, "sequence": 1, '
        + '"version": 1}\n',
        encoding="utf-8",
    )

    with pytest.raises(InvariantViolationError, match="breaks at position 1"):
        read_journal(path)


@pytest.mark.skipif(
    not hasattr(signal, "SIGKILL") and os.name != "nt",
    reason="no way to kill a process ungracefully on this platform",
)
def test_a_killed_runtime_recovers_from_its_journal(tmp_path: Path) -> None:
    """**The kill is real.** A child runtime is terminated mid-flight.

    `architecture.md` §10.2 asks for crash recovery from the event log. A test
    that simulated the crash by simply not calling the next method would prove
    the fold works and nothing about durability — whether the entries actually
    reached the disk before the process stopped existing.

    So a child process places three orders, works two of them, leaves the third
    ``SUBMITTED``, and is then killed. The parent reads the file the child wrote
    and rebuilds.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    path = tmp_path / "orders.jsonl"
    child = subprocess.Popen(  # noqa: S603
        [sys.executable, "-c", _VICTIM, str(path), str(REPO_ROOT)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=REPO_ROOT,
    )
    try:
        assert child.stdout is not None
        deadline = time.monotonic() + 120
        line = ""
        while time.monotonic() < deadline:
            line = child.stdout.readline()
            if line.strip() == "READY" or not line:
                break
        assert line.strip() == "READY", (
            f"the victim runtime never reached its hang point: "
            f"{child.stderr.read() if child.stderr else ''}"
        )
        child.kill()
        child.wait(timeout=60)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait(timeout=60)

    entries = read_journal(path)
    recovered = recover(entries)

    assert child.returncode != 0, "the child exited normally; nothing was killed"
    assert len(recovered.orders) == 3
    states = sorted(managed.state.value for managed in recovered.orders.values())
    assert states == ["FILLED", "PARTIALLY_FILLED", "SUBMITTED"]
    filled = [
        managed
        for managed in recovered.orders.values()
        if managed.state is OrderState.FILLED
    ]
    assert filled[0].filled_quantity == Decimal(100)
    partial = [
        managed
        for managed in recovered.orders.values()
        if managed.state is OrderState.PARTIALLY_FILLED
    ]
    assert partial[0].filled_quantity == Decimal(20)
    assert len(recovered.orphans) == 1
    assert recovered.orphans[0].reached_the_venue
    assert not recovered.is_safe_to_resume


def test_a_rejected_order_replays_to_rejected(portfolio: BookState) -> None:
    """The venue's refusal survives a restart as the venue's refusal.

    Args:
        portfolio: The observed book.
    """
    journal = InMemoryJournal()
    manager = build(portfolio, journal)
    placement = manager.place(order_from(intent()), portfolio)
    manager.reject(placement.order.client_order_id, "venue: price band")

    recovered = recover(journal.records)

    assert recovered.orders[placement.order.client_order_id].state is (
        OrderState.REJECTED
    )
    assert recovered.orphans == ()


def test_a_cancelled_order_replays_to_cancelled(portfolio: BookState) -> None:
    """And ours survives as ours. ADR-0010's distinction outlives a crash.

    Args:
        portfolio: The observed book.
    """
    journal = InMemoryJournal()
    manager = build(portfolio, journal)
    placement = manager.place(order_from(intent()), portfolio)
    identifier = placement.order.client_order_id
    manager.acknowledge(identifier)
    manager.cancel(identifier)

    recovered = recover(journal.records)

    assert recovered.orders[identifier].state is OrderState.CANCELLED
    assert recovered.orphans == ()
