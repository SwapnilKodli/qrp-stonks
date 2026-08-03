"""Real-time ingestion: normalise, sequence, detect gaps, replay deterministically.

The `ARCHITECTURE.md` §4.3 module. Three laws hold here, and each is enforced by a
test rather than by convention:

**Streaming preserves knowability.** ``available_ts`` is the instant *this
platform* received an event, read from the injected ``Clock``; the venue's
``event_ts`` is preserved separately. The gap between them is receipt latency,
which is information a backtest needs (`skill.md` §8). There is no
``datetime.now()`` in this package.

**Gaps are reported, never repaired.** A missing sequence number, an out-of-order
arrival and a stale feed all produce a P2.2 annotation and a structured alert.
Nothing is interpolated, carried forward, or back-filled. A synthesised
observation is indistinguishable downstream from a real one, so it corrupts every
backtest that reads it, silently and permanently (`skill.md` §15).

**Queues are bounded.** The overflow policy is explicit and configured; there is
no unbounded setting, because an unbounded queue is an out-of-memory failure
waiting for a volatile day.

The transport behind the port is currently the in-process
:class:`~qrp.data.realtime.transport.LocalTransport`. The Kafka wire protocol is
the seam (`TECH_STACK.md` §3.15), and ADR-0015 requests the client selection the
Redpanda adapter needs; swapping one for the other changes nothing above
:mod:`qrp.data.realtime.transport`.
"""

from __future__ import annotations

from qrp.data.realtime.gaps import (
    RULE_VERSION,
    SEQUENCE_RULE_ID,
    STALENESS_RULE_ID,
    GapDetector,
)
from qrp.data.realtime.replay import (
    STREAM_COLUMNS,
    canonicalise_events,
    canonicalise_frame,
    events_to_frame,
    knowable_at,
)
from qrp.data.realtime.sequencing import Arrival, ArrivalKind, SequenceTracker
from qrp.data.realtime.subscription import (
    BarDecoder,
    BoundedEventQueue,
    EventDecoder,
    RealTimeIngestor,
    StreamConfig,
)
from qrp.data.realtime.transport import (
    LocalTransport,
    StreamTransport,
    TransportError,
    TransportRecord,
)

__all__ = [
    "RULE_VERSION",
    "SEQUENCE_RULE_ID",
    "STALENESS_RULE_ID",
    "STREAM_COLUMNS",
    "Arrival",
    "ArrivalKind",
    "BarDecoder",
    "BoundedEventQueue",
    "EventDecoder",
    "GapDetector",
    "LocalTransport",
    "RealTimeIngestor",
    "SequenceTracker",
    "StreamConfig",
    "StreamTransport",
    "TransportError",
    "TransportRecord",
    "canonicalise_events",
    "canonicalise_frame",
    "events_to_frame",
    "knowable_at",
]
