# ADR-0037: `research_memory` — the anti-forgetting store, where a negative result is the point

- **Status:** Accepted — ratified 2026-08-27 by Founder (S. Kodli)
- **Tier:** 3
- **Reversal-Cost:** files=4, lines=240 — MEASURED against the working tree at M12.B U3, scaled from [ADR-0032](0032-validation-history-trial-count-persistence.md)'s `files=4, lines=180` for a 12-column PostgreSQL table — the only Founder-visible calibration point for this shape. Counted: `migrations/NNNN_research_memory.sql` (~55 lines at §6.4's 10 columns, by the measured 32-line shape of `migrations/0001_schema_version_and_extensions.sql`), a repository module (~150 lines, scaled from `qrp/evaluation/records/prediction.py`'s measured 255 lines for 6 fields), its package `__init__.py`, and the doc paragraph replacing the "nothing is persisted" statement. Reversing removes the code; **it does not remove rows already written**.
- **Date:** 2026-08-26
- **Milestone:** ROADMAP.md P12.3 T1 and T2
- **Deciders:** Founder (Architecture Authority)

## Context

`roadmap.md` P12.3 requires a *"symbolic, queryable, versioned store"* that
**preserves negative results and retired strategies with evidence and reason**,
feeds hypothesis generation, and prevents re-running falsified experiments.
`architecture.md` §22 calls the motivation by name: **catastrophic forgetting**.

`skill.md` §22 makes the same point from the research side — a permanent,
structured knowledge base is what stops a team rediscovering its own dead ends.

M12.A U2 assesses a strategy against its retirement criteria and produces a
proposal carrying its evidence. **The proposal is returned and dropped.** When a
strategy is retired, the reason it was retired goes with the process that
computed it.

This is the only table in the batch whose *absence* actively costs money over
time rather than merely blocking a milestone: every falsified hypothesis that is
not recorded is one that can be paid for twice.

## The schema `architecture.md` §6.4 already specifies

§6.4 places it in **PostgreSQL with pgvector** — *"system-of-record semantics,
relational joins to strategies/experiments, semantic recall via pgvector"* — with
**10 columns**, including a `retired_reason` marked *"mandatory for retired
strategies/negatives"* and an `embedding` carrying an **HNSW** index.

§22.8 records the store choice and its revisit trigger: pgvector rather than a
dedicated vector database, revisited *"only if the memory crosses ~10M vectors or
vector queries dominate the workload"*.

## What breaks if this does not exist

- **P12.3 is unbuildable**, and with it P12.6's hypothesis generation, which
  reads from here.
- **[ADR-0038](0038-research-queue-schema.md)'s anti-forgetting invariant has no
  referent.** §6.4 makes the `research_queue`'s `dedup_key` mean *"a hypothesis
  already falsified in `research_memory` cannot re-enter the queue"*. Without
  this table there is nothing to have been falsified in.
- **Retirement reasons are computed and discarded.** M12.A U2 produces them
  today; nothing keeps them, so the same strategy can be proposed, retired, and
  proposed again with no record that it was tried.
- **`skill.md` §22's negative-results discipline is unimplementable.**

## Options

**(a) Adopt §6.4's ten columns as written**, PostgreSQL plus pgvector, with the
HNSW index §22.8 specifies.

**(b) Adopt the relational columns now and the `embedding` column later.**
Semantic recall is §22.8's stated *value-add*; the anti-forgetting invariant is
not. This splits a smaller decision out of a larger one at the cost of a second
migration.

**(c) Defer until P12.3 is scheduled.** The cost accrues meanwhile: every
retirement between now and then is a reason that was computed and lost.

**(d) Reject the table.** `architecture.md` §6.4 specifies it, so rejecting it is
a boundary amendment needing its own Tier 3+ record. Listed for completeness,
not because it is cheap.

## Three-lens checklist (`governance.md` §4.3)

- [x] **Boundaries.** Preserves the module tree; `qrp/research_memory` exists and is empty. Contract 9 already forbids it every import but `qrp.core` and its two siblings, so the store is reachable only through a port.
- [x] **Scientific guarantee.** It **serves** `skill.md` §22's anti-forgetting discipline. The one risk it introduces is `retired_reason` going unfilled, which §6.4 already marks mandatory.
- [x] **Maintainability.** Reversible in code, not in data. pgvector is already in the stack per §22.8, so no new dependency.

No lens answers *no* or *unsure*: **Tier 3**.

## Decision

**Deferred to the Founder. This record recommends nothing.** `governance.md`
§5.1 makes any stored-data schema Tier 3, and §4.2 makes it so regardless of
line count, because durable data is the one-way door.

## Consequences

**Accepted if adopted:** the platform gains a memory, and with it the obligation
to keep it honest — a `research_memory` holding a wrong negative is worse than an
empty one, because it forecloses a line of research on a false record.

**Accepted if deferred:** P12.3 and P12.6 stay unbuildable, and every retirement
reason computed in the meantime is lost. **This is the only record in the batch
whose deferral has a running cost rather than a one-off one.**

## Status of the batch

One of **nine** records filed together at M12.B U3, beside
[ADR-0032](0032-validation-history-trial-count-persistence.md) already open —
together the complete set of stored-data schemas `architecture.md` §6.4
specifies. They are separate records because they are separable decisions:
bundling them would force an all-or-nothing vote on ten independent tables.
The index at the head of the [Tier 3–4 shortlist](TIER-3-4-SHORTLIST.md) names
which milestone each one releases.
