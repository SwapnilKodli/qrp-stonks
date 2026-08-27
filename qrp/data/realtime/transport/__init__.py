"""Durable-log transports behind :class:`~qrp.core.ports.data.RealTimeDataPort`.

The Kafka wire protocol is the seam (`tech_stack.md` §3.15), so a Redpanda
adapter and the in-process :class:`LocalTransport` are interchangeable without
any change above this package. ADR-0015 requests the Kafka client selection that
the Redpanda adapter needs.
"""

from __future__ import annotations

from qrp.data.realtime.transport.base import (
    StreamTransport,
    TransportError,
    TransportRecord,
)
from qrp.data.realtime.transport.local import LocalTransport

__all__ = [
    "LocalTransport",
    "StreamTransport",
    "TransportError",
    "TransportRecord",
]
