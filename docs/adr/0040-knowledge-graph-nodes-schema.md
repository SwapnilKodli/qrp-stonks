# ADR-0040: `knowledge_graph_nodes` — the entities the as-of projection resolves against

- **Status:** Accepted — ratified 2026-08-27 by Founder (S. Kodli)
- **Tier:** 3
- **Reversal-Cost:** files=4, lines=190 — MEASURED against the working tree at M12.B U3, scaled from [ADR-0032](0032-validation-history-trial-count-persistence.md)'s `files=4, lines=180` for a 12-column PostgreSQL table — the only Founder-visible calibration point for this shape. Counted: `migrations/NNNN_knowledge_graph_nodes.sql` (~40 lines at §6.4's 5 columns, by the measured 32-line shape of `migrations/0001_schema_version_and_extensions.sql`), a repository module (~110 lines, scaled from `qrp/evaluation/records/prediction.py`'s measured 255 lines for 6 fields), its package `__init__.py`, and the doc paragraph replacing the "nothing is persisted" statement. Reversing removes the code; **it does not remove rows already written**.
- **Date:** 2026-08-26
- **Milestone:** ROADMAP.md M3.3 T3
- **Deciders:** Founder (Architecture Authority)

## Context

`roadmap.md` M3.3 T3 requires an Apache AGE projection builder over the edge
log. A projection of edges needs endpoints, and `knowledge_graph_nodes` is where
they resolve.

§20 makes the Knowledge Graph Engine an **as-of projection** with *"no 'latest'
method"*, and §3.1 places the graph under `qrp/knowledge/`, which is empty.

This record is the smaller half of a pair. [ADR-0041](0041-knowledge-graph-edge-log-schema.md)
covers the edge log, which is the bitemporal source of truth and carries the
leakage guard; this one covers the entities those edges connect. **They are filed
separately because the edge log's tier is different**, and bundling would have
raised this one to meet it.

## The schema `architecture.md` §6.4 already specifies

§6.4 places it in **PostgreSQL / Apache AGE** — *"graph lives inside the existing
system-of-record; bitemporal integrity under one transaction manager"* — with
**5 columns**, the smallest table in the batch.

§20 and ADR-0012's decision brief already settle the store: Apache AGE over
PostgreSQL, with Neo4j the sanctioned escape hatch and KuzuDB rejected on project
death. **That choice is not reopened here.**

## What breaks if this does not exist

- **M3.3 T3's projection builder has no node table**, so T2's
  `neighbors_asof`/`paths_asof` have nothing to traverse between.
- **Entity resolution has nowhere to land.** §3.1's
  `intelligence/entities/` resolves to CIK, LEI and FIGI *"survivorship-safe,
  time-valid"*; the graph is where those identities become vertices.
- **M3.3's sub-100ms two-hop traversal target is unmeasurable**, and
  `governance.md` §8.8 already records AGE measured at **39.27 ms** for that
  traversal — a measurement taken against a benchmark rather than this schema.

## Options

**(a) Adopt §6.4's five columns as written.**

**(b) Adopt together with [ADR-0041](0041-knowledge-graph-edge-log-schema.md)**
as one migration. They are one subsystem and a node table with no edges does
nothing. The cost is that this record's decision inherits 0041's tier.

**(c) Defer until M3.3 is scheduled.** M3.3 is a Phase 3 milestone that has not
been built, so this blocks nothing currently in progress.

**(d) Reject the table.** `architecture.md` §6.4 specifies it, so rejecting it is
a boundary amendment needing its own Tier 3+ record. Listed for completeness,
not because it is cheap.

## Three-lens checklist (`governance.md` §4.3)

- [x] **Boundaries.** Preserves the module tree; `qrp/knowledge/graph/` exists and is empty. Contract 7 already restricts `qrp.knowledge` to `qrp.core` and `qrp.data`.
- [x] **Scientific guarantee.** Nodes carry identity rather than time-varying facts; the point-in-time question lives on the edges, which is 0041's.
- [x] **Maintainability.** The smallest table in the batch, in a store the repository already runs. Reversible in code, not in data.

No lens answers *no* or *unsure*: **Tier 3**.

## Decision

**Deferred to the Founder. This record recommends nothing.** `governance.md`
§5.1 makes any stored-data schema Tier 3, and §4.2 makes it so regardless of
line count, because durable data is the one-way door.

## Consequences

**Accepted if adopted:** the graph gains vertices, and the platform takes on
survivorship-safe identity mapping as a maintained obligation.

**Accepted if deferred:** M3.3 stays unbuildable. Nothing currently in progress
is blocked.

## Status of the batch

One of **nine** records filed together at M12.B U3, beside
[ADR-0032](0032-validation-history-trial-count-persistence.md) already open —
together the complete set of stored-data schemas `architecture.md` §6.4
specifies. They are separate records because they are separable decisions:
bundling them would force an all-or-nothing vote on ten independent tables.
The index at the head of the [Tier 3–4 shortlist](TIER-3-4-SHORTLIST.md) names
which milestone each one releases.
