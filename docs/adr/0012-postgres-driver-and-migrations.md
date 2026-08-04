# ADR-0012: PostgreSQL driver, SQL toolkit and migration tool

- **Status:** Accepted
- **Tier:** 3 (`GOVERNANCE.md` §4.2)
- **Reversal-Cost:** files=0, lines=0 — MEASURED at `fd350e6`, not inherited from
  the brief. No driver, toolkit or migration tool appears in `pyproject.toml` or
  `uv.lock`; no module under `qrp/` imports one; `qrp/knowledge/` holds four
  `__init__.py` files and **zero** other lines; no `migrations/` directory exists.
  Reversing this decision today changes nothing, because nothing has been built on
  it. What it becomes after M3.3 ships is tabulated in §8 of the decision brief —
  the **migration** sub-decision is the only one whose cost grows materially with
  time.
- **Date:** 2026-08-03
- **Ratified:** 2026-08-04 by the **Founder**, in-session, on the recommendation
  of the [decision brief](0012-DECISION-BRIEF.md) (`GOVERNANCE.md` §7.2)
- **Raised at:** `ROADMAP.md` P2 M2.1
- **Decision requested:** *Select a PostgreSQL driver, a SQL toolkit, and a migration tool, and add them to `TECH_STACK.md` §3.5 — once, rather than per-milestone.*

## Context

`ROADMAP.md` M2.1 lists "PostgreSQL `historical_prices` metadata" under *Expected
DB Changes*. It could not be built.

`TECH_STACK.md` §3.5 approves **PostgreSQL 17 the database** and evaluates it
against MySQL, CockroachDB and Oracle. It names **no driver** (psycopg3,
asyncpg), **no SQL toolkit** (SQLAlchemy Core), and **no migration tool**
(Alembic, sqitch, dbmate). §10 forbids introducing a dependency that is not listed
and requires a written justification plus an ADR for any new core technology.

So the milestone had a choice between inventing three unapproved dependencies or
deferring the catalogue. It deferred: the store, the port and the leakage
guarantees were built against ArcticDB and MinIO only, and no Postgres dependency
was added.

**This is not a small gap.** Every schema in `ARCHITECTURE.md` §6.4 lands in
PostgreSQL — `research_memory`, `knowledge_graph_nodes`, the append-only
`edgelog.kg_edge_events`, `research_queue`, and the immutable `validation_history`
row that the Governance Gate depends on (§18.2). Each of the following milestones
needs the same three tools:

| Milestone | Needs |
|---|---|
| P2.2 data validation | metadata catalogue |
| P3.3 knowledge graph | Apache AGE over Postgres, `edgelog` schema |
| P12.3 research memory | Postgres + pgvector, bitemporal quad-columns |
| P12.6 governance gate | `validation_history`, `research_queue` (ACID) |

Deciding once now avoids five milestones each reaching for whatever is
convenient, which is how a codebase ends up with two drivers and no migration
story.

## Decision

**Ratified by the Founder on 2026-08-04**, as recommended by the
[decision brief](0012-DECISION-BRIEF.md) §10. Record in `TECH_STACK.md` §3.5:

| Sub-decision | Chosen | Decided by |
|---|---|---|
| **Driver** | **`psycopg` (v3)** | `qrp/core/ports` contains **zero `async def`** |
| **SQL toolkit** | **None** — raw parameterised SQL behind the port | SQLAlchemy Core compiles `func.cypher()` into a call the database rejects |
| **Migrations** | **Plain versioned SQL scripts + a `schema_version` table**, with a small runner | Extension creation, `LOAD 'age'` and `create_graph()` are not diffable DDL |

### 1. Driver — `psycopg` 3

