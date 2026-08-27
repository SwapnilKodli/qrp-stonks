# ADR-0015: Python client for the Redpanda / Kafka-API durable log

**Status: Accepted** · **Tier: 2** (`governance.md` §4.2)

> **Retro-accepted under [ADR-0018](0018-governance-model.md).** Tier 2 records
> self-accept at authorship. What is accepted here is the **deferral** and the
> narrow four-method transport seam — not a client. `aiokafka` remains a
> recommendation, and selecting it is a separate decision to be taken against
> P13's measured volumes. Reversal cost is nil: no dependency was added.

**Date:** 2026-08-03 · **Milestone:** `roadmap.md` P2.3 · **Supersedes:** none

## Context

`tech_stack.md` §3.15 selects **Redpanda** as the durable replayable event log,
explicitly "for operational simplicity (single C++ binary, no JVM/ZooKeeper/GC)
and Kafka-API reversibility, **not** latency claims", with Apache Kafka (KRaft) as
the approved alternative and the Kafka wire protocol named as the streaming seam.

It names **no Python client library**, and none is in `uv.lock`. `tech_stack.md`
§10 requires any new dependency to be justified before use, so P2.3 could not
simply pick one — the same situation P2.1 met with the absent Postgres driver,
which became ADR-0012.

`roadmap.md` P2.3 needs a transport behind
:class:`~qrp.core.ports.data.RealTimeDataPort`. That port was declared at M1.1
and returns an ``AsyncIterator[Event]``, which turns out to be the decisive
constraint.

### The candidates

| | `confluent-kafka` | `aiokafka` | `kafka-python` |
|---|---|---|---|
| Backing | librdkafka (C) | pure Python asyncio | pure Python |
| Concurrency model | **synchronous** | native `async`/`await` | synchronous |
| Licence | Apache-2.0 client; Confluent stewardship | Apache-2.0 | Apache-2.0 |
| Throughput | highest of the three | lower | lowest |
| Maintenance | active, vendor-backed | active, community | effectively stalled |

`kafka-python` is out on maintenance alone and is not discussed further.

### Why this is not a coin flip

**The sync/async mismatch is a real architectural cost, not a style preference.**
`confluent-kafka` is synchronous. Bridging it into the declared `AsyncIterator`
requires a thread bridge, and a thread bridge introduces a **second concurrency
model into the ingestion path** — with its own ordering guarantees, its own
shutdown semantics, and its own interaction with the bounded queue and
backpressure policy P2.3 builds. None of that is what M2.3 is for, none of it is
currently tested, and introducing it under a milestone whose centrepiece is the
`ExecutionPort` conformance suite is exactly the scope creep `roadmap.md` sizing
warns against. If librdkafka throughput turns out to matter, it should arrive as
a deliberate performance decision with a benchmark behind it, not as a side
effect of picking a client early.

**`aiokafka` is the likely answer and that is still not sufficient reason to
adopt it now.** It fits the declared surface, the licence is clean, and this ADR
recommends it. But three things are genuinely unresolved:

1. **Throughput headroom is unmeasured.** P13's monitoring and control-plane
   volumes are unspecified. Whether pure-Python asyncio suffices is an empirical
   question nobody has asked yet, and the answer changes the recommendation.
2. **NATS is deferred but coming** (P13, `tech_stack.md` §3.15). If a single
   client strategy across both transports is worth having, that argues for
   deciding both together rather than fixing one now.
3. **The client choice inherits the seam's optionality.** Redpanda was chosen
   *because* the Kafka API makes it replaceable. Committing to a client before
   the load is known spends that optionality for nothing.

**The practical argument.** The Docker daemon has stopped three times across
P2.1–P2.3. A client whose only meaningful verification is an integration test
against a container that may not start would leave an unverified dependency in
the lockfile and a skipped test — strictly worse than a local transport that the
hermetic suite exercises in full.

## Decision

**Defer the client selection. Add no dependency at P2.3.**

Implement the transport as an adapter behind a narrow Protocol,
:class:`~qrp.data.realtime.transport.StreamTransport`, with an in-process
implementation (:class:`~qrp.data.realtime.transport.LocalTransport`) satisfying
the whole contract: append-only ordering, stable offsets, committed consumer
positions, replay from an arbitrary offset, and loud failure on a closed
transport.

The seam is deliberately smaller than any Kafka client's surface. Consumer
groups, partitions, rebalancing and compaction are real Kafka concepts that no
caller in this platform needs to name, and keeping them out is what bounds the
eventual swap. Four methods: `publish`, `consume`, `commit`, `committed_offset`.

### Recommendation to the Authority

Adopt **`aiokafka`**, on these grounds: it matches the declared `AsyncIterator`
surface with no thread bridge, its licence is Apache-2.0 with no vendor
entanglement, and the reversibility hedge that justified Redpanda applies equally
to it. Revisit only if a measured throughput requirement exceeds what pure-Python
asyncio delivers — at which point the correct response is a benchmark and a
superseding ADR, not an undocumented swap.

If the Authority prefers to wait for P13's volumes, the local transport is
sufficient through P4 with no further cost, because nothing above the seam
depends on which side of it is real.

## Consequences

### Accepted

- **The Redpanda round-trip is unverified.** `tests/data/realtime/
  test_redpanda_integration.py` asserts the broker is reachable on both published
  ports and that the transport seam is in place; it cannot assert a produce/
  consume cycle without a client. This is a stated gap, visible in the test
  report, not a silent one.
- **The local transport is not durable across processes.** Offsets and records
  live in memory, so a restart loses them — the one respect in which it differs
  from Redpanda. It is documented in the module, and it is why the cross-process
  replay determinism test replays from a recorded stream rather than from the log.
- **Phase 2 closes with the streaming transport deferred by decision.** Recorded
  here as a decision rather than an omission, which is the distinction this ADR
  exists to draw.

### Gained

- No unratified dependency in `uv.lock`, and no dependency whose only
  verification is a container that keeps stopping.
- The whole ingestion path — receipt stamping, bounded queues and backpressure,
  sequencing, gap detection, the leakage guard, deterministic replay — is
  exercised hermetically and at 100% branch coverage, without a broker.
- The swap is demonstrably bounded, and that claim is asserted by test rather
  than argued: `test_the_transport_seam_is_ready_for_the_redpanda_adapter`
  fails if the seam widens.

### Rejected alternatives

- **Adopt `confluent-kafka` now** — rejected on the thread-bridge cost above,
  which would put a second concurrency model into the ingestion path under a
  milestone that needs neither.
- **Adopt `aiokafka` now** — likely correct, and still premature. "Likely
  correct" is how unratified decisions get laundered into a lockfile.
- **Write no transport and defer P2.3's streaming work** — rejected: the
  knowability model, backpressure policy and gap-detection semantics are the
  substance of the milestone and none of them needs a broker.

## Decision requested

Select the Kafka-API client for `tech_stack.md` §3.15 — `aiokafka` recommended —
or direct that the selection wait for P13's measured throughput requirements. In
either case, confirm that the local transport is an acceptable adapter for
P2.3–P4.
