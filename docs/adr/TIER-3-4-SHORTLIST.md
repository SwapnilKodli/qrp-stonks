# Tier 3–4 shortlist — what the Founder still has to decide

Triaged under the `governance.md §4.2` gating test, as
[ADR-0018](0018-governance-model.md) directs. This document is the whole of what
still needs a human signature.

**The M-GOV.1 sitting of 2026-08-12 cleared the backlog from ten to four** — see
[ADR-0029](0029-ratification-sitting-m-gov-1.md) — **and ADR-0028 closed itself
on 2026-08-13, taking it to three.**

**M12.B U3 filed nine more on 2026-08-26**, taking the list to fourteen. Ten of
those fourteen are one decision with ten parts — the stored-data schema batch
below — and the four that are not are listed after it.

**The P12.C sitting of 2026-08-27 ratified six of the batch** — the PostgreSQL
half — see [ADR-0042](0042-ratification-sitting-p12-c.md). The count is given
exactly in *Ratified 2026-08-27* below.

!!! note "Counted again at M13.1 U0, 2026-08-31"
    **Ten records remain `Proposed`**, counted from `README.md` rather than
    carried forward from the sentence this note replaces — which said seven and
    had not been recounted since two more were filed.

    | | records |
    |---|---|
    | ClickHouse schemas | 0033, 0034, 0035, 0036 |
    | standalone | 0003, 0026, 0027, 0031 |
    | filed since | 0043, 0044 |

!!! success "Recounted at M-LEDGER.1 U0.6, 2026-08-31 — nine, and the abstention is closed"
    **Nine records remain `Proposed`**, counted from `README.md`: 0033, 0034,
    0035, 0036 (ClickHouse) and 0003, 0026, 0027, 0031, 0044 (standalone).

    Two left the count at this sitting. **[0046](0046-trial-ledger-schema.md) is
    `Accepted`** — ratified as filed. **[0043](0043-validation-history-name-collision.md)
    is `Resolved`** — the Founder selected its option (b) on 2026-08-30.

    **The abstention recorded at M-LEDGER.1 U0 is closed.** That note said 0043
    had an answer while its status line still read `Proposed`, because
    `governance.md` §7.2 forbids an agent ratifying a Tier 3–4 record. The
    Founder has now ratified both, and the status lines say so.

    What 0046 released: v0's one failing clause (durable trial counts),
    `roadmap.md` M8.3 T7 — unmet since P8.3a, the oldest in the project — and
    P12.C U3.1's process-boundary requirement.

    [ADR-0045](0045-zero-cost-historical-price-sources.md) was ratified at the
    same sitting and is **not** in that count.

## The persistence batch — one decision, ten parts

**Filed together at M12.B U3 on 2026-08-26.** Ten records, one per stored-data
schema `architecture.md` §6.4 specifies. Nine are new; [0032](0032-validation-history-trial-count-persistence.md)
has been open since P8.3a.

They are **separate records because they are separable decisions**. Bundling them
into one ADR would force an all-or-nothing vote on ten independent tables, and
four of them block milestones that have not started.

**None of them recommends anything.** `governance.md` §5.1 makes any stored-data
schema Tier 3 and §4.2 makes it so regardless of line count, because durable data
is the one-way door.

