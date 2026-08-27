# ADR-0021: Amend `architecture.md` §20 — the projection is SQL, AGE is an exploration tool

- **Status:** Accepted — ratified 2026-08-12 by Founder (S. Kodli)
- **Tier:** 4 (constitutional — it amends `architecture.md`)
- **Reversal-Cost:** files=1, lines=UNMEASURED — the amendment touches
  `architecture.md` §20 only, and reverting it is restoring one section's prose.
  The line count is unmeasured because **the amendment text has not been
  written**: this record requests the change, it does not draft it. Closing it
  means drafting §20's replacement and running `git diff --numstat`.
- **Date:** 2026-08-04
- **Raised at:** the ratification of [ADR-0017](0017-postgres-age-pgvector-image.md)
- **Decision requested:** *Amend `architecture.md` §20 so that the knowledge-graph
  projection is described as SQL over the edge log, with Apache AGE positioned as
  an exploration tool rather than the projection engine.*

> **This record is `Proposed` and must stay that way until the Founder signs it.**
> ADR-0017 was ratified in-session; this was not. Amending `architecture.md` is a
> Tier 4 act (`governance.md` §4.1) and no agent may ratify one (§11). Filing it
> `Accepted` alongside 0017 would have laundered a constitutional amendment
> through a Tier 3 ratification, which is precisely the autonomy creep
> `governance.md` §10 names as the first failure mode of the tier model.

## Ratification — 2026-08-12

**Accepted** by Founder (S. Kodli) at the M-GOV.1 sitting, with two riders.

**The amendment carries.** `architecture.md` §20 now states that the knowledge-graph
projection is **SQL**, and that Apache AGE is installed as an exploration tool and
is **not load-bearing**. `tech_stack.md` §3.12 moves with it — a technology
constitution that still described AGE as the projection would contradict a
ratified architecture section.

**Rider — schema Option B.** Accepting this amendment does **not** authorise
`edgelog.kg_edge_events`. A schema specified inside a ratified architecture
section still requires its own Tier 3 record, on the precedent of ADR-0012, which
authorised `schema_version` **by name**. Recorded as a clarification in
`governance.md` §4.2. M3.3 therefore carries an unwritten prerequisite ADR, which
belongs with the milestone that designs the table.

Recorded as assent to what was filed. Nothing below has been rewritten.

## Context

`architecture.md` §20 currently makes the append-only edge log the source of
truth and **Apache AGE the projection of it**. That is the arrangement the
platform was designed around, and it is the arrangement ADR-0017 has just
departed from.

[ADR-0017](0017-postgres-age-pgvector-image.md), ratified 2026-08-04, decided
that M3.3's projection is built **in SQL over the edge log**, with AGE installed
on the image but **not load-bearing**. The measurements behind that decision are
in ADR-0017 §3 and are not repeated here; in summary, a targeted recursive CTE
answered §20's 2-hop question at **0.95 ms median on 100k nodes / 1M edges**,
against Apache AGE at **39.27 ms median at one hundredth that scale**.

So the constitution and the ratified decision now disagree:

| | says |
|---|---|
| `architecture.md` §20 | the projection **is** AGE |
| ADR-0017 (Accepted) | the projection is **SQL**; AGE is available for exploration |

**That disagreement is deliberate and visible rather than quietly resolved.**
ADR-0017's task scope forbade amending §20, and `governance.md` §8.6 — report
conflicts, do not resolve them — makes filing this request the correct response
rather than bending either document to fit the other. This record exists so the
conflict cannot be forgotten, and so that nobody reading §20 in six months
implements AGE because the constitution told them to.

## Decision requested

Amend `architecture.md` §20 to state that:

1. the append-only edge log remains the **source of truth** — unchanged, and the
   reason the swap was cheap in the first place;
2. the as-of **projection is built in SQL** (recursive CTEs with a `LATERAL`
   per-hop as-of filter against a covering index), which is what meets the
   section's own sub-100 ms budget;
3. **Apache AGE is available for exploratory and ad-hoc traversal**, not on the
   hot path, and is not a dependency of any production read;
4. the sub-100 ms 2-hop budget itself is **unchanged** — it is met more
   comfortably, not relaxed.

`tech_stack.md` §3.12 may need a companion change, since it lists AGE as Primary
and Postgres recursive CTEs as an Approved Alternative — which this decision
inverts in practice. **Whether to amend §3.12, and whether that belongs in this
ADR or its own, is part of what is being asked.**

## Options

**A — Amend §20 as above; leave `tech_stack.md` §3.12 alone.**
Minimal. Accepts that §3.12's tiering describes intent rather than practice, which
is a smaller inconsistency than the one being fixed but is still one.

**B — Amend §20 and §3.12 together**, promoting recursive CTEs to Primary and
demoting AGE to Approved Alternative. Fully consistent, and a larger
constitutional change: two documents, and `tech_stack.md` tier changes are Tier 3
in their own right (`governance.md` §4.2).

**C — Decline; keep §20 as written and revisit ADR-0017.**
Coherent if the Founder concludes the exploration value of Cypher warrants AGE on
the hot path after all. It would mean accepting an RC-packaged extension
(`1.7.0~rc0`) at 39% of the latency budget at 1% of scale — the trade ADR-0017's
riders record as explicitly declined.

*No recommendation is offered between A and B.* Both are defensible and the choice
turns on how much weight the Founder puts on `tech_stack.md` tiers describing
practice rather than intent — a judgement about the constitution's purpose, not a
technical question the measurements can settle.

## Consequences

### If ratified

- §20 describes what the platform actually builds, so M3.3 can be implemented
  from the constitution rather than from an ADR that contradicts it.
- The Cypher-injection surface, `agtype` string parsing, the per-session
  `LOAD 'age'` under pooling, and SQLAlchemy Core's inability to express
  `cypher()` all become non-issues for production paths — they persist only for
  exploratory use.
- ADR-0017's Option 5 (drop AGE entirely) becomes a smaller step later, since §20
  would no longer name AGE as the engine.

### If declined

- ADR-0017 must be revisited, not merely noted, because its decision and §20
  cannot both stand.

### Accepted either way

- **This record does not draft the amendment text.** It requests the change and
  scopes it. Drafting §20's replacement is the follow-on work, and the reversal
  cost above is unmeasured for exactly that reason.
- Until this is decided, `architecture.md` §20 and ADR-0017 remain in recorded
  disagreement. That is uncomfortable and it is the honest state.

## References

- [ADR-0017](0017-postgres-age-pgvector-image.md) — the ratified decision that
  creates the conflict, and the measurements behind it
- [ADR-0012](0012-postgres-driver-and-migrations.md) — driver, toolkit, migrations
- [ADR-0012 Decision Brief](0012-DECISION-BRIEF.md) — where the collision surfaced
- `architecture.md` §20, §6.3, §6.4
- `tech_stack.md` §3.12
- `governance.md` §4.1, §7.2, §8.6, §10, §11
- `roadmap.md` P3 M3.3
