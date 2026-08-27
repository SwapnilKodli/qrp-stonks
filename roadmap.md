# roadmap.md — Quantitative Research Platform (QRP) Master Implementation Plan

> **Status:** Execution roadmap. The repository is EMPTY; everything is built from zero.
> **Binding documents:** `skill.md` (research constitution, §1–22 + Core Axioms + Contested-Findings Register) and `architecture.md` (engineering blueprint, §1–22 + Appendix A). This ROADMAP derives every decision from those two documents and supersedes `architecture.md §15`'s coarse 12-phase sketch.
> **Prime directive:** The QRP is not a trading bot. It is a continuously improving quantitative research operating system. Optimize for engineering quality, scientific rigor, reproducibility, and production readiness — NEVER for "building quickly."

## TL;DR
- Build the QRP in **13 phases / ~70 milestones**, each milestone sized for one Claude Code session, following a strict dependency spine: **Foundation → Core Infra → Market Data → Market Intelligence/Knowledge Graph → Feature Store → Strategy → Portfolio → Risk → Backtesting+Scientific Validation → Execution → Paper → Live → Prediction/Outcome/Research-Memory/ML/Continuous-Learning → Monitoring**. Adaptation is built LAST and only on a validated foundation.
- The single most important structural decision — enforced from Phase 0, not retroactively — is that **the production trading system can never modify itself**: `evaluation`, `learning`, and `research_memory` are import-isolated from `strategies/risk/execution/live/paper` by import-linter contracts, and an "anti-deployment" CI test asserts no research-side package can move an MLflow registry alias. This is the software encoding of `skill.md §18` and the SR 11-7 / SR 26-2 model-risk precedent.
- The critical path runs through the **Scientific Validation Platform (CPCV/DSR/PBO) and the event-driven Backtesting engine**, which gate the ML Platform and everything adaptive, while **Risk precedes Execution precedes Paper precedes Live**. Any capability that shortcuts these gates is rejected by the roadmap's quality gates.

## Key Findings (Decisions That Shape the Whole Plan)

1. **Sequence is a dependency graph, not the candidate list order.** The candidate stage list in the brief is reordered: the Scientific Validation Platform is pulled *before* the ML Platform and *fused* with the Backtesting Engine, because `skill.md §5/§11` and `architecture.md §7/§8` make CPCV/DSR/PBO a prerequisite for trusting any model. Prediction/Outcome/Research-Memory/Learning are pushed to the end because `skill.md §18–22` require a validated foundation before any adaptation.
2. **One execution abstraction, shared byte-identical across backtest/paper/live** (`architecture.md §5.2/§5.3/§16`). Built once in Phase 2 as an `ExecutionPort` and never forked.
3. **The Risk Engine owns a non-bypassable veto and is never in the strategy code path** (`skill.md §10/§16`, `architecture.md §9`). Import-linter forbids `strategies` from importing `risk` or `execution`.
4. **Structural impossibility of look-ahead** (`architecture.md §6.3/§8.3`): every historical read requires an `asof` equal to `decision_ts`; there is no "latest" default anywhere, including intelligence and knowledge-graph artifacts.
5. **Generative models may propose but never dispose** (`skill.md Core Axiom 6, §18`): no LLM sits in validation, promotion, sizing, or the risk veto. Enforced by `architecture.md §22.7` LLM-placement governance and a CI check.
6. **Tooling is already decided** (`architecture.md §2`) and is not re-litigated: Python 3.12+ control plane, Rust hot paths via PyO3/maturin, FastAPI, React+TS+Vite, PostgreSQL 17, ClickHouse + ArcticDB on S3/MinIO, Valkey, Redpanda + NATS, Polars/DuckDB, PyTorch + scikit-learn/XGBoost/LightGBM baselines, MLflow with aliases, Hydra + Pydantic, Docker, GitHub Actions + uv, OTel + Prometheus + Grafana + Loki, Vault, Keycloak, Dagster + Temporal.

## Details

### 0. How to Read and Use This Roadmap

**Three nested levels.** Phase → Milestone → Tasks (T1, T2, T3 … arrow-chained, dependency-ordered left-to-right). Tasks are the atomic unit of work.

**Every milestone carries these fields:** Purpose · Dependencies · Objectives · Implementation Tasks (T1…Tn) · Files to Create · Files to Modify · Expected Modules · Expected APIs · Expected Database Changes · Expected Tests · Documentation Requirements · Performance Requirements · Security Considerations · Failure Modes · Rollback Strategy · Acceptance Criteria · Definition of Done · Estimated Difficulty · and a copy-paste **Claude Code Implementation Prompt**.

