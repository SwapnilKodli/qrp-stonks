# ADR-0046: `trial_ledger` — the per-trial hash-chained table

- **Status:** Accepted
- **Ratified:** 2026-08-31 by the Founder (S. Kodli), at M-LEDGER.1 U0.6.
  **Accepted as filed.** The Context, Decision and Consequences below are
  unchanged. The eight columns, the derived count, `numeric` over float,
  the TRUNCATE guard and the honest bound are what was accepted, and
  rewriting the argument while recording assent would ratify a different
  record.

  **One sentence in Context is now superseded and is deliberately left standing.**
  It reads that ADR-0043 *"is still `Proposed`"* and that its status line is not
  changed here. That was true when this record was filed. The Founder resolved
  0043 on 2026-08-30 (option (b)) and that resolution is recorded on 0043 itself.
  Editing the sentence would be rewriting an accepted argument to match later
  events, which is the corruption the ratification discipline exists to prevent --
  so the correction lives here, in the status block, where it belongs.
- **Tier:** 3 (`governance.md` §4.2 standing rule 2 — any stored-data schema is
  Tier 3 regardless of line count)
- **Reversal-Cost:** files=1, lines=175 for the schema half — measured at
  M-LEDGER.1 U1 by `git diff --numstat` against `migrations/0008_trial_ledger.sql`,
  not estimated. The repository half is measured at U2. **Reversing is not
  symmetric, and that is the point:** `git revert` removes the migration file, it
  does not drop the table and it does not remove rows already written. Undoing
  this needs a forward migration, because 0007 established that applied
  migrations are immutable and a change goes forward. That asymmetry is why
  §4.2 makes any stored-data schema Tier 3 regardless of size.
- **Date:** 2026-08-31
- **Milestone:** `roadmap.md` M-LEDGER.1 U0
- **Deciders:** Founder (ratifies), Claude Code (drafts)

## Context

**This record does not raise the collision — [ADR-0043](0043-validation-history-name-collision.md)
did, and it is still `Proposed`.** 0043 established, at P12.C U1 while writing
the migration, that `validation_history` names two different tables with **not
one column in common**: `architecture.md` §6.4's one-row-per-validation
governance-gate spine, and [ADR-0032](0032-validation-history-trial-count-persistence.md)'s
one-row-per-trial hash-chained ledger.

On 2026-08-30 the Founder resolved it by selecting **0043's option (b)**:

> §6.4 keeps the name; ADR-0032's ledger is renamed. The governance-gate row
> stays `validation_history` as §6.4, §18.2, `.importlinter`'s contract 8
> comment, `tech_stack.md` and `contributing.md` §9 all already describe it; the
> trial ledger becomes `trial_ledger` or `study_trials`.

`trial_ledger` was the name chosen, because `qrp/optimization` already calls the
thing a trial ledger and nothing then has to learn a third word for it.

**This record is the transcription of that ruling into a schema**, and nothing
in it was decided by Claude Code. `governance.md` §7.2 forbids an agent
ratifying a Tier 3–4 record, so **0043's status line is not changed here** —
marking it `Accepted` would be ratifying, and that is the Founder's act.

### What stands untouched

**`architecture.md` §6.4's `validation_history` is not redefined and not built
by this milestone.** Thirteen columns, primary key `validation_id`, one row per
validation, `trial_count` as a scalar `INT`. It remains exactly as filed. It is
the auditable spine of the governance gate — what the four-eyes reviewer reads —
and §18.2 makes writing it the first step of the only legal Research →
Production path. **Nothing here implements it.**

**ADR-0032 is not redefined either.** Its reasoning is carried forward below
verbatim in substance; only the table's *name* differs, which is what option (b)
means.

### The two tables measure different things

That is why one name over both produced a collision rather than a merge:

| | `validation_history` (§6.4) | `trial_ledger` (this record) |
|---|---|---|
| answers | *was this model validated, by whom, against what* | *how hard did we search* |
| grain | one row per validation | one row per trial |
| read by | the Governance Gate, the four-eyes reviewer | the Deflated Sharpe and the PBO |
| trial count | a scalar column | **derived from the row count** |

## Decision

Create `trial_ledger` in PostgreSQL with the columns below — ADR-0032's eight,
unchanged in type, meaning or order.

| column | type | note |
|---|---|---|
| `study_id` | `uuid` | Which study. The ledger's scope. |
| `sequence` | `integer` | Position within the study, from zero. |
| `configuration` | `text` | The evaluated configuration's stable name. |
| `sharpe` | `numeric` | The raw ratio. **`numeric`, not `double precision`: the platform's arithmetic is exact and a float column would silently round what the digest covers.** |
| `observations` | `integer` | Sample length the ratio was measured over. |
| `events_delivered` | `integer` | The event-driven run's event count — the provenance stamp. |
| `digest` | `char(64)` | The chain digest over the six fields above and the predecessor's digest. |
| `recorded_at` | `timestamptz` | Wall-clock insert time. **Not** part of the digest, because the digest must be reproducible and a clock is not. |

