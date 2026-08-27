# The ratified PostgreSQL schemas

`roadmap.md` P12.C U1. Six migrations, applied against a live database, for the
six records the Founder ratified on 2026-08-27
([ADR-0042](adr/0042-ratification-sitting-p12-c.md)).

**Five tables, six migrations.** The sixth — `0007` — exists because `0006`
shipped a guarantee that was not true, and applied migrations are immutable.

## What was applied

```
0002_research_memory.sql              ADR-0037   12 columns
0003_research_queue.sql               ADR-0038    8 columns
0004_event_impact_database.sql        ADR-0039    7 columns
0005_knowledge_graph_nodes.sql        ADR-0040   10 columns
0006_kg_edge_events.sql               ADR-0041   10 columns   Tier 4
0007_kg_edge_events_truncate_guard.sql   — the correction below
```

Column counts are read back from `information_schema`, not from the migration
text — `tests/database/test_schema_p12c.py` asserts each against the live
database.

## `ADR-0032` was ratified and is **not** implemented

The Founder ratified [ADR-0032](adr/0032-validation-history-trial-count-persistence.md)
with the other five. **No migration was written for it**, and that is deliberate.

Two ratified documents specify a table called `validation_history`, and they are
not the same table:

| | ADR-0032 | `architecture.md` §6.4 |
|---|---|---|
| grain | one row per **trial** | one row per **validation** |
| key | `(study_id, sequence)` | `validation_id` |
| columns | 8 | 13 |
| overlap | **none** | **none** |

ADR-0032 cites §18 but never §6.4, so the collision was not visible in the record
accepted as filed. Choosing which specification the name refers to is a
stored-data schema decision twice over, and it sits on the promotion path
`governance.md` §9 makes non-delegable — so it is reported rather than resolved
by assumption (§8.6). Filed as
[ADR-0043](adr/0043-validation-history-name-collision.md).

**P12.6's loop is blocked on it.** A trial count cannot survive a process
boundary until the table it survives in has an agreed shape.

## The correction: `TRUNCATE` bypassed append-only

`0006` claimed append-only *"enforced twice"* — `REVOKE` plus a
`BEFORE UPDATE OR DELETE` trigger. **The claim was false for one statement.**

A row-level trigger does not fire on `TRUNCATE`, and `TRUNCATE` is neither an
`UPDATE` nor a `DELETE`, so it passed both guards. Measured against the live
database, not anticipated:

```
TRUNCATE edgelog.kg_edge_events;              -> TRUNCATE TABLE
SELECT count(*) FROM edgelog.kg_edge_events;  -> 0
```

The whole log, gone, past a guard reporting it was protected. That is the
project's most-repeated defect shape (`governance.md` §8.1) arriving in the
schema layer.

`0007` adds a statement-level `BEFORE TRUNCATE` trigger and revokes `TRUNCATE`.
It is a **new file** rather than an edit to `0006`: the runner re-hashes every
applied migration on every run and refuses if one changed, and ADR-0032 states
the rule that refusal encodes — applied migrations are immutable, and a change
goes forward.

### The honest bound

| statement | refused for | by |
|---|---|---|
| `UPDATE` | every role, owner included | trigger |
| `DELETE` | every role, owner included | trigger |
| `TRUNCATE` | every role, owner included | trigger (0007) |
| all three | every non-owner role | `REVOKE` |

A superuser can still `ALTER TABLE … DISABLE TRIGGER` first. That is a
deliberate, visible act. **Accidental mutation is impossible; deliberate
mutation is loud.** A stronger claim would not be true.

### Why no other table gets this

Only ADR-0041 specifies append-only. `research_memory` is bitemporal and its
corrections **append a new row and close the prior `tx_to`** — an `UPDATE` by
definition. An append-only trigger there would refuse the table's own documented
correction path, which is the mirror defect: a guard that blocks correct use.

## `available_ts`, and why it has no default

`architecture.md` §6.4 marks it *"mandatory and distinct from `event_ts`"*, and
§20 states the failure in its own words: *"otherwise look-ahead enters through
the graph."*

It is `NOT NULL` **with no default at all**:

- a default of `now()` would make every backfilled row claim it was knowable at
  load time;
- a default of `event_ts` would erase the distinction the column exists to carry.

Both are silent in every backtest reading the projection.

