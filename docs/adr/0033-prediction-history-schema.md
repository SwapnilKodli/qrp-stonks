# ADR-0033: `prediction_history` — the emit-time record every later evaluation reads back

- **Status:** Proposed — awaiting Founder
- **Tier:** 3
- **Reversal-Cost:** files=5, lines=310 — MEASURED against the working tree at M12.B U3, and **higher than a PostgreSQL table's**. `scripts/migrate.py` applies `migrations/NNNN_*.sql` to PostgreSQL and nothing else; there is **no ClickHouse migration mechanism in this repository**, so adopting this table means building one. Counted: the DDL file, a ClickHouse migration runner beside `scripts/migrate.py` (~120 lines, scaled from that file's measured 32-line shape plus a client and a schema-version table), a repository module (~150 lines, scaled from `qrp/evaluation/records/prediction.py`'s measured 255 lines for 6 fields), its package `__init__.py`, and the doc paragraph replacing the "nothing is persisted" statement. Reversing removes the code; **it does not remove rows already written**, which is why §4.2 makes this Tier 3 regardless of the count.
- **Date:** 2026-08-26
- **Milestone:** roadmap.md P12.1 T1
- **Deciders:** Founder (Architecture Authority)

## Context

`roadmap.md` P12.1 T1 requires a `prediction_history` schema carrying the
emit-timestamp, the PIT feature-snapshot hash, the model version, the code
commit, the predicted probability or return, and the confidence. §21.1 makes
persisting every emitted prediction **at emit time** the Outcome Evaluation
Engine's first responsibility.

M12.B U1 built `ResolvedPrediction` and the calibration that consumes it, to the
interface a persisted store would serve, and [docs/calibration.md](../calibration.md)
states that nothing is persisted. **The record that a prediction was ever made
does not survive its process.**

The failure this table prevents is one-way and specific: a prediction written
back *after* its outcome is known is indistinguishable from one written at emit
time, and no calibration figure computed afterwards can tell the difference.
Only a row whose emit timestamp was recorded before the outcome existed can.

## The schema `architecture.md` §6.4 already specifies

§6.4 places it in **ClickHouse (MergeTree)** — *"append-only, high-volume,
immutable event stream — MergeTree's sweet spot; no updates"* — with **12
columns**, including `feature_snapshot_hash` (the PIT snapshot the prediction was
made from), the code commit, the model version and the emit timestamp.

**The columns are `architecture.md`'s, not this record's.** What is undecided is
whether the table is created, not what goes in it.

## What breaks if this does not exist

- **P12.1 is unbuildable.** T2 (*"write a prediction record for every signal"*)
  and T3 (idempotent resolution) both write here.
- **P12.2 has no join partner.** [ADR-0034](0034-prediction-outcomes-schema.md)'s
  `prediction_outcomes` resolves *against* this table; without it there is
  nothing to resolve.
- **Calibration cannot be re-checked over time.** `skill.md` §19.4 requires
  calibration be re-measured continuously because it drifts. M12.B U1 measures it
  over records handed in; nothing accumulates them, so *"drifted since when"* has
  no answer.
- **`feature_snapshot_hash` has nowhere to live**, and it is the column that
  makes §21.1's required look-ahead test possible: *attribution may read only the
  PIT snapshot referenced by* `feature_snapshot_hash`.

## Options

**(a) Adopt §6.4's twelve columns as written**, in ClickHouse, and build the
ClickHouse migration mechanism this repository does not have.

**(b) Adopt the columns into PostgreSQL instead**, reusing `scripts/migrate.py`,
accepting §6.4's stated reason for ClickHouse — volume and columnar compression —
as a cost deferred rather than avoided.

**(c) Defer until P12.1 is scheduled.** The cost is that calibration stays unable
to answer *"drifted since when"*, and the answer arrives only once enough history
has accumulated to have been worth keeping.

**(d) Reject the table.** `architecture.md` §6.4 specifies it, so rejecting it is
a boundary amendment needing its own Tier 3+ record. Listed for completeness,
not because it is cheap.

## Three-lens checklist (`governance.md` §4.3)

- [x] **Boundaries.** Preserves the module tree; `qrp/evaluation` exists and contract 9 is unaffected. A ClickHouse client is a new adapter, and `tech_stack.md` already names ClickHouse.
- [x] **Scientific guarantee.** It **records** the point-in-time law rather than threatening it. `feature_snapshot_hash` is what makes the §21.1 look-ahead test possible; without the table that test has no subject.
- [x] **Maintainability.** Reversible in code, **not in data**. §4.2's standing rule exists for exactly that asymmetry.

No lens answers *no* or *unsure*, so the tier stays at §5.1's floor for a stored-data schema: **Tier 3**.

## Decision

**Deferred to the Founder. This record recommends nothing.** `governance.md`
§5.1 makes any stored-data schema Tier 3, and §4.2 makes it so regardless of
line count, because durable data is the one-way door.

## Consequences

**Accepted if adopted:** a second storage engine enters the migration story, and
this repository gains a ClickHouse DDL path it does not have. A wrong column set
becomes a migration rather than an edit. Rows written under a wrong emit-time
semantic are unrecoverable — they cannot afterwards be told from correct ones.

**Accepted if deferred:** P12.1 and P12.2 stay unbuildable, and calibration
remains a point-in-time measurement with no history behind it.

## Status of the batch

One of **nine** records filed together at M12.B U3, beside
[ADR-0032](0032-validation-history-trial-count-persistence.md) already open —
together the complete set of stored-data schemas `architecture.md` §6.4
specifies. They are separate records because they are separable decisions:
bundling them would force an all-or-nothing vote on ten independent tables.
The index at the head of the [Tier 3–4 shortlist](TIER-3-4-SHORTLIST.md) names
which milestone each one releases.