| Record | Table | Store | Tier | Releases | Cost of waiting |
|---|---|---|---|---|---|
| [0032](0032-validation-history-trial-count-persistence.md) | `validation_history` | PostgreSQL | 3 | **M8.3 T7** (already due) | **An acceptance criterion is unmet now** |
| [0033](0033-prediction-history-schema.md) | `prediction_history` | ClickHouse | 3 | P12.1 | Calibration cannot answer *"drifted since when"* |
| [0034](0034-prediction-outcomes-schema.md) | `prediction_outcomes` | ClickHouse | 3 | P12.2 | A revised label has nowhere to go |
| [0035](0035-feature-importance-history-schema.md) | `feature_importance_history` | ClickHouse | 3 → **4** if the caveat column is in scope | P12.2 T2 | `skill.md` §21's *"which features failed"* has no answer |
| [0036](0036-model-drift-history-schema.md) | `model_drift_history` | ClickHouse | 3 | P12.5, **§11.4's nine SLOs** | Detector false-alarm rate is unmeasurable |
| [0037](0037-research-memory-schema.md) | `research_memory` | PostgreSQL + pgvector | 3 | P12.3, P12.6 | **Running cost** — every retirement reason computed is lost |
| [0038](0038-research-queue-schema.md) | `research_queue` | PostgreSQL | 3 → **4** on option (b) | P12.3 T4, **P12.6 T1** | M12.B U2's decay detector stops one step short |
| [0039](0039-event-impact-database-schema.md) | `event_impact_database` | PostgreSQL | 3 → **4** on option (a) | P12.2 | Event attribution is unbuildable |
| [0040](0040-knowledge-graph-nodes-schema.md) | `knowledge_graph_nodes` | PostgreSQL / AGE | 3 | M3.3 T3 | Nothing in progress |
| [0041](0041-knowledge-graph-edge-log-schema.md) | `edgelog.kg_edge_events` | PostgreSQL | **4** | M3.3 T1 | Nothing in progress |

### Three things worth reading before the sitting

**One record is Tier 4 outright.** [0041](0041-knowledge-graph-edge-log-schema.md)
carries a leakage guard, and §20 names the failure in its own words: *"Backtests
query the AGE projection materialized `asof available_ts <= decision_ts`;
**otherwise look-ahead enters through the graph**."* A wrong `available_ts` on
that table is silent in every backtest that reads the projection, and no later
check can distinguish a wrong row from a right one. §4.3's *unsure* on the
Scientific-guarantee lens escalates it mechanically.

Three more carry a **stated escalation rather than an applied one** — 0035, 0038
and 0039. In each the *unsure* is about an option rather than about the table
§6.4 specifies, so the record is filed at Tier 3 and says precisely which reading
makes it Tier 4. That reading is the Founder's.

**Four of the ten are ClickHouse, and there is no ClickHouse migration
mechanism.** `scripts/migrate.py` applies `migrations/NNNN_*.sql` to PostgreSQL
and nothing else. Adopting 0033, 0034, 0035 or 0036 means building one first —
measured into each of those four reversal costs, and the reason their `files=`
counts exceed the PostgreSQL records'.

**One deferral has a running cost.** [0037](0037-research-memory-schema.md)'s
`research_memory` is the anti-forgetting store. M12.A U2 computes retirement
reasons today and drops them; every falsified hypothesis not recorded is one that
can be paid for twice. The other nine cost a blocked milestone, which is a
one-off.

### A gap found while deriving the set, reported and not resolved

`architecture.md` §21.2 and §18.1 both name a **Learning Queue** and a
**Retraining Queue** as distinct artifacts — *"the Learning Queue holds
drift/decay signals awaiting triage; the Retraining Queue holds approved research
jobs"* — and §11.4 gives the Learning Queue **two SLOs**, depth and oldest-item
age, with Warn and Page levels.

**§6.4 defines no table for either.** It specifies `research_queue` and nothing
else queue-shaped. Either `research_queue` is meant to serve all three roles
through its `state` column, or two schemas are missing from §6.4.

`architecture.md` is a **boundary file**, so this is reported rather than
resolved and **no record is authored for it**. It is noted here because a
Founder reading [0038](0038-research-queue-schema.md) will otherwise have to
work out on their own whether that one table is meant to be three.

---

## The four standalone records

