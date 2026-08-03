# Real-time ingestion

`ROADMAP.md` P2.3, `ARCHITECTURE.md` §4.3. The live half of the canonical
pipeline: **Market Data → Cleaning → Validation → Storage**.

Three laws hold in `qrp/data/realtime`, each enforced by a test rather than by
convention:

| Law | Enforced by |
|---|---|
| Streaming preserves knowability | `test_ingestion.py`, `test_properties.py` |
| Gaps are reported, never repaired | `test_gaps.py` — asserted as an event **count** |
| Queues are bounded | `test_ingestion.py`; there is no unbounded setting |

---

## 1. Knowability under streaming

Real time is where the point-in-time law is easiest to lose, because "now" feels
self-evident. It is not. Every ingested event carries two distinct instants:

| Field | Meaning | Source |
|---|---|---|
| `event_ts` | When the thing happened in the market | The **venue's** timestamp |
| `available_ts` | When *this platform* received it | The injected `Clock` |

**The gap between them is receipt latency, and it is information** (`skill.md`
§8). A strategy could not have acted on a print until it arrived. A backtest that
assumes zero receipt latency is optimistic in exactly the regime where latency
decides the outcome — fast markets, wide spreads, the moments the strategy was
built for.

Collapsing the two destroys that information silently. There are two ways to do
it and both are forbidden:

- Stamping `available_ts` from the venue's clock — asserts the platform received
  the event at the instant it occurred.
- Stamping it from `datetime.now()` — makes replay non-deterministic, so nothing
  downstream of ingestion can be reproduced.

**There is no `datetime.now()` or `time.time()` call anywhere in the package.**
That is asserted by an AST walk over the parsed source, not a substring search:
the first version of the test searched text and failed on this package's own
docstrings, which discuss `datetime.now()` precisely in order to forbid it.

### The guard is P2.2's, not a copy

A recorded stream is materialised as a Polars frame and passed through
`require_knowable_at_write` and `filter_to_knowable` from
`qrp/data/validation/leakage.py` — the same functions the historical store and
the cleaning pipeline call. Streaming is the guard's **third consumer**, not a
fourth implementation. `test_replay.py` asserts this by identity, because a
second leakage check that agreed with the first today would drift from it
silently, and the failure mode is a backtest that runs fine and is wrong.

```python
from qrp.data.realtime import events_to_frame, knowable_at

recorded = events_to_frame(ingestor.receive(topic, offset))
as_of_then = knowable_at(recorded, decision_ts)   # delegates to P2.2's guard
```

`asof` is mandatory on that path, as everywhere else. There is no "latest".

---

## 2. Backpressure: the overflow policy

Bursts are the normal failure mode of a market-data feed (`ARCHITECTURE.md` §4.3,
burst overload). The queue is bounded, the bound is configured, and **there is no
unbounded setting** — an unbounded queue is an out-of-memory failure waiting for a
volatile day, and it arrives at the worst possible moment.

`StreamOverflowPolicy` has exactly two values:

**`block` — the default, and the setting in all three environments.**
Reading stops until the consumer catches up. Every event is preserved. A consumer
that stalls forever stalls the pipeline, which is **loud**: it is visible to the
monitoring plane and it stops the platform acting on data it cannot keep up with.

**`drop_newest` — completeness traded for liveness.**
Arrivals beyond capacity are discarded and **each one raises an alert** carrying
`repaired: false`, `dropped`, `capacity` and the three lineage fields. A dropped
event is a gap the platform caused, and it is recorded exactly as loudly as one
the venue caused.

### Why `block` is the default

Losing a print silently is worse than halting loudly. A halt is visible; a drop is
visible only in a log nobody is reading at the time it matters. For a platform
whose central claim is that its results are reproducible, the failure that leaves
the data quietly wrong is the worse one — a stalled pipeline produces no result,
which is recoverable, whereas a silently incomplete stream produces a *plausible*
result, which is not.

Backpressure is expressed by construction rather than by a policy check: the
transport is read only when the bounded queue has room, so a consumer that stops
consuming stops the read.

---

## 3. Gap detection reports; it never repairs

`qrp/data/realtime/sequencing.py` classifies; `gaps.py` reports.

### The classifications

| Kind | Meaning | Reported? |
|---|---|---|
| `FIRST` | The first arrival on a stream | No — joining mid-flight is not data loss |
| `IN_ORDER` | Exactly the next expected number | No |
| `UNSEQUENCED` | The source provides no sequence number | No — nothing can be asserted |
| `GAP` | Numbers were skipped | **Yes** |
| `OUT_OF_ORDER` | Behind the highest seen, within the reorder window | **Yes** |
| `LATE_BEYOND_WINDOW` | Further behind than the window allows | **Yes** |
| `DUPLICATE` | A number already seen | **Yes** — never deduplicated |

Two cases deserve their own note.

**Wraparound.** A venue that wraps its counter produces a jump from the maximum
back to zero. Without a declared `sequence_modulus` that reads as an enormous
backwards step and raises a spurious alert on every wrap. With it, the arithmetic
is modular and a wrap is `IN_ORDER` — while a genuine gap across the wrap is still
a gap. When the modulus is unknown the wrap is reported as a late arrival:
**wrong, but visibly wrong**, and the fix is a configuration change. That is why
it is a setting rather than an inference.

