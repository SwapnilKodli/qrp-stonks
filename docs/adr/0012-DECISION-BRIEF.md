# ADR-0012 Decision Brief — PostgreSQL tooling, evaluated against Apache AGE

**Companion to [ADR-0012](0012-postgres-driver-and-migrations.md). Does not
replace or amend it.**

**Prepared:** 2026-08-04 · **Repository state:** `787e570` · **Status of
ADR-0012:** `Proposed`, unchanged · **Nothing here is ratified.**

The [Ratification Brief](RATIFICATION_BRIEF.md) ranks ADR-0012 first in the
blocking sequence — **0012 → M3.3 · 0010 → P7.1 · 0013 → P12**. This document
supplies the evidence ADR-0012 could not, and every recommendation in it is
marked as a recommendation.

## The decision requested

> Select a PostgreSQL **driver**, a **SQL toolkit** (or none), and a **migration
> tool**, and record them in `TECH_STACK.md` §3.5 — judged against Apache AGE,
> which is the workload that actually motivates the choice.

---

## 1. What ADR-0012 already argued, and what it could not know

ADR-0012 was filed at M2.1 and is correct as far as it goes. It establishes:

- `TECH_STACK.md` §3.5 approves PostgreSQL 17 and names **no** client, so §10
  forbids picking one without an ADR;
- M2.1 deferred rather than inventing three dependencies under pressure, and
  **added nothing**, so nothing needs unwinding either way;
- five milestones need the same three tools, and deciding once avoids a codebase
  with two drivers and no migration story.

**What it could not know.** AGE was not in scope at M2.1. The ADR names P3.3 in a
one-line table and analyses nothing about it. Its *Decision* section frames the
driver question generically — "async-first FastAPI pulls toward asyncpg; the
research plane is batch, where sync is simpler" — which is a reasonable framing
for an ordinary Postgres workload and **not** the framing that decides this one.

**It answers none of the three questions.** It scopes them and asks. That is
what this brief is for.

---

## 2. The AGE availability finding — the highest-impact discovery here

`ARCHITECTURE.md` §20 assumes Apache AGE is available on the platform's
PostgreSQL. **It is not, and no off-the-shelf image provides what §6.4 and §20
together require.**

Measured by starting each image and querying `pg_available_extensions`:

| Image | PostgreSQL | `age` | `vector` (pgvector) |
|---|---|---|---|
| `postgres:17.2-bookworm` — **what compose runs today** | 17.2 | **absent** | **absent** |
| `apache/age:latest` — the official AGE image | **18.1** | **1.7.0** | absent |
| `pgvector/pgvector:pg17` | 17.10 | absent | **present** |

The current image carries 45 stock extensions and neither of the two the
platform needs.

### Why this matters beyond M3.3

Three separate commitments collide:

- `TECH_STACK.md` §3.5 approves **PostgreSQL 17**, specifically.
- `ARCHITECTURE.md` §20 requires **AGE**, and the official image is on **PG 18**.
- `ARCHITECTURE.md` §6.4 requires **pgvector** with HNSW for `research_memory`
  (P12.3), in the **same database**.

**No published image satisfies all three.** The options, none of them free:

1. **Build a custom image** — PG17 + AGE compiled from source + pgvector. Gives
   exactly what the constitutions specify. Costs a Dockerfile, a build step in
   CI, and ownership of an AGE build against a PostgreSQL version its
   maintainers may not target.
2. **Move to PostgreSQL 18** and use `apache/age:latest`, adding pgvector on top.
   Cheapest to stand up; **amends `TECH_STACK.md` §3.5**, which is a
   constitutional change requiring tri-Authority sign-off in its own right.
3. **Split the databases** — AGE in one instance, pgvector in another. Avoids the
   version collision and breaks §6.4's single-system-of-record assumption, plus
   any cross-schema join between the graph and research memory.

*Recommendation (a recommendation, not a decision): this is a **separate ADR**,
not a sub-clause of 0012. It is an infrastructure and constitutional question,
whereas 0012 is a client-library question, and bundling them would make a
straightforward driver decision hostage to a harder one. Suggested next free
number is **0017** (see §9).*

**M3.3 cannot start until this is resolved**, regardless of how 0012 lands. That
is a finding the Ratification Brief did not have and the roadmap has not costed.