| Record | Tier | Blocks | In one line |
|---|---|---|---|
| [0003](0003-arcticdb-production-licensing.md) | 3 | nothing scheduled | **Newly filed 2026-08-12** — the reserved trigger fired when [0030](0030-zero-expenditure-until-profitability.md) set the data-infra budget to zero. BSL 1.1's Additional Use Grant and the vendor FAQ do not agree, and which reading binds is a legal question. **Recommends nothing.** |
| [0026](0026-cold-clone-verification-harness.md) | **4** | nothing scheduled | **Held.** §8.0's 8.5 row moves to *Enforced* only on a green CI run, and **no CI run has ever executed** — the M-GOV.1 push did not complete. A one-line change once it does. |
| [0027](0027-network-guard-scope.md) | **4** → **2 on demonstration** | nothing scheduled | Widening `refuse_network` is now **delegable under ruling G1**. Awaiting a demonstration — the guard observed to catch a `requests`/socket call, and a negative control proving it does not break loopback. Option (b), narrowing §8.4, stays Tier 4. |
| [0031](0031-kill-switch-missing-escalation-edge.md) | 3 | nothing scheduled | **Was missing from this list.** Filed at P7.1b and entered in the register, but never added here — found at P8.3a while adding 0032, and corrected rather than reported, since this document is not a boundary file. A hard limit or drawdown breach arriving in `NORMAL` halts on the **second** observation. **Recommends nothing**; three options. |
| [0032](0032-validation-history-trial-count-persistence.md) | 3 | **`roadmap.md` M8.3 T7** | The immutable `validation_history` table does not exist and `migrations/` holds one file. P8.3a built the trial counter in memory, to the interface a persisted store would serve, and states in the docs that a trial count does not survive its process. **This is the first record on this list that leaves a scheduled acceptance criterion unmet.** **Recommends nothing**; four options, columns specified. |

**One record blocks part of a scheduled milestone.** ADR-0032 leaves
`roadmap.md` M8.3's acceptance criterion partially unmet: the three gates exist
and carry the trial count, but T7's requirement that the count be *recorded* has
nowhere to record it. Of the rest, the persistence batch blocks P12 and M3.3 —
neither started — and the four standalone records block nothing scheduled.

### Closed 2026-08-13 by demonstration — ADR-0028

**[0028](0028-no-order-guard-discovery-mechanism.md) left this list without a
signature**, which is what a record delegated by ruling G1 looks like when the
work lands instead. Option (a), structural AST discovery, replaced the
substring match in the no-order-bypasses-Risk guard.

Four call shapes are caught — direct call, method call on an injected port,
aliased import, port held as a declared attribute. Three prose forms are not —
docstring, comment, string literal — and **the old rule matched all three**, a
comparison asserted in a test so the strengthening is measured rather than
claimed.

`require_non_vacuous` still refuses the empty scope, so **activation is
unchanged**: the gate stays skipped-but-collected until P7.1, and activates
**strong** when it fires. Option (b) was not taken and remains Founder-only.

**M3.3's edge-log split now carries an unwritten prerequisite.** Ratifying
[0021](0021-architecture-20-sql-projection.md) amended `architecture.md` §20 to a
SQL projection; it did **not** authorise `edgelog.kg_edge_events`. Under
`governance.md` §4.2.2 — recorded at the same sitting — a schema named inside a
ratified architecture section still needs its own Tier 3 record, on the ADR-0012
precedent that authorised `schema_version` **by name**. That record is
deliberately **not authored here**: it belongs with the milestone that designs
the table.

### Ratified 2026-08-12 — the M-GOV.1 sitting

Recorded by [ADR-0029](0029-ratification-sitting-m-gov-1.md). Six records, one
ruling, one architecture amendment, one standing constraint.

| Record | Outcome |
|---|---|
| [0006](0006-configuration-code-data-split.md) | **Accepted as filed** — `qrp/config/` code, root `config/` data. |
| [0008](0008-port-protocol-adapter-split.md) | **Accepted as filed** — ports in `core`, implementations in adapters. |
| [0009](0009-value-object-idiom.md) | **Accepted as filed** — stdlib dataclasses in `core`, Pydantic at boundaries. |
| [0013](0013-leakage-guard-placement.md) | **Accepted by directing the ALTERNATIVE** — the guard moves to a shared package. The record's own test (a second consumer outside `qrp.data`) has been met three times. Its Decision section was **not rewritten**. **Unblocks P12.** |
| [0021](0021-architecture-20-sql-projection.md) | **Accepted** — §20 is SQL, AGE not load-bearing, `tech_stack.md` §3.12 moved with it. Rider: schema Option B. **Unblocks M3.3.** |
| [0024](0024-sizing-ownership-portfolio-vs-risk.md) | **Accepted — Option C** — cap invariant a frozen type in `qrp/core`; **the applier is `risk`**. **Unblocks M6.1b and P7.** |
| [0025](0025-boundary-files-scope-vs-tier.md) | **Resolved by ruling G1**, not decided. `tech_stack.md` §3.9 now names SciPy; `BOUNDARY_FILES` was not narrowed. |