**No `CHECK` relates the two timestamps.** `available_ts` may legitimately
precede `event_ts` — a scheduled index reconstitution is knowable before it takes
effect — so an ordering constraint would refuse correct data while proving
nothing about the incorrect kind.

!!! warning "Option (c) was not taken"
    ADR-0041 offered routing the `available_ts` write through `qrp/knowability`,
    so the look-ahead surface would share the guard the rest of the platform
    uses. Ratified **as filed** means it does not. The column carries the
    guarantee by being mandatory; the remaining correctness of the *value* is a
    property of the writer, not of this table.

## Negative results are first-class

`skill.md` §22 makes preserving them the point of the research memory, so
`retired_reason` is not merely documented as mandatory — it is a `CHECK`:

```sql
CONSTRAINT research_memory_retirement_carries_its_reason CHECK (
    kind NOT IN ('negative_result', 'retired_strategy')
    OR (retired_reason IS NOT NULL AND btrim(retired_reason) <> '')
)
```

A retired strategy with no recorded reason is the one row that makes the store
**actively harmful** rather than merely empty: it forecloses a line of research
while saying nothing about why. Whitespace does not count.

## `research_queue`: option (b) was not taken

ADR-0038 offered splitting `state` into a queue column and a promotion column, so
no single `UPDATE` could move a row from `validating` to `promoted`. Ratified as
filed means **`state` is one column** spanning `queued | running | validating |
shadow | canary | promoted | rejected`, exactly as §6.4 specifies.

The consequence is stated in the migration rather than hidden: **this table
cannot by itself prevent a single write from advancing a candidate to a promotion
state.** `architecture.md` §18.2's four-eyes gate and `governance.md` §9's
non-delegable red line are what stand there. If that proves too thin, option (b)
is still on the record.

## No "latest" read

`CLAUDE.md`'s standing invariant: every historical read takes an `asof`, and
`asof ≡ decision_ts`. **Nothing in these migrations provides a current-row
view** — no `latest` view, no `DISTINCT ON` helper, no default-to-now predicate.
That omission is deliberate rather than pending.

## Two foreign keys, and one that is deliberately absent

- `research_queue.hypothesis_id → research_memory.memory_id` — §6.4 names one
  table, it exists, so the key **is** asserted.
- `research_memory.subject_entity` — §6.4's *Rationale* column reads *"FK to
  security master / KG node"*. Those are two different tables and the security
  master does not exist. The **specification** is the type and the index (the
  *Index* column says `btree`), so that is what is implemented. **No foreign key
  is invented.**

## Running it

```bash
docker compose up -d postgres && uv run python scripts/migrate.py
```

The ledger after P12.C U1:

```
 version |     checksum     |          applied_at
---------+------------------+-------------------------------
 0001    | 47568baef1527cbc | 2026-08-26 16:49:52.104144+00
 0002    | cc1e28040440b247 | 2026-08-26 21:44:53.803724+00
 0003    | 338e89b706c7cf89 | 2026-08-26 21:44:53.803724+00
 0004    | 06e36ffae42c09b6 | 2026-08-26 21:44:53.803724+00
 0005    | 8c52fe21e4baa1b8 | 2026-08-26 21:44:53.803724+00
 0006    | 2f50b84d3c5100a6 | 2026-08-26 21:44:53.803724+00
 0007    | (the TRUNCATE guard)
```

The runner's four refusals are unchanged with seven migrations present:
non-vacuous, gap-refusing, checksum-protected and idempotent. A second run
applies nothing.

## The guard that replaced "no domain table"

`tests/database/test_migrations.py` used to assert that **no** migration creates
a domain table, because none was named in a ratified record. Six now are, so the
assertion is no longer that no table exists but that **no table exists without a
signature**:

- every `CREATE TABLE` name must appear in `RATIFYING_ADRS`;
- that record must be on disk;
- and its header must actually read `Accepted` — parsed by the same
  `check_tier_gating.parse_status` the tier gate uses, so the two cannot
  disagree about what ratification means.

That checks strictly more than the old assertion did. Observed firing on a
record regressed to `Proposed`, and passing on the real tree.

The four ClickHouse schemas (ADRs 0033–0036) remain `Proposed` and are named
explicitly, so a migration creating one fails with the record number rather than
a generic map miss.
