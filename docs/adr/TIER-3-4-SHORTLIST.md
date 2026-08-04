# Tier 3–4 shortlist — what the Founder still has to decide

The ten `Proposed` ADRs were triaged under the `GOVERNANCE.md §4.2` gating test,
as [ADR-0018](0018-governance-model.md) directs. **Four self-accepted. Seven
remain.** This document is the whole of what still needs a human signature.

**Nothing here has been decided.** Tier 3 and Tier 4 records are the Founder's,
and no agent may ratify one. Where a source ADR carries a recommendation, it is
reproduced as a recommendation and labelled as such.

---

## What cleared, and why

Retro-accepted at their original authorship dates. Tier 1–2 records self-accept
(`GOVERNANCE.md §7.1`); their decisions are unchanged, only their statuses.

| ADR | Tier | Why it is not Tier 3 | Measured reversal cost |
|---|---|---|---|
| [0002](0002-rust-toolchain-floor.md) Rust toolchain floor | 2 | A version *floor*, not a technology selection. No boundary, no schema, no guarantee. | 1 line in `ROADMAP.md`, 1 in CI |
| [0004](0004-repository-layout.md) Repository layout | 2 | A `src/` move relocates a directory; it does not rename the package, alter the module tree, or touch any `.importlinter` contract. | **8 lines across 5 files** — at the threshold, not over it |
| [0005](0005-contract-mutation-gate.md) Contract mutation gate | 2 | *Adds* a gate. Strengthening enforcement is not a boundary change. The `dashboard → reporting` question turned out to be a sibling-independence **mutation case inside the gate**, not an open contract decision. | delete 2 files, 1 CI job |
| [0015](0015-kafka-client-selection.md) Kafka client | 2 | Its decision is **to defer and add no dependency**. Accepting it ratifies the deferral and the four-method transport seam, not a client. | nil — nothing was added |

**A note on 0004's measurement.** Its own text claimed 298 import sites. The
measured cost is 8 lines in 5 files, because a `src/` move does not rename the
package. That ~37× overstatement is the case `GOVERNANCE.md §8.8` was written
from, and it is why the tier of every record above is stated against a
measurement rather than a category.

**Asymmetry worth naming:** 0005 is Tier 2 to *add* and Tier 4 to *remove*
(`GOVERNANCE.md §8.10`). Strengthening a gate is cheap; weakening one is not.

---

## Tier 4 — non-delegable

### [ADR-0010](0010-order-fsm-missing-edges.md) — two missing edges in the order FSM

**Escalated by:** gating clause (4), production-safety surface. One of the two
gaps is the **risk-veto** path.

**Blocks:** P7.1, where the no-order-bypasses-Risk gate activates.

**What is being asked:** choose a resolution for the risk-veto gap and the
partial-fill gap, and amend `ARCHITECTURE.md §10.1` — or confirm the diagram is
correct as drawn and both are handled outside the FSM.

**Why no agent may take this.** `GOVERNANCE.md §9` makes the risk veto
non-delegable without exception. A stranded order on a vetoed path is exactly the
silent-loss shape the veto exists to prevent, and it cannot be validated by the
mechanical gates: the gate that would catch it is the one this decision unblocks.

---

## Tier 3 — Founder ratifies, blockers first

Ordered by what they block, per `GOVERNANCE.md`'s blast-radius rule.

### 1. [ADR-0012](0012-postgres-driver-and-migrations.md) — PostgreSQL driver, toolkit and migrations

**Escalated by:** Primary/core technology selection **and** a migration tool,
which means stored-data schema — auto-Tier 3 regardless of line count.

**Blocks:** M3.3, the next scheduled milestone.

**Evidence already gathered:** the
[0012 decision brief](0012-DECISION-BRIEF.md) carries measured driver spikes
against a real AGE database, and `COPY` into the edge log measured at
**118,473 rows/second**.

**Coupled with:** ADR-0017 below. They are one sitting, not two.

### 2. [ADR-0017](0017-postgres-age-pgvector-image.md) — PostgreSQL 17 with both AGE and pgvector

**Escalated by:** Primary/core technology, and it decides whether AGE is
load-bearing at all.

**Blocks:** M3.3, jointly with 0012.

**Evidence already gathered, measured not estimated:**

| | measured |
|---|---|
| `postgresql-17-age` | PGDG package, 1.7.0~rc0 — a **release candidate** |
| `postgresql-17-pgvector` | PGDG package, 0.8.6 |
| Custom image cost | a **two-line Dockerfile**, no source build, no constitutional amendment |
| Recursive CTE, 100k nodes / 1M edges | **0.95 ms median**, 1.45 ms p95 |
| Apache AGE 2-hop, 2k nodes / 10k edges | **39.27 ms median** — 39% of the §20 budget at 1% of the scale |
| AGE edge ingest | 178 edges/s, against 118,473 rows/s by `COPY` |

