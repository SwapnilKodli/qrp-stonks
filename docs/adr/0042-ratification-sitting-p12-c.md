# ADR-0042: Record of the P12.C ratification sitting

- **Status:** Accepted
- **Tier:** 4 (it records the ratification of a Tier 4 stored-data schema —
  [ADR-0041](0041-knowledge-graph-edge-log-schema.md), which carries
  `architecture.md` §20's look-ahead surface)
- **Reversal-Cost:** files=9, lines=UNMEASURED — MEASURED by file count over this
  sitting's own commit: six ADR status lines, this record, `docs/adr/README.md`
  and `docs/adr/TIER-3-4-SHORTLIST.md`. The line count is not taken, on
  [ADR-0029](0029-ratification-sitting-m-gov-1.md)'s precedent: reversing a
  *sitting* is not a text operation. Each schema reverses on its own terms and at
  its own cost, **and none of those costs is symmetric** — `git revert` removes a
  migration, it does not remove rows already written. **The costs that matter are
  recorded on the individual records**, and aggregating them would produce a
  number that describes nothing.
- **Date:** 2026-08-27
- **Milestone:** roadmap.md P12.C
- **Signatory:** Founder (S. Kodli)

> Follows the precedent of [ADR-0022](0022-ratification-sitting-0012-0017.md) and
> [ADR-0029](0029-ratification-sitting-m-gov-1.md): a sitting that decides
> several records gets one record of the sitting, so the act is auditable as an
> act rather than reconstructed from six status lines.

## Context

Thirteen records awaited a signature. Ten of them were the stored-data schema
batch filed at M12.B U3, derived from `architecture.md` §6.4's store-placement
table rather than invented — one record per schema, at the tier each earned,
none recommending a resolution.

Four of that batch (0033–0036) are ClickHouse. **They were not decided at this
sitting and remain `Proposed`.**

The six decided here are the PostgreSQL half. Their absence had a running cost
rather than a one-off one: since M12.A the evaluation plane has computed
retirement reasons every session and discarded them, and since M12.B the decay
detector has produced proposals with nowhere to put them. `skill.md` §22 makes
preserving negative results the point of the research memory, and every session
without it threw away knowledge the platform had generated.

**The agent's role in this record is transcription.** Nothing below was decided
by Claude Code, and `governance.md` §7.2 forbids an agent ratifying a Tier 3–4
record. No record's Context, Decision or Consequences was altered: a ratification
records assent to what was filed, and rewriting the argument afterwards corrupts
the record.

## Decisions

**Ratified as filed.**

Each of the six offers options — four or five apiece — and **none was selected.**
*As filed* is therefore read as the base specification each record carries: the
table `architecture.md` §6.4 specifies, without any of the variants the records
raise. Named explicitly, because the variants are not cosmetic:

- [0038](0038-research-queue-schema.md) option (b) would have **split the `state`
  column**, separating queue states from promotion states so that no single
  `UPDATE` moves a row from one to the other. **Not taken** — `state` is one
  column, as §6.4 specifies.
- [0041](0041-knowledge-graph-edge-log-schema.md) option (c) would have **routed
  the `available_ts` write through `qrp/knowability`**, making the look-ahead
  surface share the guard the rest of the platform uses. **Not taken** — the
  column carries the guarantee by being `NOT NULL` with no default, and §20's
  correctness remains a convention at the write site rather than a mechanism.
- [0039](0039-event-impact-database-schema.md) option (a) would have raised it to
  Tier 4. **Not taken**; it stands at Tier 3.

If any of those variants was intended, it is a further decision and not one this
record can infer from *as filed*.

| ADR | Tier | Schema | Store |
|---|---|---|---|
| [0032](0032-validation-history-trial-count-persistence.md) | 3 | `validation_history` — the immutable table a trial count must survive in | PostgreSQL |
| [0037](0037-research-memory-schema.md) | 3 | `research_memory` — the anti-forgetting store | PostgreSQL + pgvector |
| [0038](0038-research-queue-schema.md) | 3 | `research_queue` — the pre-committed trial budget | PostgreSQL |
| [0039](0039-event-impact-database-schema.md) | 3 | `event_impact_database` | PostgreSQL |
| [0040](0040-knowledge-graph-nodes-schema.md) | 3 | `knowledge_graph_nodes` | PostgreSQL / AGE |
| [0041](0041-knowledge-graph-edge-log-schema.md) | **4** | `edgelog.kg_edge_events` — the bitemporal source of truth | PostgreSQL |

### What each releases

- **0032** — `roadmap.md` M8.3 T7, whose acceptance criterion has been
  explicitly unmet since P8.3a. It is also the table P12.6's loop needs for a
  trial count to survive a process boundary.
- **0037 · 0038** — **P12.3 complete**, and with it P12.6's hypothesis
  generation, which reads from `research_memory`.
- **0039** — `roadmap.md` P12.2 T1. P12.2 also needs 0034 and 0035, which are
  ClickHouse and were not decided here, so **P12.2 is not released by this
  sitting.**
- **0040 · 0041** — **M3.3 complete**: the knowledge graph's nodes and its
  append-only edge log.
- **0032 · 0037 · 0038** — **P12.6**, the loop.

**M8.3 T7, M3.3, P12.3 and P12.6 are released. P12.1, P12.2 and P12.5 are not** —
each needs at least one of the four ClickHouse records still open.

### Why 0041 is Tier 4

`architecture.md` §6.4 marks `available_ts` *"mandatory and distinct from
`event_ts`"*, and §20 makes the as-of projection the mechanism by which
look-ahead is kept out of the graph. A backtest reads the projection materialised
`asof available_ts <= decision_ts`; a schema that let `available_ts` default to
`event_ts`, or be omitted, would admit look-ahead through the intelligence
substrate rather than through a strategy — where no leakage test is looking.

The record escalated itself under `governance.md` §4.3, on the *unsure* answer to
the scientific-guarantee lens. That escalation stands ratified.

## Consequences

**Accepted:** six migrations become writable, and durable data becomes a one-way
door. `governance.md` §4.2's standing rule — *any schema is Tier 3 regardless of
LOC* — exists because of exactly this: the code reverses, the rows do not.

**Accepted:** the learning plane acquires somewhere to write. That is what
`skill.md` §22 asks for and it is also the shape that most wants to become a
closed loop, so the anti-deployment guard — active since M12.A — now carries more
weight than it has at any previous point in the project.

**Not decided:** ADRs 0033–0036 remain `Proposed`. The ClickHouse-versus-Postgres
question `architecture.md` §6.4 settles on volume grounds, and which ADR-0030
reopens, is untouched by this sitting.

## References

- [ADR-0022](0022-ratification-sitting-0012-0017.md), [ADR-0029](0029-ratification-sitting-m-gov-1.md) — the sitting-record precedent
- `governance.md` §7.2 — Tier 3–4 records require Founder ratification before code depends on them
- `governance.md` §4.2 standing rule 2 — any schema is Tier 3 regardless of LOC
- `architecture.md` §6.4 — the store-placement table the batch was derived from
- `skill.md` §22 — negative results and retired knowledge are preserved, not discarded
