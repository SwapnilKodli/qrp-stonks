"""Receipt stamping, normalisation, backpressure, and the port boundary.

The knowability guarantee under streaming rests on one thing: ``available_ts`` is
the instant *this platform* received an event, taken from the injected ``Clock``,
and it is never the venue's timestamp and never a wall-clock read. Everything else
in this file exists to keep that true under pressure — bursts, disconnects, and
the temptation to hand a consumer something convenient from the transport.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from qrp.config.settings import StreamOverflowPolicy
from qrp.core.bar import Bar
from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import Instrument
from qrp.data.realtime import (
    BarDecoder,
    BoundedEventQueue,
    LocalTransport,
    RealTimeIngestor,
    StreamConfig,
    TransportError,
    TransportRecord,
)
from tests.conftest import CapturingLogger, FakeClock
from tests.data.realtime.conftest import (
    LINEAGE,
    RECEIPT_LATENCY,
    TOPIC,
    collect,
    publish_all,
    venue_at,
    wire_record,
)

# --- receipt stamping -------------------------------------------------------


def test_available_ts_comes_from_the_injected_clock(
    transport: LocalTransport, ingestor: RealTimeIngestor, stream_clock: FakeClock
) -> None:
    """The receipt instant is the clock's, not the venue's and not the wall's."""
    publish_all(transport, [wire_record(sequence=1, venue_millis=0)])

    (event,) = ingestor.receive(TOPIC, 0)

    assert event.available_ts == stream_clock.now()