**Estimation policy (grounded in current practice).** Because this is a novel greenfield system, this roadmap uses **T-shirt effort ranges (S/M/L/XL)** rather than point estimates. This follows the *Cone of Uncertainty* (Steve McConnell, *Software Estimation: Demystifying the Black Art*): estimates at initial-concept time can be off by 4× in either direction — a 16× total range — and only converge to ±10–15% near implementation. The empirical estimation literature (Magne Jørgensen) finds expert-judgment ranges are at least as accurate as formal models when domain uncertainty is high. Effort legend: **S ≈ 1 session; M ≈ 1–2 sessions; L ≈ 2–4 sessions; XL ≈ split further before starting.** Dollar/'person-month' anchors, where used, come from vendor/industry sources (QuantConnect's build-vs-buy assumes a ~$170k fully-loaded senior quant-engineer FTE; O/EMS + FIX integrations are widely quoted at 3–6 months of engineering per venue set) and are directional, not audited.

**AI-session durability.** To keep architectural consistency across many Claude Code sessions, this roadmap mandates a root `CLAUDE.md` (kept under ~200 lines / ~2,500 tokens — bloated instruction files degrade signal-to-noise and cause "context fossilization"), an `ADR/` directory, and per-milestone prompts that reference `skill.md`/`architecture.md` by section number. The pattern: implement → test → `/clear` → next milestone, each session re-reading `CLAUDE.md` and the milestone prompt.

### 1. Critical Path and Phase Dependency Graph

```mermaid
graph TD
    P0[P0 Foundation] --> P1[P1 Core Infra]
    P1 --> P2[P2 Market Data Platform]
    P2 --> P3[P3 Market Intelligence + Knowledge Graph]
    P2 --> P4[P4 Feature Store]
    P3 --> P4
    P4 --> P5[P5 Strategy Framework]
    P5 --> P6[P6 Portfolio Engine]
    P6 --> P7[P7 Risk Engine]
    P4 --> P8[P8 Backtesting + Scientific Validation]
    P7 --> P8
    P8 --> P9[P9 Execution + Broker Integration]
    P9 --> P10[P10 Paper Trading]
    P10 --> P11[P11 Live Trading]
    P8 --> P12[P12 Prediction/Outcome/Research-Memory/ML/Continuous-Learning]
    P11 --> P12
    P12 --> P13[P13 Monitoring + Future Expansion]
    P1 -. observability substrate .-> P13
```

**Critical path (longest dependency chain):** P0 → P1 → P2 → P4 → P8 → P9 → P10 → P11 → P12 → P13. The Risk Engine (P7) and Scientific Validation (P8) are the two hard gates: nothing adaptive (P12) may start until P8 exists, and no live order (P11) may flow until P7 and P10 exist.

**Why this reorders the candidate list.** The brief's candidate order places the ML Platform before the Scientific Validation Platform. This roadmap **inverts** that: CPCV/DSR/PBO and the event-driven backtester (P8) are prerequisites for the ML Platform, per `skill.md §6` ("adopt complex ML only when it beats parsimonious linear baselines under purged CV") and `§11`. It also **fuses** Backtesting with Scientific Validation into one phase because they share the single event clock and the same gates (`architecture.md §8.4`). Prediction/Outcome/Research-Memory/ML/Continuous-Learning are grouped into P12 because they form the closed learning arc (`architecture.md §5.4`) and must stand on validated backtesting, risk, and live-evidence foundations.

**Parallelizable branches:** P3 (Intelligence/Knowledge Graph) can proceed in parallel with early P4 once P2 lands; Monitoring (P13) observability wiring can begin as soon as P1's OTel substrate exists, then be completed last.

### Phase-level project-management summary

| Phase | Priority | Effort | Risk | Critical Path? | Major Deliverable |
|---|---|---|---|---|---|
| P0 Foundation | Highest | M | Low | Yes | Empty-but-working repo: uv, Ruff, mypy, import-linter, CI, Docker, CLAUDE.md |
| P1 Core Infra | Highest | L | Low | Yes | Config, DI, OTel logging, core domain types + ports, test infra |
| P2 Market Data | Highest | XL | Med | Yes | PIT store (ArcticDB), cleaning/validation/leakage guard, streaming, ExecutionPort |
| P3 Intelligence + KG | High | XL | High | Partly | EDGAR PIT, news dedup, entity resolution, AGE as-of edge log |
| P4 Feature Store | High | L | Med | Yes | Offline/online-parity features, versioning, `asof` reads only |
| P5 Strategy | High | M | Low | Yes | Plugin strategies, signal engine, mandatory `edge_rationale` |
| P6 Portfolio | High | L | Med | Yes | HRP, Ledoit-Wolf, fractional Kelly, vol targeting (NO MVO) |
| P7 Risk | Highest | L | High | Yes | Independent veto, CVaR budget, kill-switch FSM |
| P8 Backtest+Validation | Highest | XL | High | Yes | Event-driven Rust engine, CPCV/DSR/PBO gates, walk-forward, MC, stress |
| P9 Execution+Broker | High | L | High | Yes | Order FSM, idempotency, reconciliation, IB/Alpaca/CCXT |
| P10 Paper | High | M | Med | Yes | Same ExecutionPort against sim/paper, monitoring |
| P11 Live | High | L | Highest | Yes | Staged promotion, four-eyes, emergency shutdown |
| P12 Learning arc | Medium | XL | High | Yes | Prediction/Outcome/Research-Memory/ML/CPCV loop + governance gate |
| P13 Monitoring+Future | Medium | L | Low | Tail | SLOs incl. continuous-research SLOs; expansion seams |

---

### PHASE 0 — Project Foundation

**Priority:** Highest · **Effort:** M · **Risk:** Low · **Blocking deps:** none · **Parallelizable:** formatting/lint config parallel with CI scaffolding · **Timeline:** short · **Deliverable:** an empty-but-working monorepo that already enforces every architectural boundary.

#### Milestone 0.1 — Repository, tooling, and boundary enforcement skeleton
- **Purpose:** Stand up the `qrp/` modular-monolith skeleton with all Phase-1+ package directories present as empty namespaces, and turn on dependency-rule enforcement from commit #1 so no later milestone can violate the hexagonal boundaries.
- **Dependencies:** none.
- **Objectives:** uv-managed Python 3.12 project; Rust workspace under `rust/`; Ruff + mypy + import-linter + pytest wired into GitHub Actions; Docker dev image; `CLAUDE.md`, `ADR/`, conventional-commits + trunk-based branching.
- **Implementation Tasks:**
  - **T1** Initialize repo with `uv init`, `pyproject.toml`, Python 3.12 pin → **T2** create `qrp/` package tree (`core/`, `data/…`, `features/`, `strategies/`, `ml/`, `portfolio/`, `risk/`, `execution/`, `backtesting/`, `optimization/`, `live/`, `paper/`, `monitoring/`, `reporting/`, `dashboard/`, `analytics/`, `experiment_tracking/`, `intelligence/{news,filings,macro,events,entities,altdata,confidence}/`, `knowledge/{graph,edgelog,queries}/`, `evaluation/{attribution,calibration,records}/`, `learning/{drift,decay,scheduler,hypotheses}/`, `research_memory/{store,negatives}/`, `config/`, `tests/`, `scripts/`, `docs/`, `assets/`, `examples/`) each with `__init__.py` → **T3** create `rust/` cargo workspace with placeholder PyO3 crates (`event_engine`, `order_book`, `decoders`, `intel_decoders`) and maturin build config → **T4** add Ruff + mypy (strict) → **T5** author `.importlinter` with the full contract set (below) → **T6** author `CLAUDE.md` (<200 lines: ubiquitous language, forbidden shortcuts, section-referencing convention) and `docs/adr/0001-architecture-baseline.md` → **T7** GitHub Actions CI: lint → type-check → import-linter → pytest → maturin build (matrix) → **T8** Docker dev image + `docker-compose` for PostgreSQL 17/ClickHouse/Valkey/Redpanda/NATS/MinIO → **T9** write the **anti-deployment placeholder test** and the **no-order-bypasses-risk placeholder test** (skipped-but-collected) so the gates exist before the code they guard → **T10** update docs + CONTRIBUTING.
- **Import-linter contracts (authored now, enforced forever):** `core` imports nothing internal; each domain layer imports only `core`; **`strategies` forbidden from importing `risk` or `execution`**; `risk` isolated from strategy paths; `intelligence`+`knowledge` import only `core`+`data` and are read by the domain only through `features`; **`evaluation`, `learning`, `research_memory` may NOT be imported by `strategies`, `risk`, `execution`, `live`, `paper`**; no circular dependencies. (import-linter `layers`/`forbidden`/`independence` contract types implement these directly.)
- **Files to Create:** `pyproject.toml`, `.importlinter`, `ruff.toml`, `mypy.ini`, `.github/workflows/ci.yml`, `Dockerfile`, `docker-compose.yml`, `CLAUDE.md`, `ADR/0001…md`, `rust/Cargo.toml`, crate stubs, all package `__init__.py`.
- **Files to Modify:** none (greenfield).
- **Expected Modules:** package namespaces only.
- **Expected APIs:** none.
- **Expected DB Changes:** none (containers provisioned, schemas later).
- **Expected Tests:** CI smoke test; import-linter contract test; two skipped guard tests.
- **Documentation:** README quickstart, CLAUDE.md, ADR-0001.
- **Performance:** CI < 10 min cold.
- **Security:** no secrets in repo; Vault/Keycloak deferred but `.env.example` only.
- **Failure Modes:** maturin/PyO3 toolchain mismatch (pin Rust ≥1.64/manylinux2014); import-linter false negatives on namespace packages (use `root_packages`).
- **Rollback:** revert to previous commit; no runtime state.
- **Acceptance Criteria:** `lint-imports` passes with all contracts; CI green; `maturin develop` builds a placeholder crate.
- **Definition of Done:** fresh clone → `uv sync` → `docker compose up` → `pytest` green.
- **Estimated Difficulty:** M.

**Claude Code Implementation Prompt (0.1)**
> **Objective:** Create the empty-but-working `qrp/` modular monolith per `architecture.md §3` with all package directories and the Rust workspace, and enforce every dependency rule from the first commit.
> **Scope:** Repo init, folder tree, tooling, CI, Docker, import-linter contracts, CLAUDE.md, ADR-0001. No business logic.
> **Constraints:** Python 3.12+, uv, Ruff, mypy strict, import-linter, maturin/PyO3 (Rust ≥1.64, manylinux2014). Trunk-based dev, conventional commits. Do NOT create any module that imports across a forbidden boundary.
> **Tests:** import-linter contract test; CI smoke; skipped anti-deployment and no-risk-bypass guard tests present.
> **Documentation:** README, CLAUDE.md (<200 lines), ADR-0001.
> **Forbidden shortcuts:** Do not skip any import-linter contract; do not place secrets in the repo; do not merge if CI is red.
> **Success criteria:** `lint-imports` green with the full contract set from `architecture.md §3`; `pytest` green; `maturin develop` works.
> **Expected outputs:** a clonable repo that builds, lints, type-checks, and enforces boundaries with zero business logic.

---

### PHASE 1 — Core Infrastructure

**Priority:** Highest · **Effort:** L · **Risk:** Low · **Blocking deps:** P0 · **Parallelizable:** config vs logging vs core-types · **Deliverable:** the domain kernel — core value types, ports, config, DI, structured logging, testing infrastructure.

#### Milestone 1.1 — Core domain types and ports (`qrp/core`)
- **Purpose:** Define the immutable ubiquitous-language kernel (`Instrument`, `Order`, `Fill`, `Bar`, `Event`, `Money`, `Clock`) and the ports every adapter will implement, so all later layers depend only on `core`.
- **Dependencies:** P0.
- **Objectives:** Pydantic/attrs value objects with numerical robustness; the single monotonic `Clock` and `Event` base; all ports (`MarketDataPort`, `ExecutionPort`, `RiskPort`, `IntelligencePort`, `KnowledgeGraphPort`, `OutcomeEvaluationPort`, etc.) as `Protocol`s.
- **Implementation Tasks:** **T1** define `Money` (decimal, currency-safe) + property tests → **T2** `Instrument`/`Order`/`Fill`/`Bar`/`Event` immutable types → **T3** `Clock` protocol (sim + wall) enforcing single monotonic event time → **T4** declare ports as typed Protocols (no implementations) → **T5** define domain exceptions hierarchy → **T6** Hypothesis property tests for money arithmetic, order state invariants → **T7** docs: ubiquitous-language glossary in `docs/domain.md`.
- **Files to Create:** `qrp/core/{money,instrument,order,fill,bar,event,clock,ports,exceptions}.py`, `tests/core/…`, `docs/domain.md`.
- **Expected APIs:** importable Protocols; no I/O.
- **Expected Tests:** unit + Hypothesis property tests for every calculation (per `skill.md §17`).
- **Performance:** value objects allocation-light; no premature optimization.
- **Failure Modes:** float contamination of `Money` (forbid float constructor); mutable leakage (freeze objects).
- **Acceptance Criteria:** `core` imports nothing internal; 100% branch coverage on calculations.
- **Definition of Done:** ports stable enough that no later phase edits `core` signatures.
- **Difficulty:** M.

**Claude Code Implementation Prompt (1.1)**
> **Objective:** Implement the `qrp/core` domain kernel and all ports per `architecture.md §3/§4` and `skill.md §16/§17`.
> **Constraints:** `core` imports nothing internal; determinism; `Money` never accepts float; every calculation has a unit + Hypothesis property test.
> **Forbidden shortcuts:** no I/O in `core`; no adapter imports; no "latest"/wall-clock reads.
> **Success criteria:** import-linter `core`-imports-nothing contract holds; property tests green.

#### Milestone 1.2 — Configuration, DI, structured logging, test infrastructure
- **Purpose:** Hydra-layered + Pydantic-typed configs with Vault-referenced secrets; a lightweight DI/plugin registry; OTel structured JSON logging carrying `run_id`/`config_hash`/`correlation_id`; the shared test harness.
- **Implementation Tasks:** **T1** Pydantic Settings + Hydra config groups (`env/{dev,paper,live}`) → **T2** content-hash every resolved config (`config_hash`) → **T3** DI container + plugin discovery (entry points) → **T4** OTel logging/tracing/metrics bootstrap → **T5** Vault reference resolver (dev stub) → **T6** pytest fixtures, `pytest-benchmark`, Hypothesis profiles, golden-master harness scaffold → **T7** docs.
- **Files to Create:** `qrp/config/…`, `qrp/core/di.py`, `qrp/core/logging.py`, `config/*.yaml`, `tests/conftest.py`.
- **Expected Tests:** config-validation unit tests; logging correlation-id propagation test.
- **Failure Modes:** config drift (bind `config_hash` to every downstream lineage record); secret leakage into logs (redaction filter).
- **Acceptance Criteria:** every experiment/backtest/order will be able to record its `config_hash`.
- **Difficulty:** L.

**Claude Code Implementation Prompt (1.2)** — *Objective:* Implement config/DI/logging/test infra per `architecture.md §13/§16`. *Constraints:* every config content-hashed; secrets only via Vault references; logs are structured JSON with run_id/config_hash/correlation_id. *Success:* config_hash reproducible; no secret ever printed.

---

### PHASE 2 — Market Data Platform

**Priority:** Highest · **Effort:** XL · **Risk:** Med · **Blocking deps:** P1 · **Parallelizable:** historical vs realtime adapters; cleaning vs validation · **Deliverable:** PIT-correct, survivorship-free market data with structural leakage guards, plus the one shared `ExecutionPort`.

#### Milestone 2.1 — Historical PIT store (ArcticDB) with bitemporal `asof`
- **Purpose:** Versioned, bitemporal historical store where **every read requires an `asof` = `decision_ts`** and there is no "latest" default (`architecture.md §6.3`). ArcticDB versions data on every write and supports point-in-time (`as_of`) reads — e.g. `lib.read("AAPL", as_of=pandas.Timestamp("2024-01-03T18:00:00"))` returns the version that was latest as of that instant — matching this requirement directly.
- **Implementation Tasks:** **T1** define `HistoricalDataPort.read(symbol, asof, …)` (no default asof) → **T2** ArcticDB library layout on MinIO/S3 (Parquet/Arrow) → **T3** bitemporal valid-time vs transaction-time columns → **T4** survivorship-free universe construction → **T5** corporate actions as as-of factor transformations → **T6** immutable append-only audit → **T7** leakage test: reject `available_ts > decision_ts` → **T8** golden-master read reproducibility test → **T9** docs.
- **Expected DB Changes:** ArcticDB libraries; PostgreSQL `historical_prices` metadata; schema requires `asof`.
- **Expected Tests:** as-of determinism; `available_ts > decision_ts` rejection; survivorship checks.
- **Failure Modes:** silent "latest" reads (banned at API level); corporate-action look-ahead (apply as-of only).
- **Acceptance Criteria:** no code path can read without an `asof`.
- **Difficulty:** L.

**Claude Code Implementation Prompt (2.1)** — reference `architecture.md §6.3/§8.3`, `skill.md §5/§8/§11`; forbid any "latest" read; ArcticDB bitemporal; `asof ≡ decision_ts`.

#### Milestone 2.2 — Cleaning, validation, and the leakage guard
- **Purpose:** Deterministic cleaning + a validation/leakage-guard layer between ingestion and storage (`architecture.md §5`).
- **Implementation Tasks:** **T1** `DataCleaningPort` (dedup, outliers, gaps) → **T2** `DataValidationPort` schema/range/monotonic-time checks → **T3** leakage guard (single monotonic clock enforcement) → **T4** data-quality gap-rate metric to monitoring → **T5** property tests on idempotent cleaning → **T6** golden-master on a fixture dataset → **T7** docs.
- **Difficulty:** M.

#### Milestone 2.3 — Real-time/streaming ingestion + the shared `ExecutionPort`
- **Purpose:** Redpanda-durable event log + NATS control signals; define the ONE `ExecutionPort` used identically by backtest/paper/live (`architecture.md §5.2/§5.3/§16`).
- **Implementation Tasks:** **T1** `RealTimeDataPort` over Redpanda → **T2** bounded queues, backpressure, Arrow zero-copy → **T3** `ExecutionPort` interface (single abstraction) → **T4** crash-recoverable consumer offsets → **T5** integration test replaying a recorded stream deterministically → **T6** docs.
- **Difficulty:** L.

**Claude Code Implementation Prompt (2.3)** — implement one `ExecutionPort` only; prove via a test scaffold that the same port will be swappable across backtest/paper/live.

---

### PHASE 3 — Market Intelligence Layer + Knowledge Graph

**Priority:** High · **Effort:** XL · **Risk:** High · **Blocking deps:** P2 · **Parallelizable:** intelligence adapters vs graph engine · **Deliverable:** PIT-correct intelligence feeding a bitemporal as-of knowledge graph, read by the domain only through `features`.

#### Milestone 3.1 — SEC EDGAR PIT ingestion (module 4.27, `architecture.md §19`)
- **Purpose:** Correct point-in-time dissemination logic and fair-access compliance. Per SEC.gov "Accessing EDGAR Data": *"Current guidelines limit each user to a total of no more than 10 requests per second"* (enforced from July 27, 2021), and *"Some filing submissions that begin after 5:30 p.m. ET — or 10:00 p.m. for Ownership forms 3, 4, 5 — will be disseminated the next business day."* A descriptive `User-Agent` header is mandatory or EDGAR returns 403.
- **Implementation Tasks:** **T1** `IntelligencePort.artifacts_asof` + `EventExtractionPort.extract` → **T2** EDGAR client with **mandatory descriptive User-Agent** and a token-bucket enforcing **≤10 requests/second** → **T3** PIT logic: `acceptanceDateTime` vs `filingDate` vs `reportDate`; **post-5:30 p.m. ET ⇒ next-business-day dissemination**; the Forms 3/4/5 10:00 p.m. exception → **T4** persist artifacts with `available_ts` (no "latest") → **T5** tests incl. dissemination-time edge cases → **T6** docs.
- **Failure Modes:** IP block from exceeding 10 req/s (token-bucket throttle + backoff); dissemination look-ahead (use acceptanceDateTime→next-business-day rule).
- **Difficulty:** L.

#### Milestone 3.2 — News dedup, macro vintages (ALFRED), entity resolution
- **Implementation Tasks:** **T1** `NewsPort` interface → **T2** Reuters/Databento-style adapter → **T3** dissemination-time stamping → **T4** syndication deduplication → **T5** ALFRED macro vintages (point-in-time revisions) → **T6** `EntityResolverPort.resolve` precision-over-recall to CIK/LEI/FIGI → **T7** integration tests → **T8** docs.
- **Difficulty:** L.

#### Milestone 3.3 — Knowledge Graph Engine (module 4.28, `architecture.md §20`)
- **Purpose:** Apache AGE on PostgreSQL as the **as-of projection** over an append-only event-sourced edge log that is the bitemporal source of truth; **no "latest" method exists**.
- **Implementation Tasks:** **T1** `EdgeLogPort.assert_edge/retract_edge/replay_asof` over `edgelog.kg_edge_events` (`event_ts`/`available_ts`/`tx_ts`, BRIN indexes) → **T2** `KnowledgeGraphPort.neighbors_asof/paths_asof` (no "latest") → **T3** AGE projection builder from the edge log → **T4** as-of replay determinism test → **T5** 2-hop as-of traversal perf target (<100ms) → **T6** flag AGE Cypher/index limitations in ADR; Neo4j sanctioned escape hatch; **KuzuDB rejected — Apple agreed to acquire Kùzu Inc. on October 9, 2025 and the GitHub repo was archived October 10, 2025 (final release v0.11.3), upstream now read-only** → **T7** docs.
- **Failure Modes:** AGE index limitations on large graphs (document; escape hatch); accidental "latest" traversal (no such API).
- **Difficulty:** XL (split: edge log; projection; traversal).

**Claude Code Implementation Prompt (3.3)** — reference `architecture.md §20`, `§6.4`; edge log is bitemporal source of truth; AGE is projection only; every traversal takes an `asof`; target sub-100ms 2-hop.

---

### PHASE 4 — Feature Store

**Priority:** High · **Effort:** L · **Risk:** Med · **Blocking deps:** P2 (+P3 for intelligence features) · **Deliverable:** offline/online-parity features from one transformation code path, versioned, `asof`-only.

#### Milestone 4.1 — Feature engine with train/serve parity
- **Purpose:** Prevent train/serve skew by computing offline and online features from the **same transformation code** (`architecture.md §7`). Industry practice is unambiguous that a single feature-definition/computation path is the mechanism that eliminates skew; a feature store guarantees *schema* parity but not *freshness* parity, so a fixtures-based parity test is still required.
- **Implementation Tasks:** **T1** `FeaturePort.compute(asof)` (single code path) → **T2** indicator library (measurements not strategies; flag information redundancy per `skill.md §7`) → **T3** feature versioning + content hashes → **T4** feature validation + leakage tests → **T5** offline/online parity test (identical outputs on fixed inputs) → **T6** Valkey caching → **T7** intelligence/graph features read only via `features` with `asof` → **T8** docs.
- **Failure Modes:** skew from divergent pipelines (single code path); freshness skew (parity test on fixtures).
- **Difficulty:** L.

**Claude Code Implementation Prompt (4.1)** — one transformation code path for offline+online; every feature read takes `asof`; parity test mandatory; features are not strategies.

---

### PHASE 5 — Strategy Framework

**Priority:** High · **Effort:** M · **Risk:** Low · **Blocking deps:** P4 · **Deliverable:** plugin strategies that declare an economic edge before any backtest.

#### Milestone 5.1 — Strategy plugin architecture + Signal engine
- **Implementation Tasks:** **T1** `StrategyPort` plugin interface (cannot import `risk`/`execution`) → **T2** mandatory `edge_rationale` field enforced at registration (`skill.md §1`, `architecture.md §6`) → **T3** `SignalPort` producing signals + confidence → **T4** strategy lifecycle (proposed→…→retired) with **retirement criteria fixed pre-deployment** (`skill.md §14`) → **T5** unit tests incl. "strategy without edge_rationale is rejected" → **T6** import-linter proof that `strategies` imports neither `risk` nor `execution` → **T7** docs.
- **Difficulty:** M.

**Claude Code Implementation Prompt (5.1)** — a strategy MUST declare `edge_rationale` before it can be registered; `strategies` may not import `risk` or `execution`; retirement criteria are set at creation.

---

### PHASE 6 — Portfolio Engine

**Priority:** High · **Effort:** L · **Risk:** Med · **Blocking deps:** P5 · **Deliverable:** robust allocation — **MVO is disallowed**.

#### Milestone 6.1 — Allocation, sizing, constraints
- **Purpose:** Implement HRP + Ledoit-Wolf shrinkage + factor-model covariance + Black-Litterman posteriors, fractional Kelly, vol targeting (`skill.md §9`). HRP (López de Prado 2016) addresses instability, concentration and out-of-sample underperformance of quadratic optimizers and, unlike MVO, does not require inverting the covariance matrix — it can allocate even on a singular covariance matrix.
- **Implementation Tasks:** **T1** covariance estimators (Ledoit-Wolf shrinkage, factor model) → **T2** **HRP** (tree clustering → quasi-diagonalization → recursive bisection) → **T3** Black-Litterman as posterior expected returns (not final weights) → **T4** **fractional Kelly (½ or ¼), never full**, with hard caps → **T5** volatility targeting + exposure/correlation limits → **T6** **assert MVO is not importable/available** (Markowitz's curse) → **T7** property tests: HRP works on singular covariance; Kelly capped → **T8** docs.
- **Failure Modes:** ill-conditioned covariance (HRP tolerates; MVO would explode — hence banned); full-Kelly overbetting (hard cap).
- **Difficulty:** L.

**Claude Code Implementation Prompt (6.1)** — reference `skill.md §9`; implement HRP/Ledoit-Wolf/BL/fractional-Kelly; MVO is explicitly disallowed; Kelly fraction ≤ ½ with hard caps.

---

### PHASE 7 — Risk Engine

**Priority:** Highest · **Effort:** L · **Risk:** High · **Blocking deps:** P6 · **Deliverable:** an independent veto that is never in the strategy path.

#### Milestone 7.1 — Independent risk veto + kill-switch FSM
- **Purpose:** `RiskPort` invoked around every order; **CVaR/ES preferred over VaR** because VaR is not sub-additive (not coherent) while CVaR (Rockafellar-Uryasev 2000) is coherent; Risk-of-Ruin is master constraint (`skill.md §10`, `architecture.md §9`).
- **Implementation Tasks:** **T1** pre/in/post-trade controls table (position, gross/net exposure, sector, correlation, volatility, drawdown, circuit breakers) → **T2** **CVaR/ES budget** (Rockafellar-Uryasev) + EVT tails → **T3** fractional-Kelly + ATR sizing caps → **T4** kill-switch FSM **NORMAL→DEGRADED→HALT_NEW→FLATTEN→SHUTDOWN** with documented manual reset → **T5** prove Risk is invoked around every order and is import-isolated from strategy code → **T6** activate the "no order path bypasses Risk" CI test from P0 → **T7** stress + property tests → **T8** docs.
- **Failure Modes:** limit-widening intraday (forbidden; immutable operator rule); risk bypass (CI test fails the build).
- **Acceptance Criteria:** every order in every path (backtest/paper/live) passes through Risk; VaR never used as the coherent measure.
- **Difficulty:** L.

**Claude Code Implementation Prompt (7.1)** — reference `skill.md §10/§14`, `architecture.md §9`; Risk owns the veto, sits outside strategy code, uses CVaR/ES not VaR; kill-switch FSM with documented reset; activate the no-bypass CI gate.

---

### PHASE 8 — Backtesting Engine + Scientific Validation Platform

**Priority:** Highest · **Effort:** XL · **Risk:** High · **Blocking deps:** P4 + P7 · **Deliverable:** the two-tier backtester and the CPCV/DSR/PBO gates that everything adaptive depends on. **This is the pivot of the critical path.**

#### Milestone 8.1 — Event-driven high-fidelity backtester (Rust/PyO3)
- **Purpose:** Single monotonic event clock; models slippage, latency, spread, partial fills, **square-root market impact I≈Y·σ·√(Q/V)**, fees, configurable taxes, queue position, liquidity, corporate actions (`skill.md §12`, `architecture.md §8`). The square-root exponent is now on firm empirical footing: Sato & Kanazawa (*Phys. Rev. Lett.* 135, 257401, 2025; arXiv:2411.13965), using all trading accounts for all liquid Tokyo Stock Exchange stocks over eight years, find *"the exponent δ is equal to 1/2 within statistical errors at both the individual stock level and the individual trader level,"* rejecting the Gabaix-Gopikrishnan-Plerou-Stanley and Farmer-Gerig-Lillo-Waelbroeck non-universality models.
- **Implementation Tasks:** **T1** Rust event engine crate (PyO3) with one event queue → **T2** structural look-ahead impossibility: `asof` required, `available_ts>decision_ts` rejected, no forward-peek API (`§8.3`) → **T3** cost model (slippage, spread, fees, taxes, square-root impact) → **T4** partial fills + queue position + latency → **T5** reuse the SAME `ExecutionPort`/`Strategy`/`Portfolio`/`Risk` objects as live (byte-identical) → **T6** golden-master backtest reproduces bit-for-bit → **T7** vectorized fast-screen tier marked **never for go/no-go** → **T8** docs.
- **Difficulty:** XL (split: event engine; cost model; parity proof).

#### Milestone 8.2 — Validation pipeline: purged/embargoed CV, CPCV, walk-forward
- **Purpose:** CPCV **structurally enforced — standard k-fold is not available in the API** (`architecture.md §7`). Peer-reviewed comparison (Arian, Norouzi & Seco, *Knowledge-Based Systems*, 2024) finds CPCV markedly superior to K-Fold, Purged K-Fold, and especially Walk-Forward at mitigating overfitting, evidenced by lower PBO and higher DSR.
- **Implementation Tasks:** **T1** purged k-fold with embargo → **T2** **CPCV** producing a distribution of OOS paths → **T3** event-driven walk-forward → **T4** true hold-out + block bootstrap → **T5** remove/forbid plain k-fold from the public API → **T6** leakage tests green → **T7** docs.
- **Difficulty:** L.

#### Milestone 8.3 — Statistical gates: t>3.0, Deflated Sharpe, PBO; stress + Monte Carlo
- **Purpose:** Reality-check gates before anything is trusted (`skill.md §11`, `architecture.md §8.4`). Per Harvey, Liu & Zhu (*Review of Financial Studies* 2016, 29(1):5–68): *"a new factor needs to clear a much higher hurdle, with a t-statistic greater than 3.0"* (vs. the conventional 2.0), because most claimed findings in financial economics are likely false.
- **Implementation Tasks:** **T1** t-statistic hurdle **≥3.0** → **T2** **Deflated Sharpe Ratio** (Bailey & López de Prado) deflating by the *number of trials* using the variance of trial Sharpes → **T3** **PBO via CSCV** → **T4** White's Reality Check + Hansen's SPA → **T5** Monte Carlo with block bootstrap + EVT tails → **T6** stress testing scenarios → **T7** **record the trial count** in `validation_history` (immutable) → **T8** docs.
- **Failure Modes:** selection bias from trial-count omission (DSR requires trial count; store it); go/no-go on vectorized screen (forbidden).
- **Acceptance Criteria:** no strategy/model advances without t>3.0 AND acceptable DSR AND acceptable PBO, all net-of-cost, always reporting the distribution and trial count.
- **Difficulty:** L.

**Claude Code Implementation Prompt (8.1–8.3)** — reference `skill.md §5/§11/§12`, `architecture.md §8`; single event clock; CPCV only (no k-fold); gates t>3.0 + DSR + PBO with stored trial_count; golden-master bit-for-bit; vectorized screen never decides go/no-go; square-root impact law in the cost model.

---

### PHASE 9 — Execution Engine + Broker Integration

**Priority:** High · **Effort:** L · **Risk:** High · **Blocking deps:** P8 (parity proven) · **Deliverable:** order lifecycle FSM with idempotency and crash recovery, behind the shared `ExecutionPort`.

#### Milestone 9.1 — Order lifecycle FSM + idempotency + reconciliation
- **Implementation Tasks:** **T1** order FSM **CREATED→VALIDATED→RISK_APPROVED→SUBMITTED→ACKED→PARTIALLY_FILLED→FILLED** with REJECTED/CANCELLED terminals → **T2** deterministic `client_order_id` idempotency → **T3** bounded exponential backoff + jitter → **T4** continuous reconciliation vs broker → **T5** crash recovery from event log with orphaned-order detection → **T6** algos (TWAP/VWAP/POV/IS, Almgren-Chriss) preferring **arrival-price/IS benchmarking** → **T7** tests incl. prediction/resolution idempotency style → **T8** docs.
- **Difficulty:** L.

#### Milestone 9.2 — Broker adapters (IB / Alpaca / CCXT)
- **Implementation Tasks:** **T1** adapters implement `ExecutionPort` (domain never imports adapter) → **T2** scoped, rotated, per-environment credentials via Vault → **T3** sandbox integration tests → **T4** slippage measured live vs model → **T5** docs.
- **Difficulty:** M.

**Claude Code Implementation Prompt (9.x)** — reference `architecture.md §10/§12`; adapters implement `ExecutionPort`; idempotent `client_order_id`; recover from the event log; every order still passes Risk.

---

### PHASE 10 — Paper Trading

> **SEQUENCING ADJUSTMENT, recorded 2026-08-25 at M-RUNTIME.1.** P10 and P11 are
> **blocked on external access, not on engineering**: both need a broker account
> and paid market data, which [ADR-0030](docs/adr/0030-zero-expenditure-until-profitability.md)
> sets a zero budget for. Everything downstream of P9.1 that needs neither was
> built first, in dependency order — the composed decision path
> (`qrp/execution/composition.py`), monitoring (`qrp/monitoring`), reporting
> (`qrp/reporting`, `qrp/analytics`) and the gates over all three.
>
> **P10.1 T1 is already satisfiable.** The composition wires the same
> `Strategy/Portfolio/Risk/ExecutionPort` objects and is parameterised by the
> port — structurally, since `.importlinter` contract 2 puts `execution` below
> `backtesting` and no backtest type is reachable from it. A paper adapter is the
> only missing piece, and it is the piece ADR-0030 blocks.
>
> **P10.1 T2 is partly satisfied.** `qrp/monitoring` implements every rule in
> `architecture.md §11.1` and records per row whether anything here **produces**
> the observation: three do, five do not, and two of those five are findings
> rather than gaps — see [monitoring](docs/monitoring.md). Performance and
> portfolio reporting is `qrp/reporting`; attribution is `qrp/analytics`.
>
> **M-RUNTIME.1 shipped four units**, each independently green: U1 the composed
> decision path, U2 monitoring, U3 reporting and attribution, U4 six new standing
> gates (M-GATE.9). The standing-gate count went **28 → 34**; none was removed,
> widened or weakened.


**Priority:** High · **Effort:** M · **Risk:** Med · **Blocking deps:** P9 · **Deliverable:** the same code path against a paper/sim broker, with monitoring — the mandatory stage before live.

#### Milestone 10.1 — Paper trading harness
- **Implementation Tasks:** **T1** wire the SAME `Strategy/Portfolio/Risk/ExecutionPort` to a paper adapter → **T2** performance/risk/portfolio monitoring → **T3** prove sequence diagram parity with live (`architecture.md §5.2`) → **T4** paper-trading gate in the promotion pipeline → **T5** docs.
- **Acceptance Criteria:** byte-identical domain path to backtest and live; live performance is evidence never proof (`skill.md §18`).
- **Difficulty:** M.

---

### PHASE 11 — Live Trading

**Priority:** High · **Effort:** L · **Risk:** Highest · **Blocking deps:** P10 · **Deliverable:** staged live deployment with four-eyes promotion and emergency shutdown.

#### Milestone 11.1 — Staged promotion + safety systems
- **Implementation Tasks:** **T1** staged CI/CD promotion research→paper→live (`skill.md §15`) → **T2** **four-eyes** approval for live promotion (Keycloak RBAC, separation of duties) → **T3** emergency shutdown/kill-switch integration → **T4** health checks + immutable hash-chained audit → **T5** small-size live start; pre-committed retirement criteria enforced → **T6** post-mortem after any breach (`skill.md §14`) → **T7** docs.
- **Failure Modes:** manual override abuse (only via documented kill switch; every intervention logged); limit widening intraday (forbidden).
- **Difficulty:** L.

**Claude Code Implementation Prompt (11.1)** — reference `skill.md §14/§15`, `architecture.md §14/§18`; four-eyes live promotion; kill switch is the only override; all interventions logged to a hash-chained audit.

---

### PHASE 12 — Prediction, Outcome Evaluation, Research Memory, ML, and Continuous Learning

**Priority:** Medium (build LAST) · **Effort:** XL · **Risk:** High · **Blocking deps:** P8 + P11 · **Deliverable:** the closed learning arc that "launches research automatically, deploys never" (`architecture.md §21`). **Every improvement passes the full validation gauntlet; production never modifies itself.**

#### Milestone 12.1 — Prediction Store + per-prediction immutable record (`skill.md §21`)
- **Implementation Tasks:** **T1** `prediction_history` schema (emit-timestamp, PIT feature-snapshot hash, model version, code commit, predicted prob/return, confidence) → **T2** write a prediction record for every signal → **T3** idempotent resolution → **T4** tests → **T5** docs.
- **Difficulty:** M.

#### Milestone 12.2 — Outcome Evaluation Engine (module 4.29)
- **Implementation Tasks:** **T1** `OutcomeEvaluationPort.resolve` (direction, timing, calibration, net-of-cost PnL, regime label, `promote_to_research` decided at resolution) → **T2** `AttributionPort.attribute` (SHAP with correlated-feature caveat; permutation/MDA under purged CV; ablation; Brinson/factor attribution) → **T3** `CalibrationPort.calibrate` (Brier + Murphy decomposition; reliability diagrams; ECE noted as not a proper scoring rule; Platt/isotonic) — **calibration matters more than accuracy because Kelly consumes probabilities** → **T4** `prediction_outcomes` schema → **T5** tests → **T6** docs.
- **Difficulty:** L.

#### Milestone 12.3 — Research Memory (module: `research_memory`, `architecture.md §22`)
- **Implementation Tasks:** **T1** symbolic, queryable, versioned store (PostgreSQL + pgvector, bitemporal quad-columns, GIN on statement/evidence_refs, HNSW on embedding) → **T2** preserve **negative results and retired strategies with evidence and reason** → **T3** feeds hypothesis generation; prevents re-running falsified experiments → **T4** `research_queue` (UNIQUE `dedup_key`, `trial_count_budget`) → **T5** tests → **T6** docs. (pgvector chosen over a dedicated vector DB at current corpus scale, `§22.8`.)
- **Difficulty:** L.

#### Milestone 12.4 — ML Platform: training, CPCV validation, MLflow aliases, drift as early-warning
- **Purpose:** Per MLflow docs, *"As of MLflow 2.9.0, Model Stages have been deprecated and will be removed in a future major release"*; promotion uses model-version **aliases** — assign a `champion` alias to the version serving production traffic and a `challenger` alias to the candidate.
- **Implementation Tasks:** **T1** feature store offline/online parity reused → **T2** training (triple-barrier labels, uniqueness weights, sequential bootstrap) → **T3** **default to parsimonious regularized linear baselines**; complex ML only if it beats them under purged CV (`skill.md §6`; Gu, Kelly & Xiu 2020) → **T4** validation pipeline reuses P8 CPCV/DSR/PBO → **T5** MLflow registry with **aliases `@champion`/`@challenger`** → **T6** drift detection as **early-warning only** → **T7** tests → **T8** docs.
- **Difficulty:** XL.

#### Milestone 12.5 — Drift/decay detection (`skill.md §19.1/§19.5`)
- **Implementation Tasks:** **T1** data vs concept vs label drift taxonomy → **T2** detectors: ADWIN, DDM/EDDM, Page-Hinkley/CUSUM, KSWIN, PSI (0.1/0.25 bands), KS/Wasserstein, BOCPD → **T3** **delayed-label problem**: supervised detectors (DDM/EDDM/ADWIN) require near-immediate labels and are inapplicable when financial labels take days-to-weeks; unsupervised P(X) monitoring + NannyML CBPE is only an early-warning proxy — and CBPE itself assumes no concept drift, so a true change in P(Y|X) cannot be confirmed from inputs alone (Bayram et al. 2022) — every signal `is_early_warning=True` → **T4** detectors tuned to **not be trigger-happy** (false alarms inflate trial count) → **T5** alpha-decay tests (Chow, CUSUM, Bai-Perron, SPRT, BOCPD; underwater duration ~1/S²) → **T6** `model_drift_history` schema (detector enum incl. `nannyml_cbpe`, `is_early_warning`) → **T7** docs.
- **Difficulty:** L.

#### Milestone 12.6 — Learning Loop + Governance Gate + orchestration
- **Purpose:** The hard, non-bypassable pipeline (`skill.md §19`): Prediction→Outcome→Attribution→Measurement→Drift→Research Experiment→Validation(CPCV/WF, DSR/PBO)→Paper→Governance Gate→Production Promotion. Temporal's durable execution is the right tool for the human-in-the-loop governance step: a workflow can `wait_condition()` for a signal for seconds-to-months while consuming no compute, and durable timers/signals survive worker restarts and deployments — the approval decision is stored in Event History and never lost.
- **Implementation Tasks:** **T1** `ResearchSchedulerPort.enqueue` (idempotent on `dedup_key`) — **launches research automatically, deploys never** → **T2** Dagster asset-lineage pipelines (primary — software-defined assets give lineage, caching, and observability) → **T3** Temporal durable governance workflow (human-in-the-loop approval with durable timers/signals; Airflow 3.x sanctioned alternative) → **T4** champion/challenger + shadow + canary + **armed rollback** → **T5** **independent reviewer organizationally separate from the proposer** (the SR 11-7 "effective challenge" principle); four-eyes; write immutable `validation_history` row (`dsr`/`pbo`/`t_stat`/`brier_score`/`trial_count`/`reviewer_id`) → **T6** the ONLY legal path Research→Production: Validation row → Governance Gate → alias→`@challenger`→shadow→canary→`@champion` (`architecture.md §18`) → **T7** **activate the anti-deployment CI test**: assert no `evaluation`/`learning`/`research_memory` package can write a registry alias → **T8** LLM-placement governance (propose-only) → **T9** docs.
- **Failure Modes:** self-modification (import-linter + anti-deployment test make it structurally impossible); trigger-happy retraining (detectors are early-warning only; governance gate required); chasing live PnL (optimize on validated OOS, never live).
- **Acceptance Criteria:** production never modifies itself; no LLM in validation/promotion/sizing/risk; every promotion has an independent reviewer + four-eyes + immutable validation row + armed rollback.
- **Difficulty:** XL (split across several sessions).

**Claude Code Implementation Prompt (12.6)** — reference `skill.md §18/§19`, `architecture.md §18/§21/§22`; the learning arc launches research automatically and deploys NEVER; Dagster for assets, Temporal for durable governance; independent reviewer + four-eyes; activate the anti-deployment test; import-linter keeps `evaluation`/`learning`/`research_memory` out of `strategies/risk/execution/live/paper`.

---

### PHASE 13 — Monitoring Platform + Future Expansion

**Priority:** Medium · **Effort:** L · **Risk:** Low · **Blocking deps:** P12 (research SLOs) · **Deliverable:** SLO-driven observability including continuous-research SLOs, plus documented expansion seams.

#### Milestone 13.1 — SLOs and dashboards
- **Implementation Tasks:** **T1** system SLO table with Warn/Page (market-data freshness, order-ack p99, broker connectivity, CPU/RAM, data-quality gap rate, model drift PSI 0.1/0.25, intraday drawdown) → **T2** **continuous-research SLOs** (prediction accuracy, calibration Brier/ECE, concept-drift CBPE, regime-detection latency, knowledge growth, research throughput, learning-queue depth/oldest-item age, challenger-vs-champion health) → **T3** Grafana/Prometheus/Loki dashboards → **T4** Perspective/Plotly/TradingView Lightweight Charts panels → **T5** docs.
- **Difficulty:** L.

#### Milestone 13.2 — Future-expansion seams
- **Implementation Tasks:** **T1** document seams for options/futures/crypto/forex, satellite/alt-data, distributed compute, GPU training, Kubernetes, autonomous research (as seams, not builds) → **T2** ADRs → **T3** service-extraction boundaries validated by import-linter.
- **Difficulty:** S.

---

### 2. Cross-Cutting Quality Gates (every milestone must pass)

- All tests pass · docs updated · architecture-compliance verified · lint passes · type-checking passes · logging implemented · no duplicate logic · dependency rules maintained (import-linter) · security reviewed · performance validated.
- **Domain gates:** leakage/look-ahead tests green · golden-master backtest reproduces bit-for-bit · import-linter contracts hold · **no order path bypasses the Risk Engine** · **the anti-deployment test passes** · as-of graph replay determinism · prediction-resolution idempotency.
- **Test-pyramid target:** a high-risk financial system skews toward more integration/E2E than a typical web app (a ~60/25/15 unit/integration/E2E split is a reasonable anchor), with property-based tests (Hypothesis) sitting inside the unit layer for every calculation and simulation/chaos tests wrapping the event engine and broker adapters.

### 3. Learning-Safety Lifecycle (structurally enforced from Phase 0)

```mermaid
graph LR
    O[Observe] --> C[Collect Data] --> S[Store Evidence] --> A[Analyze Outcomes]
    A --> D[Detect Drift early-warning] --> R[Launch Research auto]
    R --> V[Validate CPCV/DSR/PBO] --> PT[Paper Trade]
    PT --> G[Governance Gate + Four-Eyes]
    G --> P[Production Deployment armed rollback]
    P -.never self-modifies.-> O
```

The three enforcement mechanisms — present from the earliest phases, not retrofitted:
1. **Import-linter contracts (P0):** `evaluation`/`learning`/`research_memory` cannot be imported by `strategies`/`risk`/`execution`/`live`/`paper`.
2. **Anti-deployment CI test (created skipped in P0, activated in P12):** asserts no research-side package can write an MLflow alias.
3. **No-order-bypasses-Risk CI test (created skipped in P0, activated in P7):** asserts every order path invokes the Risk veto.

### 4. Contested Findings — how the roadmap hedges (from `skill.md` Register)
- **Online/continual learning safety (entry 6):** resolved conservatively — no online learning in production; all learning offline, validated, gated.
- **Do drift detectors add value net of false alarms (entry 7):** detectors are early-warning only and tuned against trigger-happiness; they enqueue research, never trigger deployment.
- **Alt-data/options/analyst/insider signals net of costs (entry 8):** admitted only through the 7-gate protocol (PIT→incremental IC/EV→capacity/cost→decay→redundancy→legal/ToS→vendor stability).
- **Knowledge-graph relationship stability (entry 9):** graph relationships carry evidence/confidence and are always read as-of; traded only after passing the same validation gauntlet.

## Recommendations

1. **Start now with P0 and do not write a single line of business logic until every import-linter contract and both guard tests exist.** The cheapest place to make self-modification structurally impossible is commit #1; retrofitting it later is the most likely way this platform fails its own constitution.
2. **Treat P8 (Backtesting + Scientific Validation) as the project's center of gravity.** Do not begin any ML or adaptive work (P12) until CPCV-only validation, the t>3.0/DSR/PBO gates, and bit-for-bit golden-master backtests are green. Benchmark that changes the plan: if the event-driven engine cannot reproduce a golden-master run bit-for-bit, stop and fix determinism before proceeding.
3. **Build Risk (P7) before Execution (P9), and Paper (P10) before Live (P11) — no exceptions.** The promotion gate to live is four-eyes + an immutable validation row + armed rollback. Threshold that changes staging: if slippage measured live diverges materially from the model, halt promotion and recalibrate the cost model.
4. **Keep `CLAUDE.md` under ~200 lines and refactor it whenever Claude Code repeats a mistake.** Externalize task-scoped reasoning into per-milestone prompt files so the constitution stays high-signal across sessions. Use implement→test→`/clear`→next-milestone rhythm.
5. **Adopt trunk-based development with short-lived branches, a merge queue, and conventional commits.** This suits a small, high-velocity, heavily-automated team and keeps CI the enforcement point for every quality gate; it is the branching model current practice favors precisely because it forces the strong test coverage this platform already requires.
6. **Revisit orchestration choice after P12.1:** Dagster for asset lineage is the default; introduce Temporal only for the durable, human-in-the-loop governance workflow. If governance workflows stay simple, defer Temporal to avoid operational overhead.

## Caveats

- **Effort estimates are ranges, not commitments.** Per the Cone of Uncertainty, concept-stage estimates can be off by up to 4× either way; treat all S/M/L/XL sizings as directional and re-estimate at the start of each phase. Public sources give no clean person-month figure for an event-driven backtester, risk engine, or CPCV harness — a genuine evidence gap, which is itself the reason to prefer ranges over points.
- **Vendor-sourced cost anchors carry mild "build-is-hard-so-buy" bias** (e.g., O/EMS + FIX integration quoted at 3–6 months per venue; internal platform teams quoted in the mid-seven-figures annually). Use them as order-of-magnitude context only.
- **Regulatory precedent is current, not static.** The roadmap invokes SR 11-7 (2011) as the model-risk precedent for "the production system never modifies itself"; its successor **SR 26-2 (effective April 17, 2026)** supersedes SR 11-7 and SR 21-8 but carries forward the same core principles of independent validation and "effective challenge" while adding explicit tailoring/materiality and (notably) placing generative/agentic AI outside its formal scope. The roadmap's governance design (independent reviewer, four-eyes, immutable validation records) satisfies both.
- **Apache AGE has documented Cypher/index limitations** at graph scale; the roadmap keeps Neo4j as a sanctioned escape hatch and treats the edge log (not AGE) as the source of truth so a projection swap does not lose data.
- **Drift detection under delayed labels is fundamentally limited:** no method can conclusively detect a change in P(Y|X) from inputs alone, so all such signals are early-warning proxies, never deployment triggers.
- **This roadmap is a plan, not a guarantee of edge.** Everything decays: McLean & Pontiff (*Journal of Finance* 2016, 71(1):5–32), studying 97 predictors, find portfolio returns are *"26% lower out-of-sample and 58% lower post-publication"* — an estimated 32% publication-driven decay. The platform's durable value is the disciplined process, not any single strategy.