**Primary key `(study_id, sequence)`.**

### The count is derived, never stored

There is no `trial_count` column and there will not be one. ADR-0032's reasoning,
carried forward:

> `TrialUniverse` has no `count` field; the number is derived from the trials it
> holds. A persisted universe would derive it from rows the same way.

`skill.md` §18's anti-pattern is *"counting only the trials in the final
experiment while ignoring the hundreds the adaptive loop silently ran"*. A
caller who can write the number can write a flattering one — and the flattering
one is not a lie anybody has to tell out loud, it is the number that felt like
the real experiment. A stored count is exactly that affordance in a column.

### Immutability semantics

`UPDATE`, `DELETE` **and `TRUNCATE`** all refuse, for every role including the
owner — so immutability is a property of the database rather than of the code
that writes to it, which is the distinction `architecture.md` §18 makes when it
calls a *row* immutable.

**`TRUNCATE` is guarded from line one, and migration 0006 is why.** 0006 claimed
append-only *"enforced twice"* — `REVOKE` plus a `BEFORE UPDATE OR DELETE`
trigger — and a single `TRUNCATE` emptied the Tier 4 edge log past both, because
a row-level trigger does not fire on `TRUNCATE` and `TRUNCATE` is neither an
`UPDATE` nor a `DELETE`. Migration 0007 fixed it forward with a statement-level
trigger. That lesson is applied here at the start rather than discovered again.

**The honest bound.** A superuser can `ALTER TABLE … DISABLE TRIGGER` first.
Accidental mutation is impossible; deliberate mutation is loud. **A stronger
claim would not be true.**

### Append semantics

A row is inserted at `sequence = max(sequence) + 1` for its `study_id`, with the
digest computed from the previous row's. A gap in `sequence`, or a digest that
does not chain, is rejected at insert rather than discovered at read.

### Amendment semantics

**There is no correction path.** A trial recorded wrongly is superseded by a new
study, because a study whose recorded trials were edited is not the study that
ran — the same argument `qrp/optimization/trials.py` already makes about the
in-memory chain.

### What the chain does not give, restated

Persistence does not change this and must not be read as changing it:

* **Detected:** amending a recorded trial, deleting one from the middle,
  reordering, splicing two studies together.
* **NOT detected:** truncating the *tail*, or fabricating a short universe from
  nothing. **A prefix of a valid chain is a valid chain**, and no hash can tell
  that five hundred were run. Writing the rows to a database does not fix that —
  it makes the surviving rows durable, not the missing ones visible.

## What breaks if this does not exist

**v0's learning clause, and it is the only clause failing.** `docs/v0_state.md`
records the measurement: `TrialLedger` holds `list[TrialRecord]` in memory,
nothing writes it anywhere, and querying the live database for every user table
returns eight without `validation_history` among them. So the trial count every
Deflated Sharpe and PBO deflates by **exists for the lifetime of one Python
process**. The platform can answer *how many did this process test*, and cannot
answer *how many hypotheses has this project tested*.

Also: `roadmap.md` M8.3 T7's acceptance criterion, unmet since P8.3a — the
oldest unmet criterion in the project — and P12.6's loop, which `roadmap.md`
P12.C U3.1 requires to carry a trial count across a process boundary.

## Consequences

**Positive.** v0's failing clause closes. A study's search effort becomes
auditable after the process that ran it has exited, which is what makes the
trial count evidence rather than a runtime detail.

**Negative, stated plainly.**

- **Durable data is a one-way door.** `git revert` removes the code and not the
  rows. A wrong column set becomes a migration rather than an edit.
- **The ledger acquires a dependency on a running PostgreSQL** for the persistent
  path. The in-memory path remains for tests and for callers that do not want
  durability, and both go through one interface so neither can disagree with the
  other.
- **Tail truncation stays undetectable.** See above. This record does not close
  it and does not claim to.

## References

- [ADR-0043](0043-validation-history-name-collision.md) — the record that raised
  the collision this resolves, still `Proposed`
- [ADR-0032](0032-validation-history-trial-count-persistence.md) — the column set,
  carried forward unchanged
- [ADR-0042](0042-ratification-sitting-p12-c.md) — the *as filed* rule that
  resolved to §6.4's table
- [ADR-0012](0012-postgres-driver-and-migrations.md) — the migration mechanism
- `architecture.md` §6.4, §18.2 — `validation_history`, untouched here
- `governance.md` §4.2 standing rule 2, §7.2, §9
- `docs/v0_state.md` — the failing clause this closes
- `qrp/optimization/trials.py` — the in-memory chain these columns mirror
