# ADR-0022: Record of the ratification sitting for ADR-0012 and ADR-0017

- **Status:** Accepted
- **Tier:** 4 (it edits `docs/adr/` records that `check_tier_gating.py` treats as
  boundary-carrying, and it records a constitutional-adjacent act)
- **Reversal-Cost:** files=6, lines=UNMEASURED — the sitting touches two ratified
  ADRs, two new records, the shortlist and the index. The line count is stamped
  after the commit rather than guessed here, per the ADR-0020 correction where a
  pre-commit guess of `files=13` proved to be 23. Reverting means `git revert` of
  one commit and returning both ADRs to `Proposed`; **no code depends on either
  decision yet**, which ADR-0012's own measured cost of `files=0, lines=0`
  establishes.
- **Date:** 2026-08-04
- **Deciders:** Founder (directed in-session)
- **Milestone:** Ratification sitting (out-of-band; not a `ROADMAP.md` phase)
- **Follows:** [ADR-0020](0020-mechanise-three-disciplines.md)

> **A correction to this record's own premise.** The sitting was expected to be
> blocked by `scripts/check_tier_gating.py`, as ADR-0019 and ADR-0020 were, with
> this file as what unblocks it. **It was not.** The check reported *"no boundary
> path touched"*, correctly: the sitting edits `docs/adr/` only, and `docs/adr/`
> is not a boundary path — the boundary set is `.importlinter`, `qrp/core/`,
> `skill.md`, `architecture.md`, `governance.md` and `tech_stack.md`.
>
> So this record is **not** filed to satisfy a gate. It is filed because
> `GOVERNANCE.md` §7 makes a decision record the point of an ADR, and a Founder
> ratification of two Tier 3 records with three riders attached is exactly the
> kind of act that must leave a trace. The gate's silence is recorded rather than
> glossed, because writing "the check blocked this" when it did not would be the
> §8.3 failure — a claim of verification substituted for the result.
>
> What the check *did* enforce here is the ADR-0020 reversal-cost phase, which
> runs on every invocation: both new records and both ratified ones had to carry a
> structured `Reversal-Cost:` field before it would pass.

## Context

Seven Tier 3–4 records awaited the Founder after the ADR-0018 triage. Two of them
— [0012](0012-postgres-driver-and-migrations.md) and
[0017](0017-postgres-age-pgvector-image.md) — jointly gate `ROADMAP.md` M3.3 and
were flagged in `TIER-3-4-SHORTLIST.md` as one sitting rather than two, because
0017 exists only because the 0012 brief surfaced the collision.

The Founder decided both, as recommended in their respective briefs.

## Decision

**Recorded, not made.** The substance is in each ADR; this record captures the act
and its riders.

| Record | Outcome |
|---|---|
| [ADR-0012](0012-postgres-driver-and-migrations.md) | **Accepted** — `psycopg` 3; **no** SQL toolkit; versioned SQL scripts + `schema_version` |
| [ADR-0017](0017-postgres-age-pgvector-image.md) | **Accepted** — custom PG17 image with AGE and pgvector via PGDG; **projection in SQL**, AGE installed but not load-bearing |

Both are stamped `Ratified: 2026-08-04 by the Founder` with the signatory named,
per `GOVERNANCE.md` §7.2. Neither was ratified by its author.

### Riders the Founder accepted explicitly

Recorded in the relevant Decision sections, not softened:

1. **psycopg 3's core is LGPL-3.0** (against asyncpg's Apache-2.0), and
   `psycopg[binary]` bundles LGPL libpq bindings. Low-consequence for a platform
   not distributed as a binary — but `TECH_STACK.md` §2's discipline is to *state*
   licence posture rather than discover it later.
2. **The AGE package for PG17 is `1.7.0~rc0`, a release candidate.** Accepted
   *specifically because* AGE is non-load-bearing under this decision. Had AGE
   been the projection engine, an RC on the most latency-sensitive read path would
   have been a materially different proposition.
3. **`ARCHITECTURE.md` §20 requires amendment** — it states the projection *is*
   AGE. Filed as [ADR-0021](0021-architecture-20-sql-projection.md),
   **`Status: Proposed`**, and deliberately **not** amended here.

### Why ADR-0021 is `Proposed` and not `Accepted`

This is the load-bearing procedural point of the sitting. Amending
`ARCHITECTURE.md` is **Tier 4** (`GOVERNANCE.md` §4.1) and no agent may ratify a
Tier 4 record (§11). The Founder ratified two **Tier 3** records; that
authorisation does not extend to a constitutional amendment that one of them
implies.

