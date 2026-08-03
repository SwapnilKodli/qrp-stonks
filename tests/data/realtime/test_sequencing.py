"""Classifying arrivals: gaps, duplicates, reordering, and wraparound.

Every classification here is an observation. None of them changes, drops, or
invents a record — the tracker returns a verdict and the caller decides. The
no-repair guarantee is asserted end-to-end in ``test_gaps.py``; this file
establishes that the verdicts themselves are right, including in the cases that
are easy to get wrong and rare enough to ship broken.
"""

from __future__ import annotations

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.data.realtime import Arrival, ArrivalKind, SequenceTracker


def track(
    *sequences: int | None, window: int = 4, modulus: int | None = None
) -> list[Arrival]:
    """Feed a sequence of arrivals to a fresh tracker.

    Args:
        sequences: The arriving numbers, in arrival order.
        window: Reorder window.
        modulus: Sequence-space size, or ``None`` for an unbounded counter.

    Returns:
        One classification per arrival.
    """
    tracker = SequenceTracker(reorder_window=window, modulus=modulus)
    return [tracker.observe(sequence) for sequence in sequences]


def kinds(
    *sequences: int | None, window: int = 4, modulus: int | None = None
) -> list[ArrivalKind]:
    """Return just the classification kinds for a sequence of arrivals.

    Args:
        sequences: The arriving numbers, in arrival order.
        window: Reorder window.
        modulus: Sequence-space size.

    Returns:
        One kind per arrival.
    """
    return [
        arrival.kind for arrival in track(*sequences, window=window, modulus=modulus)
    ]


# --- the ordinary cases -----------------------------------------------------


def test_the_first_arrival_asserts_no_gap() -> None:
    """Joining a stream mid-flight is not data loss.

    A stream that starts at 5000 has not lost 5000 records. Treating the first
    arrival as a gap would raise an alert on every subscription.
    """
    assert kinds(5000) == [ArrivalKind.FIRST]


def test_consecutive_numbers_are_in_order() -> None:
    """The unremarkable case reports nothing."""
    assert kinds(1, 2, 3, 4) == [ArrivalKind.FIRST] + [ArrivalKind.IN_ORDER] * 3


def test_an_unsequenced_feed_asserts_nothing() -> None:
    """No sequence number means no claim can be made either way."""
    assert kinds(None, None) == [ArrivalKind.UNSEQUENCED] * 2


def test_an_empty_stream_produces_no_classifications() -> None:
    """Nothing in, nothing out."""
    assert kinds() == []


# --- gaps -------------------------------------------------------------------


def test_a_skipped_number_is_a_gap() -> None:
    """The venue emitted something that never arrived."""
    assert kinds(1, 4) == [ArrivalKind.FIRST, ArrivalKind.GAP]


def test_a_gap_reports_how_many_are_missing() -> None:
    """An operator needs the size, not just the fact.

    After 1, the next expected is 2; an arrival of 5 means 2, 3 and 4 never came.
    The count is of the *missing* numbers, not of the jump.
    """
    arrivals = track(1, 5)

    assert arrivals[1].expected == 2
    assert arrivals[1].missing == 3


def test_a_gap_does_not_stop_subsequent_tracking() -> None:
    """After a gap the tracker resynchronises on the new highest."""
    assert kinds(1, 4, 5) == [
        ArrivalKind.FIRST,
        ArrivalKind.GAP,
        ArrivalKind.IN_ORDER,
    ]


# --- reordering -------------------------------------------------------------


def test_a_late_arrival_within_the_window_is_ordinary_reordering() -> None:
    """Networks reorder. It is recorded, not treated as a fault.

    4 arrives after 6, having never been seen, and is two behind the highest —
    inside the window of four.
    """
    assert kinds(1, 6, 4, window=4) == [
        ArrivalKind.FIRST,
        ArrivalKind.GAP,
        ArrivalKind.OUT_OF_ORDER,
    ]


def test_a_late_arrival_beyond_the_window_is_escalated() -> None:
    """Too late to be ordinary reordering, so it is reported separately."""
    tracker = SequenceTracker(reorder_window=2)
    for sequence in range(1, 12):
        tracker.observe(sequence)

    assert tracker.observe(0).kind is ArrivalKind.LATE_BEYOND_WINDOW


