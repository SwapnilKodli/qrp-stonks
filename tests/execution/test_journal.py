"""The event log: append-only, hash-chained, versioned, and durable when asked."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.execution import (
    GENESIS_DIGEST,
    JOURNAL_VERSION,
    EventKind,
    FileJournal,
    InMemoryJournal,
    JournalEntry,
    entry_digest,
    read_journal,
)


def test_the_first_entry_chains_onto_the_genesis_digest() -> None:
    """An empty log is distinguishable from one whose first entry was removed."""
    journal = InMemoryJournal()

    assert journal.head_digest == GENESIS_DIGEST
    entry = journal.append(EventKind.ORDER_CREATED, "a" * 64, {"quantity": "10"})
    assert entry.digest != GENESIS_DIGEST
    assert journal.head_digest == entry.digest


def test_the_digest_is_content_derived_not_process_derived() -> None:
    """Not the built-in ``hash``, whose string seed is randomised per process."""
    one = InMemoryJournal()
    two = InMemoryJournal()
    one.append(EventKind.ORDER_ACKED, "b" * 64, {})
    two.append(EventKind.ORDER_ACKED, "b" * 64, {})

    assert one.records[0].digest == two.records[0].digest


def test_payload_key_order_does_not_move_the_digest() -> None:
    """The ordering lesson P8.1d recorded, applied to the log."""
    forward = entry_digest(
        sequence=0,
        kind=EventKind.FILL_APPLIED,
        client_order_id="c" * 64,
        payload={"quantity": "5", "venue": "X"},
        previous_digest=GENESIS_DIGEST,
    )
    backward = entry_digest(
        sequence=0,
        kind=EventKind.FILL_APPLIED,
        client_order_id="c" * 64,
        payload={"venue": "X", "quantity": "5"},
        previous_digest=GENESIS_DIGEST,
    )

    assert forward == backward


def test_the_records_view_cannot_be_written_through() -> None:
    """Append is the only mutator, and the view is a tuple."""
    journal = InMemoryJournal()
    journal.append(EventKind.ORDER_CREATED, "d" * 64, {})

    assert isinstance(journal.records, tuple)
    for name in ("amend", "delete", "truncate", "drop", "clear"):
        assert not hasattr(journal, name)
        assert not hasattr(FileJournal, name)


def test_a_file_journal_survives_the_object_that_wrote_it(tmp_path: Path) -> None:
    """Which is the only reason to prefer it over the in-memory one.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    path = tmp_path / "orders.jsonl"
    first = FileJournal(path)
    first.append(EventKind.ORDER_CREATED, "e" * 64, {"quantity": "10"})
    first.append(EventKind.ORDER_VALIDATED, "e" * 64, {})

    reopened = FileJournal(path)

    assert len(reopened) == 2
    assert reopened.records == first.records
    assert reopened.head_digest == first.head_digest


def test_a_reopened_journal_continues_the_same_chain(tmp_path: Path) -> None:
    """A restart must not begin a second chain beside the first.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    path = tmp_path / "orders.jsonl"
    FileJournal(path).append(EventKind.ORDER_CREATED, "f" * 64, {})
    reopened = FileJournal(path)

    entry = reopened.append(EventKind.ORDER_VALIDATED, "f" * 64, {})

    assert entry.sequence == 1
    assert read_journal(path)[1] == entry


def test_a_missing_file_is_an_empty_journal_not_an_error(tmp_path: Path) -> None:
    """The first start of a runtime has nothing to recover.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    assert read_journal(tmp_path / "never-written.jsonl") == ()


def test_an_edited_entry_breaks_the_chain(tmp_path: Path) -> None:
    """The detective half: a rewritten quantity no longer hashes to its digest.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    path = tmp_path / "orders.jsonl"
    journal = FileJournal(path)
    journal.append(EventKind.ORDER_CREATED, "a" * 64, {"quantity": "10"})
    journal.append(EventKind.FILL_APPLIED, "a" * 64, {"quantity": "10"})
    lines = path.read_text(encoding="utf-8").splitlines()
    row = json.loads(lines[1])
    row["payload"]["quantity"] = "1000"
    lines[1] = json.dumps(row, sort_keys=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    with pytest.raises(
        InvariantViolationError, match=r"chain in .* breaks at position 1"
    ):
        read_journal(path)


def test_a_deleted_entry_breaks_the_chain(tmp_path: Path) -> None:
    """Removing the middle of a log is how an inconvenient event disappears.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    path = tmp_path / "orders.jsonl"
    journal = FileJournal(path)
    for kind in (
        EventKind.ORDER_CREATED,
        EventKind.ORDER_VALIDATED,
        EventKind.RISK_APPROVED,
    ):
        journal.append(kind, "a" * 64, {})
    lines = path.read_text(encoding="utf-8").splitlines()
    path.write_text("\n".join([lines[0], lines[2]]) + "\n", encoding="utf-8")

    with pytest.raises(InvariantViolationError, match="breaks at position 1"):
        read_journal(path)


