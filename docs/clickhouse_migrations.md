# ClickHouse migrations

M-INFRA.1. The second store's migration substrate — **and no domain schema.**
`architecture.md` §6.4 places four P12 tables in ClickHouse; all four are
`Proposed` records ([0033](adr/0033-prediction-history-schema.md),
[0034](adr/0034-prediction-outcomes-schema.md),
[0035](adr/0035-feature-importance-history-schema.md),
[0036](adr/0036-model-drift-history-schema.md)) and none may be created until the
Founder ratifies them. This builds the mechanism that will apply them.

It mirrors what M3.0 did for PostgreSQL under ADR-0012's ratified pattern:
**versioned SQL scripts plus a version table, applied by a small deterministic
runner, no toolkit.**

## Version

```
pinned in docker-compose.yml:  clickhouse/clickhouse-server:24.8
reported by the running server: 24.8.14.39
```

!!! note "`24.8` is a minor-series tag, not a patch pin"
    The image was already pinned before this milestone, so nothing was changed.
    But the tag tracks a minor series: the running server reports `24.8.14.39`,
    and a `docker compose pull` could move the patch component without the
    compose file changing. Recorded here rather than tightened, because
    narrowing a pin trades patch-level security fixes for reproducibility and
    that trade is not this milestone's to make.

## No driver, and that is a decision

`uv.lock` contains **zero** ClickHouse packages, and `tech_stack.md` names the
database but no Python client — the same state ADR-0012 found PostgreSQL in.
Adding one would be a §10.1 technology decision requiring a record.

**None is needed.** ClickHouse's HTTP interface takes a statement as a POST body,
and `urllib.request` is in the standard library.

That is not merely cheaper. `tests/conftest.py`'s `refuse_network` guard
intercepts `urllib.request.urlopen` and permits loopback **by name**, and its own
docstring warns:

> a future dependency bringing its own transport would not be caught here, and
> this fixture would need extending.

A ClickHouse client library would be exactly that blind spot. **The stdlib keeps
the runner inside the guard the suite already has.** A test asserts no client
library is imported.

## Writing a migration

```
migrations/clickhouse/NNNN_lower_snake.sql
```

The number is the version and the ordering. Anything else in the directory is
refused, not skipped — skipping is how a migration comes to exist on disk and
never run.

### One migration, one object

Not a style preference. **It is the only discipline under which a partial
application cannot happen**, because a single-statement migration either ran or
did not.

### Why the runner splits your file

ClickHouse's HTTP handler executes **one statement per POST**, so the runner
splits on `;`. The splitter respects single-quoted strings, `--` line comments
and `/* */` blocks. It does **not** handle nested block comments or a semicolon
inside a quoted identifier; a migration needing either should be two files, which
the one-object discipline asks for anyway.

## The guarantee this store cannot give you

**ClickHouse DDL is not transactional.**

`scripts/migrate.py` wraps each PostgreSQL migration in a transaction, so a
failure leaves nothing applied. **There is no equivalent here.** A migration that
creates two objects and fails on the second leaves the first behind, and
re-running it fails differently — on the object that now already exists.

Three things follow.

### 1. Intent is recorded before the work

Every migration writes a `started` row, applies its statements, then writes a
`completed` row. A crash between them leaves a `started` with no `completed`,
which is **distinguishable from a migration that never began**. That distinction
is the whole reason the ledger has a `phase` column.

### 2. The next run refuses, and does not roll back

```
MigrationError: a previous run STARTED a migration and never COMPLETED it:

  0002: recorded as STARTED, never COMPLETED
    file: 0002_fixture_then_failure.sql
      [1] CREATE TABLE fixture_first (x UInt8) ENGINE = Memory
      [2] CREATE TABLE fixture_second (x NoSuchType) ENGINE = Memory

ClickHouse DDL is NOT transactional, so some of those statements may have
taken effect and some may not. The runner cannot tell which, and it will not
guess: an automatic rollback on a store that cannot offer one would leave a
state nobody could reason about.

Neither side is authoritative here. The ledger records an intention, not an
outcome; the database holds an outcome nobody recorded.

What to do:
  1. Inspect the objects each statement above would create:
       SELECT name FROM system.tables WHERE database = currentDatabase()
  2. Decide, and make the two agree:
       - to RETRY: drop whatever the migration created, then delete nothing
         from the ledger -- write a new migration instead, because an applied
         version number never comes back.
       - to ACCEPT: finish the remaining statements by hand, then record the
         completion with the SAME checksum this run computed.
  3. Re-run. The refusal clears only when no version is left STARTED.
```

**The shape is P9.1's reconciliation report at a different boundary**: neither
side is silently trusted, the message says *why* neither is authoritative, and it
ends with what the operator has to decide rather than with what the machine did.

The message lists the migration's statements because that is the operator's
checklist — they are the objects to go and look for.

### 3. There is no `--rollback`, and there will not be

