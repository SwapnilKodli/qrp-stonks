# Tier 3–4 shortlist — what the Founder still has to decide

Triaged under the `GOVERNANCE.md §4.2` gating test, as
[ADR-0018](0018-governance-model.md) directs. This document is the whole of what
still needs a human signature.

**The M-GOV.1 sitting of 2026-08-12 cleared the backlog from ten to four** — see
[ADR-0029](0029-ratification-sitting-m-gov-1.md) — **and ADR-0028 closed itself
on 2026-08-13, taking it to three.** None of the three blocks a scheduled
milestone.

## Five records await a signature

| Record | Tier | Blocks | In one line |
|---|---|---|---|
| [0003](0003-arcticdb-production-licensing.md) | 3 | nothing scheduled | **Newly filed 2026-08-12** — the reserved trigger fired when [0030](0030-zero-expenditure-until-profitability.md) set the data-infra budget to zero. BSL 1.1's Additional Use Grant and the vendor FAQ do not agree, and which reading binds is a legal question. **Recommends nothing.** |
| [0026](0026-cold-clone-verification-harness.md) | **4** | nothing scheduled | **Held.** §8.0's 8.5 row moves to *Enforced* only on a green CI run, and **no CI run has ever executed** — the M-GOV.1 push did not complete. A one-line change once it does. |
| [0027](0027-network-guard-scope.md) | **4** → **2 on demonstration** | nothing scheduled | Widening `refuse_network` is now **delegable under ruling G1**. Awaiting a demonstration — the guard observed to catch a `requests`/socket call, and a negative control proving it does not break loopback. Option (b), narrowing §8.4, stays Tier 4. |
| [0031](0031-kill-switch-missing-escalation-edge.md) | 3 | nothing scheduled | **Was missing from this list.** Filed at P7.1b and entered in the register, but never added here — found at P8.3a while adding 0032, and corrected rather than reported, since this document is not a boundary file. A hard limit or drawdown breach arriving in `NORMAL` halts on the **second** observation. **Recommends nothing**; three options. |
| [0032](0032-validation-history-trial-count-persistence.md) | 3 | **`roadmap.md` M8.3 T7** | The immutable `validation_history` table does not exist and `migrations/` holds one file. P8.3a built the trial counter in memory, to the interface a persisted store would serve, and states in the docs that a trial count does not survive its process. **This is the first record on this list that leaves a scheduled acceptance criterion unmet.** **Recommends nothing**; four options, columns specified. |

**One record now blocks part of a scheduled milestone.** ADR-0032 leaves
`roadmap.md` M8.3's acceptance criterion partially unmet: the three gates exist
and carry the trial count, but T7's requirement that the count be *recorded* has
nowhere to record it. The other four block nothing scheduled.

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
[0021](0021-architecture-20-sql-projection.md) amended `ARCHITECTURE.md` §20 to a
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

## Ratified 2026-08-04

Recorded by [ADR-0022](0022-ratification-sitting-0012-0017.md). Both jointly gated
M3.3 and were taken in one sitting.

| Record | Outcome |
|---|---|
| [0012](0012-postgres-driver-and-migrations.md) | **Accepted** — `psycopg` 3; **no** SQL toolkit; versioned SQL scripts + `schema_version`. Decided by *zero `async def` in `qrp/core/ports`*. Rider: psycopg 3's core is LGPL-3.0. |
| [0017](0017-postgres-age-pgvector-image.md) | **Accepted** — custom PG17 image with AGE and pgvector via PGDG packages; **projection in SQL**, AGE installed but **not load-bearing**. Decided by 0.95 ms recursive-CTE median at 1M edges against AGE's 39.27 ms at 1/100th the scale. Riders: the AGE package is `1.7.0~rc0`; `ARCHITECTURE.md` §20 needs amending, filed as 0021. |

~~**M3.3 is still not unblocked.**~~ **Superseded 2026-08-12.** These
ratifications unblocked `migrations/` and the Dockerfile, both delivered by M3.0.
The remaining blocker — [0021](0021-architecture-20-sql-projection.md)
reconciling `ARCHITECTURE.md` §20 with ratified 0017 — **was ratified at the
M-GOV.1 sitting. M3.3 is unblocked**, less the edge-log schema record noted at
the head of this document.

**`TECH_STACK.md` §3.5 was listed here as unblocked preparatory work. It was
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
which is the architecturally-significant test. Under `GOVERNANCE.md §4.3` the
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
`ARCHITECTURE.md` §20 contradicting a ratified decision until it is signed**,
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
