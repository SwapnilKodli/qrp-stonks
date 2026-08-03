# Architecture Decision Records

ADRs live in `docs/adr/NNNN-title.md`, are numbered monotonically, and follow the
**Nygard format**: Status · Context · Decision · Consequences
(`CONTRIBUTING.md` §2.3, §18).

Status transitions: **Proposed → Accepted → (Deprecated | Superseded by ADR-NNNN)**.

**An ADR is never deleted.** Superseded records remain for the historical account —
the software-engineering mirror of `skill.md` §22, where negative results and
retired knowledge are preserved rather than discarded.

## Start here — the ratification brief

**[RATIFICATION_BRIEF.md](RATIFICATION_BRIEF.md)** consolidates all ten open
decisions into one document: ranked by what they block, with the coupled votes
identified, a measured reversal-cost ledger, and a two-to-three paragraph summary
of each so an Authority need not open the source ADRs to vote.

Read it before the index below. Three of the ten block scheduled work — **0012**
(gates M3.3), **0010** (gates P7.1) and **0013** (gates P12).

**[0012-DECISION-BRIEF.md](0012-DECISION-BRIEF.md)** supplies the Apache
AGE-specific evidence ADR-0012 could not, because AGE was out of scope when it
was filed. It carries measured driver spikes against a real AGE database and a
finding the roadmap has not costed: **no published image provides PostgreSQL 17
with both AGE and pgvector**, so M3.3 has an unmet infrastructure prerequisite
whichever way ADR-0012 lands. **[ADR-0017](0017-postgres-age-pgvector-image.md)**
files that collision as a decision: both extensions turn out to be PGDG *packages*
installable onto the approved PG17 base, and a measured 2-hop traversal shows
plain SQL meeting the §20 latency budget with ~100× headroom where AGE consumes
39% of it at 1% of the scale.

## Index

| ADR | Title | Status | Decision requested |
|---|---|---|---|
| [0001](0001-architecture-baseline.md) | Architecture baseline | Accepted | — |
| [0002](0002-rust-toolchain-floor.md) | Rust toolchain floor | **Proposed** | Amend `ROADMAP.md` M0.1 from "≥1.64" to "≥1.83" |
| [0004](0004-repository-layout.md) | Repository layout (D2) | **Proposed** | Ratify the flat layout, or direct a move to `src/qrp/` now |
| [0005](0005-contract-mutation-gate.md) | Import-contract mutation gate | **Proposed** | Ratify a sixth CI gate; decide `dashboard → reporting` |
| [0006](0006-configuration-code-data-split.md) | Configuration code/data split | **Proposed** | Ratify `qrp/config/` code vs root `config/` data |
| [0008](0008-port-protocol-adapter-split.md) | Ports in `core`, implementations in adapters | **Proposed** | Ratify as the standing pattern for all ports |
| [0009](0009-value-object-idiom.md) | Value-object idiom | **Proposed** | Ratify stdlib dataclasses in `core`, Pydantic at boundaries |
| [0010](0010-order-fsm-missing-edges.md) | Two missing edges in the order FSM | **Proposed** | Choose a resolution for the risk-veto and partial-fill gaps |
| [0012](0012-postgres-driver-and-migrations.md) | PostgreSQL driver, toolkit and migrations | **Proposed** | Select a driver, SQL toolkit and migration tool for `TECH_STACK.md` §3.5 |
| [0013](0013-leakage-guard-placement.md) | The leakage guard lives in `qrp.data.validation` | **Proposed** | Ratify the placement, and accept that the learning plane is outside its reach |
| [0015](0015-kafka-client-selection.md) | Python client for the Redpanda / Kafka-API log | **Proposed** | Select the client (`aiokafka` recommended), or defer to P13's measured volumes |
| [0017](0017-postgres-age-pgvector-image.md) | PostgreSQL 17 with both AGE and pgvector | **Proposed** | Choose the image, and whether AGE is load-bearing; also blocks M3.3 |

All twelve open records await tri-Authority sign-off (`CONTRIBUTING.md` §2.4).
None was ratified by its author.

**ADR-0013 needs ratification before P12.** It records a real tension rather than
a preference: the leakage guard lives in `qrp/data`, which contract 9 makes
unreachable from the learning plane, and it cannot move to `core` under the
purity contract. Nothing before P12 is blocked by it; P12 is.

### Number allocation

Numbers are allocated from this index, skipping those reserved below for
`TECH_STACK.md` *Recommendations* Stage 1. **0003, 0007, 0011, 0014 and 0016 are
reserved and must not be reused** — in particular 0003 is ArcticDB licensing, not
the repository layout, which is 0004. The next free number is **0018**.

## Open / proposed, not yet authored

These are recorded here so they are not lost between sessions. Authoring them
requires the relevant Authority; they are **not** in scope for the milestone that
surfaced them.

All records surfaced through Phase 1 have now been authored; see the index above.

### Reserved by `TECH_STACK.md` *Recommendations*, Stage 1

| ADR | Subject | Trigger |
|---|---|---|
| 0003 | ArcticDB production licensing | Quote exceeds data-infra budget, or upstream cadence stalls > 2 quarters |
| 0007 | Dagster → Prefect acquisition (announced 13 Jul 2026) | OSS licence change, forced Dagster+ dependency, or > 2 quarters without a maintenance release |
| 0011 | SR 11-7 → SR 26-2 citation update | Issued 17 Apr 2026; supersedes SR 11-7 and SR 21-8 |
| 0014 | Astral (uv/Ruff) vendor risk post-OpenAI | Any licence change or governance signal |
| 0016 | Secrets/IaC posture: OpenBao and OpenTofu as defaults | Vault/Terraform BSL terms become unacceptable |

## Writing a new ADR

Copy the structure of [0001](0001-architecture-baseline.md). An ADR is required
whenever a change alters a module boundary, a dependency contract, or a core
technology (`CONTRIBUTING.md` §2.2; `TECH_STACK.md` §10). Consequences must state
the costs accepted, not only the benefits — an ADR with no negative consequences
has not been thought through.