**The measurement that decided it: `qrp/core/ports` contains zero `async def`.**
Counted across all five port modules. Every method M3.3 implements —
`KnowledgeGraphPort.neighbors_asof`, `paths_asof`, `EdgeLogPort.assert_edge`,
`retract_edge`, `replay_asof` — is declared synchronous. The only async surface in
the whole port set is an `AsyncIterator` *returned from a sync `def`* on two
streaming market-data methods, which is a different thing and is already served by
P2.3 without a driver.

asyncpg is async-only. Adopting it would put an event loop underneath a
synchronous port — a bridge with its own ordering, shutdown and error-propagation
semantics, in the adapter for the platform's most latency-sensitive read path
(§20's sub-100 ms 2-hop target).

**This is [ADR-0015](0015-kafka-client-selection.md)'s argument in mirror image,
and the same answer is given.** ADR-0015 rejected `confluent-kafka` because
bridging a *sync* client into an *async* port adds a second concurrency model.
This rejects asyncpg because bridging an *async* client under a *sync* port does
the same. One rule governs both: **match the declared port surface; do not bridge
concurrency models to accommodate a library.** The platform is not converging on a
single concurrency model — it is converging on *not bridging*. `RealTimeDataPort`
declares `AsyncIterator`, so streaming is async; `KnowledgeGraphPort` and
`EdgeLogPort` declare sync methods, so the graph is sync. Stated explicitly here
because the two ADRs would otherwise read as inconsistent to someone arriving
later.

asyncpg's measured throughput advantage is real and does **not** decide this:
3.3× on `executemany` (55 763 vs 16 647 rows/s) and 1.3× on COPY (153 456 vs
118 473 rows/s). The edge log's write path is bulk-append, where COPY is the
mechanism and the gap is 30%. Buying that with a permanent concurrency bridge is
a poor trade.

`psycopg` also ships `py.typed`, avoiding the scoped `ignore_missing_imports`
that `arcticdb` and `pandas` needed in `mypy.ini`.

> **Rider accepted by the Founder: psycopg 3's core is LGPL-3.0**, against
> asyncpg's Apache-2.0, and `psycopg[binary]` bundles LGPL libpq bindings. This
> platform is not distributed as a binary, so the licence is low-consequence — but
> `TECH_STACK.md` §2's discipline is to *state* licence posture rather than
> discover it later, and it is stated here. ADR-0014 remains reserved for the
> vendor/licence class of question.

### 2. Toolkit — none

**The measurement that decided it:** SQLAlchemy Core renders `func.cypher(...)`
arguments as **bound VARCHAR parameters**. AGE's signature is
`cypher(name, cstring[, agtype])` and requires a literal graph name and a literal
dollar-quoted body, so the call does not resolve — Core *compiles* it and the
database *rejects* it with `UndefinedFunction: function cypher(character varying,
character varying) does not exist`.

Every Cypher query would therefore be `text()` regardless, which is raw SQL with
extra steps. Core retains real value for the relational half — reflection of both
ordinary tables and AGE label tables works — but that half is a handful of
append-only tables with fixed schemas defined once in a migration, where
reflection buys little and dialect portability buys nothing: `agtype`, `cypher()`
and BRIN are PostgreSQL-specific, so the code is unportable by construction.

The abstraction already exists where it belongs: behind `KnowledgeGraphPort` and
`EdgeLogPort` (`ARCHITECTURE.md` §3.2). Adding SQLAlchemy would introduce a
dependency that cannot express the queries motivating it, cannot type the payload
it carries, and buys portability the workload cannot use.

**Binding constraint on the adapter:** both drivers accept AGE's server-side
parameter map and **both reject a driver placeholder written inside the Cypher
body**, with a syntax error at the database. That is the desirable outcome — the
unsafe construction never silently works. The adapter must use AGE's parameter map
and **must never build a Cypher body by interpolation.**

SQLAlchemy **ORM** was not evaluated and remains out of scope: `ARCHITECTURE.md`
§1.3 and §3.2 rule out an ORM-shaped domain.

### 3. Migrations — versioned SQL scripts + `schema_version`

Alembic is designed for SQLAlchemy and imports it, so adopting it means adopting
the dependency §2 rejects — for a revision graph and an autogenerate feature that
cannot see `agtype` or AGE labels anyway. sqitch, dbmate and yoyo each solve a
dependency-management problem this platform does not have: one database, one
deployer.

**The AGE-specific constraint that settles it.** Extension and graph creation are
not ordinary DDL: `CREATE EXTENSION age` is once per database and needs
superuser; `LOAD 'age'` and `SET search_path` are **per session**, so they belong
in connection setup rather than a migration; and `create_graph('name')` is a
function call creating a schema plus catalog rows, not a `CREATE TABLE` and not
something autogenerate can diff. That category is a hand-written `execute()`
under any tool, so a framework's main feature contributes nothing.

**`ARCHITECTURE.md` §6.3's append-only requirement decides the rest.** A reviewer
must be able to see whether a migration rewrites history. Plain SQL makes that
directly readable: open the file, look for `UPDATE` or `DELETE` against
`edgelog.kg_edge_events`. A framework that *generates* migrations turns the same
question into reading generated output — and generated output is what people stop
reading.

Migration scripts are data, not a Python package, so they belong beside root
`config/` under the ADR-0006 precedent: **`migrations/` at the repository root.**
That placement is unchanged under a `src/` layout, so ADR-0004 does not gate it.

**A guard is recommended, not mandated here:** a CI check refusing any migration
file containing `UPDATE` or `DELETE` against an append-only table. §6.3 currently
relies on review for this, and the check is cheap.

## Consequences

### Positive

- Chosen once, in one place, rather than five times under milestone pressure.
- Unblocks P2.2 onward, all of which need a metadata catalogue.
- Keeps `TECH_STACK.md` the single answer to "what may I import", which is what
  makes §10 enforceable at all.

### Negative — accepted

- **M2.1 shipped without its metadata catalogue.** The store is fully functional
  and point-in-time correct without it — ArcticDB holds the data and its own
  versioning — but there is no relational index over symbols, versions and
  ingestion runs, so "which symbols do we hold, and how much" is currently a scan
  rather than a query.
- A later milestone must add the catalogue and backfill it from the store.

### Neutral

- No Postgres dependency was added at M2.1, so nothing needs unwinding whichever
  way this lands.
- The PostgreSQL 17 container is already provisioned in `docker-compose.yml` and
  verified running; only the client-side tooling is undecided.

### What this ratification does **not** unblock

**M3.3 is still gated on infrastructure, not on this record.**
[ADR-0017](0017-postgres-age-pgvector-image.md), ratified in the same sitting,
settles the image. Adding the three dependencies to `TECH_STACK.md` §3.5 and
creating `migrations/` is the work this unblocks; M3.3 itself additionally needs
the image built.

Under ADR-0017 the projection is **SQL over the edge log**, with AGE installed but
not load-bearing. That **strengthens** every decision above rather than disturbing
it: the toolkit rejection loses its only counter-argument once `cypher()` is off
the hot path, and the driver's AGE-specific criteria fall away entirely, leaving
the sync-port argument standing alone — which was always the one that decided it.

Five rows remain **UNVERIFIED**, carried forward from §9 of the brief and not
closed here: pgvector with `psycopg` on the combined image; AGE's behaviour on
PostgreSQL 17 rather than 18 (all driver spikes ran on PG18.1, the only place AGE
runs today — client-side `agtype` behaviour is *inferred* not measured to be
identical); the sub-100 ms 2-hop traversal against a real M3.3 projection;
connection pooling under AGE's per-session `LOAD`; and Alembic managing
`create_graph`, which is now moot.

## References

- `ROADMAP.md` P2 M2.1 *Expected DB Changes*
- `ARCHITECTURE.md` §6.1, §6.2, §6.4, §18.2
- `TECH_STACK.md` §3.5, §10
- `CONTRIBUTING.md` §2.4
