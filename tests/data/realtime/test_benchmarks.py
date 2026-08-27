"""Baselines for ingestion throughput and gap detection.

Recorded, **not budgeted**. `contributing.md` §19 requires optimisation to follow
a profile, and a budget guessed before any hot path exists is a number pulled from
the air. These establish what P4's feature pipeline and P8's event-driven engine
will regress against, when there is something real to regress.

Measured against the in-process transport, so they time the platform's own work —
decode, stamp, buffer, classify — rather than a broker's network latency. When the
Redpanda adapter arrives under ADR-0015 the difference between these numbers and
the same run over the wire is exactly the transport's cost, which is a more useful
thing to know than either figure alone.
"""

from __future__ import annotations

from datetime import timedelta

from pytest_benchmark.fixture import BenchmarkFixture

from qrp.data.realtime import (
    GapDetector,
    LocalTransport,
    RealTimeIngestor,
    SequenceTracker,
    events_to_frame,
)
from tests.conftest import CapturingLogger
from tests.data.realtime.conftest import (
    LINEAGE,
    TOPIC,
    publish_all,
    venue_at,
    wire_record,
)

#: A burst of the size a liquid instrument produces in a busy minute.
BURST = 2_000

#: Every fiftieth record is dropped, so the detector does real work rather than
#: short-circuiting on a stream it never flags.
GAP_EVERY = 50


def _sequences() -> list[int]:
    """Build the benchmark's sequence numbers, with periodic holes.

    Returns:
        Sequence numbers in arrival order.
    """
    return [n for n in range(BURST) if n % GAP_EVERY != 0]


def test_ingestion_throughput_baseline(
    benchmark: BenchmarkFixture,
    transport: LocalTransport,
    ingestor: RealTimeIngestor,
) -> None:
    """Baseline for decoding, stamping and buffering a burst."""
    publish_all(
        transport,
        [wire_record(sequence=n, venue_millis=n % 200) for n in range(BURST)],
    )

    result = benchmark(lambda: ingestor.receive(TOPIC, 0))

    assert len(result) == BURST


def test_gap_detection_baseline(benchmark: BenchmarkFixture) -> None:
    """Baseline for classifying a burst and annotating every hole in it."""
    sequences = _sequences()

    def detect() -> int:
        tracker = SequenceTracker(reorder_window=64)
        detector = GapDetector(
            stream=TOPIC,
            max_staleness=timedelta(seconds=60),
            logger=CapturingLogger(),
            lineage=LINEAGE,
        )
        found = 0
        for sequence in sequences:
            annotation = detector.inspect(
                tracker.observe(sequence),
                event_ts=venue_at(sequence % 200),
                received_at=venue_at(sequence % 200 + 400),
            )
            found += annotation is not None
        return found

    assert benchmark(detect) == BURST // GAP_EVERY - 1


def test_stream_recording_baseline(
    benchmark: BenchmarkFixture,
    transport: LocalTransport,
    ingestor: RealTimeIngestor,
) -> None:
    """Baseline for materialising a recorded stream through the leakage guard."""
    publish_all(
        transport,
        [wire_record(sequence=n, venue_millis=n % 200) for n in range(BURST)],
    )
    events = ingestor.receive(TOPIC, 0)

    result = benchmark(lambda: events_to_frame(events))

    assert result.height == BURST
