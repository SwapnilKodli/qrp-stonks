"""The transport seam: what a durable log looks like from inside the platform.

`tech_stack.md` §3.15 selects Redpanda "for operational simplicity and Kafka-API
reversibility, not latency claims", and names the Kafka wire protocol as *the
streaming seam*. This module is that seam expressed in code: a Protocol narrow
enough that a Kafka-API client, a local in-process log, or a future replacement
all satisfy it, and narrow enough that swapping one for another cannot reach
:class:`~qrp.core.ports.data.RealTimeDataPort`.

**No type declared here crosses the port boundary.** ``TransportRecord`` is a wire
record — an offset, a sequence number, an opaque payload. It is normalised into a
``qrp.core`` event before any consumer sees it, exactly as ArcticDB's types are
confined behind the historical store at roadmap.md P2.1. A consumer that could
observe an offset would acquire a dependency on the log's identity, and swapping
the transport would then be a domain change rather than an adapter change.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError, QRPError


class TransportError(QRPError):
    """A durable-log transport failed.

    Raised rather than swallowed. `architecture.md` §4.3 names reconnect storms as
    a failure mode of this module; the mitigation belongs to the operator and to
    the log's own replay, not to a silent retry loop that turns a broken feed into
    a quiet one.
    """


@dataclass(frozen=True, slots=True, kw_only=True)
class TransportRecord:
    """One record as the durable log holds it, before normalisation.

    Attributes:
        topic: The durable log topic the record was read from.
        offset: The log's own position. Monotone within a topic and owned by the
            transport — the platform commits it, and never interprets it as time.
        sequence: The **venue's** sequence number for the stream, where the source
            provides one. Distinct from ``offset``: a gap in ``sequence`` means
            the venue emitted something we never received, whereas a gap in
            ``offset`` would mean the log lost a record. ``None`` when the source
            does not sequence its output.
        venue_ts: When the venue says the event occurred — valid time. Never the
            time we received it.
        payload: The record body, as an opaque mapping. Normalisation into a
            ``qrp.core`` event happens above this layer.

    Raises:
        InvariantViolationError: If the offset is negative or ``venue_ts`` is not
            timezone-aware UTC.
    """

    topic: str
    offset: int
    sequence: int | None
    venue_ts: Timestamp
    payload: Mapping[str, object]

    def __post_init__(self) -> None:
        """Validate the offset and the venue timestamp.

        Raises:
            InvariantViolationError: If the offset is negative or the timestamp is
                naive.
        """
        if self.offset < 0:
            raise InvariantViolationError(
                f"transport offset must be non-negative; got {self.offset}"
            )
        require_utc(self.venue_ts, "venue_ts")


@runtime_checkable
class StreamTransport(Protocol):
    """A durable, replayable, offset-addressed log.

    Deliberately smaller than the Kafka client surface it will eventually wrap:
    consumer groups, partitions, rebalancing and compaction are all real Kafka
    concepts that no caller in this platform needs to name. Keeping them out is
    what makes the eventual Redpanda adapter a bounded swap.

    ``runtime_checkable`` so the integration suite can assert that the seam a
    Redpanda adapter must satisfy is the one actually in place — the evidence
    ADR-0015 rests on when it claims the swap is bounded.
    """

    def publish(self, topic: str, record: TransportRecord) -> int:
        """Append a record to a topic.

        Args:
            topic: The topic to append to.
            record: The record to append.

        Returns:
            The offset the record was written at.

        Raises:
            TransportError: If the append fails.
        """
        ...

    def consume(self, topic: str, from_offset: int | None) -> Iterator[TransportRecord]:
        """Read a topic forward from an offset.

        Args:
            topic: The topic to read.
            from_offset: Offset to resume from, or ``None`` to resume from the
                committed consumer position.

        Returns:
            An iterator over records in offset order.

        Raises:
            TransportError: If the topic cannot be read.
        """
        ...

    def commit(self, topic: str, offset: int) -> None:
        """Record consumer progress so a restart resumes without a gap.

        Args:
            topic: The topic being consumed.
            offset: The offset processed up to and including.

        Raises:
            TransportError: If the commit fails.
        """
        ...

    def committed_offset(self, topic: str) -> int | None:
        """Return the committed consumer position for a topic.

        Args:
            topic: The topic to query.

        Returns:
            The committed offset, or ``None`` if nothing has been committed.
        """
        ...
