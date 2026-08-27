# ADR-0017: Obtaining PostgreSQL 17 with both Apache AGE and pgvector

**Status: Accepted** · **Tier: 3** (`governance.md` §4.2)

- **Ratified:** 2026-08-04 by the **Founder**, in-session, on the recommendation
  in §6 of this record (`governance.md` §7.2). Not ratified by its author.
- **Reversal-Cost:** files=2, lines=6 — MEASURED in §7 of this record: reversing
  the custom image means deleting a ~6-line Dockerfile and one `image:` line in
  `docker-compose.yml`, with no application change if the projection is SQL.
  `qrp/knowledge/` holds only `__init__.py` files today, so nothing else depends
  on the choice.

> **The decision taken is in §10 below.** §1–§9 are the evidence that produced it
> and are preserved unchanged, including the dissent recorded in §6, which was
> considered and not taken.

**Date:** 2026-08-04 · **Raised at:** the [ADR-0012 Decision
Brief](0012-DECISION-BRIEF.md) §2 · **Blocks:** `roadmap.md` P3 M3.3

- **Decision requested:** *How does the platform obtain a single PostgreSQL
  instance carrying both Apache AGE and pgvector — and, given the evidence
  below, does it still need AGE at all?*

## Context

`architecture.md` §6.4 places `knowledge_graph_nodes`,
`knowledge_graph_edges`, `edgelog.kg_edge_events` **and** `research_memory`
(pgvector + HNSW) in one PostgreSQL system of record. §20 requires AGE.
`tech_stack.md` §3.5 approves PostgreSQL 17.

The ADR-0012 brief found that **no published image satisfies all three** and
recommended a separate ADR. This is that ADR. It re-verified the finding, and
then probed one thing the brief did not: **package** availability, as distinct
from **image** availability.

That probe changes the answer.

---

## 1. The image matrix, re-verified

Re-measured on 2026-08-04 by starting each image and querying
`pg_available_extensions`. **No drift** from the ADR-0012 brief.

| Image | PostgreSQL | `age` | `vector` |
|---|---|---|---|
| `postgres:17.2-bookworm` — what compose runs | 17.2 | absent | absent |
| `apache/age:latest` | 18.1 | 1.7.0 | absent |
| `pgvector/pgvector:pg17` | 17.10 | absent | 0.8.x |

**The finding stands at the image level and dissolves at the package level.**
Both extensions are published by PGDG for PostgreSQL 17 and are installable into
the stock image with `apt-get`:

```
postgresql-17-age       Candidate: 1.7.0~rc0-1.pgdg12+1
postgresql-17-pgvector  Candidate: 0.8.6-1.pgdg12+1
```

Installed into a throwaway `postgres:17.2-bookworm` container, both create and
load cleanly:

```
age    1.7.0
vector 0.8.6
```

So **Option 1 (custom image) is a two-line Dockerfile, not a source build.** That
is a materially different cost from the one the 0012 brief assumed, and it is the
first thing an Authority should know.

**One caveat, stated plainly:** the PGDG package for AGE on PG17 is versioned
`1.7.0~rc0` — a **release candidate**. `pg_extension` reports `1.7.0`, but the
Debian packaging says release candidate, and this would be the system of record.

---

## 2. Method

| | |
|---|---|
| CPU | Intel Core i7-10510U @ 1.80 GHz, 4 cores / 8 threads |
| RAM | 15.8 GB |
| OS | Windows 10 Enterprise 19045 · Docker 29.4.1 |
| Database | throwaway `postgres:17.2-bookworm` container, port 5441 |
| Client | psycopg 3.3.4 in a throwaway `uv run --no-project` environment |

**A single laptop, one run per configuration.** Ratios are what the decision
turns on; absolute figures are indicative, not production capacity. Run-to-run
variance was visible (the recursive-CTE median at the 250k scale moved between
1.09 ms and 3.53 ms across two runs) and is reported rather than smoothed.

All spikes lived under `spikes/adr-0017/` and **have been deleted**;
`pyproject.toml` and `uv.lock` are byte-identical to their pre-task state.

---

## 3. The measurement that reframes the decision

`architecture.md` §20 makes the **edge log the source of truth and the AGE graph
a projection of it**, and budgets a 2-hop as-of traversal at **sub-100 ms**. So
the question "do we need AGE" is empirical, and the 0012 brief left it open.

### 3.1 Plain PostgreSQL 17, recursive CTE over the edge log

Synthetic `kg_edge_events` shaped per §6.4 — `event_ts`/`available_ts`/`tx_ts`,
BRIN index, plus 5% retractions so the as-of projection does real work. Two query
shapes, 12 random start nodes each.

