"""An in-process durable log satisfying :class:`StreamTransport`.

**This is an adapter, not a test double.** It implements the whole transport
contract — append-only ordering, stable offsets, committed consumer positions,
replay from an arbitrary offset — so that everything above it (sequencing,
backpressure, gap detection, replay determinism) is exercised for real rather
than against a stub that agrees with whatever the caller expects.

Why it exists at all: `tech_stack.md` §3.15 approves Redpanda but names no Python
client, and §10 forbids adding one without justification. ADR-0015 requests that
selection. Until it is ratified, this transport keeps the ingestion path fully
testable, and because the seam is the Kafka wire protocol rather than a client
API, replacing it is a bounded swap with no change to
:class:`~qrp.core.ports.data.RealTimeDataPort`.

What it is not: durable across processes. Offsets and records live in memory, so
a restart loses them. That is the one respect in which it differs from Redpanda,
it is stated rather than hidden, and it is why the cross-process replay test in
``tests/data/realtime`` replays from a recorded stream file rather than from this
log.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field

from qrp.core.exceptions import InvariantViolationError
from qrp.data.realtime.transport.base import TransportError, TransportRecord


@dataclass(eq=False)
class LocalTransport:
    """An append-only in-process log with per-topic offsets.

    Attributes:
        topics: Records per topic, in append order. The list index *is* the
            offset, which is what makes replay from an offset a slice.
        committed: The committed consumer position per topic.
        closed: Whether the transport has been shut down. A consumer that reads a
            closed transport fails loudly; `architecture.md` §4.3 treats a
            silently-dead feed as the failure worth preventing.
    """

    topics: dict[str, list[TransportRecord]] = field(default_factory=dict)
    committed: dict[str, int] = field(default_factory=dict)
    closed: bool = False

    def publish(self, topic: str, record: TransportRecord) -> int:
        """Append a record, assigning it the next offset.

        The record's own ``offset`` is ignored and replaced: offsets are the log's
        to assign, and honouring a caller-supplied one would let two records claim
        the same position.

        Args:
            topic: The topic to append to.
            record: The record to append.

        Returns:
            The offset assigned.

        Raises:
            TransportError: If the transport is closed.
        """
        self._require_open()
        log = self.topics.setdefault(topic, [])
        offset = len(log)
        log.append(
            TransportRecord(
                topic=topic,
                offset=offset,
                sequence=record.sequence,
                venue_ts=record.venue_ts,
                payload=record.payload,
            )
        )
        return offset

    def consume(self, topic: str, from_offset: int | None) -> Iterator[TransportRecord]:
        """Read a topic forward from an offset.

        Args:
            topic: The topic to read.
            from_offset: Offset to start at, or ``None`` to resume from the
                committed position. Resuming from the committed position starts at
                the record **after** the last committed one, so a restart neither
                repeats nor skips.

        Returns:
            An iterator over records in offset order.

        Raises:
            TransportError: If the transport is closed or the topic is unknown.
            InvariantViolationError: If ``from_offset`` is negative.
        """
        self._require_open()
        if topic not in self.topics:
            raise TransportError(
                f"unknown topic {topic!r}; the transport holds "
                f"{sorted(self.topics)}. An unknown topic is reported rather than "
                f"treated as empty: silence and absence must not look alike."
            )
        if from_offset is not None and from_offset < 0:
            raise InvariantViolationError(
                f"from_offset must be non-negative; got {from_offset}"
            )
        start = from_offset if from_offset is not None else self._resume_offset(topic)
        return iter(self.topics[topic][start:])

    def commit(self, topic: str, offset: int) -> None:
        """Record consumer progress.

        Args:
            topic: The topic being consumed.
            offset: The offset processed up to and including.

        Raises:
            TransportError: If the transport is closed or the topic is unknown.
            InvariantViolationError: If the offset is negative or moves backwards.
                A backwards commit would silently re-deliver records already
                processed, which downstream is indistinguishable from duplicate
                market data.
        """
        self._require_open()
        if topic not in self.topics:
            raise TransportError(f"cannot commit an unknown topic {topic!r}")
        if offset < 0:
            raise InvariantViolationError(
                f"commit offset must be non-negative; got {offset}"
            )
        previous = self.committed.get(topic)
        if previous is not None and offset < previous:
            raise InvariantViolationError(
                f"commit offset moved backwards on {topic!r}: {previous} -> "
                f"{offset}. Consumer progress is monotone; a backwards commit "
                f"re-delivers records already processed."
            )
        self.committed[topic] = offset

    def committed_offset(self, topic: str) -> int | None:
        """Return the committed consumer position.

        Args:
            topic: The topic to query.

        Returns:
            The committed offset, or ``None`` if nothing has been committed.
        """
        return self.committed.get(topic)

    def close(self) -> None:
        """Shut the transport down.

        Subsequent reads and writes raise rather than returning empty, so a
        disconnect surfaces as a failure instead of as a feed that quietly stops
        producing.
        """
        self.closed = True

    def _resume_offset(self, topic: str) -> int:
        """Return the offset a resuming consumer should start at.

        Args:
            topic: The topic being resumed.

        Returns:
            One past the committed offset, or 0 if nothing has been committed.
        """
        committed = self.committed.get(topic)
        return 0 if committed is None else committed + 1

    def _require_open(self) -> None:
        """Reject any operation on a closed transport.

        Raises:
            TransportError: If :meth:`close` has been called.
        """
        if self.closed:
            raise TransportError(
                "transport is closed. A disconnected feed fails loudly rather "
                "than returning an empty stream, because an empty stream is "
                "indistinguishable from a quiet market (architecture.md 4.3)."
            )