def test_reordering_does_not_move_the_highest_backwards() -> None:
    """A late record must not make the next in-order record look like a gap.

    The out-of-order 4 must leave the highest at 6, so that 7 is unremarkable. If
    reordering reset the highest, every recovery from a late record would raise a
    spurious gap alert.
    """
    assert kinds(1, 6, 4, 7, window=4)[-1] is ArrivalKind.IN_ORDER


def test_a_zero_window_makes_every_late_arrival_beyond_it() -> None:
    """A feed declared strictly ordered treats any reordering as an anomaly."""
    assert kinds(1, 5, 2, window=0)[-1] is ArrivalKind.LATE_BEYOND_WINDOW
    assert kinds(1, 5, 2, window=4)[-1] is ArrivalKind.OUT_OF_ORDER


# --- duplicates -------------------------------------------------------------


def test_a_repeated_number_is_a_duplicate() -> None:
    """Reported, never silently dropped and never deduplicated.

    A repeat may be a venue retransmission or a genuine duplicate. The P2.2
    precedent applies: detect and report; the caller decides.
    """
    assert kinds(1, 2, 2) == [
        ArrivalKind.FIRST,
        ArrivalKind.IN_ORDER,
        ArrivalKind.DUPLICATE,
    ]


def test_an_all_duplicate_stream_is_entirely_duplicates() -> None:
    """The degenerate case classifies cleanly rather than degrading."""
    assert kinds(7, 7, 7, 7)[1:] == [ArrivalKind.DUPLICATE] * 3


def test_a_duplicate_after_reordering_is_still_recognised() -> None:
    """Every number seen is remembered, not only the highest."""
    assert kinds(1, 2, 3, 4, 5, 3, 3, window=4)[-1] is ArrivalKind.DUPLICATE


# --- wraparound -------------------------------------------------------------


def test_a_wrap_is_in_order_when_the_modulus_is_declared() -> None:
    """Without the modulus every wrap would raise a spurious alert."""
    assert kinds(8, 9, 0, modulus=10)[-1] is ArrivalKind.IN_ORDER


def test_a_gap_across_a_wrap_is_still_a_gap() -> None:
    """Declaring a modulus must not blind the tracker to real loss."""
    assert kinds(8, 1, modulus=10)[-1] is ArrivalKind.GAP


def test_a_late_arrival_across_a_wrap_is_not_read_as_a_huge_jump() -> None:
    """Modular arithmetic must not turn a late record into a forward leap."""
    assert kinds(0, 1, 9, modulus=10, window=4)[-1] is ArrivalKind.OUT_OF_ORDER


def test_an_undeclared_modulus_reports_a_wrap_as_late() -> None:
    """The honest failure mode when the modulus is unknown.

    Reported as a late arrival rather than silently accepted. Wrong, but visibly
    wrong, and the fix is a configuration change — which is why
    ``sequence_modulus`` is a setting rather than an inference.
    """
    assert kinds(8, 9, 0, window=4)[-1] is ArrivalKind.LATE_BEYOND_WINDOW


# --- validation -------------------------------------------------------------


def test_a_negative_reorder_window_is_rejected() -> None:
    """A window below zero describes no policy."""
    with pytest.raises(InvariantViolationError, match="non-negative"):
        SequenceTracker(reorder_window=-1)


def test_a_non_positive_modulus_is_rejected() -> None:
    """A sequence space must have room for at least one number."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        SequenceTracker(reorder_window=1, modulus=0)


# --- the anomaly predicate --------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "anomalous"),
    [
        (ArrivalKind.IN_ORDER, False),
        (ArrivalKind.FIRST, False),
        (ArrivalKind.UNSEQUENCED, False),
        (ArrivalKind.GAP, True),
        (ArrivalKind.OUT_OF_ORDER, True),
        (ArrivalKind.LATE_BEYOND_WINDOW, True),
        (ArrivalKind.DUPLICATE, True),
    ],
)
def test_only_anomalies_are_reportable(kind: ArrivalKind, anomalous: bool) -> None:
    """Every kind is classified explicitly, so a new one cannot default to quiet.

    Args:
        kind: The classification under test.
        anomalous: Whether it should be reported.
    """
    arrival = Arrival(kind=kind, sequence=1, expected=1)

    assert arrival.is_anomalous is anomalous