def test_a_journal_from_another_version_is_refused(tmp_path: Path) -> None:
    """Guessing at a different record shape rebuilds a book from wrong fields.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    path = tmp_path / "orders.jsonl"
    path.write_text(
        json.dumps(
            {
                "version": JOURNAL_VERSION + 1,
                "sequence": 0,
                "kind": "ORDER_CREATED",
                "client_order_id": "a" * 64,
                "payload": {},
                "digest": "0" * 64,
            },
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )

    with pytest.raises(InvariantViolationError, match="journal version"):
        read_journal(path)


def test_a_blank_line_is_tolerated(tmp_path: Path) -> None:
    """A trailing newline is not a corrupt entry.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    path = tmp_path / "orders.jsonl"
    FileJournal(path).append(EventKind.ORDER_CREATED, "a" * 64, {})
    path.write_text(path.read_text(encoding="utf-8") + "\n\n", encoding="utf-8")

    assert len(read_journal(path)) == 1


def test_an_entry_renders_to_one_sorted_json_line() -> None:
    """The durable form is a function of content alone."""
    entry = InMemoryJournal().append(
        EventKind.FILL_APPLIED, "a" * 64, {"quantity": "5"}
    )
    row = json.loads(entry.as_json())

    assert "\n" not in entry.as_json()
    assert row["version"] == JOURNAL_VERSION
    assert list(row) == sorted(row)


def test_a_hand_built_entry_with_the_wrong_sequence_is_refused(
    tmp_path: Path,
) -> None:
    """Position and recorded sequence must agree, or the log is not the run.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    path = tmp_path / "orders.jsonl"
    fabricated = JournalEntry(
        sequence=7,
        kind=EventKind.ORDER_CREATED,
        client_order_id="a" * 64,
        payload={},
        digest=entry_digest(
            sequence=7,
            kind=EventKind.ORDER_CREATED,
            client_order_id="a" * 64,
            payload={},
            previous_digest=GENESIS_DIGEST,
        ),
    )
    path.write_text(fabricated.as_json() + "\n", encoding="utf-8")

    with pytest.raises(InvariantViolationError, match="breaks at position 0"):
        read_journal(path)


def test_every_event_kind_is_distinguishable_at_the_string_level() -> None:
    """CLAUDE.md defect #13: a ``StrEnum`` member that shadows another is silent.

    Two members with the same value compare equal, and the second becomes an
    alias reachable only by the first's name — so a journal would record one
    event under another's label and nothing would raise.
    """
    values = [member.value for member in EventKind]
    names = [member.name for member in EventKind]

    assert len(set(values)) == len(values), values
    assert len(set(names)) == len(names)
    assert set(values) == set(names), "a value that differs from its name invites drift"
    assert len(EventKind.__members__) == len(list(EventKind)), (
        "an aliased member is reachable by name and invisible to iteration"
    )


def test_the_journal_entry_is_frozen() -> None:
    """A record that can be edited in place is not a record."""
    entry = InMemoryJournal().append(EventKind.ORDER_ACKED, "a" * 64, {})
    assign = setattr

    with pytest.raises(dataclasses.FrozenInstanceError):
        assign(entry, "kind", EventKind.ORDER_REJECTED)


def test_both_journals_report_their_length_and_iterate(tmp_path: Path) -> None:
    """The two implementations differ in durability and in nothing else.

    Args:
        tmp_path: Pytest's temporary directory.
    """
    memory = InMemoryJournal()
    disk = FileJournal(tmp_path / "orders.jsonl")
    for journal in (memory, disk):
        journal.append(EventKind.ORDER_CREATED, "a" * 64, {})
        journal.append(EventKind.ORDER_VALIDATED, "a" * 64, {})

    assert len(memory) == len(disk) == 2
    assert [entry.kind for entry in memory] == [entry.kind for entry in disk]
    assert list(memory) == list(memory.records)
    assert list(disk) == list(disk.records)