**Recommendation carried in the ADR (a recommendation, not a decision):** take
the custom PG17 + AGE + pgvector image *and* build M3.3's projection in SQL,
leaving AGE installed but not load-bearing. **A dissent is recorded** in favour of
dropping AGE outright, which the same measurements also support and which costs
an `ARCHITECTURE.md §20` and `TECH_STACK.md §3.12` amendment.

Six rows in that ADR remain **UNVERIFIED**, each with what would close it.

### 3. [ADR-0013](0013-leakage-guard-placement.md) — the leakage guard lives in `qrp.data.validation`

**Escalated by:** gating clause (3), scientific-guarantee blast radius. The guard
enforces the point-in-time law.

**Blocks:** P12.

**The real tension, which is not a preference:** the guard lives in `qrp/data`,
which contract 9 makes unreachable from the learning plane, and it cannot move to
`core` under the purity contract. Ratifying it means accepting that the learning
plane is outside the guard's reach.

### 4. [ADR-0009](0009-value-object-idiom.md) — stdlib dataclasses in `core`, Pydantic at boundaries

**Escalated by:** gating clause (2), measured reversal cost. **`@dataclass`
appears at 12 sites across 10 files in `qrp/core`** — over the >5-file threshold.

**Blocks:** nothing scheduled. The idiom is already implemented and enforced by an
AST purity scan.

Measured baselines already recorded: `Money` construction 900 ns, `Money.__add__`
1.3 µs, `Bar` construction 4.3 µs including its guards.

### 5. [ADR-0008](0008-port-protocol-adapter-split.md) — ports in `core`, implementations in adapters

**Escalated by:** it adopts a **standing pattern binding every future port**,
which is the architecturally-significant test. Under `GOVERNANCE.md §4.3` the
"unsure" case escalates one tier, and this is that case: the pattern does not
*change* a dependency contract, it fixes the reading of one.

**Blocks:** nothing today; P2's `HistoricalDataPort` and P9's `BrokerPort` face
the same question and would otherwise re-litigate it.

### 6. [ADR-0006](0006-configuration-code-data-split.md) — `qrp/config/` code vs root `config/` data

**Escalated by:** gating clause (2). Reversal touches **7 Python files in
`qrp/config` and 7 data files in root `config/` — 14 files**, over the threshold.

**Blocks:** nothing scheduled.

---

## Summary

| | count | ADRs |
|---|---|---|
| Self-accepted (Tier 2) | 4 | 0002, 0004, 0005, 0015 |
| Founder decides (Tier 3) | 6 | 0012, 0017, 0013, 0009, 0008, 0006 |
| Founder decides (Tier 4, non-delegable) | 1 | 0010 |

**Three block scheduled work:** 0012 and 0017 gate M3.3 and are one sitting;
0013 gates P12; 0010 gates P7.1.

**Four block nothing** — 0009, 0008, 0006, and the already-cleared 0004. They are
Tier 3 by measurement rather than by urgency, and can wait without cost.

The [ratification brief](RATIFICATION_BRIEF.md) supplies the per-ADR summaries
for the sitting. It is the last artifact the old process produced.

---

### Honest limits of this triage

- **`0008` and `0006` are the two calls most open to challenge.** Neither changes
  a boundary; both were escalated by the "unsure escalates one tier" rule and, for
  0006, by a file count that includes files that would *move* rather than be
  rewritten. A reasonable reading puts both at Tier 2. They are listed as Tier 3
  because escalating on doubt is the rule, and because neither blocks anything, so
  the cost of the caution is zero.
- **Correction (ADR-0020).** An earlier revision of this document said the
  reversal cost was unmeasured for "0012, 0017, 0013 and 0010". **That was wrong
  about 0017**, which carries a measured cost in its own §7: reversing the custom
  image is a ~6-line Dockerfile plus one `image:` line in `docker-compose.yml`,
  verified against a `qrp/knowledge/` that holds only `__init__.py` files. The
  error was found by reading the ADRs rather than trusting this summary — the
  §8.7 discipline applied to a document that had itself skipped it.

  Every Tier 3+ record now carries a machine-checked `Reversal-Cost:` field:

  | Record | Reversal cost |
  |---|---|
  | 0017 | **measured** — files=2, lines=6 |
  | 0018, 0019 | **measured** — from `git … --numstat` |
  | 0006 | files=14 measured; **lines outstanding** |
  | 0009 | files=10 measured; **lines outstanding** |
  | 0008, 0010, 0012, 0013 | **UNMEASURED**, each with a stated reason |

  The four `UNMEASURED` records are mostly unmeasured *because the decision is
  unmade*: 0010 asks the Founder to choose between resolutions with different
  costs, and 0012's cost depends on which driver is selected. Measuring before
  the choice would cost a change nobody has decided to make.
- **ADR-0017 was not among the ten** the review triaged — it was filed after the
  review was written. It is included here because it is `Proposed`, Tier 3, and
  jointly blocks M3.3 with 0012; leaving it out would have made this shortlist
  incomplete on the one milestone that is actually blocked.
