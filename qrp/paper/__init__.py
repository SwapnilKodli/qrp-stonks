"""Paper runtime wiring, byte-identical to live but against a real paper venue.

M-PAPER.1. This package is the platform's **operating mode**, not a rehearsal
for one: the Founder's ruling of 2026-08-31 (recorded in ADR-0047's status
block) is that QRP runs paper-only across many runs, and live capital is not a
near-term step. Everything here is built for repeated operation rather than for
a single proof.

What is here
------------

* :mod:`qrp.paper.credentials` — the three environment variables, read with no
  defaults, refused when absent, and redacted under ``repr``.
* :mod:`qrp.paper.endpoint` — the paper host, and the reason a live host is not
  an expression this package can produce.
* :mod:`qrp.paper.transport` — the only network call, stdlib ``urllib`` so it
  stays inside ``refuse_network``'s chokepoint, behind a Protocol so the default
  suite runs on committed fixtures.
* :mod:`qrp.paper.broker` — the ``ExecutionPort``, routed through Risk.
* :mod:`qrp.paper.account` — the ``BrokerPort`` reconciliation reads.

What is deliberately not here
------------------------------

**No ``HistoricalDataPort``.** Alpaca's market data is governed by the NASDAQ
OMX Global Subscriber Agreement and the NYSE Market Data Display Services
Agreement. ADR-0047 recorded both as UNREAD; ADR-0048 read them. M-PAPER.1 U3
stays blocked on the Founder decision ADR-0048 names, and both agreements count
derived data as the data, so no real-data fixture may be committed. Only
account endpoints — this platform's own orders, positions and balances — are
reached.

**No second conformance suite.** M2.3's suite in ``tests/execution_contract`` is
subclassed unmodified, so paper and backtest are held to one contract.

**No live endpoint.** See :mod:`qrp.paper.endpoint`.
"""

from __future__ import annotations

from qrp.paper.account import (
    AlpacaPaperAccount,
    VenueBook,
    VenuePosition,
)
from qrp.paper.broker import (
    VENUE_STATE,
    AlpacaAck,
    AlpacaPaperBroker,
    as_execution_port,
    is_duplicate_rejection,
    venue_state,
)
from qrp.paper.credentials import REQUIRED, PaperCredentials, from_environment
from qrp.paper.endpoint import (
    LIVE_HOST,
    PAPER_HOST,
    PAPER_PREFIX,
    paper_url,
    require_paper_endpoint,
)
from qrp.paper.transport import (
    ContentShapeError,
    PaperVenueError,
    Transport,
    UrllibTransport,
    VenueResponse,
    decode_json,
)

__all__ = [
    "LIVE_HOST",
    "PAPER_HOST",
    "PAPER_PREFIX",
    "REQUIRED",
    "VENUE_STATE",
    "AlpacaAck",
    "AlpacaPaperAccount",
    "AlpacaPaperBroker",
    "ContentShapeError",
    "PaperCredentials",
    "PaperVenueError",
    "Transport",
    "UrllibTransport",
    "VenueBook",
    "VenuePosition",
    "VenueResponse",
    "as_execution_port",
    "decode_json",
    "from_environment",
    "is_duplicate_rejection",
    "paper_url",
    "require_paper_endpoint",
    "venue_state",
]
