# The database substrate

PostgreSQL 17 carrying Apache AGE and pgvector, plus a versioned-SQL migration
runner. This is `roadmap.md` M3.0 — the infrastructure prerequisite M3.3 needs.

**Two already-ratified decisions, implemented. No new ADR was authored.**

```bash
docker compose up -d postgres                                  # build and start
export QRP_POSTGRES_DSN=postgresql://qrp:...@localhost:5432/qrp
uv run python scripts/migrate.py                               # apply
uv run python scripts/migrate.py --dry-run                     # report only
```

!!! note "The second store has its own runner"
    M-INFRA.1 built the same substrate for ClickHouse — see
    [ClickHouse migrations](clickhouse_migrations.md). Discovery, the vacuity
    refusal, the gap check and the checksum rule are **shared code**, in
    `scripts/_migrations.py`; what differs is that **ClickHouse DDL is not
    transactional**, so that runner records intent before applying and refuses a
    partial application rather than offering a rollback it cannot honour.


## The image (ADR-0017)

ADR-0017 dissolved a three-way collision: no published PG17 image carries both
AGE and pgvector — but both are PGDG **apt packages**, and the official
`postgres:17.2-bookworm` image already has the PGDG repository configured. So
this is a package install, not a source build, and needs no constitutional
amendment.

| Extension | Pinned package | Installed version |
|---|---|---|
| Apache AGE | `postgresql-17-age=1.7.0~rc0-1.pgdg12+1` | `1.7.0` |
| pgvector | `postgresql-17-pgvector=0.8.6-1.pgdg12+1` | `0.8.6` |

**AGE is `1.7.0~rc0` — a release candidate.** That is the rider ADR-0022
attached to the ratification, and it is why both versions are pinned exactly: an
unpinned install would silently move off the version the decision was taken
against.

!!! warning "AGE is installed but **not load-bearing**"
    ADR-0017 ratified the graph projection **in SQL**. A recursive CTE measured
    **0.95 ms** median at 100k nodes / 1M edges against AGE's **39.27 ms** at one
    hundredth the scale — roughly 40× slower.

    AGE is here for Cypher exploration only. **Nothing in the platform may depend
    on it**, and no AGE Cypher exists anywhere in the tree.

The Dockerfile is **6 instruction lines** (one `FROM`, two `ARG`, one `RUN`),
matching ADR-0017's measured estimate.

## The driver (ADR-0012)

**psycopg 3**, decided by a measurement rather than a preference: `qrp/core/ports`
contains **zero `async def`**, so asyncpg would mean a permanent concurrency
bridge for a synchronous port surface. The migration runner is correspondingly
synchronous and does not create the first coroutine.

**Riders, restated rather than assumed:**

- **psycopg 3's core is LGPL-3.0** (ADR-0022).
- The **`binary` extra is required, not chosen.** The pure-Python core links a
  *system* libpq, which is absent on the developer host and not guaranteed on a
  CI runner — `import psycopg` fails outright without it. The extra ships a
  prebuilt libpq (PostgreSQL License, permissive) alongside the same LGPL-3.0
  core. It is how the ratified driver is obtained on a machine without libpq, not
  a different driver.
- **No `pool` extra.** ADR-0012 rejected a toolkit, and one test's connection is
  not a pool.

## Migrations

Ordinary, reviewable, versioned SQL applied by a small deterministic runner.
ADR-0012 rejected a SQL toolkit; none is reintroduced under another name, and a
test asserts that by inspecting the runner's **imports**, not its source text.

Write `migrations/NNNN_lower_snake.sql`. The number is the version and the
ordering; the name is for a reader.

### Four guards, each observed to fire

`governance.md` §8.1: a guard that has never been observed to fail is not a
guard.

| Guard | Refuses | Why |
|---|---|---|
| **Non-vacuous** | zero discovered migrations | A runner reporting "nothing to apply" over an empty directory **reads exactly like a successful run**. M-GATE.2 found both dormant guards passing that way. |
| **Idempotent** | — (a second run applies nothing) | Anything else means a migration could run twice. |
| **Gap-refusing** | `0003` with no `0002` | A gap means a file was lost, renamed or never committed; applying the rest leaves a schema no version number describes. |
| **Immutable once applied** | an edited applied file | The database no longer matches the ledger, so every later statement about the schema rests on a false record. |

Verbatim, the checksum refusal:

```
migrate: REFUSED.

an APPLIED migration has been edited:
  0001_schema_version_and_extensions.sql: ledger 47568baef152…, file 9a649d640a15…

The database no longer matches what the ledger records, so every later
statement about the schema rests on a false record. Applied migrations are
immutable: write a NEW migration that makes the change forward.
```

**To change an applied migration, write a new one that makes the change
forward.** There is no edit path and no `--force`.

### The ledger

`schema_version` records `version`, `checksum` and `applied_at`. **Append-only in
spirit**: applying INSERTs, and the runner never issues an UPDATE or a DELETE —
`architecture.md` §6.3's immutable append-only audit, applied to the record of
the schema's own history.

Migration `0001` creates the ledger and enables both extensions. **Nothing else.**

## What is deliberately absent

**No domain schema.** `governance.md` §4.2 makes any stored-data schema Tier 3
regardless of size. `schema_version` is Tier-3-safe **only because ADR-0012
ratified it by name**; nothing else is.

**`edgelog.kg_edge_events` in particular is out of scope.** It is named in no
ratified ADR, and `architecture.md` §20 still describes an **AGE** projection
while ratified ADR-0017 replaced it with **SQL**. ADR-0021 — the amendment that
would reconcile them — is still `Proposed`. Writing against a section that
contradicts a ratified decision is the resolve-by-assumption failure §8.6
forbids. A test asserts no migration mentions it.

## `tech_stack.md` §3.5 is **not** updated, and that is deliberate

`TIER-3-4-SHORTLIST.md` lists the §3.5 entries as unblocked preparatory work.
They are not.

`tech_stack.md` is in `check_tier_gating.py`'s `BOUNDARY_FILES`, so **any** edit
demands a ratified Tier 3+ ADR — including a clarification that changes no tier.
M3.0 authored no ADR by design; the whole point of this milestone was to add
capability without adding to a nine-deep ratification backlog.

That collision is recorded as **[ADR-0025](adr/0025-boundary-files-scope-vs-tier.md)**
and is unsigned. Until it is, the technology constitution stays silent about the
Postgres image and psycopg, exactly as it stays silent about scipy.

## Container-dependent tests skip, they do not flake

The apply-path tests need a running Postgres and skip loudly when
`QRP_POSTGRES_DSN` is unset — matching the MinIO and Redpanda suites.
`contributing.md` §17: a container-dependent test that flakes is a defect, not
something to paper over.

The discovery, sequencing and checksum logic is pure and is tested **offline**
against scratch directories, so the guards are exercised on every run regardless
of Docker.

`refuse_network` allows loopback by destination, so a local Postgres is reachable
by design (`governance.md` §8.4) — the fixture is neither weakened nor exempted.

## What remains open

- **No CI run has ever executed.** The `10. postgres migrations` job is wired and
  unproven, like the four before it.
- **M3.3 still needs the SQL projection written**, and that is blocked on
  ADR-0021 reconciling `architecture.md` §20 with ratified ADR-0017.
- **AGE is a release candidate.** `1.7.0~rc0` is what PGDG publishes for PG17;
  there is no stable release to pin instead.