**Reordering does not move the highest backwards.** If it did, every recovery from
a late record would raise a spurious gap on the next in-order arrival.

### The rule

> A detected gap produces an **annotation** and an **alert**, and nothing else.

No interpolation. No last-value carry-forward. No synthetic bar. No back-fill.

A fabricated observation is indistinguishable downstream from a real one — same
shape, same timestamps, no marker a feature pipeline would notice — so it corrupts
every backtest that reads it, permanently and without a symptom (`skill.md` §15).

The test that guards this is a **count**: given a stream with a deliberate hole,
the number of events reaching a consumer equals the number that arrived, and a
Hypothesis property extends that to every stream shape. Every structured log
record carries `repaired: false` deliberately — an operator should be able to
confirm the rule from the record itself, because reading the source at three in
the morning is not a workflow anyone follows.

### Annotations are P2.2's model

Gap detection emits `CleaningAnnotation` — the same type the cleaning pipeline
emits, storable by the same path, reviewable in the same workflow. A gap and a bad
tick are the same kind of fact: an observation *about* data, versioned and
bitemporal. Two annotation models would mean two review workflows and two chances
to disagree about what a data defect is.

Severity is always `REVIEW`. A gap is evidence for a human, not grounds for a
pipeline to discard a batch.

An annotation's `available_ts` is the receipt instant of the record that
**revealed** the gap: the platform could not have noticed a hole until something
arrived on the far side of it.

### Staleness

Measured against `asof`, never a wall clock, so replaying a recorded stream
reaches the same verdict as running live. A feed that has produced nothing at all
is **stale by definition** — a dead feed returns nothing rather than raising, and
silence must not look like health.

---

## 4. Deterministic replay

A recorded stream replays to byte-identical output, in this process and in a fresh
one. Without it nothing downstream of ingestion is reproducible, and `skill.md`
§11 makes an unreproducible result unpromotable — the streaming path would
silently disqualify every strategy validated on it.

Three properties make this structural rather than conventional:

- **No wall clock.** Receipt time comes from the injected `Clock`, so a replay
  reproduces the original instants rather than inventing new ones.
- **No randomness, no process-local state.** Sequencing and gap detection are pure
  functions of the arrival order.
- **A canonical rendering.** Prices and volumes are serialised as **strings**, not
  floats: float formatting is the classic way for two machines to disagree about
  identical data, and it would make the cross-process check flaky rather than
  wrong — which is worse.

---

## 5. The transport seam

`RealTimeDataPort` is satisfied by `RealTimeIngestor`, which sits above a narrow
`StreamTransport` Protocol — four methods: `publish`, `consume`, `commit`,
`committed_offset`.

**No transport type crosses the port.** `TransportRecord`, offsets and payloads
stop at the adapter; consumers receive `qrp.core` events. A consumer that could
observe an offset would acquire a dependency on the log's identity, and swapping
the transport would then be a domain change rather than a configuration change.
This is the ArcticDB precedent from P2.1, applied to streaming.

The seam is deliberately smaller than any Kafka client's surface: consumer groups,
partitions, rebalancing and compaction are real Kafka concepts that no caller here
needs to name, and keeping them out is what bounds the eventual swap.

**The transport today is `LocalTransport`**, an in-process durable log. It is an
adapter, not a test double: append-only ordering, stable offsets, committed
consumer positions, replay from an arbitrary offset, and loud failure when closed.
It differs from Redpanda in exactly one respect — it is not durable across
processes — and that is stated rather than hidden.

The Redpanda adapter is **deferred by decision, not missing**:
[ADR-0015](adr/0015-kafka-client-selection.md) requests the Kafka client selection
that `TECH_STACK.md` §3.15 leaves open. Adding it is an adapter behind the same
Protocol, with no change to the port or to anything above it — a claim asserted by
`test_the_transport_seam_is_ready_for_the_redpanda_adapter` rather than argued.

### Disconnects fail loudly

A closed transport raises on every operation. It does not return an empty stream,
because an empty stream is indistinguishable from a quiet market — which is how a
disconnect becomes an unnoticed data gap. An unknown topic is reported for the
same reason: silence and absence must not look alike.

---

## 6. Configuration

Nothing here is hardcoded. A tick feed and a daily-bar feed disagree about every
threshold, and one fixed for either is silently wrong for the other.

```yaml
realtime:
  brokers: localhost:9092
  topic_prefix: qrp.dev
  queue_capacity: 1024
  overflow_policy: block
  reorder_window: 64
  sequence_modulus: null
  max_staleness_seconds: 300
```

Typed as `RealTimeSettings` in `qrp/config/settings.py`. The composition root
reads it and builds `StreamConfig`, following the `StoreLocation` precedent from
P2.1 — so the adapter never depends on the settings library.

---

## Related

- [`docs/data_cleaning.md`](data_cleaning.md) — the annotation model gap detection
  reuses, and the leakage guard
- [`docs/historical_store.md`](historical_store.md) — the bitemporal model
- [`docs/execution_contract.md`](execution_contract.md) — the other half of P2.3
- [ADR-0015](adr/0015-kafka-client-selection.md) — the deferred client selection
