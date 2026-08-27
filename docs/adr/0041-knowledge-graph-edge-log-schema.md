# ADR-0041: `edgelog.kg_edge_events` — the bitemporal source of truth, and where look-ahead enters the graph

- **Status:** Accepted — ratified 2026-08-27 by Founder (S. Kodli)
- **Tier:** 4
- **Reversal-Cost:** files=4, lines=230 — MEASURED against the working tree at M12.B U3, scaled from [ADR-0032](0032-validation-history-trial-count-persistence.md)'s `files=4, lines=180` for a 12-column PostgreSQL table — the only Founder-visible calibration point for this shape. Counted: `migrations/NNNN_kg_edge_events.sql` (~60 lines at §6.4's 9 columns, by the measured 32-line shape of `migrations/0001_schema_version_and_extensions.sql`), a repository module (~140 lines, scaled from `qrp/evaluation/records/prediction.py`'s measured 255 lines for 6 fields), its package `__init__.py`, and the doc paragraph replacing the "nothing is persisted" statement. Reversing removes the code; **it does not remove rows already written**.
- **Date:** 2026-08-26
- **Milestone:** roadmap.md M3.3 T1
- **Deciders:** Founder (Architecture Authority)

## Context

`roadmap.md` M3.3 T1 requires `EdgeLogPort.assert_edge/retract_edge/replay_asof`
over `edgelog.kg_edge_events`. §20 makes the edge log the **bitemporal source of
truth** and Apache AGE only a projection over it: *"the edge-log is authoritative
and replayable."*

**This is the record in the batch that carries a leakage guard.** §20 states the
failure directly:

> Backtests query the AGE projection materialized `asof available_ts <=
> decision_ts`; **otherwise look-ahead enters through the graph.**

A supply-chain edge disclosed in a 10-K becomes knowable at the filing's
*dissemination* time, not its period-of-report. A row whose `available_ts` was
set to `event_ts` is indistinguishable from a correct one, and every backtest
reading through the projection inherits the error silently — the shape
ADR-0013 and `qrp/knowability` exist to prevent, one substrate further out.

## The schema `architecture.md` §6.4 already specifies

§6.4 specifies `edgelog.kg_edge_events` in **PostgreSQL, append-only**, with **9
columns** and three timestamps: `event_ts` (valid time), `available_ts` (when the
platform could have known it) and `tx_ts` (transaction time), each with a **BRIN**
index because the log is append-mostly and time-correlated.

Edges are **asserted and retracted, never deleted** — the `op` column — and §6.4
marks `available_ts` *"mandatory and distinct from `event_ts`"*.

## What breaks if this does not exist

- **M3.3 is unbuildable in its entirety.** T1 writes the log, T3 projects from
  it, T4's as-of replay determinism test replays it.
- **The knowledge graph has no source of truth.** An AGE-only graph would be a
  mutable projection with no way to reconstruct what was known on a past date,
  which §20 forbids by naming AGE *"projection only"*.
- **`skill.md` §20's intelligence layer cannot reach features safely.** §3.2 rule
  7 lets the domain read `knowledge` only through `features` and only with an
  `asof`; the `asof` resolves against `available_ts` on this table.

## Options

**(a) Adopt §6.4's nine columns as written**, with `available_ts` NOT NULL and
the three BRIN indexes.

**(b) Adopt with `available_ts >= event_ts` enforced as a CHECK constraint.**
§6.4 makes the column mandatory and distinct; it does not make the ordering a
constraint. A dissemination time before the event it discloses is not merely
wrong, it is the specific shape of the leak. **This is a strengthening and
therefore the Founder's to add.**

**(c) Adopt with the write path routed through `qrp/knowability`'s
`require_knowable_at_write`**, so the guard already enforcing this rule for every
frame in `qrp.data` and `qrp.features` also guards the graph. ADR-0013 Option B
moved that guard into its own package precisely so any layer could reach it.

**(d) Defer until M3.3 is scheduled.** M3.3 is a Phase 3 milestone that has not
been built; nothing currently in progress is blocked.

**(e) Reject the table.** §6.4 and §20 both specify it, so rejecting it amends
two boundary sections.

## Three-lens checklist (`governance.md` §4.3)

- [x] **Boundaries.** Preserves the module tree; `qrp/knowledge/edgelog/` exists and is empty. Contract 7 restricts `qrp.knowledge` to `qrp.core` and `qrp.data`, and this schema does not change that.
- [?] **Scientific guarantee.** **Unsure, and this is the escalation.** §20 states that look-ahead enters through the graph if the projection is not materialized against `available_ts`. A wrong `available_ts` semantic on this table is silent in every backtest that reads through it, and no later check can distinguish a wrong row from a right one.
- [x] **Maintainability.** Append-only with BRIN indexes, in a store the repository already runs. Reversible in code, not in data — and here the data is the system of record, so a wrong row is a wrong history.

**The Scientific-guarantee lens answers *unsure*, and §4.3 escalates one tier on
an *unsure*.** From §5.1's Tier 3 floor for a stored-data schema, this record is
therefore filed at **Tier 4**.

That is the mechanical application of §4.3 rather than a recommendation. The
*unsure* is not hypothetical: §20 names the failure in its own words, and it is
the one failure this platform's entire point-in-time apparatus exists to prevent.
**Options (b) and (c) exist to answer it, and choosing between them is the
Founder's.**

## Decision

**Deferred to the Founder. This record recommends nothing.** `governance.md`
§5.1 makes any stored-data schema Tier 3, and §4.2 makes it so regardless of
line count, because durable data is the one-way door.

## Consequences

**Accepted if adopted:** the knowledge graph gains a replayable source of truth,
and the platform gains a second surface on which `available_ts` must be right.
Option (c) makes that surface share the guard the rest of the platform already
uses; option (a) leaves it a convention.

**Accepted if deferred:** M3.3 stays unbuildable. Nothing currently in progress
is blocked, and — unlike [ADR-0037](0037-research-memory-schema.md) — deferral
accrues no running cost, because no edges are being computed and discarded in the
meantime.

## Status of the batch

One of **nine** records filed together at M12.B U3, beside
[ADR-0032](0032-validation-history-trial-count-persistence.md) already open —
together the complete set of stored-data schemas `architecture.md` §6.4
specifies. They are separate records because they are separable decisions:
bundling them would force an all-or-nothing vote on ten independent tables.
The index at the head of the [Tier 3–4 shortlist](TIER-3-4-SHORTLIST.md) names
which milestone each one releases.