---

## 3. Method

All measurements below were taken on:

| | |
|---|---|
| CPU | Intel Core i7-10510U @ 1.80 GHz, 4 cores / 8 threads |
| RAM | 15.8 GB |
| OS | Windows 10 Enterprise 19045 |
| Docker | 29.4.1 |
| Python | 3.13.7 |
| Database | `apache/age:latest` — PostgreSQL 18.1, AGE 1.7.0, throwaway container on port 5439 |

Spike code lived under `spikes/adr-0012/`, was run in throwaway environments via
`uv run --no-project --with …`, and **has been deleted**. `pyproject.toml` and
`uv.lock` are byte-identical to their pre-task state (SHA-256 verified, §8).

**A single laptop, single-run-per-configuration.** Throughput figures below are
*indicative of ratio, not of absolute production capacity*, and the ratios are
what the decision turns on. Where a figure is an impression rather than a
measurement it is labelled as one.

**Caveat on the database version:** the AGE-specific measurements were taken on
**PostgreSQL 18.1**, because that is the only place AGE runs today (§2). Driver
behaviour against `agtype` is a client-side concern and is not expected to differ
on PG17, but this is an inference, not a measurement.

---

## 4. Driver comparison — psycopg 3.3.4 vs asyncpg 0.31.0

| Dimension | psycopg 3 | asyncpg | Decides? |
|---|---|---|---|
| **`agtype` return type** | `str` — client-side parsing required | `str` — same | No |
| **Custom type adapter** | Yes; `TypeInfo.fetch(conn, "agtype")` resolves (OID 16461) | Yes; `set_type_codec("agtype", schema="ag_catalog")` accepted | No |
| **`cypher()` with AGE's server-side parameter map** | **Works** | **Works** | No |
| **Placeholder *inside* the Cypher body** | **Rejected — `SyntaxError`** | **Rejected — `PostgresSyntaxError`** | No — but see below |
| **COPY throughput** (20 000 rows, `datetime` objects, median of 5) | 118 473 rows/s | **153 456 rows/s** | No |
| **`executemany` throughput** (2 000 rows) | 16 647 rows/s | **55 763 rows/s** (≈3.3×) | No |
| **BRIN bitmap scan used** (identical selective predicate) | Yes | Yes | No |
| **Ships `py.typed`** | **Yes** | **No** | Weakly |
| **Concurrency model** | Sync **and** async | **Async only** | **Yes — decisive** |
| **pgvector interaction** | UNVERIFIED — no image carries both | UNVERIFIED — same | — |
| **License** | LGPL-3.0 (psycopg3 core) | Apache-2.0 | Weakly |

### The parameterisation finding — good news, and it applies to both

`ARCHITECTURE.md` §20's Cypher-in-SQL calls take the query as a **string**, which
looks like an injection surface. It is not, provided the right mechanism is used:

```sql
SELECT * FROM cypher('graph', $$ CREATE (n:P {name: $nm}) RETURN n $$, %s)
AS (n agtype)          -- %s carries an agtype JSON parameter map
```

Both drivers pass the parameter map safely. **Both reject a driver placeholder
written inside the Cypher body**, with a syntax error, at the database. That is
the desirable outcome: the unsafe construction does not silently work, so nobody
can reach for string interpolation and have it appear to succeed.

*This is a shared property and does not distinguish the drivers. It does mean
whichever is chosen, the adapter must use AGE's parameter map and never build a
Cypher body by interpolation — worth stating in the ADR that ratifies this.*

### The measurement that decides it

**`qrp/core/ports` contains zero `async def`.** Counted across all five port
modules. `KnowledgeGraphPort.neighbors_asof`, `paths_asof`, `EdgeLogPort.assert_edge`,
`retract_edge` and `replay_asof` — every method M3.3 implements — are declared
**synchronous**:

```python
def neighbors_asof(self, node, edge_types, asof, max_hops) -> Subgraph: ...
def replay_asof(self, asof, tx_asof) -> GraphSnapshot: ...
```

The only async surface anywhere in the port set is `AsyncIterator` **returned
from a sync `def`** on the two streaming market-data methods — which is a
different thing, and is already served by P2.3 without a driver.

