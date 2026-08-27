# ADR-0035: `feature_importance_history` — attribution vectors, and the caveat that has to travel with them

- **Status:** Proposed — awaiting Founder
- **Tier:** 3
- **Reversal-Cost:** files=5, lines=270 — MEASURED against the working tree at M12.B U3, and **higher than a PostgreSQL table's**. `scripts/migrate.py` applies `migrations/NNNN_*.sql` to PostgreSQL and nothing else; there is **no ClickHouse migration mechanism in this repository**, so adopting this table means building one. Counted: the DDL file, a ClickHouse migration runner beside `scripts/migrate.py` (~120 lines, scaled from that file's measured 32-line shape plus a client and a schema-version table), a repository module (~120 lines, scaled from `qrp/evaluation/records/prediction.py`'s measured 255 lines for 6 fields), its package `__init__.py`, and the doc paragraph replacing the "nothing is persisted" statement. Reversing removes the code; **it does not remove rows already written**, which is why §4.2 makes this Tier 3 regardless of the count.
- **Date:** 2026-08-26
- **Milestone:** roadmap.md P12.2 T2
- **Deciders:** Founder (Architecture Authority)

## Context

`roadmap.md` P12.2 T2 requires SHAP with its correlated-feature caveat,
permutation/MDA under purged CV, and ablation. §21.1 lists
`feature_importance_history` among the engine's outputs.

`skill.md` §19.3 states the limit plainly: under correlated features SHAP is
unreliable, and *"in finance, where features are deterministic transforms of the
same price (§7: ten momentum indicators ≈ one factor), this is the common case,
not the exception."* §21.1 requires the caveat be *"flagged in every attribution
vector's metadata"*.

**A caveat carried in metadata needs a metadata column.** M12.B U2 attributes
outcomes to predictions; it does not attribute a prediction to its features,
because that needs a model and this table.

## The schema `architecture.md` §6.4 already specifies

§6.4 places it in **ClickHouse (MergeTree)** — *"wide, high-volume per-prediction
attribution vectors; columnar compression"* — with **6 columns**, including the
attribution method and the per-feature vector.

**The caveat column §21.1 requires is not among the six**, and that gap is stated
here rather than resolved: adding a column to a §6.4 table is a boundary
amendment.

## What breaks if this does not exist

- **P12.2 T2 is unbuildable**, and with it §21.1's *"which features contributed /
  failed"* — one of `skill.md` §21's mandatory post-prediction questions.
- **The SHAP caveat has nowhere to be flagged.** §21.1 requires it *per vector*.
  A caveat stated once in a docstring is not the guarantee one attached to each
  number is, and this repository has learned that difference more than once.
- **MDA cannot be cross-checked against SHAP** across runs, because neither
  survives.
- **§21.1's required look-ahead test has no subject**: *attribution may read only
  the PIT snapshot referenced by* `feature_snapshot_hash`. That test compares a
  stored attribution against a stored snapshot hash.

## Options

**(a) Adopt §6.4's six columns as written**, and carry the caveat elsewhere.

**(b) Adopt with an explicit caveat column** — required and non-null — so
§21.1's *"flagged in every attribution vector's metadata"* is a constraint rather
than a habit. §6.4 does not specify one, so this is simultaneously a schema
decision and a §6.4 amendment.

**(c) Defer until P12.2 is scheduled.**

**(d) Reject the table.** `architecture.md` §6.4 specifies it, so rejecting it is
a boundary amendment needing its own Tier 3+ record. Listed for completeness,
not because it is cheap.

## Three-lens checklist (`governance.md` §4.3)

- [x] **Boundaries.** Preserves the module tree. Written by `qrp/evaluation` and read by the Learning plane, both permitted by §18.1.
- [?] **Scientific guarantee.** **Unsure — and it is the reason the tier is discussed below.** §19.3 makes SHAP unreliable under correlated features and §21.1 requires the caveat per vector. §6.4's six columns do not carry one. A table that stores an unreliable number without its unreliability is how the caveat gets lost.
- [x] **Maintainability.** Reversible in code, not in data. Adding a required column later means backfilling rows whose caveat nobody recorded.

**The Scientific-guarantee lens answers *unsure*, and §4.3 escalates one tier on
an *unsure*.** From §5.1's Tier 3 floor that would give **Tier 4**.

It is filed at **Tier 3 with the escalation stated rather than applied**, because
the *unsure* is about a column §6.4 does not specify rather than about the table
it does. **If the Founder reads the missing caveat column as part of this
decision rather than a separate one, this record is Tier 4** — and that reading
is the Founder's, not this record's.

## Decision

**Deferred to the Founder. This record recommends nothing.** `governance.md`
§5.1 makes any stored-data schema Tier 3, and §4.2 makes it so regardless of
line count, because durable data is the one-way door.

## Consequences

**Accepted if adopted:** attribution vectors become durable, and an unreliable
estimator becomes a durable unreliable estimator. Option (b)'s caveat column is
the whole difference between those two sentences.

**Accepted if deferred:** P12.2 T2 stays unbuildable and `skill.md` §21's *"which
features failed"* has no answer.

## Status of the batch

One of **nine** records filed together at M12.B U3, beside
[ADR-0032](0032-validation-history-trial-count-persistence.md) already open —
together the complete set of stored-data schemas `architecture.md` §6.4
specifies. They are separate records because they are separable decisions:
bundling them would force an all-or-nothing vote on ten independent tables.
The index at the head of the [Tier 3–4 shortlist](TIER-3-4-SHORTLIST.md) names
which milestone each one releases.
