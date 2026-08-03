"""Gap detection: report what is missing, never manufacture it.

The rule this module exists to enforce, stated once so it cannot be softened by
implication: **a detected gap produces an annotation and an alert, and nothing
else**. No interpolation, no last-value carry-forward, no synthetic bar, no
back-fill. A fabricated observation is indistinguishable downstream from a real
one — it has the same shape, the same timestamps, and no marker a feature pipeline
would notice — so it corrupts every backtest that reads it, permanently and
silently (`skill.md` §15; `ARCHITECTURE.md` §4.3).

Annotations reuse the P2.2 model (:class:`~qrp.data.cleaning.CleaningAnnotation`)
rather than a parallel one. A gap and a bad tick are the same kind of fact — an
observation about data, versioned and bitemporal — and two annotation models would
mean two review workflows, two storage paths and two chances to disagree.

Severity is always ``REVIEW``. A gap is evidence for a human, not grounds for a
pipeline to discard a batch.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Final

from qrp.core.event import Timestamp
from qrp.core.logging import LoggerPort, LogLevel, LogRecord
from qrp.data.cleaning.annotations import CleaningAnnotation
from qrp.data.historical.audit import Lineage
from qrp.data.realtime.sequencing import Arrival, ArrivalKind
from qrp.data.validation.result import Severity

#: Rule id recorded on every sequence-derived annotation.
SEQUENCE_RULE_ID: Final = "stream_sequence"

#: Rule id recorded on every staleness annotation.
STALENESS_RULE_ID: Final = "stream_staleness"

#: Bumped when the classification logic changes, so a historical annotation stays
#: attributable to the logic that produced it (the P2.2 convention).
RULE_VERSION: Final = 1

#: What each anomalous arrival means, in the words a reviewer needs.
_EXPLANATIONS: Final[dict[ArrivalKind, str]] = {
    ArrivalKind.GAP: (
        "the venue emitted records the platform never received; replay the "
        "durable log to recover them. Nothing has been synthesised"
    ),
    ArrivalKind.OUT_OF_ORDER: (
        "arrived behind the highest seen but within the reorder window; ordinary "
        "network reordering, recorded rather than corrected"
    ),
    ArrivalKind.LATE_BEYOND_WINDOW: (
        "arrived further behind than the reorder window allows; too late to be "
        "ordinary reordering"
    ),
    ArrivalKind.DUPLICATE: (
        "a sequence number already seen; may be a venue retransmission or a "
        "genuine duplicate, so it is reported rather than deduplicated"
    ),
}


@dataclass(frozen=True, slots=True, kw_only=True)
class GapDetector:
    """Turns arrival classifications and feed staleness into annotations.

    Holds no state: every method is a pure function of its arguments, so the same
    stream always yields the same annotations regardless of when it is processed.
    Sequence state lives in :class:`~qrp.data.realtime.sequencing.SequenceTracker`.

    Attributes:
        stream: Identifier of the stream being watched, recorded as the
            annotation's symbol so gaps are attributable per feed.
        max_staleness: How long the feed may be silent before it is reported.
            Settings-driven: a tick feed and a daily-bar feed disagree entirely
            about what silence means.
        logger: Sink for the structured detection record.
        lineage: Run identity stamped on every log line.
    """

    stream: str
    max_staleness: timedelta
    logger: LoggerPort
    lineage: Lineage

    def inspect(
        self, arrival: Arrival, *, event_ts: Timestamp, received_at: Timestamp
    ) -> CleaningAnnotation | None:
        """Report an anomalous arrival, or ``None`` when there is nothing to say.

        Args:
            arrival: The classification from the sequence tracker.
            event_ts: The venue's timestamp for the arriving record.
            received_at: When the platform received it, from the injected
                ``Clock``. Becomes the annotation's ``available_ts``: the gap
                could not have been noticed before the record that revealed it
                arrived.

        Returns:
            A ``REVIEW`` annotation, or ``None`` for an unremarkable arrival.
        """
        if not arrival.is_anomalous:
            return None

        detail = (
            f"sequence {arrival.sequence} on {self.stream}: {arrival.kind.value} "
            f"(expected {arrival.expected}"
            f"{f', {arrival.missing} missing' if arrival.missing else ''}) — "
            f"{_EXPLANATIONS[arrival.kind]}"
        )
        self._log(
            event="realtime.gap_detected",
            fields={
                "stream": self.stream,
                "kind": arrival.kind.value,
                "sequence": arrival.sequence,
                "expected": arrival.expected,
                "missing": arrival.missing,
                "repaired": False,
            },
            timestamp=received_at,
        )
        return CleaningAnnotation(
            rule_id=SEQUENCE_RULE_ID,
            rule_version=RULE_VERSION,
            parameters=f'{{"kind":"{arrival.kind.value}"}}',
            symbol=self.stream,
            target_event_ts=event_ts,
            severity=Severity.REVIEW,
            detail=detail,
            event_ts=event_ts,
            available_ts=received_at,
            tx_ts=received_at,
        )

    def inspect_staleness(
        self, *, last_event_ts: Timestamp | None, asof: Timestamp
    ) -> CleaningAnnotation | None:
        """Report a feed that has gone quiet for longer than tolerated.

        Measured against ``asof`` rather than a wall clock, so the check means the
        same thing replaying a recorded stream as it does live — the P2.2
        freshness convention.

        A feed that has produced nothing at all is stale by definition. Silence
        and health must not look alike: a dead feed returns nothing rather than
        raising, which is precisely why it needs its own detection.

        Args:
            last_event_ts: Venue timestamp of the most recent event, or ``None``
                if the feed has produced none.
            asof: The instant to measure against, from the injected ``Clock``.

        Returns:
            A ``REVIEW`` annotation, or ``None`` if the feed is fresh enough.
        """
        if last_event_ts is not None and asof - last_event_ts <= self.max_staleness:
            return None

        age = "no events at all" if last_event_ts is None else str(asof - last_event_ts)
        detail = (
            f"{self.stream} is stale at {asof.isoformat()}: {age}, exceeding the "
            f"configured {self.max_staleness} tolerance. Reported only — no event "
            f"has been synthesised to fill the silence"
        )
        self._log(
            event="realtime.staleness_detected",
            fields={
                "stream": self.stream,
                "last_event_ts": (
                    None if last_event_ts is None else last_event_ts.isoformat()
                ),
                "max_staleness_seconds": self.max_staleness.total_seconds(),
                "repaired": False,
            },
            timestamp=asof,
        )
        return CleaningAnnotation(
            rule_id=STALENESS_RULE_ID,
            rule_version=RULE_VERSION,
            parameters=f'{{"max_staleness_seconds":{self.max_staleness.total_seconds()}}}',
            symbol=self.stream,
            target_event_ts=last_event_ts if last_event_ts is not None else asof,
            severity=Severity.REVIEW,
            detail=detail,
            event_ts=last_event_ts if last_event_ts is not None else asof,
            available_ts=asof,
            tx_ts=asof,
        )

    def _log(
        self, *, event: str, fields: dict[str, object], timestamp: Timestamp
    ) -> None:
        """Emit one structured detection record.

        ``repaired`` is always ``False`` and is emitted deliberately: an operator
        reading the log should be able to confirm from the record itself that
        nothing was fabricated, without reading this source.

        Args:
            event: The event name.
            fields: Detection-specific fields.
            timestamp: When the detection was made, from the injected ``Clock``.
        """
        self.logger.emit(
            LogRecord(
                timestamp=timestamp,
                level=LogLevel.WARNING,
                service="qrp.data.realtime",
                event=event,
                run_id=self.lineage.run_id,
                config_hash=self.lineage.config_hash,
                correlation_id=self.lineage.correlation_id,
                fields=fields,
            )
        )
