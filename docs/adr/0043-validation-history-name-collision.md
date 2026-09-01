# ADR-0043: `validation_history` names two different tables

- **Status:** Resolved
- **Resolved:** 2026-08-30 by the Founder (S. Kodli), recorded at
  M-LEDGER.1 U0.6. **Option (b) selected:** `architecture.md` §6.4 keeps
  the name `validation_history`; ADR-0032's per-trial ledger is renamed
  **`trial_ledger`**, specified by
  [ADR-0046](0046-trial-ledger-schema.md). Neither §6.4 nor ADR-0032 is
  redefined -- only the table's name differs, which is what option (b)
  means. Options (a), (c) and (d) were not taken: §6.4 is not amended, the
  two tables are not merged, and the decision is not deferred. The
  Context and Options below are unchanged.
- **Tier:** 3 (`governance.md` §4.2 standing rule 2 — any stored-data schema is
  Tier 3 regardless of line count)
- **Reversal-Cost:** files=UNMEASURED, lines=UNMEASURED — **the decision is
  unmade, so there is nothing to measure.** Neither table has been created and
  neither should be before this resolves; the same posture 0010, 0012, 0024 and
  0025 took while open. What *is* bounded is the shape: options (a) and (b) are
  each one migration plus one repository module, and differ only in which table
  carries which name. Option (c) amends `architecture.md` §6.4, which is a
  constitution. **Measure at ratification, against the commit that implements
  whichever option is chosen.**
- **Date:** 2026-08-27
- **Milestone:** roadmap.md P12.C U1
- **Raised at:** P12.C U1, while writing the migration
  [ADR-0032](0032-validation-history-trial-count-persistence.md) authorises
- **Decision requested:** *Decide which table is named `validation_history`, and
  what the other one is called.*

## Context

The Founder ratified [ADR-0032](0032-validation-history-trial-count-persistence.md)
as filed on 2026-08-27, recorded in
[ADR-0042](0042-ratification-sitting-p12-c.md). Writing its migration surfaced
that **two ratified documents specify a table called `validation_history`, and
they are not the same table.**

### ADR-0032's table — one row per *trial*

| column | type |
|---|---|
| `study_id` | `uuid` |
| `sequence` | `integer` |
| `configuration` | `text` |
| `sharpe` | `numeric` |
| `observations` | `integer` |
| `events_delivered` | `integer` |
| `digest` | `char(64)` |
| `recorded_at` | `timestamptz` |

Primary key `(study_id, sequence)`. These eight fields are exactly what
`qrp.optimization.TrialRecord` already carries, hash-chained onto its
predecessor. The grain is **one row per configuration a study evaluated.**

### `architecture.md` §6.4's table — one row per *validation*

| column | type |
|---|---|
| `validation_id` | `BIGINT IDENTITY` |
| `candidate_model` | `TEXT` |
| `code_commit` / `data_hash` / `config_hash` | `TEXT` |
| `method` | `TEXT` |
| `dsr` / `pbo` / `t_stat` / `brier_score` | `DOUBLE PRECISION` |
| `trial_count` | `INT` |
| `verdict` | `TEXT` |
| `reviewer_id` | `TEXT` |
| `created_ts` | `TIMESTAMPTZ` |

Primary key `validation_id`. The grain is **one row per validation**, and §6.4
calls it *"the auditable spine of the governance gate"*. `architecture.md` §18.2
makes writing this row the first step of the only legal Research → Production
path.

### There is no overlap

**Not one column is common to both.** The primary keys differ, the grains
differ, and the two serve different sections: §6.4's row is what the Governance
Gate and the four-eyes reviewer read; ADR-0032's rows are what a Deflated Sharpe
is deflated against.

**ADR-0032 never references §6.4.** Its References list cites `roadmap.md` M8.3
T7, `architecture.md` §18, `contributing.md` §9, `governance.md` §4.2/§8.6/§9,
`qrp/optimization/trials.py` and ADR-0012 — and no §6.4. The collision was
therefore not visible in the record that was accepted as filed, and the
ratification cannot be read as having resolved it.

## Why this is not an implementer's decision

`governance.md` §4.2's second standing rule makes any stored-data schema Tier 3
regardless of line count. Choosing which of two ratified specifications a table
name refers to is a schema decision twice over, and §9 makes the promotion path
— which §6.4's table *is* — non-delegable.

Picking one by default would also be the specific failure `governance.md` §8.6
names: resolving by assumption a gap that should have been reported.

## What breaks while this is open

- **P12.6's loop cannot close.** `roadmap.md` P12.C U3.1 requires a trial count
  to survive a process boundary, and ADR-0032's table is what it survives in.
- **`roadmap.md` M8.3 T7 stays unmet**, as it has since P8.3a — the acceptance
  criterion ADR-0032 was filed to close.
- **`architecture.md` §18.2's promotion path stays unimplementable**, because the
  row it begins with has no agreed shape.

Nothing is *lost* meanwhile — unlike [ADR-0037](0037-research-memory-schema.md),
whose deferral discards retirement reasons every session. No study currently
runs, so no trial count is being thrown away today.

## Options

**(a) ADR-0032's ledger takes the name; §6.4's table is renamed.** The trial
ledger becomes `validation_history`; §6.4's governance-gate row becomes something
else — `promotion_decisions`, say. Costs an `architecture.md` §6.4 amendment,
which is a boundary file and therefore its own Tier 3+ record.

**(b) §6.4 keeps the name; ADR-0032's ledger is renamed.** The governance-gate
row stays `validation_history` as §6.4, §18.2, `.importlinter`'s contract 8
comment, `tech_stack.md` and `contributing.md` §9 all already describe it; the
trial ledger becomes `trial_ledger` or `study_trials`. Costs an amendment to
ADR-0032's title and column heading — a ratified record, so the amendment is
recorded rather than edited in place. **Touches the fewest existing documents**,
but that is an observation about blast radius, not a recommendation.

**(c) They are one table after all.** If the Founder's intent was that a
validation row carries its trials, the two column sets merge into a parent/child
pair and both records need amending. This is the largest change and the only one
that alters what either table *means*.

**(d) Defer.** M8.3 T7 stays unmet and P12.6 stays blocked. This is the state
today, made explicit.

**No recommendation is offered.** `governance.md` §5.1 makes any stored-data
schema the Founder's, and this one sits on the promotion path §9 makes
non-delegable.

## Consequences

**Accepted, any option:** one migration becomes writable and P12.6 unblocks.
Durable data is the one-way door, so the name chosen here is the one every later
query, every audit and every model card references.

**Deferred:** P12.6 does not close and M8.3 T7 remains the oldest unmet
acceptance criterion in the project.

## References

- [ADR-0032](0032-validation-history-trial-count-persistence.md) — the record whose implementation surfaced this
- [ADR-0042](0042-ratification-sitting-p12-c.md) — the sitting that ratified it as filed
- `architecture.md` §6.4 — the other specification
- `architecture.md` §18.2 — the promotion path §6.4's table begins
- `governance.md` §4.2 standing rule 2, §8.6, §9, §5.1
- `qrp/optimization/trials.py` — the in-memory ledger ADR-0032's columns mirror
