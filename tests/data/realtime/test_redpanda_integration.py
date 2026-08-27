"""Integration: the Redpanda container, over the Kafka wire protocol.

**Currently reachability-only, and deliberately so.** `tech_stack.md` §3.15
approves Redpanda but names no Python client, and §10 forbids adding one without
justification. ADR-0015 requests that selection and states the trade-off; until it
is ratified there is no client with which to round-trip a record, so this module
verifies what it can — that the broker is up and speaking on its Kafka and admin
ports — and says plainly what it cannot.

That is not a placeholder. It is the honest boundary of what can be asserted
without an unratified dependency, and it makes the gap visible in the test report
rather than only in a document. The round-trip test goes here, unchanged in shape,
the moment ADR-0015 is decided: the transport seam is
:class:`~qrp.data.realtime.transport.StreamTransport`, so the Redpanda adapter
slots in behind the same port with no change above it.

Skipped when the container is absent rather than failed or retried
(`contributing.md` §17: a flaky test is a defect, and a retry hides it). Run the
stack first::

    docker compose up -d
"""

from __future__ import annotations

import socket
from typing import Final

import pytest

from qrp.data.realtime import LocalTransport, StreamTransport

#: Kafka API port published by the compose service.
REDPANDA_KAFKA_PORT: Final = 9092

#: Admin API port, used to distinguish "listening" from "actually Redpanda".
REDPANDA_ADMIN_PORT: Final = 9644


def _port_is_open(port: int) -> bool:
    """Report whether a local TCP port is accepting connections.

    Args:
        port: The port to probe.

    Returns:
        ``True`` if a connection succeeds within a short timeout.
    """
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.0):
            return True
    except OSError:
        return False


requires_redpanda = pytest.mark.skipif(
    not _port_is_open(REDPANDA_KAFKA_PORT),
    reason=(
        f"Redpanda is not reachable on port {REDPANDA_KAFKA_PORT}; run "
        f"`docker compose up -d`. Skipped rather than retried: a "
        f"container-dependent test that flakes is a defect, not something to "
        f"paper over (contributing.md 17)."
    ),
)


@requires_redpanda
def test_the_redpanda_broker_is_reachable() -> None:
    """The durable log is up and listening on both published ports.

    The limit of what can be asserted without a Kafka client. It is worth
    asserting anyway: it distinguishes "the transport is deferred by decision"
    from "the infrastructure was never stood up", and those are very different
    states to hand to whoever ratifies ADR-0015.
    """
    assert _port_is_open(REDPANDA_KAFKA_PORT)
    assert _port_is_open(REDPANDA_ADMIN_PORT), (
        "the Kafka port is open but the admin port is not; something is "
        "listening on 9092 that is probably not Redpanda"
    )


@requires_redpanda
def test_the_transport_seam_is_ready_for_the_redpanda_adapter() -> None:
    """The port a Redpanda adapter must satisfy is already in place.

    What this establishes for ADR-0015: adopting a Kafka client is an adapter
    behind :class:`~qrp.data.realtime.transport.StreamTransport`, not a change to
    the ingestion path, the port, or anything above them. The swap is bounded, and
    this is the assertion that says so.
    """
    assert isinstance(LocalTransport(), StreamTransport)

    surface = {
        name
        for name in dir(StreamTransport)
        if not name.startswith("_") and callable(getattr(StreamTransport, name, None))
    }

    assert surface == {"publish", "consume", "commit", "committed_offset"}, (
        f"the transport seam has drifted to {sorted(surface)}. Every method here "
        f"is one a Redpanda adapter must implement, so widening it widens the "
        f"cost of the swap tech_stack.md 3.15 chose Redpanda to keep cheap."
    )
