# ADR-0012: PostgreSQL driver, SQL toolkit and migration tool

- **Status:** Proposed
- **Tier:** 3 (`GOVERNANCE.md` §4.2)
- **Reversal-Cost:** files=UNMEASURED, lines=UNMEASURED — the driver, SQL toolkit and migration tool are undecided, and reversal cost differs per combination. The 0012 decision brief measured *performance*, not reversal. Closing it means costing a swap away from each candidate once one is selected.
- **Date:** 2026-08-03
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

Ask the Authorities to select and record in `TECH_STACK.md` §3.5:

1. **A driver** — the obvious candidates are `psycopg` (v3) and `asyncpg`. Note
   that `ARCHITECTURE.md` §2.2 chooses FastAPI and an async-first API surface,
   which pulls toward `asyncpg` or `psycopg` in async mode; but the research and
   validation planes are batch, where sync is simpler.
2. **A SQL toolkit, or none** — SQLAlchemy Core gives composable, dialect-aware
   SQL without the ORM that `TECH_STACK.md` §3.3 rejected Django REST for. Plain
   SQL with a driver is also defensible for a schema this stable, and keeps the
   bitemporal predicates readable.
3. **A migration tool** — Alembic is conventional with SQLAlchemy; sqitch and
   dbmate are toolkit-independent. Whatever is chosen must support the
   append-only, correction-by-new-row discipline of `ARCHITECTURE.md` §6.3: a
   migration that rewrites history in place would break the audit guarantee.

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

## References

- `ROADMAP.md` P2 M2.1 *Expected DB Changes*
- `ARCHITECTURE.md` §6.1, §6.2, §6.4, §18.2
- `TECH_STACK.md` §3.5, §10
- `CONTRIBUTING.md` §2.4
