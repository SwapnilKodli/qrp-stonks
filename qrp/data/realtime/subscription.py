"""Streaming ingestion: receipt stamping, backpressure, and the port itself.

Implements :class:`~qrp.core.ports.data.RealTimeDataPort`.

**Knowability under streaming.** Real time is where the point-in-time law is
easiest to lose, because "now" feels self-evident. It is not. Every ingested
event carries two distinct instants:

``event_ts``
    The venue's timestamp — when the thing happened in the market.
``available_ts``
    When *this platform* received it, read from the injected ``Clock``.

The gap between them is network and broker latency, and it is **information, not
noise** (`skill.md` §8): a strategy could not have acted on a print until it
arrived, and a backtest that assumes zero receipt latency is optimistic in
exactly the regime where latency matters most. Collapsing the two — stamping
``available_ts`` from the venue's clock, or from ``datetime.now()`` — destroys
that information silently and makes replay non-deterministic.

**No wall clock anywhere in this module.** Receipt time comes from the injected
``Clock`` and nowhere else. That is what makes a recorded stream replay to
byte-identical output in another process.

**No transport type crosses the port.** ``TransportRecord``, offsets and payloads
stop here; consumers receive ``qrp.core`` events. Offsets are committed through
:meth:`RealTimeIngestor.commit` and never handed out, because a consumer that
could observe one would acquire a dependency on the log's identity.
"""

from __future__ import annotations

from collections import deque
from collections.abc import AsyncIterator, Iterator, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from qrp.config.settings import StreamOverflowPolicy
from qrp.core.bar import Bar
from qrp.core.clock import Clock
from qrp.core.event import Event, Timestamp
from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import Instrument
from qrp.core.logging import LoggerPort, LogLevel, LogRecord
from qrp.core.money import Money
from qrp.data.historical.audit import Lineage
from qrp.data.realtime.transport.base import StreamTransport, TransportRecord


class EventDecoder(Protocol):
    """Turns a wire record into a ``qrp.core`` event.

    Separated from the ingestor because payload shape is a property of the *feed*,
    not of the platform: a Databento DBN record, a venue's JSON tick and a
    vendor's bar all reach the same port through different decoders. Keeping the
    schema here means adding a feed is a new decoder, never an edit to the
    ingestion path.
    """

    def decode(self, record: TransportRecord, available_ts: Timestamp) -> Event:
        """Decode one record.

        Args:
            record: The wire record.
            available_ts: Receipt instant, supplied by the ingestor from the
                injected ``Clock``. A decoder must never read a clock itself.

        Returns:
            A normalised event.

        Raises:
            InvariantViolationError: If the payload cannot be decoded.
        """
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class BarDecoder:
    """Decodes OHLCV payloads into :class:`~qrp.core.bar.Bar`.

    Attributes:
        instrument: The instrument every record on this stream describes.
    """

    instrument: Instrument

    def decode(self, record: TransportRecord, available_ts: Timestamp) -> Event:
        """Decode one OHLCV payload.

        Args:
            record: The wire record. ``venue_ts`` becomes ``event_ts``.
            available_ts: Receipt instant from the injected ``Clock``.

        Returns:
            A validated bar.

        Raises:
            InvariantViolationError: If a required field is missing or is not an
                exact decimal string. Prices arrive as strings and are parsed as
                ``Decimal``: a float would already have lost precision by the time
                it reached this line.
        """
        return Bar(
            event_ts=record.venue_ts,
            available_ts=available_ts,
            instrument=self.instrument,
            open=self._money(record.payload, "open"),
            high=self._money(record.payload, "high"),
            low=self._money(record.payload, "low"),
            close=self._money(record.payload, "close"),
            volume=_exact(record.payload, "volume"),
        )

    def _money(self, payload: Mapping[str, object], name: str) -> Money:
        """Read one price field as :class:`~qrp.core.money.Money`.

        Args:
            payload: The record payload.
            name: The field to read.

        Returns:
            The parsed price in the instrument's currency.

        Raises:
            InvariantViolationError: If the field is absent or unparseable.
        """
        return Money(amount=_exact(payload, name), currency=self.instrument.currency)