def test_venue_time_and_receipt_time_are_preserved_separately(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """The gap between them is receipt latency, and it is information.

    A strategy could not have acted on a print until it arrived. Collapsing the
    two instants makes every backtest assume zero latency — optimistic in exactly
    the regime where latency decides the outcome (`skill.md` §8).
    """
    publish_all(transport, [wire_record(sequence=1, venue_millis=0)])

    (event,) = ingestor.receive(TOPIC, 0)

    assert event.event_ts == venue_at(0)
    assert event.available_ts - event.event_ts == RECEIPT_LATENCY
    assert event.available_ts > event.event_ts


def test_receipt_time_advances_with_the_clock(
    transport: LocalTransport, ingestor: RealTimeIngestor, stream_clock: FakeClock
) -> None:
    """Two events received at different instants carry different receipt times."""
    publish_all(transport, [wire_record(sequence=1, venue_millis=0)])
    first = ingestor.receive(TOPIC, 0)[0]

    stream_clock.advance(timedelta(seconds=5))
    second = ingestor.receive(TOPIC, 0)[0]

    assert second.available_ts - first.available_ts == timedelta(seconds=5)


def test_the_package_contains_no_wall_clock_read() -> None:
    """No ``datetime.now`` or ``time.time`` call anywhere in the package.

    Asserted on the parsed source rather than on behaviour, following the
    ``qrp.core`` purity scan from ROADMAP.md M1.1: a wall-clock read added on a
    rarely-taken branch would pass every behavioural test in this file and break
    replay determinism only in production.

    An **AST** walk, not a substring search. The first version of this test
    searched the text and failed on this package's own docstrings, which discuss
    ``datetime.now()`` precisely in order to forbid it. A test that cannot tell a
    call from a mention would be quietly disabled the moment someone deleted the
    prose.
    """
    import ast
    from pathlib import Path

    import qrp.data.realtime as package

    forbidden = {("datetime", "now"), ("time", "time")}
    offenders: list[str] = []
    for path in sorted(Path(str(package.__file__)).parent.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            if (
                isinstance(function, ast.Attribute)
                and isinstance(function.value, ast.Name)
                and (function.value.id, function.attr) in forbidden
            ):
                offenders.append(f"{path.name}:{node.lineno}")

    assert offenders == [], (
        f"{offenders} read a wall clock. Time enters through the injected Clock "
        f"and nowhere else; a wall-clock read makes replay non-deterministic and "
        f"the whole streaming path untestable (ARCHITECTURE.md 8.3)."
    )


# --- normalisation ----------------------------------------------------------


def test_records_are_normalised_into_core_events(
    transport: LocalTransport, ingestor: RealTimeIngestor, stream_instrument: Instrument
) -> None:
    """Consumers receive ``qrp.core`` types, decoded from the wire payload."""
    publish_all(transport, [wire_record(sequence=1, venue_millis=0, close="123.45")])

    (event,) = ingestor.receive(TOPIC, 0)

    assert isinstance(event, Bar)
    assert event.instrument == stream_instrument
    assert event.close.amount == Decimal("123.45")


def test_no_transport_type_reaches_the_consumer(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """Offsets, payloads and wire records stop at the adapter.

    A consumer that could observe an offset would acquire a dependency on the
    log's identity, and swapping Redpanda for anything else would then be a domain
    change rather than a configuration change.
    """
    publish_all(transport, [wire_record(sequence=1, venue_millis=0)])

    (event,) = ingestor.receive(TOPIC, 0)

    assert not isinstance(event, TransportRecord)
    assert not hasattr(event, "offset")
    assert not hasattr(event, "payload")


def test_a_float_price_on_the_wire_is_rejected(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """Precision must not already be lost by the time the decoder runs."""
    transport.publish(
        TOPIC,
        TransportRecord(
            topic=TOPIC,
            offset=0,
            sequence=1,
            venue_ts=venue_at(0),
            payload={
                "open": 1.1,
                "high": 1.1,
                "low": 1.1,
                "close": 1.1,
                "volume": "1",
            },
        ),
    )

    with pytest.raises(InvariantViolationError, match="arrived as float"):
        ingestor.receive(TOPIC, 0)


def test_a_missing_payload_field_is_rejected(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """An incomplete record fails loudly rather than decoding to a partial bar."""
    transport.publish(
        TOPIC,
        TransportRecord(
            topic=TOPIC,
            offset=0,
            sequence=1,
            venue_ts=venue_at(0),
            payload={"open": "1", "high": "1", "low": "1"},
        ),
    )

    with pytest.raises(InvariantViolationError, match="missing required field"):
        ingestor.receive(TOPIC, 0)


def test_an_unparseable_payload_field_is_rejected(
    stream_instrument: Instrument,
) -> None:
    """A field of the wrong type is named, not coerced."""
    decoder = BarDecoder(instrument=stream_instrument)
    record = TransportRecord(
        topic=TOPIC,
        offset=0,
        sequence=1,
        venue_ts=venue_at(0),
        payload={
            "open": "1",
            "high": "1",
            "low": "1",
            "close": "1",
            "volume": [1, 2],
        },
    )

    with pytest.raises(InvariantViolationError, match="must be a decimal string"):
        decoder.decode(record, venue_at(1))


def test_a_decimal_payload_field_is_accepted(stream_instrument: Instrument) -> None:
    """A payload that already holds exact decimals needs no reparsing."""
    decoder = BarDecoder(instrument=stream_instrument)
    record = TransportRecord(
        topic=TOPIC,
        offset=0,
        sequence=1,
        venue_ts=venue_at(0),
        payload={
            "open": Decimal("2.5"),
            "high": Decimal("2.5"),
            "low": Decimal("2.5"),
            "close": Decimal("2.5"),
            "volume": 7,
        },
    )

    bar = decoder.decode(record, venue_at(1))

    assert isinstance(bar, Bar)
    assert bar.volume == Decimal(7)


# --- the async port surface -------------------------------------------------


def test_the_async_stream_yields_the_same_events(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """``stream`` is the declared port method and shares one implementation."""
    publish_all(
        transport,
        [wire_record(sequence=n, venue_millis=n, close=f"10{n}.00") for n in range(3)],
    )

    streamed = collect(ingestor.stream(TOPIC, 0))

    assert streamed == ingestor.receive(TOPIC, 0)
    assert len(streamed) == 3


# --- backpressure -----------------------------------------------------------


def test_a_burst_beyond_capacity_loses_nothing_under_block(
    transport: LocalTransport,
    stream_clock: FakeClock,
    stream_logger: CapturingLogger,
    stream_instrument: Instrument,
) -> None:
    """The default policy preserves every event.

    Blocking can stall a pipeline, and a stall is loud. The alternative loses data
    quietly, and quiet data loss is the failure this platform exists to make
    impossible.
    """
    ingestor = RealTimeIngestor(
        transport=transport,
        decoder=BarDecoder(instrument=stream_instrument),
        clock=stream_clock,
        config=StreamConfig(
            queue_capacity=2, overflow_policy=StreamOverflowPolicy.BLOCK
        ),
        logger=stream_logger,
        lineage=LINEAGE,
    )
    publish_all(transport, [wire_record(sequence=n, venue_millis=n) for n in range(10)])

    received = ingestor.receive(TOPIC, 0)

    assert len(received) == 10
    assert [r.event_ts for r in received] == [venue_at(n) for n in range(10)]


def test_drop_newest_discards_the_excess_and_alerts(
    transport: LocalTransport,
    stream_clock: FakeClock,
    stream_logger: CapturingLogger,
    stream_instrument: Instrument,
) -> None:
    """A dropped event is a *reported* gap, never a silent one."""
    ingestor = RealTimeIngestor(
        transport=transport,
        decoder=BarDecoder(instrument=stream_instrument),
        clock=stream_clock,
        config=StreamConfig(
            queue_capacity=2, overflow_policy=StreamOverflowPolicy.DROP_NEWEST
        ),
        logger=stream_logger,
        lineage=LINEAGE,
    )
    publish_all(transport, [wire_record(sequence=n, venue_millis=n) for n in range(5)])

    received = ingestor.receive(TOPIC, 0)

    assert len(received) == 2
    overflows = [
        r for r in stream_logger.records if r.event == "realtime.queue_overflow"
    ]
    assert len(overflows) == 3
    assert overflows[0].fields["repaired"] is False
    assert overflows[0].run_id == LINEAGE.run_id
    assert overflows[0].correlation_id == LINEAGE.correlation_id


def test_an_unbounded_queue_cannot_be_configured() -> None:
    """There is no capacity that means "grow without limit"."""
    for capacity in (0, -1):
        with pytest.raises(InvariantViolationError, match="strictly positive"):
            StreamConfig(queue_capacity=capacity)


def test_the_queue_refuses_rather_than_dropping_silently() -> None:
    """``offer`` reports refusal; the caller decides what it means."""
    queue = BoundedEventQueue(capacity=1)
    first = wire_record(sequence=1, venue_millis=0)
    bar = BarDecoder(instrument=_instrument_for_queue_test()).decode(first, venue_at(1))

    assert queue.offer(bar) is True
    assert queue.offer(bar) is False
    assert list(queue.drain()) == [bar]
    assert queue.is_full is False


def _instrument_for_queue_test() -> Instrument:
    """Build an instrument for the queue unit test.

    Returns:
        A representative equity.
    """
    from qrp.core.instrument import AssetClass, InstrumentId
    from qrp.core.money import Currency

    return Instrument(
        figi=InstrumentId("BBG000B9XRY4"),
        symbol="AAPL",
        asset_class=AssetClass.EQUITY,
        currency=Currency.USD,
        tick_size=Decimal("0.01"),
        lot_size=Decimal(1),
    )


# --- offsets and disconnects ------------------------------------------------


def test_committing_lets_a_restart_resume_without_a_gap(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """Resuming from the committed position neither repeats nor skips."""
    publish_all(transport, [wire_record(sequence=n, venue_millis=n) for n in range(5)])
    ingestor.commit(TOPIC, 2)

    resumed = ingestor.receive(TOPIC, None)

    assert [event.event_ts for event in resumed] == [venue_at(3), venue_at(4)]


def test_an_uncommitted_topic_resumes_from_the_beginning(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """Nothing committed means nothing processed, so nothing is skipped."""
    publish_all(transport, [wire_record(sequence=n, venue_millis=n) for n in range(3)])

    assert len(ingestor.receive(TOPIC, None)) == 3


def test_a_backwards_commit_is_rejected(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """Consumer progress is monotone; re-delivery is indistinguishable from dupes."""
    publish_all(transport, [wire_record(sequence=0, venue_millis=0)])
    ingestor.commit(TOPIC, 0)
    transport.publish(TOPIC, wire_record(sequence=1, venue_millis=1))
    ingestor.commit(TOPIC, 1)

    with pytest.raises(InvariantViolationError, match="moved backwards"):
        ingestor.commit(TOPIC, 0)


def test_a_disconnect_mid_stream_fails_loudly(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """A dead feed raises; it does not return an empty stream.

    An empty stream is indistinguishable from a quiet market, which is how a
    disconnect becomes an unnoticed data gap (`ARCHITECTURE.md` §4.3).
    """
    publish_all(transport, [wire_record(sequence=0, venue_millis=0)])
    transport.close()

    with pytest.raises(TransportError, match="transport is closed"):
        ingestor.receive(TOPIC, 0)


def test_an_unknown_topic_is_reported_not_treated_as_empty(
    ingestor: RealTimeIngestor,
) -> None:
    """Silence and absence must not look alike."""
    with pytest.raises(TransportError, match="unknown topic"):
        ingestor.receive("qrp.test.nonexistent", 0)


def test_a_negative_offset_is_rejected(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """An offset below zero names no position."""
    publish_all(transport, [wire_record(sequence=0, venue_millis=0)])

    with pytest.raises(InvariantViolationError, match="non-negative"):
        ingestor.receive(TOPIC, -1)


def test_an_empty_topic_yields_nothing(transport: LocalTransport) -> None:
    """A topic that exists but holds nothing is legitimately empty."""
    transport.publish(TOPIC, wire_record(sequence=0, venue_millis=0))

    assert list(transport.consume(TOPIC, 1)) == []


def test_the_transport_assigns_its_own_offsets(transport: LocalTransport) -> None:
    """A caller-supplied offset is ignored; two records cannot claim one slot."""
    first = transport.publish(TOPIC, wire_record(sequence=0, venue_millis=0))
    second = transport.publish(TOPIC, wire_record(sequence=1, venue_millis=1))

    assert (first, second) == (0, 1)
    assert [r.offset for r in transport.consume(TOPIC, 0)] == [0, 1]


def test_a_negative_wire_offset_is_rejected() -> None:
    """A record cannot claim a position that does not exist."""
    with pytest.raises(InvariantViolationError, match="non-negative"):
        TransportRecord(
            topic=TOPIC,
            offset=-1,
            sequence=0,
            venue_ts=venue_at(0),
            payload={},
        )


def test_a_naive_venue_timestamp_is_rejected() -> None:
    """A naive timestamp has no defined instant, so it cannot be ordered."""
    from datetime import datetime

    with pytest.raises(InvariantViolationError):
        TransportRecord(
            topic=TOPIC,
            offset=0,
            sequence=0,
            venue_ts=datetime(2026, 3, 2, 14, 30),
            payload={},
        )


def test_a_closed_transport_refuses_writes_and_commits(
    transport: LocalTransport,
) -> None:
    """Every operation on a closed transport raises, not just reads."""
    transport.publish(TOPIC, wire_record(sequence=0, venue_millis=0))
    transport.close()

    with pytest.raises(TransportError):
        transport.publish(TOPIC, wire_record(sequence=1, venue_millis=1))
    with pytest.raises(TransportError):
        transport.commit(TOPIC, 0)


def test_committing_an_unknown_topic_is_rejected(transport: LocalTransport) -> None:
    """Progress cannot be recorded against a stream nobody is producing."""
    with pytest.raises(TransportError, match="unknown topic"):
        transport.commit("qrp.test.nonexistent", 0)


def test_a_negative_commit_offset_is_rejected(transport: LocalTransport) -> None:
    """An offset below zero names no position."""
    transport.publish(TOPIC, wire_record(sequence=0, venue_millis=0))

    with pytest.raises(InvariantViolationError, match="non-negative"):
        transport.commit(TOPIC, -1)


def test_the_committed_offset_is_readable(transport: LocalTransport) -> None:
    """An operator can see how far a consumer has got."""
    transport.publish(TOPIC, wire_record(sequence=0, venue_millis=0))

    assert transport.committed_offset(TOPIC) is None
    transport.commit(TOPIC, 0)
    assert transport.committed_offset(TOPIC) == 0
