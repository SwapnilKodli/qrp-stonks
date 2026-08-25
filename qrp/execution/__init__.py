"""The order runtime: the lifecycle FSM, idempotency, reconciliation, recovery.

`architecture.md` §10.1-10.2. Every order this package places is journalled, then
presented to the independent Risk Engine, then — and only if approved — handed to
the single :class:`~qrp.core.ports.trading.ExecutionPort`. The standing
no-order-bypasses-Risk gate reads :mod:`qrp.execution.manager` to say so, and
that gate has been ACTIVE since P8.1c.

What is here
------------

* :mod:`qrp.execution.lifecycle` — the managed order: the FSM from
  :mod:`qrp.core.order`, unmodified and un-duplicated, plus the accumulated
  filled quantity ADR-0010 ruled is **data, not state**.
* :mod:`qrp.execution.manager` — the runtime. Journal first, then act.
* :mod:`qrp.execution.journal` — the append-only, hash-chained event log
  recovery rebuilds from.
* :mod:`qrp.execution.recovery` — a pure fold over that log, plus orphan
  detection. It re-submits nothing.
* :mod:`qrp.execution.reconciliation` — internal versus broker state.
  **Reports; never repairs.**
* :mod:`qrp.execution.retry` — bounded exponential backoff whose jitter has no
  random number generator, over an enumeration in which a non-idempotent
  operation cannot be named.
* :mod:`qrp.execution.algorithms` — TWAP, VWAP, POV and Implementation
  Shortfall schedules, benchmarked against **arrival price**.
* :mod:`qrp.execution.composition` — the whole decision path as one thing:
  signal → target weights → sizing → Risk → order. Parameterised by its
  :class:`~qrp.core.ports.trading.ExecutionPort`, and **structurally** so:
  contract 2 puts ``execution`` below ``backtesting``, so no backtest type is
  reachable from here.

What is deliberately not here
------------------------------

**No broker adapter, no stub, and no credential path.** `roadmap.md` M9.2's
IBKR, Alpaca and CCXT adapters need accounts and paid market data, which
[ADR-0030](../../docs/adr/0030-zero-expenditure-until-profitability.md) sets a
zero budget for. They are deferred indefinitely, and a stub would be worse than
their absence: it would let a paper runtime be wired up against something that
looks like a venue and is not.

**No second :class:`~qrp.core.ports.trading.ExecutionPort` implementation.**
P8.1c's :class:`~qrp.backtesting.execution.SimulatedBroker` is the only one, and
M2.3's conformance suite in ``tests/execution_contract`` is the only conformance
suite. This package *consumes* the port; it does not implement it. Note the
direction that follows from `.importlinter` contract 2 — ``execution`` sits
**below** ``backtesting``, so nothing here can import the simulated broker, and a
caller injects it.

**No change to** :mod:`qrp.core.order`. ADR-0010 anticipated ``Order`` gaining a
``filled_quantity`` field at this milestone; ``qrp/core/`` is a boundary prefix
and the tier gate would demand a ratified Tier 3+ record that does not exist. The
field lives in :class:`~qrp.execution.lifecycle.ManagedOrder` instead, which is
where ADR-0010's own reasoning puts it — M1.1 omitted it *"as P9 execution
state"*, and this is P9. Reported in ``docs/execution.md``.
"""

from __future__ import annotations

from qrp.execution.algorithms import (
    ArrivalPrice,
    ExecutionSchedule,
    ImplementationShortfallParameters,
    ParticipationRate,
    ScheduleSlice,
    VolumeProfile,
    implementation_shortfall_schedule,
    participation_schedule,
    slippage_against_arrival,
    twap_schedule,
    vwap_schedule,
)
from qrp.execution.composition import (
    TRACE_VERSION,
    CycleRiskPort,
    DecisionInputs,
    DecisionOutcome,
    DecisionPipeline,
    ReferencePrice,
    to_relative_allocation,
)
from qrp.execution.journal import (
    GENESIS_DIGEST,
    JOURNAL_VERSION,
    EventKind,
    FileJournal,
    InMemoryJournal,
    Journal,
    JournalEntry,
    entry_digest,
    read_journal,
)
from qrp.execution.lifecycle import ManagedOrder
from qrp.execution.manager import ManagedAck, OrderManager, Placement
from qrp.execution.reconciliation import (
    WORKING_STATES,
    Divergence,
    DivergenceKind,
    ReconciliationReport,
    read_broker_orders,
    reconcile,
    working_orders,
)
from qrp.execution.recovery import Orphan, RecoveredBook, recover
from qrp.execution.retry import (
    BackoffPolicy,
    RetryableOperation,
    backoff_schedule,
    jitter_fraction_for,
)

__all__ = [
    "GENESIS_DIGEST",
    "JOURNAL_VERSION",
    "TRACE_VERSION",
    "WORKING_STATES",
    "ArrivalPrice",
    "BackoffPolicy",
    "CycleRiskPort",
    "DecisionInputs",
    "DecisionOutcome",
    "DecisionPipeline",
    "Divergence",
    "DivergenceKind",
    "EventKind",
    "ExecutionSchedule",
    "FileJournal",
    "ImplementationShortfallParameters",
    "InMemoryJournal",
    "Journal",
    "JournalEntry",
    "ManagedAck",
    "ManagedOrder",
    "OrderManager",
    "Orphan",
    "ParticipationRate",
    "Placement",
    "ReconciliationReport",
    "RecoveredBook",
    "ReferencePrice",
    "RetryableOperation",
    "ScheduleSlice",
    "VolumeProfile",
    "backoff_schedule",
    "entry_digest",
    "implementation_shortfall_schedule",
    "jitter_fraction_for",
    "participation_schedule",
    "read_broker_orders",
    "read_journal",
    "reconcile",
    "recover",
    "slippage_against_arrival",
    "to_relative_allocation",
    "twap_schedule",
    "vwap_schedule",
    "working_orders",
]
