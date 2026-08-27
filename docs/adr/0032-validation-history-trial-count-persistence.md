# ADR-0032: `validation_history` — the immutable table a trial count must survive in

- **Status:** Accepted — ratified 2026-08-27 by Founder (S. Kodli)
- **Tier:** 3
- **Reversal-Cost:** files=4, lines=180 — MEASURED against the working tree at
  P8.3a. Adopting requires `migrations/0002_validation_history.sql` (the table,
  its indexes and its two triggers — ~90 lines by the shape of
  `migrations/0001_schema_version_and_extensions.sql`), a repository module under
  `qrp/optimization/` implementing the append and the read (~70 lines), its tests
  (~110 lines, not counted below as they are additive), and one paragraph each in
  `qrp/optimization/__init__.py` and `docs/statistical_gates.md` replacing the
  "not persisted" statement. **Reversing is not symmetric and that is the point.**
  `git revert` removes the code in the same four files; it does not remove rows
  already written, and §4.2's standing rule — *any schema or stored-data
  migration is Tier 3 regardless of LOC* — exists because durable data is the
  one-way door. The measurable half is small; the unmeasurable half is that a
  wrong column set becomes a migration rather than an edit.
- **Date:** 2026-08-19
- **Milestone:** roadmap.md P8.3a
- **Deciders:** Founder (Architecture Authority)

## Context

`roadmap.md` M8.3 T7 requires the trial count to be recorded in
`validation_history`, described as **immutable**, and the milestone's acceptance
criterion is *"no strategy/model advances without t > 3.0 AND acceptable DSR AND
acceptable PBO, all net-of-cost, always reporting the distribution and trial
count."* `architecture.md` §18 makes an immutable `validation_history` row the
first step of the only legal promotion path, and `contributing.md` §9's model
card requires the experiment ID and trial count to be *recorded*.

**The table does not exist.** `migrations/` contains one file,
`0001_schema_version_and_extensions.sql`, and no schema in this repository
declares `validation_history`. Every document that names it — `architecture.md`
§18, `contributing.md` §9, `tech_stack.md`, `.importlinter`'s contract 8 comment
— names it as a thing that will exist.

P8.3a built the trial counter as `qrp.optimization.TrialLedger`: study-scoped,
hash-chained, and derived rather than caller-supplied. **It lives in memory.** A
trial count therefore does not survive the process that produced it, and M8.3's
acceptance criterion is not fully met until it does.

Creating the table is a stored-data schema change. `governance.md` §4.2's second
standing rule makes any schema Tier 3 regardless of line count, and the Founder's
Schema Option B ruling means a schema specified inside a ratified architecture
section still requires its own record. This is that record.

## Decision

**None taken.** No table is created, no migration is written, and no stub exists
in `migrations/`. `governance.md` §8.6 requires a gap between what the documents
assume and what the code has to be reported rather than resolved by assumption.

What P8.3a did instead was build the in-memory counter to **the interface a
persisted store would serve**, so that adding persistence is a backing change and
not a redesign:

- `TrialUniverse` has no `count` field; the number is derived from the trials it
  holds. A persisted universe would derive it from rows the same way.
- Each `TrialRecord` carries `(sequence, configuration, sharpe, observations,
  events_delivered, digest)`, and the digest chains onto its predecessor's. Those
  six fields are the row.
- `TrialLedger.seal()` takes no arguments — there is no way to seal a subset of a
  study — so a persisted `seal` has no partial-write mode to specify.

## What is being asked for

A table with these columns, or the Founder's correction to them:

| column | type | note |
|---|---|---|
| `study_id` | `uuid` | Which study. The ledger's scope. |
| `sequence` | `integer` | Position within the study, from zero. |
| `configuration` | `text` | The evaluated configuration's stable name. |
| `sharpe` | `numeric` | The raw ratio. `numeric`, not `double precision`: the platform's arithmetic is exact and a float column would silently round what the digest covers. |
| `observations` | `integer` | Sample length the ratio was measured over. |
| `events_delivered` | `integer` | The event-driven run's event count — the provenance stamp. |
| `digest` | `char(64)` | The chain digest over the six fields above and the predecessor's digest. |
| `recorded_at` | `timestamptz` | Wall-clock insert time. **Not** part of the digest, because the digest must be reproducible and a clock is not. |

- **Primary key** `(study_id, sequence)`.
- **Immutability semantics.** `UPDATE` and `DELETE` revoked on the table and
  refused by a trigger, so immutability is a property of the database rather than
  of the code that writes to it — the distinction `architecture.md` §18 is making
  when it says *immutable* about a row rather than about a repository method.
- **Append semantics.** A row is inserted at `sequence = max(sequence) + 1` for
  its `study_id`, with the digest computed from the previous row's. A gap in
  `sequence`, or a digest that does not chain, is rejected at insert rather than
  discovered at read.
- **Never amended.** There is no correction path. A trial recorded wrongly is
  superseded by a new study, because a study whose recorded trials were edited is
  not the study that ran — which is the same argument
  `qrp/optimization/trials.py` makes about the in-memory chain.

## Options for the Founder

**(a) Adopt the table as specified.** Persistence lands in P8.3b or P11,
`TrialLedger` acquires a repository behind the same interface, and M8.3's
acceptance criterion is met.

**(b) Adopt a different column set.** The eight above are what the in-memory
record already carries; a different set is a different record, and saying so now
is cheaper than a second migration later.

**(c) Defer to P11.** The gates have no caller yet — nothing in the platform
runs a study — so nothing is currently losing a trial count on exit. Deferring
costs nothing today and leaves `roadmap.md` M8.3's acceptance criterion
explicitly unmet, which is the state this record makes visible.

**(d) Locate it elsewhere.** `architecture.md` §18 and `tech_stack.md` put
`validation_history` in Postgres; ClickHouse is the platform's other durable
store. This record does not argue for either.

**No recommendation is offered.** `governance.md` §9 makes promotion
non-delegable, and `validation_history` is the first row of the promotion path.
The choice of what that row contains is not one an implementer should make by
default.

## Consequences

Until this is ratified and the migration written:

- **A trial count does not survive its process.** `docs/statistical_gates.md` and
  `qrp/optimization/__init__.py` both say so in those words.
- **`roadmap.md` M8.3's acceptance criterion is partially met.** The three gates
  exist, are net-of-cost, report the distribution and carry the trial count; the
  count is not *recorded* in the sense T7 means.
- **The anti-deployment gate is unaffected.** It activates in P12.6 and concerns
  registry aliases, not this table.

## References

- `roadmap.md` M8.3 T7 — the requirement
- `architecture.md` §18 — the promotion path this row begins
- `contributing.md` §9 items 5 and 6 — the model card's experiment ID and trial
  count
- `governance.md` §4.2 standing rule 2 — any schema is Tier 3 regardless of LOC
- `governance.md` §8.6, §9
- `qrp/optimization/trials.py` — the in-memory counter built to this interface
- [ADR-0012](0012-postgres-driver-and-migrations.md) — the migration mechanism
  this table would use