def _exact(payload: Mapping[str, object], name: str) -> Decimal:
    """Read a payload field as an exact decimal.

    Args:
        payload: The record payload.
        name: The field to read.

    Returns:
        The parsed value.

    Raises:
        InvariantViolationError: If the field is absent, or is a float, or cannot
            be parsed exactly.
    """
    if name not in payload:
        raise InvariantViolationError(
            f"stream payload is missing required field {name!r}; got {sorted(payload)}"
        )
    value = payload[name]
    if isinstance(value, float):
        raise InvariantViolationError(
            f"stream payload field {name!r} arrived as float {value!r}. Prices and "
            f"quantities cross the wire as strings; a float has already lost "
            f"precision by the time it reaches this line."
        )
    if isinstance(value, Decimal):
        return value
    if isinstance(value, str | int):
        return Decimal(value)
    raise InvariantViolationError(
        f"stream payload field {name!r} must be a decimal string or integer; got "
        f"{type(value).__name__}"
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class StreamConfig:
    """Ingestion policy for one stream.

    A local value object rather than the Pydantic settings model, following the
    ``StoreLocation`` precedent from roadmap.md P2.1: the composition root reads
    :class:`~qrp.config.settings.RealTimeSettings` and builds this, so the adapter
    never depends on the settings library.

    Attributes:
        queue_capacity: Bound on the ingestion queue. Strictly positive.
        overflow_policy: What happens when a burst exceeds the bound.

    Raises:
        InvariantViolationError: If the capacity is not strictly positive.
    """

    queue_capacity: int
    overflow_policy: StreamOverflowPolicy = StreamOverflowPolicy.BLOCK

    def __post_init__(self) -> None:
        """Reject a non-positive capacity.

        Raises:
            InvariantViolationError: If the capacity is not strictly positive. A
                capacity of zero would accept nothing; a negative one is
                meaningless. Neither may be silently coerced into "unbounded".
        """
        if self.queue_capacity <= 0:
            raise InvariantViolationError(
                f"queue_capacity must be strictly positive; got "
                f"{self.queue_capacity}. There is no unbounded setting: an "
                f"unbounded queue is an out-of-memory failure waiting for a "
                f"volatile day (architecture.md 4.3)."
            )


@dataclass(eq=False)
class BoundedEventQueue:
    """A fixed-capacity buffer with an explicit, non-negotiable bound.

    Attributes:
        capacity: Maximum events held at once.
        buffer: Events awaiting a consumer, in arrival order.
        dropped: How many events the overflow policy discarded. Non-zero only
            under :attr:`~qrp.config.settings.StreamOverflowPolicy.DROP_NEWEST`,
            and always reported — a drop is a gap the platform caused, and it is
            recorded exactly as loudly as one the venue caused.
    """

    capacity: int
    buffer: deque[Event] = field(default_factory=deque)
    dropped: int = 0

    @property
    def is_full(self) -> bool:
        """Whether the buffer has reached capacity."""
        return len(self.buffer) >= self.capacity

    def offer(self, event: Event) -> bool:
        """Add an event if there is room.

        Args:
            event: The event to buffer.

        Returns:
            ``True`` if buffered, ``False`` if the buffer was full. The caller
            decides what a refusal means; this class never drops silently.
        """
        if self.is_full:
            return False
        self.buffer.append(event)
        return True

    def drain(self) -> Iterator[Event]:
        """Yield and remove every buffered event, in arrival order.

        Returns:
            An iterator over the buffered events.
        """
        while self.buffer:
            yield self.buffer.popleft()


@dataclass(frozen=True, slots=True, kw_only=True)
class RealTimeIngestor:
    """The :class:`~qrp.core.ports.data.RealTimeDataPort` implementation.

    Attributes:
        transport: The durable log behind the port. Its types never escape.
        decoder: Turns wire records into ``qrp.core`` events.
        clock: Source of receipt time. The only time source in this module.
        config: Queue bound and overflow policy.
        logger: Sink for structured ingestion records.
        lineage: Run identity stamped on every log line.
    """

    transport: StreamTransport
    decoder: EventDecoder
    clock: Clock
    config: StreamConfig
    logger: LoggerPort
    lineage: Lineage

    def stream(self, topic: str, from_offset: int | None) -> AsyncIterator[Event]:
        """Consume a durable topic from an offset.

        Args:
            topic: The durable log topic.
            from_offset: Offset to resume from, or ``None`` to resume from the
                committed consumer position.

        Returns:
            An async iterator of normalised events, each stamped with the receipt
            instant read from the injected ``Clock``.
        """
        return self._stream(topic, from_offset)

    def commit(self, topic: str, offset: int) -> None:
        """Record consumer progress so a restart resumes without a gap.

        Args:
            topic: The durable log topic.
            offset: The offset processed up to and including.
        """
        self.transport.commit(topic, offset)

    def receive(self, topic: str, from_offset: int | None) -> tuple[Event, ...]:
        """Consume a topic synchronously, applying the same policies.

        The pull-based sibling of :meth:`stream`, for callers that are not
        driving an event loop — the recorder and the benchmark suite among them.
        It shares one implementation with :meth:`stream`, so the backpressure and
        receipt-stamping behaviour a test observes here is the behaviour the
        async path has.

        Args:
            topic: The durable log topic.
            from_offset: Offset to resume from, or ``None`` for the committed
                position.

        Returns:
            Every event that survived the overflow policy, in arrival order.
        """
        return tuple(self._pump(topic, from_offset))

    async def _stream(
        self, topic: str, from_offset: int | None
    ) -> AsyncIterator[Event]:
        """Yield decoded events as they are read.

        Args:
            topic: The durable log topic.
            from_offset: Offset to resume from.

        Returns:
            An async iterator of events.
        """
        for event in self._pump(topic, from_offset):
            yield event

    def _pump(self, topic: str, from_offset: int | None) -> Iterator[Event]:
        """Read, decode, buffer and release events under the overflow policy.

        Backpressure is expressed by *construction*: the transport is read only
        when the bounded queue has room, so a consumer that stops consuming stops
        the read. Under
        :attr:`~qrp.config.settings.StreamOverflowPolicy.DROP_NEWEST` the read
        continues and the excess is discarded with an alert.

        Args:
            topic: The durable log topic.
            from_offset: Offset to resume from.

        Returns:
            An iterator over released events.
        """
        queue = BoundedEventQueue(capacity=self.config.queue_capacity)
        blocking = self.config.overflow_policy is StreamOverflowPolicy.BLOCK

        for record in self.transport.consume(topic, from_offset):
            event = self.decoder.decode(record, self.clock.now())
            if queue.offer(event):
                continue
            if blocking:
                yield from queue.drain()
                queue.offer(event)
            else:
                queue.dropped += 1
                self._log_overflow(topic, queue.dropped)
        yield from queue.drain()

    def _log_overflow(self, topic: str, dropped: int) -> None:
        """Alert on an event discarded by the overflow policy.

        Args:
            topic: The topic that overflowed.
            dropped: How many events have been dropped on this pass.
        """
        self.logger.emit(
            LogRecord(
                timestamp=self.clock.now(),
                level=LogLevel.WARNING,
                service="qrp.data.realtime",
                event="realtime.queue_overflow",
                run_id=self.lineage.run_id,
                config_hash=self.lineage.config_hash,
                correlation_id=self.lineage.correlation_id,
                fields={
                    "topic": topic,
                    "capacity": self.config.queue_capacity,
                    "dropped": dropped,
                    "policy": self.config.overflow_policy.value,
                    "repaired": False,
                },
            )
        )