A runner that offered one on a store that cannot support it would be worse than
one that stops. It would have to guess which statements took effect, and a wrong
guess leaves a state nobody can reason about.

## The ledger

`migrations/clickhouse/0001_schema_migrations.sql` creates it and **nothing
else**.

| column | why |
|---|---|
| `version` | the four-digit version. **Not a primary key** — a version has two rows |
| `checksum` | SHA-256 of the file as applied; the runner refuses if it moves |
| `phase` | `0` started, `1` completed. Ordered, so `max(phase)` is the state |
| `phase_name` | the same fact in words, so the table reads without a comment |
| `recorded_at` | for a human reading a partial application, never for deciding which row wins |

```
┌─version─┬─checksum─────────┬─phase─┬─phase_name─┬─────────────recorded_at─┐
│ 0001    │ bc8c15bbac302ed3 │     0 │ started    │ 2026-08-26 14:27:09.635 │
│ 0001    │ bc8c15bbac302ed3 │     1 │ completed  │ 2026-08-26 14:27:09.645 │
└─────────┴──────────────────┴───────┴────────────┴─────────────────────────┘
```

### Append-only, and how far that can be enforced

`architecture.md` §6.3 makes audit tables append-only. **On ClickHouse that
cannot be enforced**, and the honest statement is worth making plainly:

- PostgreSQL's ledger is append-only because the runner issues no `UPDATE`.
- ClickHouse's `ALTER TABLE … UPDATE` is *permitted*. It is an asynchronous
  rewrite rather than a row edit, which makes it expensive — not impossible.
- There is no engine-level revocation that would make the table immutable to a
  user who can write to it at all.

So the guarantee is **by shape, and asserted rather than claimed**: state is
carried in `phase`, applying inserts two rows, and a test walks the runner's own
AST to confirm it contains no `ALTER` and no `DELETE`. That is what is true; a
stronger claim would not be.

### Why `MergeTree` and not `ReplacingMergeTree`

A `ReplacingMergeTree` keyed on `version` would collapse the two rows into the
latest — but **only after a merge nobody scheduled**. The read would be correct
eventually, and *"eventually correct"* is not a property a migration ledger may
have.

`max(phase) GROUP BY version` is a pure aggregation. It is correct with both rows
still present, which is the state immediately after applying, and a test asserts
exactly that.

### The bootstrap asymmetry

Migration `0001` creates the ledger, so **its intent cannot be recorded before it
runs** — there is nowhere to record it. The `started` row is written after the
table exists rather than before.

That asymmetry is unavoidable, and it is the second reason 0001 creates the
ledger and nothing else: a lone `CREATE TABLE IF NOT EXISTS` either ran or did
not, so the case the intent record exists to detect cannot arise there. A test
measures that 0001 is exactly one statement.

## The five guards, each observed to fire

| guard | refuses | shared with `migrate.py`? |
|---|---|---|
| **non-vacuous** | an empty migration directory | yes |
| **gap-refusing** | `0003` with no `0002` | yes |
| **immutable once applied** | an edited applied migration | yes |
| **idempotent** | nothing on a second run | mechanism differs |
| **partial-application** | a `started` with no `completed` | **ClickHouse only** |

The first three live in `scripts/_migrations.py` and **both runners import
them** — a test asserts they are the *same objects*, so a second copy would fail
rather than drift. That is T3's requirement met by sharing rather than by
duplicating: a second runner with the same job and different bugs is the thing
worth avoiding.

## Running it

```bash
docker compose up -d clickhouse && uv run python scripts/migrate_clickhouse.py
```

| exit | meaning |
|---|---|
| `0` | every migration is applied, or was already |
| `1` | a guard refused — gap, checksum, empty set, or a partial application |
| `2` | the server could not be reached |

**`1` and `2` are deliberately different.** An outage is not a refusal, and a
refusal is not an outage; collapsing them is how an operator retries the wrong
thing.

The runner refuses rather than guessing a connection:

```
MigrationError: these environment variables are unset: ['CLICKHOUSE_DB',
'CLICKHOUSE_PASSWORD', 'CLICKHOUSE_USER']. They are the same ones
docker-compose.yml requires; copy .env.example to .env. Refusing to guess a
connection -- a migration applied to the wrong database is not recoverable by
re-running it.
```

It also refuses a non-HTTP endpoint, because `urlopen` would happily open a
`file:` URL and the runner would then report success having applied nothing.

## What is not here

**No domain table.** A test enumerates the four §6.4 ClickHouse tables by name
and asserts no migration mentions any of them.

**No toolkit and no framework.** ADR-0012 rejected one for PostgreSQL and that
binds; if a future need seems to call for one, that contradicts a ratified
decision — report it (`governance.md` §8.6) rather than adopting one.

**No async.** ADR-0012 turned on `qrp/core/ports` containing zero `async def`.
Neither runner creates the first, and a test walks the AST to keep it so.
