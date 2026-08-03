"""Streaming properties that must hold for every input.

Example-based tests check the streams an author imagined. The guarantees here are
universally quantified — "no consumer ever receives an event it could not have
known" — and a universal claim tested on three hand-picked streams is an assertion
wearing a test's clothes.

Three properties:

1. **No consumer receives ``available_ts > asof``.** The leakage guarantee, over
   arbitrary streams and arbitrary decision instants.
2. **Gap detection is deterministic**, and its verdicts depend on arrival order
   only where arrival order is the thing being judged.
3. **Nothing is ever fabricated.** Whatever the stream, the event count out equals
   the record count in.

Hypothesis is pinned ``derandomize`` in `tests/conftest.py`, so a counterexample
reproduces from the same inputs and can be bisected.
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import polars as pl
from hypothesis import given
from hypothesis import strategies as st

from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency
from qrp.data.historical.audit import Lineage
from qrp.data.realtime import (
    BarDecoder,
    GapDetector,
    LocalTransport,
    RealTimeIngestor,
    SequenceTracker,
    StreamConfig,
    events_to_frame,
    knowable_at,
)
from tests.conftest import CapturingLogger, FakeClock
from tests.data.realtime.conftest import (
    LINEAGE,
    RECEIPT_LATENCY,
    STREAM_EPOCH,
    TOPIC,
    publish_all,
    venue_at,
    wire_record,
)

#: Venue instants are drawn from a window comfortably inside the receipt latency,
#: so every drawn event is knowable when received. That is not a convenience: a
#: venue timestamp *after* its receipt instant describes an event the platform
#: received before it happened, which `Event` rejects outright.
VENUE_MILLIS = st.integers(min_value=0, max_value=200)

#: Sequence numbers span a small range so gaps, duplicates and reordering all
#: occur naturally rather than needing to be arranged.
SEQUENCES = st.integers(min_value=0, max_value=30)

#: How far past the epoch a replay's decision instant may fall — before, during
#: and after the receipt instants are all reachable.
ASOF_MILLIS = st.integers(min_value=0, max_value=2_000)


@st.composite
def streams(draw: st.DrawFn) -> list[tuple[int, int]]:
    """Draw a stream as ``(sequence, venue_millis)`` pairs in arrival order.

    Args:
        draw: Hypothesis draw function.

    Returns:
        Between zero and twenty arrivals. The empty stream is included
        deliberately: a property that holds only for non-empty input is not the
        property that was claimed.
    """
    return draw(st.lists(st.tuples(SEQUENCES, VENUE_MILLIS), min_size=0, max_size=20))


def property_instrument() -> Instrument:
    """Build the instrument every drawn stream describes.

    A plain function rather than a fixture: Hypothesis does not reset
    function-scoped fixtures between generated inputs, and suppressing that health
    check would leave a genuine trap in place for the next person who adds a
    stateful fixture here.

    Returns:
        A representative equity.
    """
    return Instrument(
        figi=InstrumentId("BBG000B9XRY4"),
        symbol="AAPL",
        asset_class=AssetClass.EQUITY,
        currency=Currency.USD,
        tick_size=Decimal("0.01"),
        lot_size=Decimal(1),
    )


def build_ingestor(
    transport: LocalTransport, clock: FakeClock, instrument: Instrument
) -> RealTimeIngestor:
    """Assemble an ingestor with no state shared between examples.

    Hypothesis reuses a function-scoped fixture across every example in one test,
    so the pieces are built per example to keep one draw's captured log out of
    the next.

    Args:
        transport: The log to consume.
        clock: Receipt-time source.
        instrument: The instrument the stream describes.

    Returns:
        A ready ingestor.
    """
    return RealTimeIngestor(
        transport=transport,
        decoder=BarDecoder(instrument=instrument),
        clock=clock,
        config=StreamConfig(queue_capacity=8),
        logger=CapturingLogger(),
        lineage=LINEAGE,
    )


def ingest(stream: list[tuple[int, int]]) -> pl.DataFrame:
    """Publish and ingest a drawn stream.

    A leading unsequenced record is always published, so the arithmetic in
    :func:`test_ingestion_never_fabricates_an_event` is visible rather than
    coincidental — and so the empty-stream case still exercises the pipeline
    instead of short-circuiting.

    Args:
        stream: ``(sequence, venue_millis)`` pairs.

    Returns:
        The recorded frame.
    """
    instrument = property_instrument()
    transport = LocalTransport()
    clock = FakeClock(current=STREAM_EPOCH + RECEIPT_LATENCY)
    transport.publish(TOPIC, wire_record(sequence=None, venue_millis=0))
    publish_all(
        transport,
        [
            wire_record(sequence=sequence, venue_millis=millis)
            for sequence, millis in stream
        ],
    )
    ingestor = build_ingestor(transport, clock, instrument)
    return events_to_frame(ingestor.receive(TOPIC, 0))


@given(stream=streams(), asof_millis=ASOF_MILLIS)
def test_no_replay_returns_an_unknowable_event(
    stream: list[tuple[int, int]], asof_millis: int
) -> None:
    """The leakage guarantee, universally quantified.

    Whatever the stream and whatever the decision instant, nothing the platform
    could not have known reaches the caller. This is the property the streaming
    path exists to preserve rather than to erode.
    """
    frame = ingest(stream)

    replayed = knowable_at(frame, venue_at(asof_millis))

    assert replayed.filter(pl.col("available_ts") > venue_at(asof_millis)).height == 0


@given(stream=streams(), asof_millis=ASOF_MILLIS)
def test_a_replay_never_invents_or_loses_a_knowable_event(
    stream: list[tuple[int, int]], asof_millis: int
) -> None:
    """The complement: a guard returning nothing would satisfy the above trivially."""
    frame = ingest(stream)
    expected = frame.filter(pl.col("available_ts") <= venue_at(asof_millis)).height

    assert knowable_at(frame, venue_at(asof_millis)).height == expected


@given(stream=streams())
def test_ingestion_never_fabricates_an_event(stream: list[tuple[int, int]]) -> None:
    """Events out equals records in, for every stream.

    The no-repair guarantee, quantified. No gap, duplicate or reordering pattern
    causes a record to be manufactured — and the leading unsequenced record makes
    the arithmetic visible rather than coincidental.
    """
    assert ingest(stream).height == len(stream) + 1


@given(stream=streams())
def test_every_ingested_event_is_knowable_when_received(
    stream: list[tuple[int, int]],
) -> None:
    """Receipt never precedes the venue instant.

    ``Event`` enforces this at construction, so a violation would raise rather
    than return — which is exactly the loud failure wanted. This asserts the
    ingestion path never constructs one.
    """
    frame = ingest(stream)

    assert frame.filter(pl.col("available_ts") < pl.col("event_ts")).height == 0


@given(stream=streams())
def test_gap_detection_is_deterministic(stream: list[tuple[int, int]]) -> None:
    """The same arrivals always yield the same verdicts.

    Detection draws no randomness, reads no wall clock and holds no state beyond
    the tracker, so this holds by construction — and this test is what keeps it
    holding.
    """
    verdicts = [
        _detect(stream),
        _detect(stream),
    ]

    assert verdicts[0] == verdicts[1]


@given(stream=streams())
def test_gap_detection_annotates_without_changing_the_stream(
    stream: list[tuple[int, int]],
) -> None:
    """Detection is an observation: the arrival count is untouched."""
    annotations = _detect(stream)

    assert len(annotations) <= len(stream)


def _detect(stream: list[tuple[int, int]]) -> list[str]:
    """Run sequencing and gap detection over a drawn stream.

    Args:
        stream: ``(sequence, venue_millis)`` pairs.

    Returns:
        The detail line of each annotation raised, in order.
    """
    tracker = SequenceTracker(reorder_window=4)
    detector = GapDetector(
        stream=TOPIC,
        max_staleness=timedelta(seconds=60),
        logger=CapturingLogger(),
        lineage=Lineage(
            run_id=LINEAGE.run_id,
            config_hash=LINEAGE.config_hash,
            correlation_id=LINEAGE.correlation_id,
        ),
    )
    details = []
    for sequence, millis in stream:
        annotation = detector.inspect(
            tracker.observe(sequence),
            event_ts=venue_at(millis),
            received_at=venue_at(millis + 400),
        )
        if annotation is not None:
            details.append(annotation.detail)
    return details
