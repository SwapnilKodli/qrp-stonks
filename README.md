# QRP — Quantitative Research Platform

An in-development **quantitative research and ML systems platform** focused on reliable data ingestion, point-in-time reads, reproducible experiments and explicit boundaries between research and execution.

## Engineering highlights

- Python domain kernel with typed ports, an order-lifecycle state machine and dependency contracts.
- Bitemporal historical storage, freshness checks, non-destructive cleaning and leakage guards.
- Streaming ingestion, feature-store and parity checks, market-intelligence ingestion and as-of knowledge-graph queries.
- Python/Rust integration via PyO3, Docker Compose infrastructure, CI and architectural mutation tests.
- ML baselines, labelling, validation, registry modules and paper-broker adapter code.

**Status:** Work in progress. Implementations exist across these subsystems, but the presence of a module does not establish end-to-end readiness. Some architecture gates are intentionally skipped until their owning milestones. No claim of live deployment, profitable strategies or universal prevention of bias is made.

Start with [the domain model](docs/domain.md), [architecture](architecture.md), and [ADRs](docs/adr/README.md). The roadmap is the original implementation plan, not a current release checklist.

## What this is not

From `architecture.md` §1.4:

- **Not an HFT or co-located matching engine.** The target is mid-frequency
  (seconds to days), with a design that permits later latency specialisation.
- **Not a discretionary trading GUI.**
- **Not a data vendor or a brokerage.**
- **Not a "predict the price" system.** Prediction accuracy is secondary to net
  expected value.

## Quickstart

```bash
# 1. Environment. `uv sync` builds the PyO3 extension via the maturin backend and
#    therefore needs a Rust toolchain (>= 1.83). For Python-only work:
uv sync --no-install-project

# 2. Local infrastructure. Copy the placeholder env file first — compose fails
#    loudly rather than silently defaulting to a well-known password.
cp .env.example .env
docker compose up -d

# 3. Verify the gates.
uv run ruff check . && uv run ruff format --check .
uv run mypy --strict
uv run lint-imports
uv run pytest

# 4. Install the pre-commit hooks (ruff, mypy, lint-imports, gitleaks).
uv run pre-commit install
```

`docker compose up` provisions PostgreSQL 17, ClickHouse, Valkey, Redpanda, NATS
and MinIO. No schema is created: DDL arrives with the milestones that own it
(P2+).

## Architecture enforcement gates

These are CI gates, not documentation promises. They exist from commit #1 because
retrofitting them onto a populated codebase means unwinding real violations.

| Gate | Mechanism | Status |
|---|---|---|
| **Dependency contracts** | `.importlinter` — 9 named contracts encoding `architecture.md` §3.2 | **Active** |
| **Contract mutation gate** | `tests/architecture/test_contract_mutations.py` — injects every forbidden edge and asserts the *named* contract breaks | **Active**; ADR-0005 *Accepted* |
| **Anti-deployment** | `tests/architecture/test_anti_deployment.py` — no research-side package writes an MLflow registry alias | Collected, skipped; activates at P12.6 |
| **No order bypasses Risk** | `tests/architecture/test_no_order_bypasses_risk.py` — every order path traverses the Risk Engine | Collected, skipped; activates at P7.1 |
| **Gate integrity** | `tests/architecture/test_gate_integrity.py` — every gate above still exists, still blocks, still has a probe | **Active**; ADR-0018 |
| **Tier gating** | `scripts/check_tier_gating.py` — a boundary change must carry a ratified Tier 3+ ADR | **Active**; ADR-0018 |

`lint-imports` reporting "9 kept, 0 broken" only means no violation exists today —
it does not mean the contracts would catch one. The mutation gate is what makes
the first row trustworthy: during P0 M0.1 two contracts were authored with the
wrong layer delimiter and enforced nothing while reporting `KEPT`.

The two skipped gates must remain **collected** (visible in
`pytest --collect-only`). Their existence before the code they guard is the point.

The single most important contract is #8: `evaluation`, `learning` and
`research_memory` may never be imported by `strategies`, `risk`, `execution`,
`live` or `paper`. That is the software encoding of `skill.md` Core Axiom 6 — the
production trading system can never modify itself, and generative models may
**propose but never dispose**.

The remaining three mandatory gates from `contributing.md` §17 — leakage /
look-ahead, as-of graph replay determinism, and prediction-resolution idempotency
— are correctly deferred to the milestones that own the code they check.

The last two rows guard the gate set itself. A deleted gate is loud; a silently
weakened one is not, and `governance.md` §8.10 makes weakening one a Tier 4 act
rather than a cleanup. The nine standing verification disciplines that keep every
row above honest are [`governance.md`](governance.md) §8.

## Repository layout

