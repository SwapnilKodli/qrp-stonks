# ADR-0036: `model_drift_history` — detector output that must stay early-warning, in a column

- **Status:** Proposed — awaiting Founder
- **Tier:** 3
- **Reversal-Cost:** files=5, lines=260 — MEASURED against the working tree at M12.B U3, and **higher than a PostgreSQL table's**. `scripts/migrate.py` applies `migrations/NNNN_*.sql` to PostgreSQL and nothing else; there is **no ClickHouse migration mechanism in this repository**, so adopting this table means building one. Counted: the DDL file, a ClickHouse migration runner beside `scripts/migrate.py` (~120 lines, scaled from that file's measured 32-line shape plus a client and a schema-version table), a repository module (~110 lines, scaled from `qrp/evaluation/records/prediction.py`'s measured 255 lines for 6 fields), its package `__init__.py`, and the doc paragraph replacing the "nothing is persisted" statement. Reversing removes the code; **it does not remove rows already written**, which is why §4.2 makes this Tier 3 regardless of the count.
- **Date:** 2026-08-26
- **Milestone:** roadmap.md P12.5 T6
- **Deciders:** Founder (Architecture Authority)

## Context

`roadmap.md` P12.5 T6 requires a `model_drift_history` schema *"(detector enum
incl. `nannyml_cbpe`, `is_early_warning`)"*. §21.2 makes drift detectors
**early-warning producers only**: they populate the Learning Queue and never
trigger a production change.

M-RUNTIME.1 U2 built the PSI drift measure in `qrp/monitoring/drift.py`, with
`skill.md` Register entry 7's limits stated: PSI measures `P(X)` and not
`P(y|X)`, and trigger-happy detectors *"inflate the effective trial count (§13)
and can discard valid models into transients"*. **Nothing accumulates its
output.**

`is_early_warning` is the column that keeps §21.2's rule attached to the data. A
detector reading stored as though it were a verdict is exactly the failure the
rule exists to prevent, and prose in a docstring does not travel with a row.

## The schema `architecture.md` §6.4 already specifies

§6.4 places it in **ClickHouse (MergeTree)** — *"time-series of detector outputs;
analytical dashboards"* — with **7 columns**, including the detector enum and the
`is_early_warning` flag `roadmap.md` P12.5 T6 names.

`architecture.md` §11.4 already gives the research plane its SLOs over this
data — concept drift, calibration, learning-queue depth — with `Warn` and `Page`
levels. **The SLOs exist; the table they read does not.**

## What breaks if this does not exist

- **P12.5 is unbuildable.** T2's detector suite (ADWIN, DDM/EDDM, Page-Hinkley,
  CUSUM, KSWIN, PSI, KS/Wasserstein, BOCPD) writes here, and every one of them
  carries streaming state between calls — state that survives a call is exactly
  the persistence M12.A and M12.B may not add.
- **§11.4's research-plane SLOs have nothing to read.** M-RUNTIME.1 U2
  implemented §11.1's eight rows; §11.4's nine were deferred to P12 precisely
  because they need this table.
- **A drift reading has nowhere to carry `is_early_warning`**, so §21.2's rule
  survives only as prose.
- **Trigger-happiness cannot be measured.** Register entry 7 warns that false
  alarms inflate the trial count; measuring that needs a history of alarms.

## Options

**(a) Adopt §6.4's seven columns as written**, in ClickHouse.

**(b) Adopt with `is_early_warning` NOT NULL DEFAULT TRUE** and no path that
sets it false without a linked governance record, so §21.2's rule is a schema
constraint. §6.4 does not specify the default; it is a strengthening and
therefore the Founder's.

**(c) Defer until P12.5 is scheduled.**

**(d) Reject the table.** `architecture.md` §6.4 specifies it, so rejecting it is
a boundary amendment needing its own Tier 3+ record. Listed for completeness,
not because it is cheap.

## Three-lens checklist (`governance.md` §4.3)

- [x] **Boundaries.** Preserves the module tree. §18.1 puts drift statistics in the Learning plane's WRITE column, so no plane right changes.
- [x] **Scientific guarantee.** It carries `skill.md` Register entry 7's position rather than threatening it — provided `is_early_warning` is on the row. Option (b) is what makes that a guarantee instead of a habit.
- [x] **Maintainability.** Reversible in code, not in data. A stored alarm history is what makes a detector's own false-alarm rate measurable, which is the opposite of a maintenance burden.

No lens answers *no* or *unsure*: **Tier 3**. Option (b) is a strengthening within the same tier.

## Decision

**Deferred to the Founder. This record recommends nothing.** `governance.md`
§5.1 makes any stored-data schema Tier 3, and §4.2 makes it so regardless of
line count, because durable data is the one-way door.

## Consequences

**Accepted if adopted:** drift readings become durable and comparable across
runs, and §11.4's SLOs become measurable. A reading stored without
`is_early_warning` set correctly is worse than no reading, because it can be read
as a verdict.

**Accepted if deferred:** P12.5 stays unbuildable, §11.4's nine SLOs stay
unimplementable, and the platform keeps measuring drift one call at a time with
nothing to compare against.

## Status of the batch

One of **nine** records filed together at M12.B U3, beside
[ADR-0032](0032-validation-history-trial-count-persistence.md) already open —
together the complete set of stored-data schemas `architecture.md` §6.4
specifies. They are separate records because they are separable decisions:
bundling them would force an all-or-nothing vote on ten independent tables.
The index at the head of the [Tier 3–4 shortlist](TIER-3-4-SHORTLIST.md) names
which milestone each one releases.
