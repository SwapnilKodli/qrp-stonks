# ADR-0030: Zero monetary expenditure until QRP demonstrates profitable trading

- **Status:** Accepted — Founder-directed, 2026-08-12
- **Tier:** 4 (a standing constraint binding every future `TECH_STACK.md` §10.1
  selection, and therefore the technology constitution itself)
- **Reversal-Cost:** files=0, lines=0 — MEASURED at `2596cd0`. Nothing in
  `pyproject.toml`, `uv.lock`, `Cargo.lock` or `docker-compose.yml` charges at
  the point of use today, and no paid service is configured, so **reversing this
  constraint changes no file.** That is the whole point of recording it now: the
  cost of adopting it is nil today and rises with every paid dependency that
  would otherwise be admitted. The cost of *lifting* it is likewise nil — it
  lifts on a demonstrated fact, not on a refactor.
- **Date:** 2026-08-12
- **Milestone:** M-GOV.1
- **Signatory:** Founder (S. Kodli)

## Context

The platform has been built to this point on a stack that is free at the point of
use: PostgreSQL, ClickHouse, Valkey, Redpanda, NATS, MinIO, Polars, DuckDB,
PyTorch, MLflow, OpenTofu, OpenBao. Several of those choices were made
*explicitly* to avoid a licence — Valkey over Redis, OpenBao over Vault,
Redpanda's Kafka-API compatibility as a reversibility seam.

That has so far been an emergent property of good engineering choices rather than
a stated constraint. The Founder makes it explicit.

## Decision

**The project incurs no monetary cost — no paid licences, data subscriptions,
hosted services or infrastructure — until QRP demonstrates profitable trading.**

**Spend is authorised by demonstrated profit, not by need.** A technology being
necessary, superior, or the obvious choice does not authorise paying for it. The
constraint is not a budget to be argued against; it is a precondition.

### It binds `TECH_STACK.md` §10.1

Every future technology selection carries a new first filter, applied **before**
technical merit:

> **Does this cost money at the point of use?** If yes, it is out of scope until
> the constraint lifts — **regardless of technical merit**, and regardless of it
> being the Primary recommendation on every other axis.

A candidate excluded by this filter is recorded as excluded *by the constraint*,
not as technically rejected. That distinction matters: when the constraint lifts,
those candidates return to consideration on their merits, and a record that
disguised a cost exclusion as a technical one would have lost the reason.

### It lifts on a fact, not a decision

The constraint lifts when QRP **demonstrates profitable trading**. This record
does not define that threshold — doing so would be inventing a criterion the
Founder did not state. When the question becomes live it needs its own record,
and `skill.md`'s existing standards for what counts as a demonstrated result are
the obvious starting point.

## Consequences identified in `TECH_STACK.md`

Named as identified, **not resolved**. Each needs its own assessment when it
becomes live; none is decided here.

- **ArcticDB.** Released under **Business Source License 1.1**, whose text
  requires a paid licence for production use. §10.1's own summary already flags
  *"ArcticDB's paid-production-licence requirement"* as one of two changes
  requiring an ADR. **Under a zero budget the trigger reserved for ADR-0003 —
  *"quote exceeds data-infra budget"* — has fired**, and 0003 is filed alongside
  this record.
- **Paid market-data vendors.** Any commercial feed — the vendors §3 lists among
  approved alternatives for market data — charges at the point of use and is out
  of scope. The platform currently ingests SEC EDGAR, ALFRED and news sources
  that do not.
- **Hosted infrastructure.** Managed Postgres, managed Kafka, managed object
  storage, any cloud runner beyond a free tier. The stack is self-hosted via
  `docker compose` today, so nothing changes; what changes is that migrating *to*
  a managed service is now out of scope rather than a judgement call.
- **Enterprise editions and dual-licensed tiers.** Neo4j Enterprise — sanctioned
  in §3.12 as the escape hatch if graph workload outgrows the projection — is
  commercial. The escape hatch narrows to Neo4j Community under GPLv3/AGPLv3,
  with the licence-compatibility question that raises, or to ArcadeDB.
- **GitHub Actions minutes beyond the free allowance.** CI is not yet running at
  all; when it does, the free tier is the budget.

**This list is what could be identified from `TECH_STACK.md` at this sitting. It
is not asserted to be complete**, and the filter above applies whether or not a
cost appears on it.

## Three-lens checklist

- [x] **Boundaries.** No module tree, Plane or dependency contract is touched.
      The constraint governs *selection*, not structure.
- [x] **Scientific guarantee.** None threatened. It could, over time, exclude a
      data source whose absence weakens a result — and the correct response is to
      report the weakened result honestly rather than to buy the data, which is
      what `skill.md`'s standards already require of any result.
- [x] **Maintainability.** Trivially reversible: it lifts on a fact and changes
      no file. The maintenance burden is that it must be *applied* at every
      selection, which is why it is written into §10.1's filter rather than left
      as an understanding.

## Consequences

**Immediate:** ADR-0003 is filed, because its reserved trigger has fired.

**Standing:** every `TECH_STACK.md` selection from this date carries the
cost filter as its first test, and any candidate excluded by it is recorded as
cost-excluded rather than technically rejected.

**Not decided here:** what counts as demonstrated profitable trading, and
therefore when the constraint lifts.