**Ruling G1 — direction governs, not file class** (`governance.md` §4.2.1). A
change that strictly strengthens a gate, or corrects a constitution's statement
of fact to match measured reality, is **Tier 2 and self-accepts — on
demonstration**: observed to fail on the input it newly catches, and observed to
pass on a negative control. Weakening remains Tier 4.

**No implementation was authorised.** No sizing type, no guard move, no
`.importlinter` amendment, no edge-log schema. Each is its own session.

### Ratified 2026-08-04 — ADR-0010

`VETOED` added as a distinct terminal reachable from `VALIDATED` and
`RISK_APPROVED`, so a risk veto no longer strands an order. **P7.1 is
unblocked.** Routing vetoes to the existing `REJECTED` was rejected: it would
permanently destroy the ability to measure veto rate as a query over order state
rather than a join against `risk_events`. The partial-fill self-loop was
deliberately **not** added — successive fills change accumulated quantity, which
is data, not state — with the reasoning recorded for P9.1. Measured reversal
cost: 3 files, 148 lines, dominated by the 81→100 test matrix rather than by the
change itself.

## Ratified 2026-08-27

Recorded by [ADR-0042](0042-ratification-sitting-p12-c.md). Six records, the
PostgreSQL half of the persistence batch, **ratified as filed** — no option was
offered on any of them and none was chosen.

| Record | Tier | Outcome | Releases |
|---|---|---|---|
| [0032](0032-validation-history-trial-count-persistence.md) | 3 | **Accepted as filed** — the eight-column trial ledger | `roadmap.md` M8.3 T7, open since P8.3a |
| [0037](0037-research-memory-schema.md) | 3 | **Accepted as filed** — PostgreSQL + pgvector, HNSW on `embedding` | P12.3; ends the running cost |
| [0038](0038-research-queue-schema.md) | 3 | **Accepted as filed** — option (b)'s state split **not** taken | P12.3 T4, P12.6 T1 |
| [0039](0039-event-impact-database-schema.md) | 3 | **Accepted as filed** | P12.2 T1 only — P12.2 also needs 0034 and 0035 |
| [0040](0040-knowledge-graph-nodes-schema.md) | 3 | **Accepted as filed** | M3.3 T3 |
| [0041](0041-knowledge-graph-edge-log-schema.md) | **4** | **Accepted as filed** — `available_ts` mandatory and distinct from `event_ts` | M3.3 T1 |

**M8.3 T7, M3.3, P12.3 and P12.6 are released. P12.1, P12.2 and P12.5 are not** —
each needs at least one of the four ClickHouse records still open.

**A collision surfaced during implementation and is NOT resolved by this
sitting.** ADR-0032 specifies `validation_history` with eight columns at one row
per *trial*; `architecture.md` §6.4 specifies a table of the same name with
thirteen columns at one row per *validation*. There is no column overlap and the
grains differ. ADR-0032 cites §18 but never §6.4, so the two were never
reconciled in the record that was accepted. Filed as
[ADR-0043](0043-validation-history-name-collision.md); **P12.6's loop is blocked
on it**, because the table a trial count must survive in cannot be written until
the name resolves.

## Ratified 2026-08-04

Recorded by [ADR-0022](0022-ratification-sitting-0012-0017.md). Both jointly gated
M3.3 and were taken in one sitting.