**asyncpg is async-only.** Adopting it for M3.3 means every `EdgeLogPort` and
`KnowledgeGraphPort` call runs an event loop underneath a synchronous port — a
bridge with its own ordering, shutdown and error-propagation semantics, in the
adapter for the platform's most latency-sensitive read path (§20's sub-100 ms
2-hop target).

**This is ADR-0015's argument in mirror image**, and the Authority's reasoning
there applies unchanged: a concurrency-model bridge is real, untested machinery
that arrives as a side effect of a library choice rather than as a deliberate
decision with a benchmark behind it. ADR-0015 rejected `confluent-kafka` for
exactly this. Adopting asyncpg here would answer the same question the opposite
way, in the same codebase, within two milestones.

asyncpg's throughput advantage is real — 3.3× on `executemany`, 1.3× on COPY —
and it does not decide this. `psycopg` sustains 118 000 COPY rows/s on a laptop,
and the edge log's write path is bulk-append, where COPY is the mechanism and the
gap is 30%. Buying that with a permanent concurrency bridge is a poor trade.

### Recommendation — driver

***A recommendation, not a decision:* adopt `psycopg` (v3).**

Because it matches the declared port surface without a bridge; because it ships
`py.typed`, avoiding the scoped `ignore_missing_imports` that `arcticdb` needed
at M2.1; because it offers async as well, so a future async port costs nothing;
and because it keeps 0012 and 0015 consistent on concurrency.

**One flag for the Authority:** psycopg3's core is **LGPL-3.0**, against
asyncpg's Apache-2.0. `psycopg[binary]` bundles LGPL libpq bindings. For a
platform that is not distributed as a binary this is a low-consequence licence,
but `TECH_STACK.md` §2's discipline is to state licence posture rather than
discover it later — and the Ratification Brief notes ADR-0014 is reserved for
exactly this class of question.

---

## 5. Toolkit — SQLAlchemy Core is not usable for the half that matters

`ARCHITECTURE.md` §20 already anticipates that hot traversals will be **native
SQL over `agtype` with explicit indexes**, with Cypher reserved for exploration.
That makes the toolkit question narrow and answerable.

Measured against SQLAlchemy 2.0.51:

| Probe | Result |
|---|---|
| `agtype` known to the PostgreSQL dialect | **No** — absent from `ischema_names` |
| `cypher()` expressed in the Core expression language | Compiles, **does not execute** |
| …the SQL it generates | `SELECT anon_1.n FROM cypher(%(cypher_1)s::VARCHAR, %(cypher_2)s::VARCHAR) AS anon_1` |
| …the error | `UndefinedFunction: function cypher(character varying, character varying) does not exist` |
| `text()` with bind parameters | **Works**; `agtype` arrives as `str` |
| Reflection of an ordinary relational table | **Works** — all six edge-log columns |
| Reflection of an AGE label table | **Works** |

**The decisive result:** SQLAlchemy Core renders `func.cypher(...)` arguments as
**bound VARCHAR parameters**. AGE's signature is `cypher(name, cstring[, agtype])`
and requires a literal graph name and a literal dollar-quoted body, so the call
does not resolve. Core *compiles* a `cypher()` expression and the database
*rejects* it.

So every Cypher query would be `text()` regardless — which is raw SQL with extra
steps. Core retains genuine value for the relational half (reflection works, and
composable predicates over the edge log are pleasant), but that half is a
handful of append-only tables with fixed schemas defined once in a migration,
where reflection buys little and dialect portability buys nothing: `agtype`,
`cypher()` and BRIN are all PostgreSQL-specific, so the code is unportable by
construction.

### Recommendation — toolkit

***A recommendation, not a decision:* no toolkit. Raw parameterised SQL behind
the port.**

The adapter is already isolated behind `KnowledgeGraphPort` and `EdgeLogPort`
(`ARCHITECTURE.md` §3.2), which is where the abstraction belongs. Adding
SQLAlchemy would introduce a dependency that cannot express the queries that
motivated it, cannot type the payload it carries, and buys portability the
workload cannot use. The bitemporal predicates stay readable as SQL — which
`ARCHITECTURE.md` §6.3 makes worth optimising for, since they are the thing a
reviewer must check.

