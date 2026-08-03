"""Classifying arrivals against a venue's sequence numbers.

This module **observes**; it decides nothing and repairs nothing. Each arrival is
classified against what has been seen so far, and the classification is a fact
that :mod:`qrp.data.realtime.gaps` turns into an annotation. Splitting the two
keeps the arithmetic here exhaustively testable and keeps the reporting policy
somewhere a reviewer can read it whole.

Why classification rather than correction: a missing sequence number means the
venue emitted something the platform never received. The only honest responses
are to record the fact and to replay the durable log. Synthesising the missing
record — interpolating a price, carrying the last one forward — produces a value
indistinguishable downstream from a real observation, and every backtest that
reads it is quietly wrong forever after (`skill.md` §15).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from qrp.core.exceptions import InvariantViolationError


class ArrivalKind(StrEnum):
    """How one arrival relates to the sequence seen so far."""

    #: Exactly the next expected number. Nothing to report.
    IN_ORDER = "in_order"

    #: The first arrival on this stream. No predecessor to compare against, so no
    #: gap can be asserted — a stream that starts at 5000 has not lost 5000
    #: records, it has simply been joined mid-flight.
    FIRST = "first"

    #: Ahead of the expected number: one or more records were never received.
    GAP = "gap"

    #: Behind the highest seen, but within the reorder window. Networks reorder;
    #: this is normal and is reported rather than treated as a fault.
    OUT_OF_ORDER = "out_of_order"

    #: Behind the highest seen by more than the reorder window. Too late to be
    #: ordinary reordering, so it is escalated separately.
    LATE_BEYOND_WINDOW = "late_beyond_window"

    #: A number already seen. Reported, never silently dropped and never
    #: deduplicated — a repeat may be a venue retransmission or a genuine
    #: duplicate, and the caller decides (the P2.2 precedent).
    DUPLICATE = "duplicate"

    #: The source provides no sequence number, so nothing can be asserted.
    UNSEQUENCED = "unsequenced"


@dataclass(frozen=True, slots=True, kw_only=True)
class Arrival:
    """One classified arrival.

    Attributes:
        kind: How this arrival relates to the sequence so far.
        sequence: The arriving sequence number, or ``None`` when unsequenced.
        expected: The number that was expected next, or ``None`` when there was no
            expectation to hold.
        missing: How many numbers were skipped. Non-zero only for
            :attr:`ArrivalKind.GAP`.
    """

    kind: ArrivalKind
    sequence: int | None
    expected: int | None
    missing: int = 0

    @property
    def is_anomalous(self) -> bool:
        """Whether this arrival is worth reporting."""
        return self.kind not in (
            ArrivalKind.IN_ORDER,
            ArrivalKind.FIRST,
            ArrivalKind.UNSEQUENCED,
        )


@dataclass(eq=False)
class SequenceTracker:
    """Per-stream sequence state.

    Deterministic and free of I/O: the same arrivals in the same order always
    produce the same classifications, which is what makes the replay test in
    ``tests/data/realtime`` meaningful.

    Attributes:
        reorder_window: How far behind the highest seen number an arrival may be
            and still count as ordinary network reordering. Settings-driven; a
            hardcoded window is wrong for every feed but one.
        modulus: The sequence space size when the venue wraps its counter, or
            ``None`` for an unbounded counter. Without it, a wrap from the maximum
            back to zero reads as an enormous backwards jump and would be reported
            as a spurious late arrival on every wrap.
        highest: The highest number seen so far.
        seen: Every number seen, so a duplicate is recognised even after
            reordering.
    """

    reorder_window: int
    modulus: int | None = None
    highest: int | None = None
    seen: set[int] = field(default_factory=set)

    def __post_init__(self) -> None:
        """Validate the window and modulus.

        Raises:
            InvariantViolationError: If the window is negative or the modulus is
                not strictly positive.
        """
        if self.reorder_window < 0:
            raise InvariantViolationError(
                f"reorder_window must be non-negative; got {self.reorder_window}"
            )
        if self.modulus is not None and self.modulus <= 0:
            raise InvariantViolationError(
                f"sequence modulus must be strictly positive; got {self.modulus}"
            )

    def observe(self, sequence: int | None) -> Arrival:
        """Classify one arrival and fold it into the state.

        Args:
            sequence: The arriving sequence number, or ``None`` when the source
                does not sequence its output.

        Returns:
            The classification. Never ``None``, and never a correction.
        """
        if sequence is None:
            return Arrival(kind=ArrivalKind.UNSEQUENCED, sequence=None, expected=None)
        if self.highest is None:
            self.highest = sequence
            self.seen.add(sequence)
            return Arrival(kind=ArrivalKind.FIRST, sequence=sequence, expected=None)
        if sequence in self.seen:
            return Arrival(
                kind=ArrivalKind.DUPLICATE,
                sequence=sequence,
                expected=self._next_after(self.highest),
            )

        expected = self._next_after(self.highest)
        arrival = self._classify(sequence, expected)
        self.seen.add(sequence)
        if arrival.kind is not ArrivalKind.OUT_OF_ORDER:
            self.highest = max(self.highest, sequence, key=self._ordering_key)
        return arrival

    def _classify(self, sequence: int, expected: int) -> Arrival:
        """Classify a not-yet-seen sequence number.

        Args:
            sequence: The arriving number.
            expected: The number that was expected next.

        Returns:
            The classification.
        """
        if sequence == expected:
            return Arrival(
                kind=ArrivalKind.IN_ORDER, sequence=sequence, expected=expected
            )

        forward = self._distance(expected, sequence)
        if forward is not None:
            return Arrival(
                kind=ArrivalKind.GAP,
                sequence=sequence,
                expected=expected,
                missing=forward,
            )

        behind = self._behind(sequence)
        kind = (
            ArrivalKind.OUT_OF_ORDER
            if behind <= self.reorder_window
            else ArrivalKind.LATE_BEYOND_WINDOW
        )
        return Arrival(kind=kind, sequence=sequence, expected=expected)

    def _distance(self, expected: int, sequence: int) -> int | None:
        """Return how many numbers were skipped, or ``None`` if not ahead.

        Args:
            expected: The number expected next.
            sequence: The number that arrived.

        Returns:
            The count of skipped numbers, or ``None`` when the arrival is behind
            rather than ahead.
        """
        if self.modulus is None:
            return sequence - expected if sequence > expected else None
        forward = (sequence - expected) % self.modulus
        # A wrap is only credible as a small forward step. Interpreted as a
        # forward jump, an arrival far "ahead" in modular space is far more likely
        # to be an ordinary late record, so it is treated as behind.
        return forward if 0 < forward <= self.modulus // 2 else None

    def _behind(self, sequence: int) -> int:
        """Return how far behind the highest seen a number is.

        Args:
            sequence: The number that arrived.

        Returns:
            A non-negative distance.
        """
        highest = self.highest if self.highest is not None else sequence
        if self.modulus is None:
            return highest - sequence
        return (highest - sequence) % self.modulus

    def _next_after(self, sequence: int) -> int:
        """Return the number that follows one, wrapping if a modulus is set.

        Args:
            sequence: The number to advance from.

        Returns:
            The next expected number.
        """
        return sequence + 1 if self.modulus is None else (sequence + 1) % self.modulus

    def _ordering_key(self, sequence: int) -> int:
        """Return a sort key that respects wraparound.

        Under a modulus the raw integer order is wrong across a wrap, so the key
        is the distance travelled from the current highest rather than the value
        itself.

        Args:
            sequence: The number to rank.

        Returns:
            A comparable key.
        """
        if self.modulus is None or self.highest is None:
            return sequence
        return (sequence - self.highest) % self.modulus