| Scale | Naive median / p95 | **Targeted median / p95** | Meets 100 ms |
|---|---|---|---|
| 10k nodes / 50k edges | 42.8 / 52.4 ms | **1.25 / 1.69 ms** | yes |
| 50k nodes / 250k edges | 206.7 / 266.2 ms | **3.53 / 7.06 ms** | yes |
| **100k nodes / 1M edges** | 1511.7 / 1817.5 ms | **0.95 / 1.45 ms** | **yes** |

The *naive* shape materialises the whole as-of projection before traversing and
degrades badly — which is instructive, not a defect of PostgreSQL. The
**targeted** shape pushes the as-of filter into a `LATERAL` per hop against a
covering index and stays near a millisecond at a million edges.

**Plain PostgreSQL answers §20's traversal ~100× inside budget at 1M edges.**

### 3.2 Apache AGE 1.7.0 on PostgreSQL 17, same question

Reduced to **2k nodes / 10k edges** — one-hundredth the largest CTE scale —
because a first attempt at 10k/50k did not complete in ten minutes.

| Measurement | Result |
|---|---|
| AGE functions on PG17 (`create_graph`, `CREATE`, `MATCH`) | **yes** |
| Node load, 2 000 nodes | 0.02 s |
| **Edge load, 10 000 edges** | **56.06 s — 178 edges/second** |
| 2-hop traversal, median / p95 | **39.27 / 69.27 ms** |
| Meets sub-100 ms at this scale | yes |

### 3.3 What the comparison says

At **one-hundredth the scale**, AGE's traversal is **~40× slower** than the
plain-SQL equivalent (39 ms vs 0.95 ms), and it consumes 39% of the §20 latency
budget where plain SQL consumes 1%.

The ingest gap is starker. AGE edge creation via `MATCH … CREATE` ran at **178
edges/second**. The append-only edge log, loaded by `COPY` through psycopg,
measured **118 473 rows/second** in the ADR-0012 brief — **three orders of
magnitude** apart.

*Two honest qualifications.* The scales differ, and the AGE figure is at the
**easier** scale, so the gap is a lower bound rather than an exaggeration. And
AGE's ingest cost is specific to Cypher `MATCH … CREATE`; a bulk loader writing
AGE's underlying tables directly might do far better. **That alternative was not
tested — UNVERIFIED** (§7).

### 3.4 The guarantee that motivates one database — confirmed

`tech_stack.md` §3.13 chose pgvector over a dedicated vector store for
single-transaction consistency with `research_memory`. Measured on the combined
PG17 image: a Cypher `CREATE` and a pgvector `INSERT` issued in **one
transaction**, then rolled back, left **neither** behind — graph rows after
rollback: 0; vector rows: unchanged at 2.

So the combined image genuinely delivers what §6.4 assumes. **That is an
argument for the custom image and against splitting the databases**, and it holds
whether or not AGE is retained.

---

## 4. Options

### Option 1 — Custom image: PG17 + AGE + pgvector

A Dockerfile over `postgres:17.2-bookworm` installing both PGDG packages.

- **For:** satisfies `tech_stack.md` §3.5, §20 and §6.4 simultaneously and with
  no constitutional amendment. Measured to work, including cross-extension
  transactional consistency (§3.4). Two lines.
- **Against:** the project now owns an image — a supply-chain surface, a CI build
  step, and responsibility for rebuilding on PG17 patch releases. The AGE package
  is an **RC** (§1). `architecture.md` §3.1 does not list a `docker/` directory,
  so placement needs a decision.

### Option 2 — Adopt PostgreSQL 18 with `apache/age:latest`

- **For:** no build; AGE is first-party there.
- **Against:** **requires amending `tech_stack.md` §3.5** — a constitutional
  change in its own right. And it **does not solve the problem**: that image has
  no pgvector, so §6.4 still fails and a build step returns anyway. It trades a
  Dockerfile for a constitutional amendment *and still needs the Dockerfile*.
- *This option is dominated by Option 1 and is recorded only so the Authority can
  see it was considered.*

### Option 3 — Split the databases

AGE in one instance, pgvector in another.

- **For:** each runs a stock image.
- **Against:** **destroys the guarantee §3.4 just confirmed.** A
  `research_memory` row and the graph edges that justify it could no longer be
  written in one transaction, so a crash between them leaves a claim citing
  evidence that does not exist — precisely the inconsistency
  `tech_stack.md` §3.13 chose pgvector to avoid. It also forfeits any join
  between the graph and research memory, and doubles the operational surface.