*SQLAlchemy **ORM** is out of scope and was not evaluated: `ARCHITECTURE.md` §1.3
and §3.2 rule out an ORM-shaped domain.*

---

## 6. Migrations

| Option | Fit |
|---|---|
| **Alembic** 1.18.5 | Designed for SQLAlchemy and imports it; `op.execute()` handles arbitrary DDL, so extension and graph creation are expressible. But adopting it means adopting SQLAlchemy — the dependency §5 recommends against — for a revision graph and an autogenerate feature that cannot see `agtype` or AGE labels anyway. |
| **Plain versioned SQL scripts** + a `schema_version` table | Fully transparent, reviewable as SQL, no dependency. Hand-rolled runner (~100 lines: order files, check applied set, apply in a transaction, record). |
| **sqitch / yoyo / dbmate** | Toolkit-independent. sqitch adds a Perl runtime; dbmate a Go binary; yoyo a Python dependency. Each solves a dependency-management problem the platform does not have — there is one database and one deployer. |

### The AGE-specific constraint

Extension and graph creation are **not ordinary DDL**:

- `CREATE EXTENSION age` is once per database and needs superuser.
- `LOAD 'age'` and `SET search_path` are **per session**, so they belong in
  connection setup, **not** in a migration. Measured: both drivers require this
  on every connection; neither carries it across pooled connections implicitly.
- `create_graph('name')` is a function call that creates a schema plus catalog
  rows — not `CREATE TABLE`, and not something autogenerate can diff.

Whichever tool is chosen, that third category is a hand-written `execute()`
either way, so a migration framework's main feature — diffing models against the
database — contributes nothing.

### `ARCHITECTURE.md` §6.3's append-only requirement

Migrations must never rewrite historical rows. Plain SQL scripts make this
directly reviewable: a reviewer reads the file and sees whether it contains an
`UPDATE` or `DELETE` against `edgelog.kg_edge_events`. A framework that generates
migrations makes the same question a matter of reading generated output — and
generated output is what people stop reading.

### Recommendation — migrations

***A recommendation, not a decision:* plain versioned SQL scripts with a
`schema_version` table, and a small runner.**

If the Authority prefers a tool, **Alembic** is the least-bad, and it should be
adopted **only if** SQLAlchemy is also adopted — pairing Alembic with raw SQL
takes the dependency and leaves its main feature unused.

*A suggested guard, whichever way this lands: a CI check refusing any migration
file containing `UPDATE` or `DELETE` against an append-only table. That is
enforcement §6.3 currently relies on review for, and it is cheap.*

---

## 7. Interaction with other open decisions

**ADR-0015 (Kafka client) — the important one.** ADR-0015 deferred the Kafka
client and recommended `aiokafka`, rejecting `confluent-kafka` because bridging a
*sync* client into an *async* port would add a second concurrency model. This
brief recommends `psycopg` for the mirror reason: avoiding an *async* client
under a *sync* port.

Both decisions follow one rule — **match the declared port surface; do not bridge
concurrency models to accommodate a library.** The platform is not converging on a
single concurrency model; it is converging on *not bridging*. `RealTimeDataPort`
declares `AsyncIterator`, so streaming is async. `KnowledgeGraphPort` and
`EdgeLogPort` declare sync methods, so the graph is sync. That is a coherent
answer, and the ADR that ratifies 0012 should say so explicitly, or the two will
read as inconsistent to someone arriving later.

**ADR-0013 (leakage-guard reachability).** No interaction. The guard is a Polars
frame operation in `qrp/data/validation`; a Postgres-backed store adds a consumer
in `qrp/knowledge`, which contract 7 already permits to import `qrp.data`. It does
**not** help the learning plane, which contract 9 still bars from `qrp.data` — so
0013's tension is untouched. *(The guard now has **9** import sites, up from 7 at
the Ratification Brief.)*

**ADR-0004 (layout).** Migration scripts are data, not a Python package, so they
belong beside root `config/` under the ADR-0006 precedent — `migrations/` at the
repository root. Under a `src/` layout that placement is unchanged, so 0004 does
not gate this. One line for whichever ADR ratifies it.