```
qrp/                  the modular monolith (architecture.md 3.1)
  core/               domain primitives + ports; imports nothing internal
  data/               market, historical, realtime, cleaning, validation
  features/           strategies/  ml/  portfolio/  risk/  execution/
  backtesting/        optimization/  live/  paper/
  monitoring/         reporting/  dashboard/  analytics/  experiment_tracking/
  intelligence/       news, filings, macro, events, entities, altdata, confidence
  knowledge/          graph, edgelog, queries  — as-of reads only
  evaluation/         learning/  research_memory/  — the learning plane
rust/                 PyO3 crates: event_engine, order_book, decoders, intel_decoders
config/  tests/  scripts/  docs/  assets/  examples/
```

Dependencies point **inward toward `core`**. Adapters sit at the edges. The
learning plane is a read-only observer of production, never a dependency of it.

## Public-release boundaries

Review all branches, tags and historical commits for credentials, private infrastructure, proprietary data and redistribution restrictions. Verify tests from a fresh clone before advertising a passing build. This quickstart is for local research infrastructure, not real trades.

## Document map

The constitutions are **immutable**; amending one is a **Tier 4** act requiring an
ADR and the Founder's ratification ([`governance.md`](governance.md) §11). The
three-Authority sign-off this line used to describe was retired by
[ADR-0018](docs/adr/0018-governance-model.md): with one human and two AI roles the
separation it encoded was fictional, and a control that appears to provide
separation of duties but does not is worse than none.

| Document | Governs | Read it before |
|---|---|---|
| [`skill.md`](skill.md) | Research constitution — what an edge *is*, the t>3.0 hurdle, decay, the non-bypassable Learning Loop | touching signals, validation, sizing or promotion |
| [`architecture.md`](architecture.md) | Engineering blueprint — the stack, the §3 module tree, dependency contracts, the Five Planes | any structural change |
| [`roadmap.md`](roadmap.md) | Execution plan — 13 phases, ~70 milestones, each sized for one session | starting any milestone |
| [`governance.md`](governance.md) | Constitutional authority — who decides what, the four decision tiers, the ADR lifecycle, the nine standing verification disciplines, the two non-delegable red lines | any decision you are unsure you may take alone |
| [`contributing.md`](contributing.md) | Engineering handbook — coding standards, review policy, Definition of Done | your first contribution |
| [`tech_stack.md`](tech_stack.md) | Technology constitution — approved tools, tiers, tripwires | adding any dependency |
| [`CLAUDE.md`](CLAUDE.md) | Working agreement for AI contributors (< 200 lines, high signal) | every session |
| [`docs/domain.md`](docs/domain.md) | Ubiquitous-language glossary: every kernel type, its invariants, and the section that governs it | using any domain term |
| [`docs/configuration.md`](docs/configuration.md) | Layering order, the `config_hash` contract, secret references | adding or reading configuration |
| [`docs/logging.md`](docs/logging.md) | Mandatory lineage fields, correlation propagation, the redaction guarantee | emitting a log line |
| [`docs/historical_store.md`](docs/historical_store.md) | The bitemporal model, the two temporal axes, survivorship-free universes, corporate actions | reading history |
| [`docs/data_cleaning.md`](docs/data_cleaning.md) | Non-destructive cleaning, the causality argument per rule, the reusable leakage guard, validation severities | cleaning, validating, or producing any timestamped artifact |
| [`docs/realtime_ingestion.md`](docs/realtime_ingestion.md) | Receipt vs venue time, the backpressure policy, gap detection and the no-repair rule, deterministic replay | ingesting any live stream |
| [`docs/feature_store.md`](docs/feature_store.md) | How offline/online parity is made structural, the `available_ts` max-of-inputs rule, each transform's causality argument, and why redundancy is reported but never pruned | adding a feature or any causal transform |
| [`docs/execution_contract.md`](docs/execution_contract.md) | What the `ExecutionPort` conformance suite guarantees, and how P8/P10/P11 consume it | implementing an `ExecutionPort` |
| [`docs/edgar_ingestion.md`](docs/edgar_ingestion.md) | EDGAR's three timestamps, the dissemination rules with worked examples, SEC fair-access enforcement, the holiday calendar | ingesting filings or any dated public disclosure |
| [`docs/news_macro_ingestion.md`](docs/news_macro_ingestion.md) | News knowability without an anchor and its weaker guarantees, the provenance schema, dedup-never-merge, ALFRED vintages with a worked revision | ingesting news, macro, or any source lacking a dissemination stamp |
| [`docs/adr/`](docs/adr/README.md) | Architecture Decision Records, Nygard format | changing a boundary |

**Contributing:** read [`contributing.md`](contributing.md) in full before your
first PR. It is immutable and is not restated here. Note in particular §15 (PRs
under ~400 lines of substantive change), §17 (testing policy — coverage is a
gap-finder, not a KPI) and §22 (Definition of Done).

## Citation convention

Reference sections by number: `skill.md §N`, `architecture.md §N`,
`roadmap.md P#.M#`, `contributing.md §N`, `tech_stack.md §N`. A bare `§N` inside
`architecture.md` refers to that document.