| Record | Outcome |
|---|---|
| [0012](0012-postgres-driver-and-migrations.md) | **Accepted** — `psycopg` 3; **no** SQL toolkit; versioned SQL scripts + `schema_version`. Decided by *zero `async def` in `qrp/core/ports`*. Rider: psycopg 3's core is LGPL-3.0. |
| [0017](0017-postgres-age-pgvector-image.md) | **Accepted** — custom PG17 image with AGE and pgvector via PGDG packages; **projection in SQL**, AGE installed but **not load-bearing**. Decided by 0.95 ms recursive-CTE median at 1M edges against AGE's 39.27 ms at 1/100th the scale. Riders: the AGE package is `1.7.0~rc0`; `architecture.md` §20 needs amending, filed as 0021. |

~~**M3.3 is still not unblocked.**~~ **Superseded 2026-08-12.** These
ratifications unblocked `migrations/` and the Dockerfile, both delivered by M3.0.
The remaining blocker — [0021](0021-architecture-20-sql-projection.md)
reconciling `architecture.md` §20 with ratified 0017 — **was ratified at the
M-GOV.1 sitting. M3.3 is unblocked**, less the edge-log schema record noted at
the head of this document.

**`tech_stack.md` §3.5 was listed here as unblocked preparatory work. It was
not** — the claim was wrong when written and M3.0 could not act on it, because
`tech_stack.md` is a boundary file and `check_tier_gating.py` treated *any* edit
as Tier 3, including a clarification that merely recorded an already-ratified
decision.

**Closed 2026-08-12 by ruling G1.** A correction of a constitution's statement of
fact is now Tier 2 on demonstration, so the deadlock is gone. §3.9 names SciPy and
§3.12 moved with ADR-0021. [0025](0025-boundary-files-scope-vs-tier.md) is
**Resolved**.

The original correction, by M-AUDIT.1, is kept: a shortlist that says "unblocked"
about blocked work is the same failure as the stale summary in §8.7 — a reader
trusts the summary instead of the source. Which is why both notes above were
rewritten at this sitting rather than left to rot.

---

**Nothing below has been decided.** Tier 3 and Tier 4 records are the Founder's,
and no agent may ratify one. Where a source ADR carries a recommendation, it is
reproduced as a recommendation and labelled as such.

---

## What cleared, and why

Retro-accepted at their original authorship dates. Tier 1–2 records self-accept
(`governance.md §7.1`); their decisions are unchanged, only their statuses.

| ADR | Tier | Why it is not Tier 3 | Measured reversal cost |
|---|---|---|---|
| [0002](0002-rust-toolchain-floor.md) Rust toolchain floor | 2 | A version *floor*, not a technology selection. No boundary, no schema, no guarantee. | 1 line in `roadmap.md`, 1 in CI |
| [0004](0004-repository-layout.md) Repository layout | 2 | A `src/` move relocates a directory; it does not rename the package, alter the module tree, or touch any `.importlinter` contract. | **8 lines across 5 files** — at the threshold, not over it |
| [0005](0005-contract-mutation-gate.md) Contract mutation gate | 2 | *Adds* a gate. Strengthening enforcement is not a boundary change. The `dashboard → reporting` question turned out to be a sibling-independence **mutation case inside the gate**, not an open contract decision. | delete 2 files, 1 CI job |
| [0015](0015-kafka-client-selection.md) Kafka client | 2 | Its decision is **to defer and add no dependency**. Accepting it ratifies the deferral and the four-method transport seam, not a client. | nil — nothing was added |

**A note on 0004's measurement.** Its own text claimed 298 import sites. The
measured cost is 8 lines in 5 files, because a `src/` move does not rename the
package. That ~37× overstatement is the case `governance.md §8.8` was written
from, and it is why the tier of every record above is stated against a
measurement rather than a category.

**Asymmetry worth naming:** 0005 is Tier 2 to *add* and Tier 4 to *remove*
(`governance.md §8.10`). Strengthening a gate is cheap; weakening one is not.

---

## Tier 4 — non-delegable

### [ADR-0010](0010-order-fsm-missing-edges.md) — two missing edges in the order FSM

**Escalated by:** gating clause (4), production-safety surface. One of the two
gaps is the **risk-veto** path.

**Blocks:** P7.1, where the no-order-bypasses-Risk gate activates.

