# ADR-0034: `prediction_outcomes` — the delayed-label partner, where a revision is a new row

- **Status:** Proposed — awaiting Founder
- **Tier:** 3
- **Reversal-Cost:** files=5, lines=290 — MEASURED against the working tree at M12.B U3, and **higher than a PostgreSQL table's**. `scripts/migrate.py` applies `migrations/NNNN_*.sql` to PostgreSQL and nothing else; there is **no ClickHouse migration mechanism in this repository**, so adopting this table means building one. Counted: the DDL file, a ClickHouse migration runner beside `scripts/migrate.py` (~120 lines, scaled from that file's measured 32-line shape plus a client and a schema-version table), a repository module (~140 lines, scaled from `qrp/evaluation/records/prediction.py`'s measured 255 lines for 6 fields), its package `__init__.py`, and the doc paragraph replacing the "nothing is persisted" statement. Reversing removes the code; **it does not remove rows already written**, which is why §4.2 makes this Tier 3 regardless of the count.
- **Date:** 2026-08-26
- **Milestone:** roadmap.md P12.2 T4
- **Deciders:** Founder (Architecture Authority)

## Context

`roadmap.md` P12.2 T4 requires a `prediction_outcomes` schema. §21.1 makes
resolution *"on label maturity"* the engine's second responsibility and names the
hard parts: **delayed, out-of-order and revised labels**, and the
`promote_to_research` boolean decided at resolution.

M12.B U1 built `ResolvedPrediction` carrying both instants — the prediction's
`asof` and the outcome's `available_ts` — and refuses an outcome claiming to have
been knowable before the prediction that anticipated it. M12.B U2's attribution
and decay detection both read it. **None of it is stored.**

`skill.md` §19.1's delayed-label problem is structural: financial labels mature
over days to weeks. An in-memory resolution cannot be delayed, because the
process does not last that long.

## The schema `architecture.md` §6.4 already specifies

§6.4 places it in **ClickHouse (MergeTree)** — *"delayed-label join partner to
`prediction_history`; analytical scans over resolution windows"* — with **10
columns**, including the realized outcome, the realization timestamp, net-of-cost
PnL, a regime label, `promote_to_research`, and a **`revised_flag`**.

§21.1 is explicit about the last: *"Outcome revision (restated fundamentals) — a
new `prediction_outcomes` row with `revised_flag=1`, never an overwrite."*

## What breaks if this does not exist

- **P12.2 is unbuildable.** Every one of T1's outputs lands here.
- **A revised label has nowhere to go.** Restated fundamentals are ordinary in
  this domain, and §6.3's correctness property — *corrections are new rows, never
  updates* — needs a table with a `revised_flag` to be a property of.
- **`promote_to_research` is decided at resolution and then forgotten.** §21.1
  makes it part of the outcome record; in memory it survives one process.
- **M12.B U2's decay detection cannot span a real window.** It reads records
  handed in; the signal it looks for takes months to develop.

## Options

**(a) Adopt §6.4's ten columns as written**, in ClickHouse, with the append-only
revision rule resting on the absence of an UPDATE path.

**(b) Adopt with the revision rule enforced in the schema** — the `revised_flag`
plus uniqueness on `(prediction_id, revision_seq)` rather than on `prediction_id`
alone, so an overwrite is a constraint violation rather than a convention. §6.4
does not specify this; it is a strengthening and therefore the Founder's.

**(c) Defer until P12.2 is scheduled.**

**(d) Reject the table.** `architecture.md` §6.4 specifies it, so rejecting it is
a boundary amendment needing its own Tier 3+ record. Listed for completeness,
not because it is cheap.

## Three-lens checklist (`governance.md` §4.3)

- [x] **Boundaries.** Preserves the module tree. Read by the Learning plane, which §18.1 permits — `prediction_*` is in its READ column.
- [x] **Scientific guarantee.** The `revised_flag` **is** §6.3's correctness property made storable. Without the table the property has nothing to hold.
- [x] **Maintainability.** Reversible in code, not in data. A wrong revision rule is worse than a missing one, because the rows look correct.

No lens answers *no* or *unsure*: **Tier 3**.

## Decision

**Deferred to the Founder. This record recommends nothing.** `governance.md`
§5.1 makes any stored-data schema Tier 3, and §4.2 makes it so regardless of
line count, because durable data is the one-way door.

## Consequences

**Accepted if adopted:** the same ClickHouse migration cost as
[ADR-0033](0033-prediction-history-schema.md), and a resolution rule that must be
right first time — a row written as an overwrite cannot be un-overwritten.

**Accepted if deferred:** P12.2 stays unbuildable, and M12.B's decay detection
keeps reading windows a caller assembled rather than windows that accumulated.

## Status of the batch

One of **nine** records filed together at M12.B U3, beside
[ADR-0032](0032-validation-history-trial-count-persistence.md) already open —
together the complete set of stored-data schemas `architecture.md` §6.4
specifies. They are separate records because they are separable decisions:
bundling them would force an all-or-nothing vote on ten independent tables.
The index at the head of the [Tier 3–4 shortlist](TIER-3-4-SHORTLIST.md) names
which milestone each one releases.