Filing 0021 `Accepted` alongside them would have laundered a constitutional
amendment through a Tier 3 sitting — **exactly the autonomy creep
`GOVERNANCE.md` §10 names as the tier model's first failure mode.** So
`ARCHITECTURE.md` §20 and ADR-0017 now disagree, on the record, visibly, until the
Founder signs 0021. That is the correct state under §8.6 (report conflicts, do not
resolve them), not an oversight.

### The dissent in ADR-0017 was considered and not taken

ADR-0017 §6 records a dissent with its own recommendation, favouring Option 5 —
drop AGE outright, take stock `pgvector/pgvector:pg17`, write no Dockerfile. The
measurements support it and it removes the RC dependency entirely. It was
considered and declined: it forfeits Cypher for exploration and costs a §20 *and*
`TECH_STACK.md` §3.12 amendment now, where Option 1 reaches the same performance
position and leaves Option 5 available later at near-zero cost. The dissent is
preserved in place per `GOVERNANCE.md` §7.6 rather than deleted.

### Reversal cost measured, not inherited

ADR-0012 carried `files=UNMEASURED`. The task directed measuring it if cheap; it
was. **Measured at `fd350e6`: `files=0, lines=0`.** No driver, toolkit or
migration tool in `pyproject.toml` or `uv.lock`; zero `qrp/` modules importing
one; `qrp/knowledge/` holds four `__init__.py` files and **zero** other lines; no
`migrations/` directory. The brief's §8 claim was re-verified at current HEAD
rather than trusted from `787e570`.

ADR-0017 already carried `files=2, lines=6` and was left as measured.

### The three-lens checklist

- [x] **Boundaries.** Preserved. No `qrp/` change, no `.importlinter` change, no
      module tree change. `ARCHITECTURE.md` deliberately untouched — see above.
- [x] **Scientific guarantee.** Untouched. `skill.md` and `tech_stack.md`
      byte-identical. Neither decision affects the point-in-time law; ADR-0013's
      tension is explicitly unchanged by both.
- [x] **Maintainability.** Both decisions are measured-reversible: 0012 at zero
      cost today, 0017 at 2 files and 6 lines.

## Consequences

### What this unblocks, and what it does not

**M3.3 is not unblocked by these ratifications alone.** What they unblock is the
preparatory work: adding `psycopg` to `TECH_STACK.md` §3.5, creating
`migrations/` at the repository root under the ADR-0006 precedent, and writing the
two-line Dockerfile. M3.3 itself additionally needs that image built, and its
projection written in SQL.

**Where the Dockerfile lives is not decided.** `ARCHITECTURE.md` §3.1 lists no
`docker/` directory, and adding one touches the module tree — Tier 3 in its own
right on the ADR-0004 and ADR-0006 precedent. Deferred to the milestone that
builds the image.

### Accepted costs

- **Five UNVERIFIED rows carried forward** from the 0012 brief §9 and not closed:
  pgvector with `psycopg` on the combined image; AGE on PG17 rather than PG18 —
  every driver spike ran on PG18.1, the only place AGE runs today, so identical
  client-side `agtype` behaviour on PG17 is **inferred, not measured**; the
  sub-100 ms 2-hop against a real projection; pooling under AGE's per-session
  `LOAD`; and Alembic managing `create_graph`, now moot.
- **`ARCHITECTURE.md` §20 is knowingly out of step with a ratified decision**
  until ADR-0021 is signed.
- **Two constitutions still describe AGE as Primary.** `TECH_STACK.md` §3.12 lists
  AGE Primary and recursive CTEs as an Approved Alternative, which this decision
  inverts in practice. ADR-0021 asks whether to amend it; no answer is assumed.

### Shortlist after this sitting

Seven awaited the Founder before this sitting. Two were ratified, leaving **five
carried over**; this sitting then filed **ADR-0021**, so **six** now await a
signature:

| Record | Tier | Blocks |
|---|---|---|
| [0010](0010-order-fsm-missing-edges.md) | **4** | P7.1 — **non-delegable**, one gap is the risk veto |
| [0013](0013-leakage-guard-placement.md) | 3 | P12 |
| [0021](0021-architecture-20-sql-projection.md) | **4** | nothing scheduled; `ARCHITECTURE.md` §20 stays inconsistent until signed |
| [0009](0009-value-object-idiom.md) | 3 | nothing |
| [0008](0008-port-protocol-adapter-split.md) | 3 | nothing |
| [0006](0006-configuration-code-data-split.md) | 3 | nothing |

## Related

- [ADR-0018](0018-governance-model.md) — the tier model and the ADR lifecycle
- [ADR-0019](0019-governance-cleanup-cross-links.md) — the file-the-record-rather-
  than-bypass precedent
- [ADR-0020](0020-mechanise-three-disciplines.md) — the reversal-cost field this
  sitting had to satisfy
- [TIER-3-4-SHORTLIST.md](TIER-3-4-SHORTLIST.md) — updated by this sitting
