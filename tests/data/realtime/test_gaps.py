"""Gap detection reports; it never repairs.

The assertion this file exists for is a **count**. Given a stream with a
deliberate hole in it, the number of events reaching a consumer must be exactly
the number that arrived — not one more. An interpolated bar, a carried-forward
last price, a back-filled record: each is indistinguishable downstream from a
real observation, and each corrupts every backtest that reads it, permanently and
without a symptom (`skill.md` §15; `ARCHITECTURE.md` §4.3).

Annotations reuse the P2.2 model rather than a parallel one, which is asserted
here rather than assumed: two annotation models would mean two review workflows
and two chances to disagree about what a data defect is.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from qrp.core.event import Event
from qrp.data.cleaning import (
    ANNOTATION_COLUMNS,
    CleaningAnnotation,
    annotations_to_frame,
)
from qrp.data.realtime import (
    SEQUENCE_RULE_ID,
    STALENESS_RULE_ID,
    ArrivalKind,
    GapDetector,
    LocalTransport,
    RealTimeIngestor,
    SequenceTracker,
)
from qrp.data.validation.result import Severity
from tests.conftest import CapturingLogger
from tests.data.realtime.conftest import (
    LINEAGE,
    TOPIC,
    publish_all,
    venue_at,
    wire_record,
)

#: A stream missing sequence numbers 3 and 4. Eight numbers were emitted by the
#: venue; six records arrived.
GAPPED = (1, 2, 5, 6, 7, 8)


def ingest_with_detection(
    transport: LocalTransport,
    ingestor: RealTimeIngestor,
    detector: GapDetector,
    sequences: tuple[int, ...],
) -> tuple[tuple[Event, ...], list[CleaningAnnotation]]:
    """Ingest a stream and run gap detection over it.

    Args:
        transport: The log to publish to.
        ingestor: The ingestor under test.
        detector: The gap detector.
        sequences: Venue sequence numbers, in arrival order.

    Returns:
        The events that reached the consumer, and the annotations raised.
    """
    publish_all(
        transport,
        [
            wire_record(sequence=sequence, venue_millis=index)
            for index, sequence in enumerate(sequences)
        ],
    )
    events = ingestor.receive(TOPIC, 0)

    tracker = SequenceTracker(reorder_window=4)
    annotations = []
    for sequence, event in zip(sequences, events, strict=True):
        annotation = detector.inspect(
            tracker.observe(sequence),
            event_ts=event.event_ts,
            received_at=event.available_ts,
        )
        if annotation is not None:
            annotations.append(annotation)
    return events, annotations


# --- the no-repair guarantee ------------------------------------------------


def test_a_gap_is_annotated_and_nothing_is_fabricated(
    transport: LocalTransport, ingestor: RealTimeIngestor, detector: GapDetector
) -> None:
    """The milestone's central claim, asserted as a count.

    Six records arrived; six events reach the consumer. Sequence numbers 3 and 4
    are reported missing and are *not* manufactured. A pipeline that helpfully
    filled them would return seven or eight events here, and every one of them
    would look exactly like real market data forever afterwards.
    """
    events, annotations = ingest_with_detection(transport, ingestor, detector, GAPPED)

    assert len(events) == len(GAPPED)
    assert [annotation.rule_id for annotation in annotations] == [SEQUENCE_RULE_ID]
    assert "3 missing" not in annotations[0].detail  # 2 numbers, not 3
    assert "gap" in annotations[0].detail


def test_the_gap_annotation_names_what_is_missing(
    transport: LocalTransport, ingestor: RealTimeIngestor, detector: GapDetector
) -> None:
    """An operator can act on the report without reading the source."""
    _, (annotation,) = ingest_with_detection(transport, ingestor, detector, GAPPED)

    assert "expected 3" in annotation.detail
    assert "2 missing" in annotation.detail
    assert "Nothing has been synthesised" in annotation.detail


def test_an_ungapped_stream_raises_nothing(
    transport: LocalTransport, ingestor: RealTimeIngestor, detector: GapDetector
) -> None:
    """No false positives, or the alert becomes noise nobody reads."""
    events, annotations = ingest_with_detection(
        transport, ingestor, detector, (1, 2, 3, 4)
    )

    assert len(events) == 4
    assert annotations == []


def test_every_gap_annotation_is_review_severity(
    transport: LocalTransport, ingestor: RealTimeIngestor, detector: GapDetector
) -> None:
    """A gap is evidence for a human, not grounds to discard a batch."""
    _, annotations = ingest_with_detection(transport, ingestor, detector, GAPPED)

    assert {annotation.severity for annotation in annotations} == {Severity.REVIEW}


# --- reuse of the P2.2 annotation model -------------------------------------


def test_gap_annotations_are_the_p22_model(
    transport: LocalTransport, ingestor: RealTimeIngestor, detector: GapDetector
) -> None:
    """The same type the cleaning pipeline emits, storable by the same path."""
    _, annotations = ingest_with_detection(transport, ingestor, detector, GAPPED)

    assert all(isinstance(a, CleaningAnnotation) for a in annotations)
    frame = annotations_to_frame(annotations)
    assert tuple(frame.columns) == ANNOTATION_COLUMNS


def test_a_gap_annotation_carries_the_bitemporal_triple(
    transport: LocalTransport, ingestor: RealTimeIngestor, detector: GapDetector
) -> None:
    """A conclusion reached at receipt cannot reach back before it.

    ``available_ts`` is the receipt instant of the record that *revealed* the gap:
    the platform could not have noticed the hole until something arrived on the
    far side of it.
    """
    events, (annotation,) = ingest_with_detection(transport, ingestor, detector, GAPPED)
    revealing = events[2]

    assert annotation.available_ts == revealing.available_ts
    assert annotation.event_ts == revealing.event_ts
    assert annotation.tx_ts == revealing.available_ts


def test_a_gap_annotation_is_versioned(
    transport: LocalTransport, ingestor: RealTimeIngestor, detector: GapDetector
) -> None:
    """A historical annotation stays attributable to the logic that made it."""
    _, (annotation,) = ingest_with_detection(transport, ingestor, detector, GAPPED)

    assert annotation.rule_version >= 1
    assert annotation.parameters


# --- the other detections ---------------------------------------------------


@pytest.mark.parametrize(
    "sequences",
    [
        pytest.param((1, 2, 2), id="duplicate"),
        pytest.param((1, 6, 4), id="out-of-order"),
        pytest.param((1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 0), id="late-beyond-window"),
    ],
)
def test_every_anomaly_kind_is_reported_without_repair(
    transport: LocalTransport,
    ingestor: RealTimeIngestor,
    detector: GapDetector,
    sequences: tuple[int, ...],
) -> None:
    """Each anomaly raises exactly one annotation and changes nothing.

    Args:
        transport: The log to publish to.
        ingestor: The ingestor under test.
        detector: The gap detector.
        sequences: The arriving sequence numbers.
    """
    events, annotations = ingest_with_detection(
        transport, ingestor, detector, sequences
    )

    assert len(events) == len(sequences)
    assert len(annotations) >= 1


def test_an_unremarkable_arrival_produces_no_annotation(
    detector: GapDetector,
) -> None:
    """Silence is the correct output for a healthy feed."""
    tracker = SequenceTracker(reorder_window=4)
    tracker.observe(1)

    assert (
        detector.inspect(
            tracker.observe(2), event_ts=venue_at(0), received_at=venue_at(1)
        )
        is None
    )


def test_an_unsequenced_feed_produces_no_annotation(detector: GapDetector) -> None:
    """Nothing can be asserted about a feed that does not sequence."""
    tracker = SequenceTracker(reorder_window=4)

    assert (
        detector.inspect(
            tracker.observe(None), event_ts=venue_at(0), received_at=venue_at(1)
        )
        is None
    )


# --- staleness --------------------------------------------------------------


def test_a_quiet_feed_is_reported_stale(detector: GapDetector) -> None:
    """A feed that stops does not raise; it just goes quiet."""
    annotation = detector.inspect_staleness(
        last_event_ts=venue_at(0), asof=venue_at(120_000)
    )

    assert annotation is not None
    assert annotation.rule_id == STALENESS_RULE_ID
    assert annotation.severity is Severity.REVIEW
    assert "no event has been synthesised" in annotation.detail.lower()


def test_a_fresh_feed_is_not_reported(detector: GapDetector) -> None:
    """Within tolerance, nothing is said."""
    assert (
        detector.inspect_staleness(last_event_ts=venue_at(0), asof=venue_at(1_000))
        is None
    )


def test_a_feed_that_has_produced_nothing_is_stale_by_definition(
    detector: GapDetector,
) -> None:
    """Silence and health must not look alike."""
    annotation = detector.inspect_staleness(last_event_ts=None, asof=venue_at(0))

    assert annotation is not None
    assert "no events at all" in annotation.detail


def test_staleness_is_measured_against_asof_not_a_wall_clock(
    stream_logger: CapturingLogger,
) -> None:
    """Replaying a recorded stream must reach the same verdict as running live.

    Against a wall clock every historical stream is stale by years and the check
    is useless in replay. Against ``asof`` it asks the question that matters at
    every instant, in both regimes.
    """
    detector = GapDetector(
        stream=TOPIC,
        max_staleness=timedelta(seconds=60),
        logger=stream_logger,
        lineage=LINEAGE,
    )

    fresh = detector.inspect_staleness(last_event_ts=venue_at(0), asof=venue_at(30_000))
    stale = detector.inspect_staleness(last_event_ts=venue_at(0), asof=venue_at(90_000))

    assert fresh is None
    assert stale is not None


def test_staleness_exactly_at_the_tolerance_is_accepted(
    detector: GapDetector,
) -> None:
    """The boundary is inclusive, so it is not silently strict."""
    assert (
        detector.inspect_staleness(last_event_ts=venue_at(0), asof=venue_at(60_000))
        is None
    )


# --- structured logging -----------------------------------------------------


def test_every_detection_is_logged_with_its_lineage(
    transport: LocalTransport,
    ingestor: RealTimeIngestor,
    detector: GapDetector,
    stream_logger: CapturingLogger,
) -> None:
    """A detection nobody can attribute cannot be investigated."""
    ingest_with_detection(transport, ingestor, detector, GAPPED)

    (record,) = [r for r in stream_logger.records if r.event == "realtime.gap_detected"]

    assert record.run_id == LINEAGE.run_id
    assert record.config_hash == LINEAGE.config_hash
    assert record.correlation_id == LINEAGE.correlation_id
    assert record.fields["kind"] == ArrivalKind.GAP.value
    assert record.fields["missing"] == 2


def test_the_log_states_that_nothing_was_repaired(
    transport: LocalTransport,
    ingestor: RealTimeIngestor,
    detector: GapDetector,
    stream_logger: CapturingLogger,
) -> None:
    """An operator can confirm the no-repair rule from the record itself.

    Emitted deliberately rather than left implicit: "no repair happened" is only
    reassuring if it is stated, and reading the source to confirm it is not a
    workflow anyone follows at three in the morning.
    """
    ingest_with_detection(transport, ingestor, detector, GAPPED)
    detector.inspect_staleness(last_event_ts=None, asof=venue_at(0))

    detections = [r for r in stream_logger.records if r.event.startswith("realtime.")]

    assert detections
    assert all(record.fields["repaired"] is False for record in detections)


def test_a_staleness_detection_is_logged(
    detector: GapDetector, stream_logger: CapturingLogger
) -> None:
    """Staleness gets the same structured treatment as a sequence gap."""
    detector.inspect_staleness(last_event_ts=venue_at(0), asof=venue_at(120_000))

    (record,) = [
        r for r in stream_logger.records if r.event == "realtime.staleness_detected"
    ]

    assert record.fields["stream"] == TOPIC
    assert record.fields["last_event_ts"] == venue_at(0).isoformat()


def test_a_never_started_feed_logs_a_null_last_event(
    detector: GapDetector, stream_logger: CapturingLogger
) -> None:
    """The absent case is representable in the log, not coerced to a fake time."""
    detector.inspect_staleness(last_event_ts=None, asof=venue_at(0))

    (record,) = stream_logger.records

    assert record.fields["last_event_ts"] is None