**What is being asked:** choose a resolution for the risk-veto gap and the
partial-fill gap, and amend `architecture.md §10.1` — or confirm the diagram is
correct as drawn and both are handled outside the FSM.

**Why no agent may take this.** `governance.md §9` makes the risk veto
non-delegable without exception. A stranded order on a vetoed path is exactly the
silent-loss shape the veto exists to prevent, and it cannot be validated by the
mechanical gates: the gate that would catch it is the one this decision unblocks.

---

## Tier 3 — Founder ratifies, blockers first

Ordered by what they block, per `governance.md`'s blast-radius rule.

*ADR-0012 and ADR-0017 stood at 1 and 2 here. Both were ratified on 2026-08-04;
see [Ratified 2026-08-04](#ratified-2026-08-04) above and
[ADR-0022](0022-ratification-sitting-0012-0017.md).*

### 1. [ADR-0013](0013-leakage-guard-placement.md) — the leakage guard lives in `qrp.data.validation`

**Escalated by:** gating clause (3), scientific-guarantee blast radius. The guard
enforces the point-in-time law.

**Blocks:** P12.

**The real tension, which is not a preference:** the guard lives in `qrp/data`,
which contract 9 makes unreachable from the learning plane, and it cannot move to
`core` under the purity contract. Ratifying it means accepting that the learning
plane is outside the guard's reach.

### 2. [ADR-0009](0009-value-object-idiom.md) — stdlib dataclasses in `core`, Pydantic at boundaries

**Escalated by:** gating clause (2), measured reversal cost. **`@dataclass`
appears at 12 sites across 10 files in `qrp/core`** — over the >5-file threshold.

**Blocks:** nothing scheduled. The idiom is already implemented and enforced by an
AST purity scan.

Measured baselines already recorded: `Money` construction 900 ns, `Money.__add__`
1.3 µs, `Bar` construction 4.3 µs including its guards.

### 3. [ADR-0008](0008-port-protocol-adapter-split.md) — ports in `core`, implementations in adapters

**Escalated by:** it adopts a **standing pattern binding every future port**,
which is the architecturally-significant test. Under `governance.md §4.3` the
"unsure" case escalates one tier, and this is that case: the pattern does not
*change* a dependency contract, it fixes the reading of one.

**Blocks:** nothing today; P2's `HistoricalDataPort` and P9's `BrokerPort` face
the same question and would otherwise re-litigate it.

### 4. [ADR-0006](0006-configuration-code-data-split.md) — `qrp/config/` code vs root `config/` data

**Escalated by:** gating clause (2). Reversal touches **7 Python files in
`qrp/config` and 7 data files in root `config/` — 14 files**, over the threshold.

**Blocks:** nothing scheduled.

---

## Summary

| | count | ADRs |
|---|---|---|
| Self-accepted (Tier 2) | 4 | 0002, 0004, 0005, 0015 |
| **Ratified 2026-08-04** | **2** | **0012, 0017** |
| Founder decides (Tier 3) | 3 | 0013, 0009, 0006 |
| Founder decides (Tier 4, non-delegable) | 3 | 0010, 0008 → *see note*, 0021 |

*0008 is Tier 3, not 4 — it appears in the Tier 3 body above. The Tier 4 records
are **0010** and **0021**.* Corrected inline rather than silently, because a
miscounted table is how a record gets missed.

| Tier 3 awaiting | Tier 4 awaiting |
|---|---|
| 0013, 0009, 0008, 0006 | 0010, 0021 |

**Two block scheduled work:** 0013 gates P12; 0010 gates P7.1. M3.3's two
blockers were cleared on 2026-08-04, though M3.3 still needs the image built.

**Four block nothing** — 0009, 0008, 0006 and 0021. The first three are Tier 3 by
measurement rather than urgency. **0021 blocks nothing scheduled but leaves
`architecture.md` §20 contradicting a ratified decision until it is signed**,
which is a different kind of cost from a blocked milestone and should not be
allowed to sit indefinitely on the grounds that nothing is waiting on it.

The [ratification brief](RATIFICATION_BRIEF.md) supplies the per-ADR summaries.
It is the last artifact the old process produced.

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