### Option 4 — Defer pgvector

AGE now; pgvector at P12.

- **For:** M3.3 unblocked with `apache/age:latest` and no build.
- **Against:** the collision returns at P12 **unchanged**, against a larger
  codebase, plus a PG18-vs-PG17 amendment in the meantime. Deferral here makes
  the decision later, not cheaper.

### Option 5 — Do not adopt AGE; project the edge log with SQL

`tech_stack.md` §3.12 names Postgres recursive CTEs over the edge log as an
Approved Alternative and Neo4j as the sanctioned escape hatch. §20 makes the edge
log the source of truth and AGE a **projection**, so this is a bounded swap by
design.

- **For:** stock `postgres:17.2-bookworm` plus the pgvector package — **no AGE
  package, no RC dependency, no Cypher, no `agtype`**. Measured ~1 ms p95 at 1M
  edges (§3.1), ~100× inside the §20 budget. It also **retires several problems
  the ADR-0012 brief documented**: `agtype` returning as `str`, SQLAlchemy Core
  being unable to express `cypher()`, the per-session `LOAD 'age'` under pooling,
  and the Cypher-injection surface. All of those exist only because AGE does.
- **Against:** loses Cypher for exploratory traversal, which §20 explicitly
  values. Deep or variable-length traversals beyond 2 hops are unmeasured, and a
  recursive CTE is more code to write and review than a Cypher string. If the
  graph grows far beyond the measured scale, or the query shapes become genuinely
  graph-ish, this reverses — and the escape hatch is then Neo4j, not AGE.

---

## 5. Constitutional impact

| Option | Amendments required | ADRs implicated |
|---|---|---|
| **1 — custom image** | **None.** §3.5 keeps PG17; §20 keeps AGE; §6.4 satisfied. Placement of `docker/` touches `architecture.md` §3.1's tree, as ADR-0004 and ADR-0006 each did for a directory | 0004 (layout — where the Dockerfile lives) |
| **2 — PG18** | **`tech_stack.md` §3.5** (PostgreSQL 17 → 18). Does not remove the §3.1 placement question, since pgvector still needs installing | 0004; a §3.5 amendment is tri-Authority in itself |
| **3 — split** | **`architecture.md` §6.4** (single system of record) and the **§3.13 rationale** for pgvector over a dedicated store | 0012 (two connection configurations, two migration targets) |
| **4 — defer** | §3.5 if PG18 is used in the interim; the rest deferred to P12 | 0012 |
| **5 — no AGE** | **`architecture.md` §20** (AGE as the projection engine) and **`tech_stack.md` §3.12** (AGE as Primary → Approved Alternative promoted). §6.4's *schemas* are unaffected — they are tables either way | 0012 — **simplifies it**: no `agtype`, so §5's "no toolkit" recommendation strengthens and the driver's AGE-specific criteria fall away |

**ADR-0013** is untouched by every option: the leakage guard is a Polars
operation in `qrp/data/validation`, and contract 9 still bars the learning plane
from `qrp.data` regardless of what backs the graph.

---

## 6. Recommendation

***A recommendation, not a decision.***

**Take Option 1 — the custom PG17 + AGE + pgvector image — and build M3.3's
projection in SQL over the edge log, treating AGE as available but not
load-bearing.**

This is deliberately a combination rather than a single option, because the two
questions the collision bundled together have different answers:

- **The image question has a cheap, amendment-free answer.** Both packages are in
  PGDG, both install onto the approved PG17 base, and together they deliver the
  cross-extension transactional consistency §6.4 assumes and §3.4 measured. Two
  lines of Dockerfile, no constitution touched.
- **The engine question has an empirical answer that favours SQL.** Plain
  PostgreSQL meets §20's budget with ~100× headroom at 1M edges, where AGE
  consumes 39% of it at 1% of the scale, and ingests three orders of magnitude
  slower. §20 already anticipates "native SQL over `agtype` with explicit indexes"
  for hot paths; this evidence says the hot path is *every* path at our scale.

Keeping AGE installed but off the critical path costs one `apt` line and buys the
Cypher exploration §20 values, without betting the platform's most latency-
sensitive read on an RC-packaged extension. **If AGE is never needed, Option 5
follows later at near-zero cost — the edge log is unchanged either way, which is
exactly why §20 made it the source of truth.**

*Recorded dissent with the author's own recommendation:* an Authority who weighs
supply-chain ownership heavily may prefer **Option 5 outright**, taking
`pgvector/pgvector:pg17` unmodified and writing no Dockerfile at all. That is a
coherent position, it removes the RC dependency entirely, and the measurements
support it. It costs a §20 and §3.12 amendment.

