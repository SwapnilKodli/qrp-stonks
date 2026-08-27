"""Fixtures for the real-time suite.

Two things are deliberate throughout.

**Receipt time is driven, never observed.** The clock here is a
:class:`~tests.conftest.FakeClock` that advances only when a test says so, so
``available_ts`` is a value the test chose rather than whatever the wall clock
happened to read. `contributing.md` §17 gives flaky tests zero tolerance, and a
streaming test that sleeps is a flaky test with extra steps.

**Venue time and receipt time are set independently.** :func:`wire_record` takes
both, because the whole knowability model rests on their being different: a bar
printed at 09:30 and received at 09:30.4 is one fact with two instants, and any
fixture that derives one from the other cannot express the case where they
diverge.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import pytest

from qrp.core.event import Event, Timestamp
from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency
from qrp.data.historical.audit import Lineage
from qrp.data.realtime import (
    BarDecoder,
    GapDetector,
    LocalTransport,
    RealTimeIngestor,
    StreamConfig,
    TransportRecord,
)
from tests.conftest import CapturingLogger, FakeClock

#: Fixed epoch for every fixture. Never `datetime.now()`: a test whose result
#: depends on when it runs cannot be reproduced from its inputs.
STREAM_EPOCH: Final = datetime(2026, 3, 2, 14, 30, tzinfo=UTC)

#: The topic every fixture publishes to.
TOPIC: Final = "qrp.test.bars"

#: Typical receipt latency in these fixtures. Small, positive, and never zero —
#: zero latency is the assumption that makes a backtest optimistic.
RECEIPT_LATENCY: Final = timedelta(milliseconds=400)

#: Run identity stamped on every log line the suite captures.
LINEAGE: Final = Lineage(
    run_id="run-stream", config_hash="cfg-stream", correlation_id="corr-stream"
)


def venue_at(offset_millis: int) -> Timestamp:
    """Return a venue timestamp ``offset_millis`` after the epoch.

    Milliseconds rather than seconds, so that a fixture stream of a dozen events
    still fits inside :data:`RECEIPT_LATENCY` and every event is therefore
    knowable when it is received. That constraint is not an artifact of the
    fixture — ``Event`` rejects ``available_ts < event_ts`` outright, and a
    fixture that produced venue times running ahead of the receipt clock would be
    describing data the platform received before it existed.

    Args:
        offset_millis: Whole milliseconds from the epoch.

    Returns:
        A timezone-aware UTC instant.
    """
    return STREAM_EPOCH + timedelta(milliseconds=offset_millis)


def wire_record(
    *,
    sequence: int | None,
    venue_millis: int,
    close: str = "100.00",
    topic: str = TOPIC,
) -> TransportRecord:
    """Build one wire record as a venue would emit it.

    Args:
        sequence: The venue's sequence number, or ``None`` for an unsequenced
            feed.
        venue_millis: Milliseconds after the epoch at which the venue says the
            event occurred.
        close: Closing price, as the decimal **string** the wire carries. A float
            here would have lost precision before the decoder ever saw it.
        topic: Topic the record belongs to.

    Returns:
        A record ready to publish.
    """
    payload: Mapping[str, object] = {
        "open": close,
        "high": close,
        "low": close,
        "close": close,
        "volume": "1000",
    }
    return TransportRecord(
        topic=topic,
        offset=0,
        sequence=sequence,
        venue_ts=venue_at(venue_millis),
        payload=payload,
    )


def collect(iterator: AsyncIterator[Event]) -> tuple[Event, ...]:
    """Drain an async iterator synchronously.

    ``RealTimeDataPort.stream`` is async by declaration, and no async test plugin
    is in the lockfile. Driving the loop here keeps the async surface genuinely
    exercised without adding a dependency for it (`tech_stack.md` §10).

    Args:
        iterator: The async iterator to drain.

    Returns:
        Everything it yielded, in order.
    """

    async def _drain() -> tuple[Event, ...]:
        return tuple([event async for event in iterator])

    return asyncio.run(_drain())


def publish_all(
    transport: LocalTransport, records: Sequence[TransportRecord], *, topic: str = TOPIC
) -> None:
    """Publish records to a topic in order.

    Args:
        transport: The log to publish to.
        records: The records to append.
        topic: The topic to append to.
    """
    for record in records:
        transport.publish(topic, record)


@pytest.fixture
def stream_clock() -> FakeClock:
    """A clock fixed at the epoch plus one receipt latency.

    Set ahead of the venue epoch so that every fixture's ``available_ts`` exceeds
    its ``event_ts`` by a realistic margin without a test having to arrange it.
    """
    return FakeClock(current=STREAM_EPOCH + RECEIPT_LATENCY)


@pytest.fixture
def stream_logger() -> CapturingLogger:
    """A logger capturing ingestion and gap-detection records."""
    return CapturingLogger()


@pytest.fixture
def transport() -> LocalTransport:
    """An empty in-process durable log."""
    return LocalTransport()


@pytest.fixture
def stream_instrument() -> Instrument:
    """The instrument every fixture stream describes."""
    return Instrument(
        figi=InstrumentId("BBG000B9XRY4"),
        symbol="AAPL",
        asset_class=AssetClass.EQUITY,
        currency=Currency.USD,
        tick_size=Decimal("0.01"),
        lot_size=Decimal(1),
    )


@pytest.fixture
def ingestor(
    transport: LocalTransport,
    stream_clock: FakeClock,
    stream_logger: CapturingLogger,
    stream_instrument: Instrument,
) -> RealTimeIngestor:
    """An ingestor wired to deterministic fakes, with a generous queue bound."""
    return RealTimeIngestor(
        transport=transport,
        decoder=BarDecoder(instrument=stream_instrument),
        clock=stream_clock,
        config=StreamConfig(queue_capacity=64),
        logger=stream_logger,
        lineage=LINEAGE,
    )


@pytest.fixture
def detector(stream_logger: CapturingLogger) -> GapDetector:
    """A gap detector watching the fixture stream."""
    return GapDetector(
        stream=TOPIC,
        max_staleness=timedelta(seconds=60),
        logger=stream_logger,
        lineage=LINEAGE,
    )
