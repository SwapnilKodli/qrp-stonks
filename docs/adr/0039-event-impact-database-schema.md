# ADR-0039: `event_impact_database` — curated event impacts, read as-of and never as latest

- **Status:** Accepted — ratified 2026-08-27 by Founder (S. Kodli)
- **Tier:** 3
- **Reversal-Cost:** files=4, lines=200 — MEASURED against the working tree at M12.B U3, scaled from [ADR-0032](0032-validation-history-trial-count-persistence.md)'s `files=4, lines=180` for a 12-column PostgreSQL table — the only Founder-visible calibration point for this shape. Counted: `migrations/NNNN_event_impact_database.sql` (~45 lines at §6.4's 7 columns, by the measured 32-line shape of `migrations/0001_schema_version_and_extensions.sql`), a repository module (~115 lines, scaled from `qrp/evaluation/records/prediction.py`'s measured 255 lines for 6 fields), its package `__init__.py`, and the doc paragraph replacing the "nothing is persisted" statement. Reversing removes the code; **it does not remove rows already written**.
- **Date:** 2026-08-26
- **Milestone:** ARCHITECTURE.md §21.1 (inputs); ROADMAP.md P12.2 T1
- **Deciders:** Founder (Architecture Authority)

## Context

§21.1 names `event_impact_database` among the Outcome Evaluation Engine's
**inputs**, and requires an **event overlay** on every resolved prediction and an
**event attribution** alongside the feature one — *"which external events
mattered"* is one of `skill.md` §21's mandatory post-prediction questions.

M12.B U2 attributes an outcome to the prediction that anticipated it. It cannot
say *what happened in the world* to cause it, because that needs curated event
impacts and there is nowhere to curate them.

This is the only table in the batch that is **read by the feature path as well as
the research path**, which is what makes its `asof` semantics load-bearing rather
than merely correct: §6.4's opening line binds every schema in it to the
point-in-time law, and an event impact read without an `asof` is look-ahead
entering through the research substrate.

## The schema `architecture.md` §6.4 already specifies

§6.4 places it in **PostgreSQL** — *"curated, relational, low-volume, joined into
research and features"* — with **7 columns** describing an event, the instrument
or entity it touched, and its measured impact.

§6.4's opening line binds every schema in it to the same correctness properties:
*"append-only, corrections are new rows, every historical read requires `asof`,
and intelligence/graph artifacts carry `available_ts` distinct from
`event_ts`."* Whether this table counts as an intelligence artifact under that
line is the question option (b) below turns on.

## What breaks if this does not exist

- **P12.2's event overlay and event attribution are unbuildable.**
- **`skill.md` §21's *"which external events mattered"* has no answer**, and it
  is one of the mandatory questions rather than an optional analysis.
- **§21.1's stated input list is incomplete**, so the engine's contract cannot
  be satisfied as written.
- **Regime attribution loses half its evidence.** §21.1 requires a regime label
  with a revised flag on every outcome; distinguishing a regime change from a
  single large event needs the events.

## Options

**(a) Adopt §6.4's seven columns as written**, in PostgreSQL.

**(b) Adopt with `available_ts` mandatory and distinct from the event time**,
matching what §20 already requires of the edge log. §6.4's opening line binds
every schema in it to *"intelligence/graph artifacts carry `available_ts`
distinct from `event_ts`"*, but §6.4's own seven columns for this table should be
read against that line rather than in isolation. **Reported, not resolved: which
reading binds is the Founder's.**

**(c) Defer until P12.2 is scheduled.**

**(d) Reject the table.** `architecture.md` §6.4 specifies it, so rejecting it is
a boundary amendment needing its own Tier 3+ record. Listed for completeness,
not because it is cheap.

## Three-lens checklist (`governance.md` §4.3)

- [x] **Boundaries.** Preserves the module tree. §3.1 makes `intelligence/` and `knowledge/` shared read-only substrate rather than a plane, and this table is read through `features` with an `asof` like the rest of it.
- [?] **Scientific guarantee.** **Unsure.** A curated event impact read without an `asof` is look-ahead arriving through the research substrate — the exact failure ADR-0013 and `qrp/knowability` exist to prevent, one layer further out. Option (b) is what settles it.
- [x] **Maintainability.** Reversible in code, not in data. Low volume and relational, so the ongoing cost is curation rather than engineering.

**The Scientific-guarantee lens answers *unsure*, and §4.3 escalates one tier**
— from Tier 3 to **Tier 4**.

Filed at **Tier 3 with the escalation stated**, because the *unsure* is resolved
by option (b) rather than by rejecting the table. **If the Founder takes option
(a) as written rather than (b), this record is Tier 4**, because a curated table
feeding the feature path without a mandatory `available_ts` is a point-in-time
question and §9 does not delegate those.

## Decision

**Deferred to the Founder. This record recommends nothing.** `governance.md`
§5.1 makes any stored-data schema Tier 3, and §4.2 makes it so regardless of
line count, because durable data is the one-way door.

## Consequences

**Accepted if adopted:** event attribution becomes possible, and the platform
takes on a curation obligation — a curated table is only as good as the discipline
maintaining it, and a stale one is confidently wrong.

**Accepted if deferred:** P12.2's event overlay stays unbuildable and one of
`skill.md` §21's mandatory questions stays unanswerable.

## Status of the batch

One of **nine** records filed together at M12.B U3, beside
[ADR-0032](0032-validation-history-trial-count-persistence.md) already open —
together the complete set of stored-data schemas `architecture.md` §6.4
specifies. They are separate records because they are separable decisions:
bundling them would force an all-or-nothing vote on ten independent tables.
The index at the head of the [Tier 3–4 shortlist](TIER-3-4-SHORTLIST.md) names
which milestone each one releases.