---

## 7. Reversal cost

Measured in the style the [Ratification Brief](RATIFICATION_BRIEF.md) established
for ADR-0004, whose claimed cost turned out to be 8 lines rather than 298 imports.

**Today, all options cost nothing to reverse.** `qrp/knowledge/` contains only
`__init__.py` files; no migration, schema, or adapter exists; nothing imports a
Postgres driver. Verified: `git status` clean, manifests byte-identical.

| Reversal | Concrete cost |
|---|---|
| Custom image → stock image (drop AGE) | Delete the Dockerfile (**~6 lines**) and one `image:` line in `docker-compose.yml`. No application change **if** the projection is SQL, per the recommendation |
| Stock → custom image (add AGE later) | The same ~6 lines, plus a CI build step |
| SQL projection → AGE Cypher | One adapter behind `KnowledgeGraphPort`. The **port does not change** (`architecture.md` §3.2), and the edge log does not change (§20) — so the blast radius is one package, the same bound P2.3's transport swap demonstrated |
| AGE Cypher → SQL projection | Symmetric, plus removing `agtype` handling and the per-session `LOAD` from connection setup |
| PG17 → PG18 | The `image:` line, a `tech_stack.md` §3.5 amendment, and a data migration once there is data. **The one that gets materially more expensive with time** |
| Single database → split | Two connection configurations, two migration ledgers, and the loss of the §3.4 guarantee — **not recoverable by editing code**, since it is a consistency property |

---

## 8. Consequences

### Positive

- M3.3 is unblocked with no constitutional amendment.
- §6.4's single system of record holds, with cross-extension transactional
  consistency measured rather than assumed.
- The §20 latency budget is met with two orders of magnitude of headroom, so the
  target stops being a risk item.
- Option 5 stays open at near-zero cost, because the edge log is the source of
  truth either way.

### Negative — accepted

- The project owns a container image: a build step, a supply-chain surface, and
  rebuild responsibility on PG17 patch releases.
- The AGE package for PG17 is a **release candidate**. Acceptable only because
  the recommendation keeps AGE off the critical path; it would not be acceptable
  for a load-bearing dependency.
- `architecture.md` §3.1's tree does not name a home for a Dockerfile. A
  placement must be chosen — `docker/` at the repository root is the obvious
  candidate, consistent with ADR-0006's root-`config/` precedent.

### Neutral

- Nothing needs unwinding whichever way this lands: no image, migration or
  adapter exists yet.
- ADR-0012 is unaffected as a decision, and **simplified** if AGE ends up off the
  critical path: its `agtype` and Cypher-parameterisation findings become
  informational rather than load-bearing.

---

## 9. What remains unverified

| Row | Why | What would close it |
|---|---|---|
| **AGE bulk ingest via its underlying tables** | Only Cypher `MATCH … CREATE` was measured (178 edges/s) | A loader spike writing AGE's label tables directly |
| **AGE at 100k/1M scale** | The 10k/50k load did not finish in ten minutes | Close the ingest row first, then re-measure |
| **Traversals deeper than 2 hops** | §20 budgets 2 hops; only 2 hops were measured | A spike at 3–5 hops on both engines |
| **The custom image built and running in CI** | No Dockerfile was written — this ADR proposes, it does not implement | Build it under M3.3, or a follow-up infrastructure task |
| **AGE 1.7.0 stability on PG17 beyond smoke tests** | Package is `~rc0`; only create/match/traverse were exercised | Upstream stable release, or a longer soak |
| **`tech_stack.md`'s PostgreSQL-18 tripwire** | Not evaluated; Option 2 is dominated regardless | Only relevant if Option 2 is revived |

None of these blocks the decision. The first two block a *confident* Option 5
outright, which is why the recommendation keeps AGE installed.

---

## 10. Decision

**Ratified by the Founder on 2026-08-04: Option 1 as recommended in §6 — a custom
PostgreSQL 17 image carrying both Apache AGE and pgvector via PGDG packages, with
M3.3's projection built in SQL over the edge log and AGE installed but not
load-bearing.**

This was the first of the three choices offered above. It is a *combination*
rather than a single option, because the collision bundled two questions with
different answers.

### The image question — a cheap, amendment-free answer

The ADR-0012 brief's finding — no published image provides PG17 with both
extensions — **holds at the image level and dissolves at the package level.**
Both are PGDG packages installable onto the approved PG17 base:

