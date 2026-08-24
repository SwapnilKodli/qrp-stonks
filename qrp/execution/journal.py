"""The append-only event log crash recovery rebuilds from.

`architecture.md` §10.2: *"crash recovery from the event log; orphaned-order
detection"*. This is that log — append-only, hash-chained, and versioned, with
the same construction :class:`~qrp.risk.kill_switch.TransitionLog` and
:class:`~qrp.optimization.trials.TrialLedger` use, for the same reason.

**Append is the only mutator.** There is no ``amend``, no ``delete`` and no
``truncate``; :attr:`Journal.records` hands back a tuple, so a caller cannot write
through it. :meth:`Journal.verify` re-derives every digest, so an entry edited
through the backing store breaks the chain at that position and at every position
after it.

The log is the log, and the FSM is the FSM
--------------------------------------------

ADR-0010 draws that line explicitly — *"encoding it as a transition invites the
FSM to be treated as an event log, which it is not. The event log is the event
log."* So this module records **what happened**, including things the FSM does
not represent: each individual partial fill lands here as its own entry even
though only the first of them changes state.

What is durable, and what that is not
--------------------------------------

:class:`FileJournal` appends one JSON object per line to a path the **caller
supplies**. There is no fixed location, no fixed filename, and no migration: the
format is self-describing, carries :data:`JOURNAL_VERSION`, and a file written
under a version this build does not know is refused rather than guessed at.

That said — **this is durable data with a shape**, and `governance.md` §4.2's
standing rule makes *"any schema or stored-data migration"* Tier 3 regardless of
size. Whether a runtime's own append-only log falls under that rule is the
Founder's reading to make, not this milestone's; it is **reported** in
``docs/execution.md`` and no record has been opened. Nothing here writes to a
database, and ``migrations/`` is untouched.

Recovery is a pure fold
-----------------------

:func:`~qrp.execution.recovery.recover` replays the entries in order and rebuilds
the order book. No clock is read, no id is minted, and nothing is re-submitted —
replaying a journal twice yields the identical book, which is what makes recovery
safe to run on every start rather than only after a crash.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final, Protocol

from qrp.core.exceptions import InvariantViolationError

#: Field separator for the digest preimage. ASCII unit separator: it cannot occur
#: in a rendered field, so two different entries cannot collapse to one preimage.
_FIELD_SEPARATOR: Final = "\x1f"

#: What the first entry chains onto. Sixty-four zeros — a digest no content can
#: produce, so an empty journal is distinguishable from one whose first entry was
#: removed.
GENESIS_DIGEST: Final = "0" * 64

#: The record format's version. Bumped when the **shape** of an entry changes, so
#: a reader can tell a shape change from a content change, and so a file written
#: by a build that knew a different shape is refused rather than misread.
JOURNAL_VERSION: Final = 1


class EventKind(StrEnum):
    """What happened to an order.

    Deliberately **not** the same set as
    :class:`~qrp.core.order.OrderState`. The log records events; the FSM records
    states, and ADR-0010 keeps the two apart. ``FILL_APPLIED`` is the clearest
    case: many of them occur while the state stays at ``PARTIALLY_FILLED``.
    """

    #: An order was constructed and journalled before anything was attempted.
    ORDER_CREATED = "ORDER_CREATED"

    #: Pre-submit validation passed.
    ORDER_VALIDATED = "ORDER_VALIDATED"

    #: The Risk Engine approved it.
    RISK_APPROVED = "RISK_APPROVED"

    #: The Risk Engine refused it. **Ours, not the venue's.**
    RISK_VETOED = "RISK_VETOED"

    #: Handed to the execution port.
    ORDER_SUBMITTED = "ORDER_SUBMITTED"

    #: The venue acknowledged it.
    ORDER_ACKED = "ORDER_ACKED"

    #: An execution report. One entry per fill, however many there are.
    FILL_APPLIED = "FILL_APPLIED"

    #: The venue declined it. **Theirs, not ours.**
    ORDER_REJECTED = "ORDER_REJECTED"

    #: Cancelled after acknowledgement.
    ORDER_CANCELLED = "ORDER_CANCELLED"


def entry_digest(
    *,
    sequence: int,
    kind: EventKind,
    client_order_id: str,
    payload: Mapping[str, str],
    previous_digest: str,
) -> str:
    """Return the chain digest for one entry.

    A pure function of the content and the predecessor's digest: no clock, no
    randomness, no process-local state, and **not** the built-in ``hash``, whose
    string seed is randomised per process. Payload keys are sorted, so an entry
    built from a mapping assembled in a different order still hashes the same —
    the ordering lesson P8.1d recorded.

    Args:
        sequence: Position in the chain, from zero.
        kind: What happened.
        client_order_id: Which order it happened to.
        payload: Event-specific fields, as exact strings.
        previous_digest: The preceding entry's digest.

    Returns:
        A hexadecimal SHA-256 digest.
    """
    preimage = _FIELD_SEPARATOR.join(
        (
            str(JOURNAL_VERSION),
            str(sequence),
            kind.value,
            client_order_id,
            *(f"{name}={payload[name]}" for name in sorted(payload)),
            previous_digest,
        )
    )
    return hashlib.sha256(preimage.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class JournalEntry:
    """One thing that happened, and its link in the chain.

    Attributes:
        sequence: Position in the journal, from zero.
        kind: What happened.
        client_order_id: Which order it happened to.
        payload: Event-specific fields, as exact strings. Strings rather than
            richer types for the reason
            :class:`~qrp.backtesting.golden.ReferenceRow` uses them: the durable
            form is text, and a value that round-trips through a float is not
            recorded.
        digest: This entry's chain digest.
    """

    sequence: int
    kind: EventKind
    client_order_id: str
    payload: Mapping[str, str]
    digest: str

    def as_json(self) -> str:
        """Render the entry as one line of JSON.

        Keys are sorted so the rendering is a function of content alone.

        Returns:
            A single line, without its terminator.
        """
        return json.dumps(
            {
                "version": JOURNAL_VERSION,
                "sequence": self.sequence,
                "kind": self.kind.value,
                "client_order_id": self.client_order_id,
                "payload": dict(sorted(self.payload.items())),
                "digest": self.digest,
            },
            sort_keys=True,
        )


class Journal(Protocol):
    """Where the runtime writes what it did, before it does the next thing.

    Two implementations, and the difference is durability alone:
    :class:`InMemoryJournal` for a process that does not need to survive itself,
    and :class:`FileJournal` for one that does.
    """

    def append(
        self, kind: EventKind, client_order_id: str, payload: Mapping[str, str]
    ) -> JournalEntry:
        """Record one event.

        Args:
            kind: What happened.
            client_order_id: Which order it happened to.
            payload: Event-specific fields.

        Returns:
            The appended entry.
        """
        ...

    @property
    def records(self) -> tuple[JournalEntry, ...]:
        """Return every entry, oldest first.

        Returns:
            The chain.
        """
        ...


class InMemoryJournal:
    """An append-only journal that does not outlive its process.

    Correct for a backtest, for a test, and for any run whose failure mode is
    "start again". **Not** correct for anything that must recover: use
    :class:`FileJournal` there, and note that `architecture.md` §10.2's recovery
    requirement is about surviving a crash rather than surviving a call.
    """

    __slots__ = ("_records",)

    def __init__(self) -> None:
        """Start an empty chain anchored at :data:`GENESIS_DIGEST`."""
        self._records: list[JournalEntry] = []

    def __len__(self) -> int:
        """Return how many entries the journal holds.

        Returns:
            The chain length.
        """
        return len(self._records)

    def __iter__(self) -> Iterator[JournalEntry]:
        """Iterate the entries in append order.

        Yields:
            Each entry, oldest first.
        """
        return iter(self._records)

    @property
    def records(self) -> tuple[JournalEntry, ...]:
        """Return every entry, oldest first.

        A ``tuple``, not the backing list: a caller holding one cannot append,
        replace or delete through the value it is handed.

        Returns:
            The chain.
        """
        return tuple(self._records)

    @property
    def head_digest(self) -> str:
        """Return the digest the next entry will chain onto.

        Returns:
            The last entry's digest, or :data:`GENESIS_DIGEST` when empty.
        """
        return self._records[-1].digest if self._records else GENESIS_DIGEST

    def append(
        self, kind: EventKind, client_order_id: str, payload: Mapping[str, str]
    ) -> JournalEntry:
        """Record one event.

        Args:
            kind: What happened.
            client_order_id: Which order it happened to.
            payload: Event-specific fields.

        Returns:
            The appended entry.
        """
        sequence = len(self._records)
        entry = JournalEntry(
            sequence=sequence,
            kind=kind,
            client_order_id=client_order_id,
            payload=dict(payload),
            digest=entry_digest(
                sequence=sequence,
                kind=kind,
                client_order_id=client_order_id,
                payload=payload,
                previous_digest=self.head_digest,
            ),
        )
        self._records.append(entry)
        return entry


class FileJournal:
    """An append-only journal on disk, at a path the caller chooses.

    Each entry is appended and **flushed to the operating system before the call
    returns**, because the whole point is to survive the process. The runtime's
    ordering rule follows from that: *journal first, then act*. A crash between
    the write and the action leaves an entry describing something that did not
    happen, which recovery can detect; a crash between the action and the write
    leaves an action nothing recorded, which it cannot.

    Attributes:
        path: Where the journal lives. No default: a runtime log that lands
            somewhere nobody chose is a log nobody finds.
    """

    __slots__ = ("_records", "path")

    def __init__(self, path: Path) -> None:
        """Open a journal, replaying any entries already at the path.

        Args:
            path: The journal file. Created on first append if absent.

        Raises:
            InvariantViolationError: If the existing file was written under a
                different :data:`JOURNAL_VERSION`, or if its chain does not
                verify.
        """
        self.path = path
        self._records: list[JournalEntry] = list(read_journal(path))

    def __len__(self) -> int:
        """Return how many entries the journal holds.

        Returns:
            The chain length.
        """
        return len(self._records)

    def __iter__(self) -> Iterator[JournalEntry]:
        """Iterate the entries in append order.

        Yields:
            Each entry, oldest first.
        """
        return iter(self._records)

    @property
    def records(self) -> tuple[JournalEntry, ...]:
        """Return every entry, oldest first.

        Returns:
            The chain.
        """
        return tuple(self._records)

    @property
    def head_digest(self) -> str:
        """Return the digest the next entry will chain onto.

        Returns:
            The last entry's digest, or :data:`GENESIS_DIGEST` when empty.
        """
        return self._records[-1].digest if self._records else GENESIS_DIGEST

    def append(
        self, kind: EventKind, client_order_id: str, payload: Mapping[str, str]
    ) -> JournalEntry:
        """Record one event and flush it before returning.

        Args:
            kind: What happened.
            client_order_id: Which order it happened to.
            payload: Event-specific fields.

        Returns:
            The appended entry.
        """
        sequence = len(self._records)
        entry = JournalEntry(
            sequence=sequence,
            kind=kind,
            client_order_id=client_order_id,
            payload=dict(payload),
            digest=entry_digest(
                sequence=sequence,
                kind=kind,
                client_order_id=client_order_id,
                payload=payload,
                previous_digest=self.head_digest,
            ),
        )
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(entry.as_json() + "\n")
            handle.flush()
        self._records.append(entry)
        return entry


def read_journal(path: Path) -> tuple[JournalEntry, ...]:
    """Read a journal file and verify its chain.

    Args:
        path: The journal file. A missing file is an empty journal, not an error:
            the first start of a runtime has nothing to recover.

    Returns:
        The entries, oldest first.

    Raises:
        InvariantViolationError: If the file was written under a different
            :data:`JOURNAL_VERSION`, if a line is not a well-formed entry, or if
            the chain does not verify.
    """
    if not path.exists():
        return ()
    entries: list[JournalEntry] = []
    previous = GENESIS_DIGEST
    for position, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("version") != JOURNAL_VERSION:
            raise InvariantViolationError(
                f"{path} line {position} was written under journal version "
                f"{row.get('version')!r} and this build reads version "
                f"{JOURNAL_VERSION}. The record shape may differ, and guessing at "
                f"it would rebuild an order book from fields that mean something "
                f"else. Refusing is the recoverable outcome."
            )
        entry = JournalEntry(
            sequence=row["sequence"],
            kind=EventKind(row["kind"]),
            client_order_id=row["client_order_id"],
            payload=dict(row["payload"]),
            digest=row["digest"],
        )
        expected = entry_digest(
            sequence=entry.sequence,
            kind=entry.kind,
            client_order_id=entry.client_order_id,
            payload=entry.payload,
            previous_digest=previous,
        )
        if entry.digest != expected or entry.sequence != position:
            raise InvariantViolationError(
                f"the journal chain in {path} breaks at position {position} "
                f"(order {entry.client_order_id}, {entry.kind.value}): the "
                f"recorded digest {entry.digest} is not the digest of this "
                f"content chained onto {previous}. An edited, reordered or "
                f"partially-deleted log does not describe what the runtime did, "
                f"and a book recovered from it would be confidently wrong."
            )
        previous = entry.digest
        entries.append(entry)
    return tuple(entries)