**ADR-0003 (ArcticDB licensing).** No conflict, as expected. `ARCHITECTURE.md`
§6.1's store split is deliberate: ArcticDB holds bitemporal series, PostgreSQL
holds the relational and graph system of record. Both persist; neither decision
constrains the other.

---

## 8. Reversal cost

Measured in the manner the Ratification Brief used for ADR-0004, where the
claimed cost turned out to be 8 lines rather than 298 imports.

**Today the cost is zero, for all three sub-decisions.** No Postgres driver,
toolkit or migration tool exists in `pyproject.toml` or `uv.lock`; no code
imports one; `qrp/knowledge` is an empty namespace with only an `__init__.py`.
Verified: `git status` clean, dependency files byte-identical.

What it becomes if reversed **after M3.3 ships**:

| Reversed decision | What changes |
|---|---|
| **Driver** (psycopg → asyncpg) | Every `EdgeLogPort`/`KnowledgeGraphPort` adapter method, plus a new sync↔async bridge in the adapter, plus its own tests. The **ports do not change** — that is the point of §3.2 — so the blast radius is one package. Estimated at the scale of P2.3's transport swap: bounded, one adapter, not a rewrite. |
| **Toolkit** (none → SQLAlchemy Core) | Additive. Raw SQL and Core can coexist, and §5's finding means Cypher stays `text()` regardless. Low cost whenever taken. |
| **Migrations** (scripts → Alembic) | The applied-migration ledger must be reconciled: existing scripts become an Alembic baseline revision. Awkward but mechanical, and proportional to the number of migrations, which is small early and large late. **This is the one that gets more expensive with time.** |

*So the ordering that minimises regret is: decide **migrations** deliberately now
even if the driver is deferred, because it is the only sub-decision whose
reversal cost grows materially.*

---

## 9. What remains unverified

| Row | Why | What would close it |
|---|---|---|
| **pgvector with either driver** | No image carries AGE and pgvector together (§2) | A custom image, or a second container running `pgvector/pgvector:pg17` |
| **AGE behaviour on PostgreSQL 17** | AGE only runs on PG18 today | Resolve §2 first; then re-run the driver spikes against the chosen image |
| **Sub-100 ms 2-hop traversal (§20)** | Needs a realistic graph and M3.3's projection, neither of which exists | A P3.3 spike after the image question is settled |
| **Connection pooling under AGE's per-session `LOAD`** | Measured per-connection only; no pooler was exercised | A spike with `psycopg_pool` or PgBouncer, once a driver is chosen |
| **Alembic managing `create_graph`** | Confirmed `op.execute()` exists; not exercised end-to-end | A migration spike, only if Alembic is being seriously considered |

None of these blocks the three decisions this brief is about. All of them block
M3.3, and the first two block it hardest.

---

## 10. Summary for the vote

| Sub-decision | Recommendation *(a recommendation, not a decision)* | Decided by |
|---|---|---|
| **Driver** | **psycopg 3** | Zero `async def` in `qrp/core/ports`; asyncpg would need a permanent concurrency bridge — ADR-0015's argument in mirror |
| **Toolkit** | **None** — raw parameterised SQL behind the port | SQLAlchemy Core compiles `cypher()` into a call the database rejects |
| **Migrations** | **Plain versioned SQL + `schema_version`** | Extension, `LOAD` and `create_graph` are not diffable DDL; append-only review is easier over plain SQL |
| **Also required** | **A separate ADR for the AGE/pgvector image** | No published image gives PG17 + AGE + pgvector; M3.3 blocks on it regardless of the above |

**Numbering:** ADR-0016 is reserved (`TECH_STACK.md` *Recommendations* Stage 1).
The next free number is **0017** — verified against `docs/adr/` on disk.

---

## References

- [ADR-0012](0012-postgres-driver-and-migrations.md) — the record this accompanies
- [Ratification Brief](RATIFICATION_BRIEF.md) — blocking order and reversal-cost method
- [ADR-0015](0015-kafka-client-selection.md) — the sync/async precedent
- `ARCHITECTURE.md` §1.3, §3.2, §6.1, §6.3, §6.4, §20
- `TECH_STACK.md` §2, §3.5, §3.12, §3.13, §10
- `CONTRIBUTING.md` §2.3, §2.4, §5, §7.1
- `ROADMAP.md` P3 M3.3