```
postgresql-17-age       1.7.0~rc0-1.pgdg12+1
postgresql-17-pgvector  0.8.6-1.pgdg12+1
```

Installed into a throwaway `postgres:17.2-bookworm` container, both create and
load (`age 1.7.0`, `vector 0.8.6`). **The custom image is a two-line Dockerfile,
not a source build**, so `tech_stack.md` §3.5 keeps PostgreSQL 17, §20 keeps AGE
available, §6.4 is satisfied, and **no constitution is amended for the image.**

It also preserves the guarantee that motivated one database rather than two,
confirmed rather than presumed: a Cypher `CREATE` and a pgvector `INSERT` issued
in **one transaction** and rolled back left **neither** behind — graph rows after
rollback 0, vector rows unchanged at 2. That is the single-transaction consistency
`tech_stack.md` §3.13 chose pgvector for, and it is the direct argument against
Option 3.

### The engine question — an empirical answer favouring SQL

**The measurement that decided it**, from §3:

| | median | p95 |
|---|---|---|
| Plain PG17 recursive CTE, targeted shape — **100k nodes / 1M edges** | **0.95 ms** | 1.45 ms |
| Apache AGE 1.7.0, 2-hop — **2k nodes / 10k edges** (1/100th the scale) | **39.27 ms** | 69.27 ms |

AGE meets §20's sub-100 ms budget, but consumes **39% of it at 1% of the scale** —
roughly 40× slower than the plain-SQL equivalent, and the AGE figure is at the
*easier* scale, so the gap is a lower bound rather than an exaggeration. Ingest is
starker: AGE edge creation via `MATCH … CREATE` ran at **178 edges/second**
against **118 473 rows/second** for `COPY` into the edge log.

§20 already anticipates "native SQL over `agtype` with explicit indexes" for hot
paths. This evidence says the hot path is *every* path at this platform's scale.

Keeping AGE installed but off the critical path costs one `apt` line and buys the
Cypher exploration §20 values, without betting the most latency-sensitive read
path on an RC-packaged extension. If AGE is never needed, Option 5 follows later
at near-zero cost — the edge log is unchanged either way, which is exactly why §20
made it the source of truth.

### The recorded dissent was considered and not taken

§6 records a dissent with its own recommendation: an Authority weighting
supply-chain ownership heavily could prefer **Option 5 outright** — stock
`pgvector/pgvector:pg17`, no AGE, no Dockerfile — which removes the RC dependency
entirely and which the same measurements support.

**The Founder considered it and did not take it.** Option 5 forfeits Cypher for
exploratory traversal, and it costs an `architecture.md` §20 and `tech_stack.md`
§3.12 amendment now, in exchange for avoiding a two-line Dockerfile. Option 1
reaches the same performance position while keeping the exploration tool and
leaving Option 5 available later at near-zero cost. The dissent is preserved
above rather than deleted, per `governance.md` §7.6.

### Riders accepted

> **The AGE package for PG17 is `1.7.0~rc0` — a release candidate.**
> `pg_extension` reports `1.7.0`, but the Debian packaging says RC, and this is
> the system of record. **Accepted specifically because AGE is non-load-bearing
> under this decision.** Had AGE been the projection engine, an RC on the
> platform's most latency-sensitive read path would have been a materially
> different proposition — and the measurements above are why it is not.

> **`architecture.md` §20 requires amendment.** It states the projection *is*
> AGE. Under this decision the projection is SQL and AGE is an exploration tool.
> **That amendment is not made here** — it is a constitutional change the Founder
> has not signed. It is filed as
> [ADR-0021](0021-architecture-20-sql-projection.md), `Status: Proposed`.
> Until it is ratified, §20 and this record disagree on the record, deliberately
> and visibly, rather than one being quietly bent to fit the other.

### Placement

**Where the Dockerfile lives is not decided here.** `architecture.md` §3.1 does
not list a `docker/` directory, and adding one touches the module tree — a Tier 3
question in its own right, on the ADR-0004 and ADR-0006 precedent for directory
placement. It is deferred to the milestone that builds the image.

## References

- [ADR-0012 Decision Brief](0012-DECISION-BRIEF.md) — raised this collision
- [ADR-0012](0012-postgres-driver-and-migrations.md) — driver, toolkit, migrations
- [Ratification Brief](RATIFICATION_BRIEF.md) — blocking order, reversal-cost method
- `architecture.md` §3.1, §3.2, §6.4, §20
- `tech_stack.md` §3.5, §3.12, §3.13, §10
- `contributing.md` §2.3, §2.4
- `roadmap.md` P3 M3.3
