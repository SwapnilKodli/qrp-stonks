# ARCHITECTURE.md — Institutional Quantitative Research Platform (QRP)

Master engineering blueprint. Binding companion to `skill.md` (the constitution). Where this document and `skill.md` conflict, `skill.md` wins. **Citation convention:** cross-document citations are prefixed — `skill.md §N` refers to the constitution; a bare `§N` always refers to this document.

---

## SECTION 1 — High-Level Vision

### 1.1 Why the platform exists
The QRP is a factory for **statistically repeatable inefficiencies with positive expected value net of all frictions** — brokerage, taxes, slippage, spread, liquidity, market impact, latency, sizing, risk, and behavioral error. It is not a trading bot, a strategy, or an indicator library. It is the industrialized pipeline that continuously **researches, evaluates, deploys, monitors, and retires** strategies while making the cardinal sins structurally impossible: look-ahead bias, data leakage, overfitting, and cost-blind backtests.

The core insight motivating the whole design: research-to-production skew and backtest overfitting destroy more institutional capital than bad ideas do. The literature is unambiguous. McLean & Pontiff, "Does Academic Research Destroy Stock Return Predictability?" (Journal of Finance, 2016, 71(1):5–31), studied 97 predictor variables and found that "Portfolio returns are 26% lower out-of-sample and 58% lower post-publication," an estimated "32% (58%–26%) lower return from publication-informed trading." Harvey, Liu & Zhu, "…and the Cross-Section of Expected Returns" (Review of Financial Studies, 2016, 29(1):5–68), catalogued "at least 316 factors" and concluded that "a newly discovered factor needs to clear a much higher hurdle, with a t-ratio greater than 3.0… we argue that most claimed research findings in financial economics are likely false" (versus the conventional t>2.0 cutoff). The architecture therefore treats *epistemic discipline as an engineering property*, not a cultural aspiration.

### 1.2 Primary objectives
1. **EV-first evaluation.** Every artifact is scored on expected value net of frictions, not CAGR or Sharpe alone.
2. **One execution abstraction** shared by backtest, paper, and live — the single most effective defense against research-to-production skew.
3. **Reproducibility by construction** — version code, data, models, configs, results, AND the trial count.
4. **Structural impossibility of look-ahead** via event-driven, point-in-time architecture.
5. **Independent Risk Engine with veto power**, never in the strategy code path.
6. **Continuous lifecycle** — strategies have pre-committed retirement criteria.

### 1.3 Core engineering philosophy
Clean Architecture + Domain-Driven Design + Hexagonal (ports/adapters) + SOLID, delivered as a **modular monolith** with seams pre-cut for selective extraction into services. Domain core (strategy, risk, portfolio, execution semantics) depends on nothing external; all I/O (brokers, data vendors, databases, queues) sits behind ports implemented by adapters.

### 1.4 Non-goals
- Not an HFT/co-located matching engine (sub-microsecond). We target mid-frequency (seconds-to-days) with a design that *permits* later latency specialization.
- Not a discretionary trading GUI.
- Not a data vendor or a brokerage.
- Not a "predict the price" system — prediction accuracy is secondary to net EV.

### 1.5 Design tradeoffs (stated honestly)
| Tradeoff | Choice | Cost accepted |
|---|---|---|
| Monolith vs microservices | Modular monolith first | Coarser independent scaling initially |
| Python productivity vs raw speed | Python control plane + Rust hot paths | Polyglot build complexity |
| Fidelity vs speed in backtest | Two-tier (vectorized screen + event-driven) | Maintaining two engines behind one contract |
| Feature store complexity vs skew safety | Lightweight offline/online store, not Tecton-scale | Some manual parity discipline |
| Flexibility vs safety | Risk Engine can veto researchers | Occasional false-positive vetoes |

---

## SECTION 2 — Technology Stack

Every recommendation includes rationale and honest tradeoffs. Licensing/cost flagged. Where sources disagree, both sides are given.

### 2.1 Programming language — **Python 3.12+ control plane, Rust for hot paths, C++ only where a mature library dictates**
Python owns research ergonomics and the scientific ecosystem. The GIL remains the constraint: Python 3.13's free-threaded ("no-GIL") build is real but **experimental and not production-default**; single-threaded code can run slightly slower and many C extensions are not yet thread-safe. We therefore do NOT rely on free-threading for correctness; we use it opportunistically and isolate CPU-bound parallelism via processes or Rust.

Rust is the recommended hot-path language (event loop, order book, matching simulation, market-data decoding) — memory- and thread-safe with zero-cost abstractions, exposed to Python via PyO3. This is the exact pattern NautilusTrader uses: a Rust-native deterministic event engine with Python as the control plane, achieving research-to-live parity. C++ is reserved for cases where a best-in-class library (e.g., certain vendor SDKs) mandates it. **Disagreement noted:** some shops prefer C++ for hot paths due to deeper talent pools and existing infra; Rust wins on safety and build reproducibility for a greenfield platform.

### 2.2 Backend framework — **FastAPI (async, Pydantic-native, OpenAPI)**
Async-first, automatic schema/validation via Pydantic, first-class OpenAPI. Alternatives: Litestar (faster in some benchmarks, smaller community), Flask (sync, dated). FastAPI's Pydantic integration doubles as our config/validation backbone.

### 2.3 Frontend — **React + TypeScript + Vite**, component lib TanStack Query + a design system
Rationale: largest talent pool, strong charting integrations. Dashboards are internal tools; we optimize for data density over aesthetics.

### 2.4 Relational database — **PostgreSQL 17**
The system-of-record for entities, configs, orders, experiments, audit. ACID, mature, extensible (JSONB, partitioning, logical replication). No serious contender for transactional correctness at this scale.

### 2.5 Time-series database — **split: ClickHouse for analytical bars/features at scale + ArcticDB (on S3/MinIO) for versioned research DataFrames**
This is the most contested choice; here is the evidence.
- **QuestDB** benchmarks (vendor, treat with caution) claim up to 4.8× faster ingestion and 27× faster last-point queries vs ClickHouse, while conceding ClickHouse is faster on large range/aggregation scans. Independent takes: ClickHouse wins for data-warehouse aggregation with ~10:1 compression; QuestDB for high-ingest real-time; TimescaleDB for PostgreSQL-ecosystem familiarity.
- **kdb+** is the HFT incumbent but proprietary with a DeWitt clause forbidding published benchmarks — a real procurement and reproducibility liability.
- **ArcticDB** (open-sourced by Man Group) is purpose-built by quants: serverless DataFrame store on object storage, bitemporal, versioned ("time travel"), Pandas-native, billions of rows. It maps directly to our reproducibility and point-in-time requirements.

**Decision:** ClickHouse for the high-volume analytical tier (tick→bar aggregation, feature scans); ArcticDB for versioned, point-in-time research datasets and model inputs. QuestDB is the sanctioned alternative if real-time ingestion becomes the bottleneck. We avoid kdb+ for licensing/benchmark-transparency reasons unless an HFT desk mandates it later.

### 2.6 Caching — **Redis (or Valkey)**
Redis for hot state, rate limits, online feature cache, pub/sub for intra-process fan-out. **Valkey** (the Linux Foundation fork after Redis's license change to RSALv2/SSPL) is the license-safe default; DragonflyDB is a drop-in with higher single-node throughput but a smaller track record. License risk is the deciding factor: we standardize on Valkey.

### 2.7 Message queue / streaming — **Redpanda (Kafka API) for the durable event log; NATS for lightweight control signals**
Kafka is the durability/replay standard; Redpanda is a Kafka-API-compatible C++ single-binary (no JVM, no ZooKeeper) with materially lower p99 tail latency and simpler ops. NATS gives sub-millisecond pub/sub for control-plane signals (kill-switch, health) where durability is secondary. **Tradeoff:** Kafka has the richer ecosystem; Redpanda trades ecosystem breadth for operational simplicity and latency, which suits a small quant team.

### 2.8 Object storage — **S3 (cloud) / MinIO (on-prem), Parquet + Arrow**
Immutable data lake for raw ticks, Parquet bar catalogs, model artifacts, backtest results. MinIO gives S3-API parity on-prem. Arrow is the zero-copy interchange format across Polars/DuckDB/ArcticDB/ClickHouse.

### 2.9 DataFrame engine — **Polars primary, pandas for legacy/interop, DuckDB for SQL-on-Parquet**
Polars (Rust, Arrow, multithreaded, lazy) beats pandas by roughly an order of magnitude on large ETL and avoids the GIL bottleneck; on small data (<1M rows) the two are comparable and pandas keeps ecosystem edge. DuckDB is the embedded OLAP engine for ad-hoc SQL over Parquet with excellent memory behavior. **Decision:** Polars for pipelines, pandas allowed at research boundaries, DuckDB for analyst SQL.

### 2.10 ML framework — **PyTorch primary; JAX sanctioned for research; scikit-learn/XGBoost/LightGBM for the mandatory linear/tree baselines**
Per `skill.md`, default to parsimonious regularized linear baselines and only adopt complex ML when it beats them under purged CV. PyTorch dominates production and ecosystem breadth; JAX leads raw XLA performance and functional composability but has narrower adoption and a steeper path to production. Multiple 2025 accounts describe teams starting in JAX and moving to PyTorch for ecosystem reasons. **Decision:** PyTorch is the default; JAX is permitted for specific research (e.g., massively vectorized simulation) behind the same model port.

### 2.11 Experiment tracking / model registry — **MLflow (self-hosted)**
MLflow is open-source (Apache 2.0), self-hostable for data residency, with a mature Model Registry and full lineage; promotion uses model-version **aliases** (`@champion`/`@challenger`) — registry *stages* are deprecated as of MLflow 2.9. Weights & Biases has a slicker UI and superior collaboration/visualization but is SaaS-first: CoreWeave (Nasdaq: CRWV) completed its acquisition of Weights & Biases on May 5, 2025 (announced March 4, 2025) in a deal valued at roughly $1.4 billion. For an institution requiring on-prem control and audit, MLflow's self-hosting and registry maturity win; W&B is the alternative if UX/collaboration dominates and data can leave the perimeter.

### 2.12 Configuration — **Pydantic Settings + Hydra**
Pydantic Settings for typed, validated, env-aware config objects; Hydra for hierarchical composition and experiment sweeps. Every config is content-hashed and bound to results (see §13).

### 2.13 Containerization / orchestration — **Docker; Kubernetes only at Phase 11+**
Docker for reproducible images from day one. Kubernetes deferred until distributed scale is justified — the monolith runs happily on a few large nodes first. Premature k8s is a classic over-engineering trap.

### 2.14 CI/CD — **GitHub Actions**
Matrix builds (Rust + Python), leakage tests as required gates, golden-master backtest regression, container publish. `uv` for fast, reproducible installs in CI.

### 2.15 Logging / monitoring / tracing — **OpenTelemetry + Prometheus + Grafana + Loki**
OTel for vendor-neutral traces/metrics; Prometheus for metrics TSDB; Grafana for dashboards; Loki for structured logs. Structured JSON logs everywhere (see §16).

### 2.16 Visualization / charting — **Plotly (research), TradingView Lightweight Charts (price UI), Perspective (streaming grids)**
Plotly for rich research plots; Lightweight Charts for fast financial candlestick UIs; Perspective for high-throughput streaming tables in the ops dashboard.

### 2.17 Secrets — **HashiCorp Vault**
Dynamic secrets, leasing, rotation, audit. Broker credentials and data-vendor keys never touch source or env files in plaintext.

### 2.18 AuthN/Z — **OIDC via Keycloak; OAuth2; RBAC**
Keycloak (self-hosted OIDC/SAML) for SSO and RBAC with separation of duties (§14).

### 2.19 Broker APIs — **Interactive Brokers (multi-asset), Alpaca (equities/paper), CCXT (crypto)**
All behind one `BrokerPort`. IBKR for breadth (equities, futures, options, FX); Alpaca for clean paper trading and equities; CCXT for unified crypto venue access. Tradier is a lightweight equities/options alternative.

### 2.20 Market data APIs — **Databento (tick/L2/L3), Polygon (flat-rate equities), Norgate (survivorship-free EOD), Refinitiv (enterprise reference)**
Databento is institutional-grade tick + full order book (CME/ICE/OPRA/equities) on metered or subscription pricing; note its 2025 shift of live data to subscription-only. Polygon (rebranded Massive in 2025) offers clean flat-rate equities. Norgate for survivorship-bias-free historical universes. Refinitiv for enterprise reference/corporate-actions data. All behind one `MarketDataPort`.

### 2.21 Testing — **pytest + Hypothesis + pytest-benchmark**
pytest core; Hypothesis for property-based tests (invariants, no-look-ahead); pytest-benchmark for performance regression.

### 2.22 Dependency management — **uv**
`uv` (Astral, Rust) is ~10–100× faster than Poetry for resolution/install, single binary, with lockfiles and Python-version management. Poetry remains the conservative alternative for pure library publishing. Note: Astral was subject to an acquisition announcement in 2026; uv is MIT/Apache-2.0 dual-licensed and forkable, mitigating vendor risk.

### 2.23 Formatting / linting / typing — **Ruff + mypy; import-linter for dependency rules**
Ruff (Rust) replaces black/isort/flake8 in one fast tool. mypy for static typing (strict on domain core). import-linter enforces the layer dependency contract in CI (§16).

### 2.24 Stack summary table
| Layer | Primary | Sanctioned alt | Deciding factor |
|---|---|---|---|
| Language | Python 3.12+/Rust | C++ | Safety + ecosystem |
| API | FastAPI | Litestar | Pydantic integration |
| RDBMS | PostgreSQL 17 | — | ACID system-of-record |
| TSDB | ClickHouse + ArcticDB | QuestDB / kdb+ | Analytics + versioning |
| Cache | Valkey | DragonflyDB | License safety |
| Streaming | Redpanda + NATS | Kafka | Latency + ops simplicity |
| Object store | S3/MinIO | — | Arrow/Parquet lake |
| DataFrame | Polars | pandas/DuckDB | Speed, no GIL |
| ML | PyTorch | JAX | Ecosystem |
| Tracking | MLflow | W&B | Self-host + registry |
| Config | Pydantic+Hydra | — | Validation + sweeps |
| Secrets | Vault | — | Rotation + audit |
| Auth | Keycloak/OIDC | Auth0 | Self-host RBAC |
| Pkg mgmt | uv | Poetry | Speed |
| Lint/type | Ruff/mypy | — | Speed + safety |

---

## SECTION 3 — Repository Structure

### 3.1 Directory tree
```
qrp/
├── core/              # domain primitives: Instrument, Order, Fill, Bar, Event, Money, Clock, ports
├── data/
│   ├── market/        # MarketDataPort + adapters (Databento, Polygon, IBKR)
│   ├── historical/    # point-in-time loaders, bitemporal reads, corporate actions
│   ├── realtime/      # streaming ingestion, gap detection
│   ├── cleaning/      # outlier, dedup, timezone, adjustment
│   └── validation/    # schema, freshness, leakage guards
├── features/          # feature engineering, fractional differentiation, info-driven bars, feature store client
├── strategies/        # rule-based, statistical, ML-backed strategies (pure, no I/O)
├── ml/                # training, validation (CPCV), inference, registry client, drift
├── portfolio/         # HRP, Ledoit-Wolf, Black-Litterman, vol targeting, fractional Kelly
├── risk/              # independent Risk Engine (veto), limits, CVaR, kill switch
├── execution/         # order lifecycle, algos (TWAP/VWAP/POV/IS/AC), broker adapters
├── backtesting/       # event-driven engine + vectorized screen (shared exec contract)
├── optimization/      # hyperparameter search, walk-forward orchestration
├── live/              # live runtime wiring
├── paper/             # paper runtime wiring
├── monitoring/        # health, SLOs, alerting, drift monitors
├── reporting/         # tearsheets, DSR/PBO reports, audit exports
├── dashboard/         # React/TS frontend + FastAPI BFF
├── analytics/         # performance attribution, TCA, factor analytics
├── experiment_tracking/ # MLflow integration, trial registry (counts every trial)
├── config/            # Hydra configs, Pydantic settings, risk profiles
├── tests/             # unit, integration, e2e, property, simulation, chaos, golden-master
├── scripts/           # ops/admin CLIs
├── docs/              # ADRs, runbooks, this file
├── assets/            # static
├── examples/          # example strategies/notebooks
├── intelligence/      # Market Intelligence Layer (§19) — sits BETWEEN data/ and features/
│   ├── news/          #   ingestion, dedup, dissemination-time stamping
│   ├── filings/       #   EDGAR submissions/XBRL/EFTS parsers, PIT acceptance-time logic
│   ├── macro/         #   FRED/ALFRED vintage adapters, economic calendar
│   ├── events/        #   NER, relation/event extraction, event typing
│   ├── entities/      #   entity resolution to CIK/LEI/FIGI (survivorship-safe)
│   ├── altdata/       #   alternative-data adapters + 7-gate admission harness
│   └── confidence/    #   per-artifact confidence estimation
├── knowledge/         # Knowledge Graph Engine (§20)
│   ├── graph/         #   bitemporal property-graph adapter (Apache AGE)
│   ├── edgelog/       #   append-only event-sourced edge log (system-of-record for edges)
│   └── queries/       #   as-of traversal library (asof mandatory, no "latest" default)
├── evaluation/        # Outcome Evaluation Engine (§21.1)
│   ├── attribution/   #   SHAP/MDA/ablation, Brinson/factor attribution
│   ├── calibration/   #   Brier/Murphy, reliability diagrams, Platt/isotonic
│   └── records/       #   structured learning-record assembler
├── learning/          # Learning & Research Engine (§21.2)
│   ├── drift/         #   ADWIN/DDM/PH/KSWIN/PSI/KS + NannyML CBPE/DLE wiring
│   ├── decay/         #   alpha-decay vs drawdown (Chow/CUSUM/Bai-Perron/SPRT)
│   ├── scheduler/     #   research-experiment queue (Dagster assets + Temporal governance)
│   └── hypotheses/    #   hypothesis generation from research memory (LLM-assisted, gated)
├── research_memory/   # Research Memory / Evidence Store (§7, §22)
│   ├── store/         #   symbolic, versioned knowledge base + pgvector semantic index
│   └── negatives/     #   retired strategies + falsified hypotheses (anti-forgetting)
└── rust/              # PyO3 crates: event engine, order book, decoders, intel_decoders
```

### 3.2 Dependency direction rules (enforced by import-linter)
Layers, innermost first. **Nothing imports outward.**
```mermaid
graph TD
    A[core: domain + ports] --> N[nothing internal]
    B[strategies] --> A
    C[portfolio] --> A
    D[risk] --> A
    E[features] --> A
    F[ml] --> A
    F --> E
    G[execution] --> A
    H[backtesting] --> A
    H --> G
    I[data adapters] --> A
    J[live/paper runtime] --> A
    J --> B
    J --> C
    J --> D
    J --> E
    J --> F
    J --> G
    J --> H
    J --> I
    K[dashboard/reporting/monitoring] --> J
```
Rules: (1) `core` imports nothing internal. (2) Domain layers (strategies/portfolio/risk/features) import only `core`. (3) `strategies` may NOT import `risk` or `execution` — risk is applied *around* strategies, never *by* them. (4) Adapters implement ports defined in `core`; the domain never imports an adapter. (5) No circular deps (CI-enforced). (6) `risk` is import-isolated from strategy code paths.

**Continuous-research packages (§18–§22) in the same import graph:**
```mermaid
flowchart TD
  CORE[core]
  DATA[data]
  INTEL[intelligence]
  KNOW[knowledge]
  FEAT[features]
  STRAT[strategies]
  RISK[risk]
  EXE[execution]
  EVAL[evaluation]
  LEARN[learning]
  RMEM[research_memory]

  INTEL --> CORE
  INTEL --> DATA
  KNOW --> CORE
  FEAT --> CORE
  FEAT -.reads as-of.-> INTEL
  FEAT -.reads as-of.-> KNOW
  EVAL --> CORE
  LEARN --> CORE
  RMEM --> CORE
  EVAL -.reads.-> RMEM
  LEARN -.reads.-> RMEM
  LEARN -.reads.-> EVAL

  STRAT -. FORBIDDEN .-x LEARN
  STRAT -. FORBIDDEN .-x EVAL
  STRAT -. FORBIDDEN .-x RMEM
  EXE   -. FORBIDDEN .-x LEARN
  RISK  -. FORBIDDEN .-x LEARN
```
Additional rules: (7) `intelligence` and `knowledge` import only `core` and `data`; domain layers read them **only** through `features` and **only** with an `asof` argument. (8) `evaluation`, `learning` and `research_memory` import only `core` (plus each other as shown) and **may not be imported by** `strategies`, `risk`, `execution`, `live`, or `paper` — this is the software encoding of `skill.md` §18 ("the production system never modifies itself directly"). (9) These prohibitions are enforced by import-linter in CI, not by convention.

---

## SECTION 4 — Core Modules

Each module: Purpose · Responsibilities · Inputs · Outputs · Interfaces · Dependencies · Failure Modes · Testing · Performance.

### 4.1 Market Data
- **Purpose:** unified access to real-time and historical market data.
- **Responsibilities:** subscribe, normalize to `core` types, timestamp with monotonic + exchange time.
- **Inputs:** vendor feeds. **Outputs:** normalized `Tick`/`Quote`/`Bar` events.
- **Interface:** `MarketDataPort.subscribe(symbols) -> AsyncIterator[MarketEvent]`; `get_history(symbol, start, end, asof) -> Frame`.
- **Dependencies:** core, adapters (Databento/Polygon/IBKR).
- **Failure modes:** feed disconnect, gaps, out-of-order, clock skew, silent staleness. Mitigation: gap detector, sequence numbers, freshness watchdog.
- **Testing:** adapter contract tests against recorded fixtures; property test: output monotonic in event time.
- **Performance:** Rust decoders; zero-copy Arrow; backpressure via bounded queues.

### 4.2 Historical Data
- **Purpose:** point-in-time-correct historical retrieval.
- **Responsibilities:** bitemporal reads (valid vs transaction time), survivorship-free universe reconstruction, corporate-action application as-of a date.
- **Interface:** `HistoricalPort.as_of(universe, date) -> PITFrame`.
- **Failure modes:** accidental use of restated data (look-ahead), missing delisted names. Mitigation: every query requires an `asof` param — no default "latest."
- **Testing:** golden PIT snapshots; leakage test that restated values never appear before their transaction time.

### 4.3 Real-Time Data
- **Purpose:** live ingestion into the event bus.
- **Responsibilities:** normalize, sequence, publish to Redpanda; detect gaps/staleness.
- **Failure modes:** burst overload, reconnect storms. Mitigation: bounded buffers, exponential backoff, replay from log.

### 4.4 Data Cleaning
- **Purpose:** deterministic, versioned cleaning.
- **Responsibilities:** dedup, outlier flag (not silent delete), tz normalization, split/dividend adjustment recorded as transformations.
- **Failure modes:** over-cleaning that erases real events. Mitigation: cleaning is append-only annotation, never in-place mutation; original retained.

### 4.5 Data Validation
- **Purpose:** gatekeeper before any data enters features.
- **Responsibilities:** schema checks, range/nullability, freshness, **leakage guards at module boundary** (timestamps of features ≤ decision time).
- **Interface:** `validate(frame, contract) -> Result`.
- **Testing:** property tests generating adversarial timestamps.

### 4.6 Feature Engineering
- **Purpose:** transform validated data into features with memory but stationarity.
- **Responsibilities:** fractional differentiation, information-driven bars (tick/volume/dollar), rolling stats, all timestamped at availability.
- **Failure modes:** look-ahead via centered windows or future-aligned labels. Mitigation: only causal transforms permitted; enforced by a `causal_only` contract checked in tests.

### 4.7 Strategy Engine
- **Purpose:** host strategies as pure functions of information available at time t.
- **Responsibilities:** consume events, emit `Signal` intents (side + optional conviction). No I/O, no risk, no sizing beyond conviction.
- **Interface:** `Strategy.on_event(event, state) -> list[Signal]`.
- **Dependencies:** core only.
- **Testing:** deterministic replay; property test: identical event stream → identical signals.

### 4.8 Signal Engine
- **Purpose:** combine/normalize raw strategy signals; apply meta-labeling (side from strategy, size from meta-model).
- **Responsibilities:** signal aggregation, decay, meta-labeling model application.
- **Interface:** `SignalEngine.resolve(signals, features) -> list[SizedIntent]`.

### 4.9 Portfolio Construction
- **Purpose:** turn sized intents into target weights.
- **Responsibilities:** HRP, Ledoit-Wolf shrinkage covariance, factor-model covariance, Black-Litterman for posterior expected returns (not final weights), volatility targeting, fractional Kelly (½ or ¼) with hard caps. Mean-variance optimization is explicitly disallowed as an error-maximizer.
- **Interface:** `PortfolioConstructor.target_weights(intents, cov, views) -> Weights`.
- **Failure modes:** ill-conditioned covariance. Mitigation: HRP requires no matrix inversion; shrinkage applied always.

### 4.10 Risk Engine (independent, veto)
- **Purpose:** the master constraint — survival dominates growth.
- **Responsibilities:** pre/in/post-trade checks; position/exposure/sector/correlation/volatility limits; drawdown controls; CVaR/ES (coherent, sub-additive) preferred over VaR; circuit breakers; kill switch.
- **Interface:** `RiskEngine.evaluate(proposed_orders, portfolio_state) -> Approval | Veto`.
- **Dependency rule:** strategies and portfolio NEVER import risk; the runtime routes every order through it.
- **Testing:** exhaustive limit tests; chaos tests that inject limit breaches; property test: no order path bypasses `evaluate`.

### 4.11 Execution Engine
- **Purpose:** implement orders against venues via the single execution abstraction.
- **Responsibilities:** order lifecycle FSM, algo selection (TWAP/VWAP/POV/IS/Almgren-Chriss), idempotency, retries, reconciliation.
- **Interface:** `ExecutionPort.submit(order) -> OrderAck`; identical contract used by backtest sim and live broker adapter.

### 4.12 Broker Integration
- **Purpose:** adapters behind `BrokerPort`.
- **Failure modes:** partial fills, rejects, disconnects, duplicate acks. Mitigation: client order IDs (idempotency), reconciliation loop, orphan detection.

### 4.13 Machine Learning
- **Purpose:** training/validation/inference under structural anti-leakage.
- **Responsibilities:** CPCV/purged-embargoed CV enforced by the validation harness; triple-barrier labeling; sample weighting by uniqueness.
- **Interface:** `ModelPort.fit(X,y,weights,cv)`, `ModelPort.predict(X) -> proba`.

### 4.14 Optimization
- **Purpose:** orchestrate walk-forward and parameter studies while **counting every trial** (needed for DSR/PBO).
- **Interface:** `Study.run(space) -> Trials` where Trials includes the exact trial count fed to Deflated Sharpe / PBO.

### 4.15 Hyperparameter Search
- **Purpose:** Optuna-based search bounded by CV harness; trial count logged to experiment tracker.
- **Failure modes:** silent multiple testing. Mitigation: trial count is a first-class, non-optional output.

### 4.16 Backtesting
- **Purpose:** realistic event-driven simulation sharing the execution contract (see §8).

### 4.17 Walk Forward Analysis
- **Purpose:** rolling/anchored out-of-sample validation; CPCV path generation.

### 4.18 Stress Testing
- **Purpose:** scenario/shock replay (2008, 2020, flash crashes), liquidity droughts.

### 4.19 Monte Carlo
- **Purpose:** bootstrap/synthetic-path resampling for return-distribution and risk-of-ruin estimation.

### 4.20 Paper Trading
- **Purpose:** live data, simulated fills, same runtime wiring as live.

### 4.21 Live Trading
- **Purpose:** production runtime; identical strategy/risk/portfolio code as backtest/paper.

### 4.22 Monitoring
- **Purpose:** SLOs, health, drift, PnL, data freshness (see §11).

### 4.23 Analytics
- **Purpose:** performance attribution, transaction cost analysis (arrival-price/IS benchmarking), factor exposure.

### 4.24 Visualization
- **Purpose:** research and ops plots (Plotly/Lightweight Charts/Perspective).

### 4.25 Reporting
- **Purpose:** tearsheets with DSR, PBO, drawdown, net-of-cost EV; immutable audit exports.

### 4.26 Experiment Tracking
- **Purpose:** MLflow-backed lineage binding code+data+config+model+results+trial count.

Append to the §4 module table, after 4.26 Experiment Tracking:

| # | Module | One-line purpose |
|---|--------|------------------|
| 4.27 | Market Intelligence Layer | Convert unstructured/alt data into PIT-stamped, entity-resolved intelligence artifacts (§19) |
| 4.28 | Knowledge Graph Engine | Bitemporal property graph of entity relationships, queried strictly as-of (§20) |
| 4.29 | Outcome Evaluation Engine | Track every prediction to resolution; emit structured learning records (§21.1) |
| 4.30 | Learning & Research Engine | Detect drift/decay; launch research automatically; deploy never (§21.2) |

Full specifications follow in §19–§21 using the fixed template (Purpose · Responsibilities · Inputs · Outputs · Interfaces · Dependencies · Failure Modes · Testing · Performance).

---

## SECTION 5 — Data Flow

### 5.1 Canonical pipeline (closed loop)
The terminal segment of the §5.1 canonical flowchart is preserved; the additions are the intelligence pre-stage between `MD` and `FE`, and the feedback arc from `PERF` back into research. The forward path `Strategy → Portfolio → Risk(VETO) → Execution` is **unchanged and byte-identical** to §5.2/§5.3.

```mermaid
flowchart LR
  MD[Market Data] --> CL[Cleaning]
  CL --> VAL[Validation/Leakage Guard]
  %% NEW intelligence pre-stage, PIT-stamped, upstream of features
  MD --> INTEL[Market Intelligence Layer]
  INTEL --> KG[(Knowledge Graph<br/>bitemporal)]
  INTEL --> VAL
  VAL --> ST[(Storage: ClickHouse/ArcticDB/S3)]
  ST --> FE[Feature Engineering]
  KG -. as-of read .-> FE
  FE --> STR[Strategy Engine]
  STR --> SIG[Signal Engine + Meta-label]
  SIG --> PC[Portfolio Construction]
  PC --> RISK{Risk Engine VETO}
  RISK -->|approved| EXE[Execution Engine]
  RISK -->|veto| LOG[(Audit Log)]
  EXE --> BRK[Broker/Sim]
  BRK --> CONF[Trade Confirmation]
  CONF --> PERF[Performance Tracking]
  PERF --> RDB[(Research DB)]

  %% ---- CLOSED-LOOP INTELLIGENCE CYCLE (research/learning planes only) ----
  SIG -.emit prediction.-> PRED[(Prediction Store)]
  CONF --> OEE[Outcome Evaluation Engine]
  PRED --> OEE
  OEE --> LREC[(Learning Records)]
  LREC --> RMEM[(Research Memory)]
  KG --> RMEM
  LREC --> LRE[Learning & Research Engine]
  LRE -->|launches, never deploys| RSCHED[Research Scheduler]
  RSCHED --> VP[Validation Pipeline<br/>CPCV/WF/DSR/PBO]
  VP -->|passes gates + governance| REG[(Model Registry MLflow)]
  VP -->|fails| RMEM
  REG -.four-eyes promotion.-> STR
```

The feedback arc is drawn with dotted "research/learning plane" edges deliberately: **no solid control edge runs from `LRE` back into the live path.** Promotion into `STR` occurs only through the Model Registry under the four-eyes governance gate (§14.2, §18).

### 5.2 Live sequence (shared execution abstraction)
```mermaid
sequenceDiagram
  participant Feed
  participant Strategy
  participant Portfolio
  participant Risk
  participant Exec as ExecutionPort
  participant Broker as LiveBrokerAdapter
  Feed->>Strategy: MarketEvent(t)
  Strategy->>Portfolio: Signal
  Portfolio->>Risk: ProposedOrders
  Risk-->>Portfolio: Approval/Veto
  Portfolio->>Exec: submit(order)
  Exec->>Broker: place(order, clientOrderId)
  Broker-->>Exec: Ack/Fill
  Exec-->>Portfolio: FillEvent
```

### 5.3 Backtest sequence (same contract, different adapter)
```mermaid
sequenceDiagram
  participant Replay as HistoricalReplay
  participant Strategy
  participant Portfolio
  participant Risk
  participant Exec as ExecutionPort
  participant Sim as SimBrokerAdapter
  Replay->>Strategy: MarketEvent(t)
  Strategy->>Portfolio: Signal
  Portfolio->>Risk: ProposedOrders
  Risk-->>Portfolio: Approval/Veto
  Portfolio->>Exec: submit(order)
  Exec->>Sim: place(order, clientOrderId)
  Sim-->>Exec: Ack/Fill (slippage,latency,queue)
  Exec-->>Portfolio: FillEvent
```
`Strategy`, `Portfolio`, `Risk`, and `ExecutionPort` are **byte-identical** across both paths; only the adapter behind `ExecutionPort` and the event source differ. This is the structural guarantee against research-to-production skew.

### 5.4 Learning-path sequence
Insert after §5.3. This is the sequence for a single prediction's life through the closed loop. The same `ExecutionPort` abstraction that appears in §5.2/§5.3 is reused verbatim; only the observation and research adapters are new.

```mermaid
sequenceDiagram
  participant SIG as Signal Engine
  participant PT as Prediction Tracker (svc)
  participant EXE as ExecutionPort
  participant OEE as Outcome Evaluation Engine
  participant KS as Knowledge Service
  participant LRE as Learning & Research Engine
  participant RSCHED as Research Scheduler
  participant VP as Validation Pipeline
  participant REG as Model Registry
  participant GOV as Governance Gate (four-eyes)

  SIG->>PT: record_prediction(pred_id, feature_snapshot_hash, p, conf, model_ver, code_commit, emit_ts)
  Note over PT: immutable append (prediction_history)
  SIG->>EXE: submit(order)  %% identical to live/backtest
  EXE-->>OEE: fill + confirmation (event log)
  Note over OEE: label matures days–weeks later (delayed-label problem)
  OEE->>PT: resolve(pred_id, realized_outcome, realized_ts, net_pnl)
  OEE->>OEE: attribution (SHAP/MDA), calibration (Brier/Murphy), regime label
  OEE->>KS: upsert_evidence(learning_record)  %% as-of, bitemporal
  LRE->>PT: poll unresolved/resolved deltas
  LRE->>LRE: drift (NannyML CBPE, ADWIN, PSI) + decay (CUSUM/SPRT)
  alt drift/decay above pre-committed threshold
    LRE->>RSCHED: enqueue_research(hypothesis, evidence_refs)
    RSCHED->>VP: run(CPCV + purge + embargo, DSR, PBO, t>3.0)
    VP-->>RSCHED: verdict + trial_count
    alt gates passed
      RSCHED->>GOV: request_promotion(candidate, evidence)
      GOV-->>REG: set alias @challenger (shadow → canary)
      Note over GOV,REG: independent reviewer; production model untouched
    else gates failed
      RSCHED->>KS: persist_negative_result(reason, evidence)
    end
  else within-tolerance
    LRE->>KS: log_observation(no_action)
  end
```

---

## SECTION 6 — Database Design

### 6.1 Split rationale
- **PostgreSQL** (system-of-record): entities, orders, signals, strategies, experiments, models, risk events, configs, audit — where ACID and relational integrity matter.
- **ClickHouse** (analytics): historical prices, indicators, features, metrics — high-volume append-only columnar.
- **ArcticDB** (versioned research): point-in-time DataFrames, model inputs, backtest snapshots — bitemporal and versioned.

### 6.2 Selected schemas (illustrative)
**historical_prices** (ClickHouse, partitioned by month, ordered by (symbol, ts)):
| col | type | note |
|---|---|---|
| symbol | LowCardinality(String) | |
| ts | DateTime64(9) | event time |
| open/high/low/close | Float64 | unadjusted |
| volume | Float64 | |
| adj_factor | Float64 | corporate-action factor |
| ingest_ts | DateTime64(9) | transaction time |
Retention: raw ticks 2y hot, then S3 cold; bars indefinite.

**orders** (Postgres, partitioned by day):
| col | type | note |
|---|---|---|
| order_id UUID PK | | |
| client_order_id | text UNIQUE | idempotency |
| strategy_id FK | | |
| symbol, side, qty, type, limit_px | | |
| state | enum | FSM state |
| created_at, updated_at | timestamptz | |
Indexes: (strategy_id, created_at), (state).

**trades**: fill_id PK, order_id FK, px, qty, fee, ts, venue.
**signals**: signal_id, strategy_id, symbol, side, conviction, feature_hash, ts, decision_ts.
**features**: (ClickHouse) feature_name, symbol, value, available_ts, computed_ts.
**strategies**: strategy_id, name, edge_rationale (mandatory text — WHY the edge exists), status, retirement_criteria (JSONB), created_at.
**experiments**: exp_id, code_hash, data_hash, config_hash, trial_count, created_at.
**models**: model_id, exp_id FK, artifact_uri, cv_scheme, dsr, pbo, stage.
**metrics**: (ClickHouse) run_id, metric, value, ts.
**backtests**: bt_id, strategy_id, config_hash, dsr, pbo, net_ev, max_dd, fills_uri.
**portfolio_snapshots**: snap_id, ts, weights JSONB, gross, net, var/cvar.
**risk_events**: event_id, ts, type, severity, detail JSONB, action_taken (immutable).
**logs**: (Loki) structured JSON.
**configurations**: config_hash PK, yaml, created_at (immutable, append-only).

### 6.3 Correctness properties
- **Point-in-time:** every historical read requires `asof`; restated values carry transaction time.
- **Bitemporal:** valid time (when true in the world) vs transaction time (when recorded) stored separately; enables "what did we know on date X."
- **Survivorship-free:** universes reconstructed from membership history including delisted names.
- **Corporate actions:** stored as factor transformations, applied as-of, never destructively.
- **Immutable audit:** orders/trades/risk_events/configs are append-only; corrections are new rows, never updates.
- **`asof` ≡ `decision_ts`:** on the live and backtest paths `asof` is bound to `decision_ts`; they are the same instant under two names, and no code path may set them independently.

### 6.4 Continuous-research schemas
Insert as §6.4 after §6.3. All schemas obey the §6.3 correctness properties: append-only, corrections are new rows, every historical read requires `asof`, and intelligence/graph artifacts carry `available_ts` distinct from `event_ts`.

#### Store-placement summary and justification

| Table | Store | Why here |
|-------|-------|----------|
| `prediction_history` | ClickHouse | Append-only, high-volume, immutable event stream — MergeTree's sweet spot; no updates |
| `prediction_outcomes` | ClickHouse | Delayed-label join partner to `prediction_history`; analytical scans over resolution windows |
| `research_memory` | PostgreSQL (+ pgvector) | System-of-record semantics, relational joins to strategies/experiments, semantic recall via pgvector |
| `knowledge_graph_nodes` | PostgreSQL / Apache AGE | Graph lives inside the existing system-of-record; bitemporal integrity under one transaction manager |
| `knowledge_graph_edges` | PostgreSQL / Apache AGE + edge-log | AGE as as-of materialization; append-only `edgelog` is the true bitemporal source |
| `feature_importance_history` | ClickHouse | Wide, high-volume per-prediction attribution vectors; columnar compression |
| `model_drift_history` | ClickHouse | Time-series of detector outputs; analytical dashboards |
| `event_impact_database` | PostgreSQL | Curated, relational, low-volume, joined into research and features |
| `research_queue` | PostgreSQL | Transactional job state with strong consistency; four-eyes gate needs ACID |
| `validation_history` | PostgreSQL | Immutable lineage record bound to code/data/config hashes and trial_count |

#### `prediction_history` (ClickHouse, MergeTree)

| Column | Type | Notes |
|--------|------|-------|
| prediction_id | UUID | deterministic from (model_ver, feature_snapshot_hash, emit_ts) |
| emit_ts | DateTime64(6) | when the prediction was emitted (decision_ts) |
| model_version | LowCardinality(String) | MLflow model version |
| code_commit | FixedString(40) | git SHA bound to the run |
| config_hash | FixedString(64) | content hash (§13) |
| feature_snapshot_hash | FixedString(64) | hash of the PIT feature vector actually used |
| instrument_id | UInt64 | FIGI-keyed security master id |
| predicted_prob | Float64 | model probability (calibration input) |
| predicted_return | Float64 | expected return, net-of-cost basis |
| confidence | Float64 | model self-confidence |
| horizon_s | UInt32 | intended holding horizon |
| regime_label | LowCardinality(String) | regime at emit time |

```
ENGINE = MergeTree
PARTITION BY toYYYYMM(emit_ts)
ORDER BY (model_version, instrument_id, emit_ts)
TTL emit_ts + INTERVAL 10 YEAR
```
- **ORDER BY (model_version, instrument_id, emit_ts)** — the dominant access pattern is "all predictions for a model on an instrument over a window" (calibration, decay). The sparse primary key on this tuple prunes granules aggressively.
- **PARTITION BY month** — keeps partition count bounded (ClickHouse guidance is to keep partition cardinality under ~1000 and avoid per-day partitioning over multi-year retention); enables atomic partition drop at the retention edge.
- No updates: outcomes are joined from `prediction_outcomes`, never written back (immutability).

#### `prediction_outcomes` (ClickHouse, MergeTree)

| Column | Type | Notes |
|--------|------|-------|
| prediction_id | UUID | FK-by-value to `prediction_history` |
| realized_ts | DateTime64(6) | when the label matured (days–weeks after emit) |
| realized_return | Float64 | net-of-cost realized |
| direction_correct | UInt8 | boolean |
| timing_error_s | Int32 | signed timing miss |
| net_pnl | Float64 | attributed PnL |
| brier_contribution | Float64 | calibration contribution |
| regime_at_resolution | LowCardinality(String) | may differ from emit regime |
| revised_flag | UInt8 | outcome revised (e.g., restated fundamentals) |
| promote_to_research | UInt8 | decided at resolution, not emission (`skill.md` §21) |

```
ENGINE = MergeTree
PARTITION BY toYYYYMM(realized_ts)
ORDER BY (prediction_id, realized_ts)
TTL realized_ts + INTERVAL 10 YEAR
```
- **ORDER BY (prediction_id, realized_ts)** — supports the delayed-label join to `prediction_history` and time-ordered outcome revisions. `revised_flag` + a new row (never an in-place edit) preserves the §6.3 append-only law.

#### `research_memory` (PostgreSQL + pgvector)

| Column | Type | Index | Rationale |
|--------|------|-------|-----------|
| memory_id | BIGINT GENERATED ALWAYS AS IDENTITY | PK btree | surrogate key |
| kind | TEXT | btree | 'relationship'\|'pattern'\|'macro_event'\|'negative_result'\|'retired_strategy' |
| subject_entity | BIGINT | btree | FK to security master / KG node |
| statement | JSONB | GIN | symbolic claim payload; GIN for containment queries |
| confidence | DOUBLE PRECISION | — | posterior confidence |
| evidence_refs | BIGINT[] | GIN | array of experiment/validation ids; GIN for `&&` overlap |
| embedding | vector(1024) | HNSW | semantic recall of prior analogous experiments |
| valid_from / valid_to | TIMESTAMPTZ | btree (valid_from) | valid-time (bitemporal) |
| tx_from / tx_to | TIMESTAMPTZ | btree (tx_from) | transaction-time (bitemporal) |
| retired_reason | TEXT | — | mandatory for retired strategies/negatives |

- **GIN on `statement` and `evidence_refs`** — hypothesis generation asks "what do we already believe about X?" and "which experiments touched Y?"; both are containment/overlap queries GIN accelerates.
- **HNSW on `embedding`** — semantic dedup of hypotheses prevents re-running falsified experiments (skill.md §22). pgvector is chosen over a dedicated vector DB: at expected corpus size the coupling to relational evidence and single-transaction consistency outweighs a separate service (see §22.8).
- Bitemporal quad-columns implement valid-time vs transaction-time; corrections append new rows and close the prior `tx_to`.

#### `knowledge_graph_nodes` (PostgreSQL / Apache AGE)

| Column | Type | Index | Rationale |
|--------|------|-------|-----------|
| node_id | BIGINT | PK btree | canonical internal id |
| node_type | TEXT | btree | company\|sector\|commodity\|currency\|rate\|macro_indicator\|news_event |
| figi / lei / cik | TEXT | btree each (partial, NOT NULL) | deterministic entity resolution keys |
| props | JSONB (agtype) | GIN | AGE stores properties as agtype; GIN as per AGE FAQ |
| valid_from/valid_to, tx_from/tx_to | TIMESTAMPTZ | btree | bitemporal |

#### `knowledge_graph_edges` (append-only edge-log + AGE projection)

`edgelog.kg_edge_events` (PostgreSQL, append-only — the bitemporal source of truth):

| Column | Type | Index | Rationale |
|--------|------|-------|-----------|
| event_id | BIGINT IDENTITY | PK btree | monotonic |
| src_node_id / dst_node_id | BIGINT | btree each | traversal endpoints |
| edge_type | TEXT | btree | supplier\|customer\|competitor\|partner\|owns\|indexed_in\|exposed_to |
| op | TEXT | — | 'assert'\|'retract' (edges are asserted/retracted, never deleted) |
| weight | DOUBLE PRECISION | — | revenue-dependency / relevance |
| source | TEXT | btree | 'factset_revere'\|'bloomberg_splc'\|'edgar'\|'derived' |
| event_ts | TIMESTAMPTZ | brin | when the relationship became true in the world (valid-time) |
| available_ts | TIMESTAMPTZ | brin | when the platform could have known it (leakage guard) |
| tx_ts | TIMESTAMPTZ | brin | when recorded (transaction-time) |

- **BRIN on the three timestamps** — the edge log is append-mostly and time-correlated; BRIN gives near-free range pruning for as-of reconstruction without btree bloat.
- **`available_ts` is mandatory and distinct from `event_ts`** — a supply-chain edge disclosed in a 10-K becomes knowable only at the filing's *dissemination* time, not its period-of-report. Backtests query the AGE projection materialized `asof available_ts <= decision_ts`; otherwise look-ahead enters through the graph.
- AGE holds only the **as-of materialization** for fast Cypher traversal; the edge-log is authoritative and replayable.

#### `feature_importance_history` (ClickHouse, MergeTree)

| Column | Type | Notes |
|--------|------|-------|
| prediction_id | UUID | join key |
| model_version | LowCardinality(String) | |
| feature_name | LowCardinality(String) | |
| shap_value | Float64 | correlated-feature caveat flagged in metadata |
| mda_value | Nullable(Float64) | permutation importance under purged CV |
| computed_ts | DateTime64(3) | |

```
ENGINE = MergeTree
PARTITION BY toYYYYMM(computed_ts)
ORDER BY (model_version, feature_name, prediction_id)
```
- **ORDER BY (model_version, feature_name, prediction_id)** — attribution dashboards scan "importance of feature F for model M over time"; LowCardinality on names compresses hard.

#### `model_drift_history` (ClickHouse, MergeTree)

| Column | Type | Notes |
|--------|------|-------|
| detector | LowCardinality(String) | 'psi'\|'ks'\|'wasserstein'\|'adwin'\|'ddm'\|'eddm'\|'page_hinkley'\|'kswin'\|'bocpd'\|'nannyml_cbpe' |
| model_version | LowCardinality(String) | |
| feature_name | LowCardinality(String) | nullable for model-level detectors |
| statistic | Float64 | detector output |
| band | LowCardinality(String) | 'ok'\|'warn'\|'page' (PSI 0.1/0.25 per §11) |
| is_early_warning | UInt8 | 1 = advisory only, never a production trigger |
| computed_ts | DateTime64(3) | |

```
ENGINE = MergeTree
PARTITION BY toYYYYMM(computed_ts)
ORDER BY (model_version, detector, computed_ts)
```

#### `event_impact_database` (PostgreSQL)

| Column | Type | Index | Rationale |
|--------|------|-------|-----------|
| event_id | BIGINT IDENTITY | PK | |
| event_type | TEXT | btree | earnings\|guidance\|cb_decision\|macro_release\|analyst_change\|insider_txn |
| entity_id | BIGINT | btree | KG node / instrument |
| event_ts | TIMESTAMPTZ | btree | world-time |
| available_ts | TIMESTAMPTZ | btree | dissemination-time (leakage guard) |
| observed_impact | JSONB | GIN | measured EV/IC contribution by horizon |
| evidence_refs | BIGINT[] | GIN | supporting experiments |

#### `research_queue` (PostgreSQL)

| Column | Type | Index | Rationale |
|--------|------|-------|-----------|
| job_id | BIGINT IDENTITY | PK | |
| hypothesis_id | BIGINT | btree | FK to research_memory |
| state | TEXT | btree | queued\|running\|validating\|shadow\|canary\|promoted\|rejected |
| priority | INT | btree | drift/decay severity-weighted |
| dedup_key | TEXT | UNIQUE btree | prevents re-running falsified experiments (idempotency) |
| trial_count_budget | INT | — | pre-committed; guards multiple-testing inflation |
| created_ts / updated_ts | TIMESTAMPTZ | btree | |

- **UNIQUE on `dedup_key`** — the anti-forgetting invariant: a hypothesis already falsified in `research_memory` cannot re-enter the queue, and every enqueue increments the recorded trial count.

#### `validation_history` (PostgreSQL, immutable)

| Column | Type | Index | Rationale |
|--------|------|-------|-----------|
| validation_id | BIGINT IDENTITY | PK | |
| candidate_model | TEXT | btree | |
| code_commit / data_hash / config_hash | TEXT | btree each | full reproducibility lineage |
| method | TEXT | — | 'cpcv'\|'walk_forward' |
| dsr | DOUBLE PRECISION | — | Deflated Sharpe |
| pbo | DOUBLE PRECISION | — | Probability of Backtest Overfitting |
| t_stat | DOUBLE PRECISION | — | gate t > 3.0 |
| brier_score | DOUBLE PRECISION | — | calibration gate (`skill.md` §19.4); ECE advisory only |
| trial_count | INT | — | mandatory (§6.2 parity) |
| verdict | TEXT | btree | pass\|fail |
| reviewer_id | TEXT | btree | independent reviewer (four-eyes) |
| created_ts | TIMESTAMPTZ | btree | |

- Rows are **append-only**; a re-validation is a new row referencing the same `candidate_model`. This is the auditable spine of the governance gate.

---

## SECTION 7 — Machine Learning Architecture

The training/serving spine (`RAW → FS → TRN → VAL → REG → INF → DRIFT → RB`) is wrapped by the closed learning loop and its stores. Nothing in the loop writes to production; promotion happens only via governed alias reassignment (§18).

```mermaid
flowchart TD
  RAW[(Validated Data)] --> FS[Feature Store: offline+online parity]
  FS --> TRN[Training Pipeline]
  TRN --> VAL[Validation: CPCV + purge + embargo]
  VAL --> REG[Model Registry MLflow<br/>aliases: @champion/@challenger]
  REG --> INF[Inference Pipeline online]
  INF --> DRIFT[Drift Detection<br/>early-warning only]

  %% ---- NEW closed-loop components ----
  INF --> PRED[(Prediction Store)]
  PRED --> OUT[(Outcome Store)]
  OUT --> EVID[(Evidence Store)]
  KG[(Knowledge Graph)] --> EVID
  EVID --> RMEM[(Research Memory)]
  DRIFT --> LQ[[Learning Queue]]
  OUT --> LQ
  LQ --> RSCHED[Research Scheduler]
  RSCHED --> RETRAIN[[Retraining Queue]]
  RETRAIN --> TRN
  RSCHED --> SVP[Validation Pipeline<br/>CPCV/WF/DSR/PBO/t>3.0]
  SVP --> MCE[Model Comparison Engine<br/>shadow/canary/interleaving]
  MCE -->|four-eyes| REG
  SVP -->|fail| RMEM
  DRIFT -->|drift| REG
  REG --> RBK[Rollback]
```

- **Feature Store:** offline (ClickHouse/ArcticDB) and online (Valkey) computed by the **same transformation code** to guarantee train/serve parity. **Disagreement noted:** heavyweight stores may be overkill — Tecton (the leading commercial real-time feature store, based on a ~$900M 2022 valuation) was acquired by Databricks in August 2025 and folded into its Agent Bricks offering, prompting many teams outside the Databricks ecosystem to reconsider; Feast or a lightweight in-house store suffices for a single team. We build a minimal parity-guaranteeing store, not a Tecton clone.
- **Training Pipeline:** triple-barrier labels; sample weights by label uniqueness; sequential bootstrapping.
- **Validation Pipeline:** Combinatorial Purged Cross-Validation with purging and embargo is **structurally enforced** — standard k-fold is not available in the API. CPCV generates many backtest paths, enabling PBO estimation. It applies the identical DSR, PBO and t > 3.0 gates defined in §8, whether the candidate came from a human researcher or from the learning loop.
- **Inference Pipeline:** online features served from Valkey; predictions logged for monitoring.
- **Model Registry/Versioning:** MLflow aliases (`@champion`/`@challenger`); every model bound to code/data/config hashes and trial count.
- **Concept Drift Detection:** population stability index, feature-distribution tests, performance decay monitors; automatic flag → retrain or retire.
- **Online Learning:** permitted only behind the same validation gates; never bypasses CPCV backtest before promotion.
- **Model Monitoring / Rollback:** shadow deployment, canary, one-click rollback to the prior registry alias.
- **Prediction Store / Outcome Store** — the immutable `prediction_history` / `prediction_outcomes` pair (§6.4). The delayed-label join is first-class: outcomes arrive days-to-weeks after emission, so the store is designed for late, out-of-order resolution, never in-place update.
- **Evidence Store** — the durable substrate feeding `Research Memory`; binds each learning record to its PIT feature-snapshot hash, model version, code commit, and attribution vector.
- **Research Memory** — symbolic, versioned, queryable (PostgreSQL + pgvector), holding relationships, patterns, negatives, and retired strategies with their retirement reason. Motivated by catastrophic forgetting; prevents re-running falsified experiments.
- **Learning Queue / Retraining Queue** — the Learning Queue holds drift/decay signals awaiting triage; the Retraining Queue holds *approved* research jobs. Drift detectors are **early-warning producers only** — they populate the Learning Queue and never trigger a production change.
- **Model Comparison Engine** — champion/challenger via MLflow **aliases**. Registry *stages* are deprecated since MLflow 2.9; the supported mechanism is model-version aliases such as `@champion`/`@challenger`, applied with `client.set_registered_model_alias(...)` and referenced in URIs as `models:/<name>@champion`. Promotion is a governed alias reassignment, not a redeploy, and it supports shadow deployment, canary, and interleaving.
- **Research Scheduler** — orchestrates reproducible, auditable research jobs (§21.3, §22). Online learning remains permitted only behind these same gates.

> **Disagreements flagged.** The heavyweight-feature-store debate is unresolved; we keep the offline/online parity discipline but avoid a dedicated feature-store product. Separately, whether unsupervised P(X) drift detection is actionable in finance at all is contested — see `skill.md` Contested-Findings Register entry 7, and §21.2 for how the platform contains it.

---

## SECTION 8 — Backtesting Architecture

### 8.1 Two-tier design
1. **Vectorized fast screen** — Polars/NumPy, coarse costs, for rapid hypothesis triage. NEVER used for go/no-go.
2. **Event-driven high-fidelity engine** — Rust core, nanosecond clock, models slippage, latency, spread, partial fills, market impact, fees, taxes (configurable), order-queue position, liquidity, corporate actions. This is the only engine whose results feed DSR/PBO gates.

They relate through the **shared execution contract**: the fast screen filters the space; survivors go to the event-driven engine which shares the exact `ExecutionPort` used live.

### 8.2 Cost/impact modeling
- **Market impact:** square-root law `I ≈ Y·σ·√(Q/V)` (temporary impact exponent ≈ 0.5), plus linear permanent impact per Almgren-Chriss.
- **Execution benchmark:** arrival-price / implementation shortfall preferred over VWAP/TWAP because those benchmarks are self-influenceable.
- **Slippage/latency/queue:** configurable models; queue-position simulation for limit orders.

### 8.3 Structural impossibility of look-ahead
- Single monotonic event clock; a component can only read events with `ts ≤ now`.
- Historical reads require `asof`; no "latest" default.
- Features carry `available_ts`; validation rejects any feature with `available_ts > decision_ts`.
- The engine physically delivers data in time order; there is no API to peek forward.
- Intelligence artifacts and knowledge-graph edges carry `available_ts`; the graph exposes no "latest" read, so market context is resolved strictly as-of the decision date.

### 8.4 Validation stack
Walk-forward (rolling + anchored), CPCV paths, benchmark comparison, Monte Carlo resampling, stress scenarios. Go/no-go gates: **t-stat hurdle for new factors (t > 3.0 per Harvey/Liu/Zhu), Deflated Sharpe Ratio, and PBO** must pass, with post-publication alpha-decay assumptions (McLean & Pontiff) applied.

---

## SECTION 9 — Risk Engine

### 9.1 Independence
The Risk Engine is a separate module with veto authority, invoked by the runtime around every order. Strategies cannot import or disable it.

### 9.2 Controls
| Control | Pre-trade | In-trade | Post-trade |
|---|---|---|---|
| Position limits | ✓ | ✓ | ✓ |
| Exposure/gross-net limits | ✓ | ✓ | ✓ |
| Sector limits | ✓ | | ✓ |
| Correlation limits | ✓ | | ✓ |
| Volatility limits / vol targeting | ✓ | ✓ | ✓ |
| Drawdown controls | | ✓ | ✓ |
| Circuit breakers | | ✓ | |
| CVaR/ES budget | ✓ | ✓ | ✓ |
| Fractional Kelly + hard caps | ✓ | | |
| ATR-based sizing | ✓ | | |

CVaR/Expected Shortfall is the primary tail measure because it is coherent and sub-additive (Artzner et al.; Rockafellar & Uryasev); VaR is reported but not used as the binding constraint since it violates sub-additivity and can penalize diversification (it can report a diversified portfolio as riskier than a concentrated one).

### 9.3 Kill-switch state machine
```mermaid
stateDiagram-v2
  [*] --> NORMAL
  NORMAL --> DEGRADED: soft limit breach
  DEGRADED --> NORMAL: recovered
  DEGRADED --> HALT_NEW: hard limit / drawdown
  HALT_NEW --> FLATTEN: circuit breaker
  FLATTEN --> SHUTDOWN: emergency
  HALT_NEW --> NORMAL: manual documented reset
  SHUTDOWN --> [*]
```
No manual overrides except the documented kill switch; every transition is logged immutably. Retirement criteria are fixed pre-deployment.

---

## SECTION 10 — Execution System

### 10.1 Order lifecycle FSM
```mermaid
stateDiagram-v2
  [*] --> CREATED
  CREATED --> VALIDATED
  VALIDATED --> RISK_APPROVED
  RISK_APPROVED --> SUBMITTED
  SUBMITTED --> ACKED
  ACKED --> PARTIALLY_FILLED
  PARTIALLY_FILLED --> FILLED
  ACKED --> FILLED
  SUBMITTED --> REJECTED
  ACKED --> CANCELLED
  PARTIALLY_FILLED --> CANCELLED
  VALIDATED --> VETOED
  RISK_APPROVED --> VETOED
  FILLED --> [*]
  REJECTED --> [*]
  CANCELLED --> [*]
  VETOED --> [*]
```

**`VETOED` is our refusal; `REJECTED` is the venue's.** Added by
[ADR-0010](docs/adr/0010-order-fsm-missing-edges.md), ratified 2026-08-04. §9
gives the Risk Engine veto authority *before* submission, and this diagram places
`RISK_APPROVED` between `VALIDATED` and `SUBMITTED` — so an order can be
validated, presented to Risk, refused, and left with nowhere legal to go. Both
new edges close that.

They are deliberately **not** routed to `REJECTED`. Conflating the two would
permanently destroy the ability to measure veto rate as a query over order state
rather than a join against `risk_events`, on a platform whose central claim (§9,
`skill.md` §10) is that the risk veto is independent and auditable. A `REJECTED`
order says the venue declined; a `VETOED` order says *we* did. Those are
different facts with different owners, and transaction-cost and capacity analysis
both need to tell them apart.

`VETOED` is terminal and has no outgoing transitions.

### 10.2 Reliability
- **Idempotency:** deterministic `client_order_id`; duplicate submits are no-ops.
- **Retry logic:** bounded exponential backoff with jitter; only idempotent operations retried.
- **Order validation:** price/qty/notional/tick-size checks pre-submit.
- **Algos:** TWAP, VWAP, POV, Implementation Shortfall, Almgren-Chriss optimal schedule.
- **Trade confirmation & reconciliation:** continuous reconciliation of internal vs broker state.
- **Recovery:** crash recovery from the event log; orphaned-order detection; broker-disconnect handling with safe re-sync before resuming.

---

## SECTION 11 — Monitoring

### 11.1 SLOs and thresholds (illustrative)
| Signal | SLO | Warn | Page |
|---|---|---|---|
| Market-data freshness | <2s | >5s | >15s |
| Order ack latency | p99 <250ms | >500ms | >2s |
| Broker connectivity | 99.9% | 1 drop | repeated drops |
| System CPU | <70% | >85% | >95% |
| RAM | <75% | >85% | >95% |
| Data-quality gap rate | ~0 | any gap | sustained gaps |
| Model drift (PSI) | <0.1 | 0.1–0.25 | >0.25 |
| Intraday drawdown | within budget | 50% of limit | at limit |

### 11.2 Dashboards
System health, latency, market-data quality, broker connectivity, portfolio health, PnL, risk metrics (CVaR, exposures), drift, data freshness — Grafana over Prometheus/Loki, streaming grids via Perspective.

### 11.3 Escalation
Warn → on-call channel; Page → on-call engineer; Risk breach → auto kill-switch transition + immediate page + immutable risk_event. Runbooks in `docs/`.

### 11.4 Continuous-research SLOs
Append to the §11.1 SLO table. Same format; Warn and Page thresholds.

| Metric | Warn | Page | Notes |
|--------|------|------|-------|
| Prediction accuracy (rolling directional hit-rate) | < baseline − 3σ | < baseline − 5σ | vs pre-committed baseline per model |
| Calibration (Brier / ECE) | ECE > 0.05 | ECE > 0.10 | ECE advisory (not a proper score); Brier is the gate metric |
| Concept drift (NannyML CBPE est. perf. drop) | −5% | −10% | performance *estimate* under delayed labels; advisory |
| Regime detection latency | > 2 bars | > 5 bars | bars at strategy frequency |
| Knowledge growth (net validated edges/week) | < 50% of trailing median | 0 for 2 weeks | stall implies ingestion or resolution failure |
| Research throughput (validated experiments/week) | < 50% of plan | 0 for 1 week | detects a stalled learning loop |
| Learning-queue depth | > 200 | > 1000 | backlog implies triage starvation |
| Learning-queue oldest item age | > 7 d | > 21 d | delayed-label-aware; stale signals decay in value |
| Model health (challenger-vs-champion shadow delta) | challenger −2% | champion drawdown breach | shadow-only; never auto-promotes |

All breaches emit immutable `risk_events` (§11.3) and may transition the kill-switch (§9.3) **only** for live-trading metrics; research-plane breaches page the research on-call and never touch live capital.

---

## SECTION 12 — Testing Strategy

### 12.1 Pyramid & coverage
- Unit (fast, majority) → Integration → E2E → specialized. Domain-core coverage requirement: high (strategy/risk/execution logic near-exhaustive); adapters covered by contract tests.

### 12.2 Test types
- **Unit:** pure domain logic.
- **Integration:** module pairs (features↔validation, portfolio↔risk).
- **E2E:** full backtest and paper runs.
- **Property-based (Hypothesis):** invariants — determinism, monotonic event time, no order bypasses risk.
- **Simulation:** synthetic markets, adversarial fills.
- **Performance:** pytest-benchmark regression budgets on hot paths.
- **Regression / golden-master:** a locked reference backtest whose net EV/DSR/PBO must reproduce bit-for-bit; any drift fails CI.
- **Chaos:** inject broker disconnects, feed gaps, limit breaches, clock skew.
- **Leakage/look-ahead tests (required gate):** assert no feature `available_ts > decision_ts`; assert CPCV purge/embargo removes overlaps; assert restated data never visible pre-transaction-time; assert no knowledge-graph edge with `available_ts > asof` appears in any as-of read.
- **Continuous-research gates (required):** as-of graph replay determinism; prediction-resolution idempotency and order-independence; and the **anti-deployment test** asserting no research-side package contains a code path that writes a registry alias.

### 12.3 What keeps these gates honest

The gates enumerated above state *what* must be enforced. **`governance.md` §8 — the standing verification disciplines — states how a gate is proved to enforce anything at all**, and is the governing reference for every gate in this section.

The distinction is not academic here. During P0 M0.1 two dependency contracts reported `KEPT` while enforcing nothing, because an import-linter `layers` delimiter had been inverted (`:` permits sibling imports; `|` forbids them). A passing gate is evidence that no violation exists today; it is **not** evidence that the gate would catch one. `governance.md` §8.1 therefore requires every gate to be *observed to fail on a known-bad input* before it is trusted, which is what the contract mutation gate (`tests/architecture/test_contract_mutations.py`, ADR-0005) does for §3.2's contracts.

Two meta-checks guard the gate set itself:

- **`tests/architecture/test_gate_integrity.py`** — asserts every standing gate is still invoked by CI, still blocking (no `continue-on-error`, no `if: false`), that every §3.2 contract still has a mutation case, and that the two pre-authored guards of §12.2 remain *collected* rather than deleted. It carries real probes for the lint and type gates and declares, in-module, the gates whose firing it does **not** probe.
- **`scripts/check_tier_gating.py`** — blocks a change to a boundary file that ships without a ratified Tier 3+ ADR (`governance.md` §4.2).

Weakening, skipping or removing any gate in this section is a Tier 4 act under `governance.md` §8.10, never a routine cleanup. See ADR-0018.

---

## SECTION 13 — Configuration System

- **Layering:** defaults → environment profile (dev/paper/live) → strategy config → risk profile → runtime overrides, composed by Hydra.
- **Validation:** every config is a typed Pydantic model; invalid configs fail fast at load.
- **Secrets:** never in config files; referenced by Vault path, injected at runtime.
- **Versioning & binding:** each resolved config is content-hashed; the hash is stored on every experiment/backtest/order lineage record so results are reproducible from the exact config.
- **Categories:** env vars, profiles, strategy configs, broker configs, risk profiles, ML configs, secrets.

---

## SECTION 14 — Security

### 14.1 Threat model (summary)
Assets: broker credentials, data-vendor keys, model IP, order flow. Threats: credential theft, insider misuse, tampered audit, data exfiltration, unauthorized order submission. Principle: least privilege everywhere; separation of duties between research, risk, and execution roles.

### 14.2 Controls
- **AuthN:** OIDC via Keycloak, SSO, MFA.
- **AuthZ:** RBAC — e.g., researchers cannot deploy live; only risk role can alter risk profiles; only ops can flip kill switch; four-eyes for live promotion.
- **Secrets:** Vault dynamic secrets, leasing, rotation.
- **Audit logging:** immutable, append-only, tamper-evident (hash-chained); every intervention logged.
- **Encryption:** TLS in transit; encryption at rest for DBs and object storage; broker keys encrypted and access-scoped.
- **API keys / broker creds:** scoped, rotated, never in source; separate credentials per environment.

---

## SECTION 15 — Development Roadmap

Each phase: Objectives · Deliverables · Dependencies · Acceptance Criteria · Testing.

**Phase 1 — Foundation.** Objectives: repo, core domain types, ports, CI, config, logging. Deliverables: `core`, import-linter rules, CI with lint/type/test gates. Dependencies: none. Acceptance: dependency rules enforced; golden CI green. Testing: unit + architecture tests.

**Phase 2 — Historical Data.** Objectives: PIT/bitemporal store, corporate actions, survivorship-free universes. Deliverables: ClickHouse+ArcticDB loaders, `asof` API. Dependencies: P1. Acceptance: PIT queries pass leakage tests. Testing: golden PIT snapshots.

**Phase 3 — Backtesting.** Objectives: event-driven engine + vectorized screen sharing exec contract. Deliverables: Rust event core, cost/impact models. Dependencies: P2. Acceptance: golden-master backtest reproducible; no look-ahead provable. Testing: leakage, golden-master, property.

**Phase 4 — Risk Engine.** Objectives: independent veto, limits, CVaR, kill switch. Deliverables: `risk` module + FSM. Dependencies: P1. Acceptance: no order path bypasses risk (property test). Testing: chaos + exhaustive limits.

**Phase 5 — Portfolio Engine.** Objectives: HRP, shrinkage, Black-Litterman, vol targeting, fractional Kelly. Deliverables: `portfolio`. Dependencies: P4. Acceptance: singular-covariance handled; MVO absent. Testing: numerical + property.

**Phase 6 — Execution.** Objectives: lifecycle FSM, algos, idempotency, reconciliation. Deliverables: `execution` + sim/broker adapters. Dependencies: P3,P4. Acceptance: crash recovery + orphan detection verified. Testing: chaos + integration.

**Phase 7 — Machine Learning.** Objectives: CPCV harness, triple-barrier, meta-labeling, registry. Deliverables: `ml`, MLflow. Dependencies: P2,P3. Acceptance: standard k-fold impossible via API; DSR/PBO computed. Testing: leakage + validation.

**Phase 8 — Optimization.** Objectives: walk-forward + HPO with trial counting. Deliverables: `optimization`. Dependencies: P3,P7. Acceptance: trial count bound to results. Testing: reproducibility.

**Phase 9 — Paper Trading.** Objectives: live data + sim fills, same runtime. Deliverables: `paper`. Dependencies: P6. Acceptance: parity with backtest contract. Testing: E2E.

**Phase 10 — Live Trading.** Objectives: production runtime, four-eyes promotion. Deliverables: `live`. Dependencies: P9. Acceptance: identical code path to paper; kill switch verified. Testing: chaos + DR drill.

**Phase 11 — Monitoring.** Objectives: SLOs, alerting, drift, dashboards. Deliverables: `monitoring`. Dependencies: P10. Acceptance: alerts fire in chaos drills. Testing: synthetic incidents.

**Phase 12 — Continuous Research.** Objectives: automated discovery loop, retirement automation, LLM-assisted research seams. Deliverables: research orchestration; modules 4.27–4.30 (Market Intelligence, Knowledge Graph, Outcome Evaluation, Learning & Research) and the six continuous-research services of §22. Dependencies: all. Acceptance: strategies auto-retire on pre-committed criteria. Testing: end-to-end lifecycle.

---

## SECTION 16 — Coding Standards

- **Module boundaries:** enforced by import-linter; domain core import-free; adapters behind ports.
- **Naming:** explicit, domain-language (Ubiquitous Language from DDD); no abbreviations in public APIs.
- **Logging:** structured JSON via OpenTelemetry; every log carries run_id, config_hash, correlation_id; no PII/secrets.
- **Error handling:** typed exceptions at boundaries; fail-fast in domain; retries only for idempotent I/O; never swallow.
- **Documentation:** docstrings + ADRs in `docs/` for every significant decision.
- **Dependency rules:** no circular imports; layer contract in CI.
- **Testing requirements:** leakage tests and golden-master required to merge anything touching data/backtest.
- **Performance guidelines:** profile before optimizing; hot paths in Rust; vectorize with Polars/NumPy; avoid per-row Python loops.
- **Memory:** Arrow zero-copy; streaming over materialization; bounded queues.
- **Thread safety / async / GIL:** asyncio for I/O concurrency; processes or Rust for CPU parallelism (do not assume free-threaded Python is production-ready); shared mutable state guarded or eliminated; reach for Rust/C++ when profiling shows Python is the bottleneck on a latency-critical path.

---

## SECTION 17 — Future Expansion

Design seams that admit new capability without rewrites.

| Capability | Enabling seam |
|---|---|
| Options | `Instrument` abstraction + payoff/greeks module behind existing ports |
| Futures | roll/calendar logic in `data`; margin in `risk` |
| Crypto | CCXT adapter behind `BrokerPort`/`MarketDataPort` |
| Forex | new adapters; multi-currency `Money` already in core |
| Multi-broker | multiple `BrokerPort` adapters + smart order router |
| HFT | Rust hot-path already isolated; add co-lo adapters, kernel-bypass |
| Distributed computing | modular monolith → extract services along existing module boundaries (strangler) |
| GPU acceleration | ML behind `ModelPort`; RAPIDS/PyTorch CUDA drop-in |
| Alternative data | new `MarketDataPort`/validation adapters; feature store ingests |
| LLM-assisted research | research orchestration layer; LLM proposes, CPCV/DSR/PBO gates dispose |
| Autonomous strategy discovery | optimization + experiment tracking already count trials; add generator behind same gates |
| Cloud deployment | Docker images already reproducible; add IaC |
| Kubernetes | deferred to Phase 11+; containers ready |
| Multi-hop causal graph reasoning | `knowledge/` edge-log + AGE projection already bitemporal |
| Cross-asset intelligence transfer | `intelligence/entities` canonical FIGI/LEI mapping |
| Autonomous hypothesis generation at scale | `learning/hypotheses` LLM adapter behind the §18 Research-plane gate |
| Graph-store migration (AGE → Neo4j/Memgraph) | `KnowledgeGraphPort` isolates the engine choice |

The unifying principle: **new asset classes, venues, models, and data sources enter through ports; the domain core and the anti-leakage/risk/exec guarantees never change.**

---

## SECTION 18 — The Five Independent Planes

The continuous-research architecture is organized as **five planes with hard process boundaries, distinct data-access rights, and an explicit promotion gate between them.** This is the structural realization of `skill.md` §18: the platform improves indefinitely, yet the production trading system never modifies itself. Improvement is monotone in *knowledge*, not in parameters; live performance is evidence, never proof; every learned change passes the §8 statistical framework before it can reach production.

```mermaid
flowchart LR
  subgraph INF[1 · Inference Plane]
    I1[Live/Paper Signal + Execution]
  end
  subgraph LRN[2 · Learning Plane]
    L1[Outcome Evaluation + Drift/Decay]
  end
  subgraph RES[3 · Research Plane]
    R1[Hypothesis Gen + Experiment Design + Training]
  end
  subgraph VAL[4 · Validation Plane]
    V1[CPCV/WF · DSR · PBO · t>3.0]
  end
  subgraph DEP[5 · Deployment Plane]
    D1[Governance Gate + Registry Aliases]
  end

  INF -- immutable predictions/outcomes --> LRN
  LRN -- learning records/evidence --> RES
  RES -- candidate models --> VAL
  VAL -- passing candidates --> DEP
  DEP -- four-eyes alias promotion --> INF

  INF -. NEVER writes models .-x DEP
  LRN -. NEVER deploys .-x INF
  RES -. NEVER touches live capital .-x INF
```

The Validation *Pipeline* is the component (§7); the Validation *Plane* below is the process boundary that hosts it.

### 18.1 Plane rights matrix — may read · may write · may NOT

| Plane | May READ | May WRITE | May NOT |
|-------|----------|-----------|---------|
| **1 · Inference** | production model (`@champion`), online feature store, PIT market/intelligence data as-of `decision_ts` | orders, `prediction_history`, fills, audit log | modify any model; read research-side packages; disable Risk Engine |
| **2 · Learning** | `prediction_*`, `feature_importance_history`, `model_drift_history`, Research Memory | learning records, drift/decay stats, Learning Queue, negative results | write to any model or registry alias; place orders; read live broker credentials |
| **3 · Research** | Research Memory, Evidence Store, KG as-of, ArcticDB versioned research frames | experiments, candidate models, `research_queue`, Retraining Queue | touch live capital; read live order flow in real time; promote a model |
| **4 · Validation** | candidate model + frozen datasets bound to hashes | `validation_history` (immutable), verdicts, trial counts, calibration verdicts | design its own experiments (separation of duties); promote a model itself |
| **5 · Deployment** | validation verdicts, governance approvals | registry alias reassignments (`@challenger`→`@champion`), rollback | approve its own proposals; bypass four-eyes; write model weights directly |

`intelligence/` and `knowledge/` are **shared read-only substrate, not a plane.** They are written only by ingestion and read as-of by both the Inference and Research planes; neither plane may write back to them.

### 18.2 Process boundaries and promotion gate

- Each plane runs as a **separate process group** with its own service account, secrets scope (Vault, §14), and network policy. The Inference plane's credentials cannot read research stores; research credentials cannot reach a live broker.
- The **only** legal path from Research → Production is: Validation plane writes an immutable `validation_history` row (pass, with DSR/PBO/t-stat/trial_count) → Deployment plane's Governance Gate requires an **independent reviewer, organizationally separate from the proposer** and **four-eyes** (§14.2) → alias moves to `@challenger` → shadow → canary → `@champion`. One-click armed rollback (§7) reverts the alias.
- **Regulatory grounding.** This encodes the "effective challenge" principle of interagency model-risk guidance. The original Fed/OCC guidance SR 11-7 (issued April 4, 2011; OCC Bulletin 2011-12) was superseded on April 17, 2026 by **SR 26-2 / OCC Bulletin 2026-13**, issued jointly by the Federal Reserve, OCC, and FDIC. SR 26-2 modernizes the framework and emphasizes the *quality* of the challenge over strict structural separation from model developers; we retain organizational separation of the reviewer as the conservative implementation because it is the cleanest way to guarantee challenge quality in an autonomous loop. The point stands under both regimes: detectors and research **launch** work; they never **deploy** it.

---

## SECTION 19 — Market Intelligence Layer (Module 4.27)

**Purpose.** Convert unstructured and alternative data — news, earnings, SEC filings, macro releases, economic-calendar events, analyst/insider actions — into structured, entity-resolved, point-in-time intelligence artifacts consumable by `features/` and the Knowledge Graph. It sits **between Market Data and Feature Engineering** in the pipeline (§5.1) and is bound by the platform's PIT law: every artifact carries `available_ts` (when the platform could first have known it) distinct from `event_ts` (when it became true in the world). The governing question for any datum is `skill.md` §20's — "does this information historically improve expected value?" — not "is this bullish?"

**Responsibilities.**
- News ingestion, syndication dedup, and **dissemination-time** stamping.
- Earnings and SEC-filing parsing (EDGAR submissions, XBRL `companyfacts`/`companyconcept`/`frames`, EFTS full-text search).
- Macroeconomic ingestion with **vintage** correctness (ALFRED), economic-calendar and central-bank release/embargo handling.
- Event extraction: NER, relation extraction, event typing.
- Entity resolution to permanent identifiers (CIK, LEI, FIGI, CUSIP) with survivorship-safe, time-valid mappings.
- Per-artifact confidence estimation and historical-evidence retrieval.
- Runs the §20 knowledge-graph writes and the `skill.md` §20 7-gate admission protocol (PIT integrity → incremental IC/EV over the existing feature set → capacity vs cost → decay → redundancy → legal/ToS → vendor stability) for any new data source.

**Inputs.** Commercial news/analytics feeds (RavenPack / Bigdata.com; LSEG/Refinitiv News Analytics; Benzinga); open feeds (GDELT, Common Crawl News); SEC EDGAR APIs; FRED/ALFRED; supply-chain feeds (FactSet Revere, Bloomberg SPLC); the security master.

**Outputs.** PIT-stamped intelligence artifacts (`event_impact_database`, KG node/edge assertions), each with `event_ts`, `available_ts`, source, confidence, and entity ids; feature-ready as-of views for `features/`.

**Interfaces (ports in `intelligence/ports.py`, implemented by adapters; domain never imports an adapter):**
```python
class IntelligencePort(Protocol):
    def artifacts_asof(self, universe: list[InstrumentId], asof: Timestamp,
                       kinds: set[ArtifactKind]) -> ArrowTable: ...
        # MUST reject any artifact whose available_ts > asof (leakage guard)

class EventExtractionPort(Protocol):
    def extract(self, doc: RawDocument) -> list[Event]: ...   # NER + relation + typing

class EntityResolverPort(Protocol):
    def resolve(self, mention: str, asof: Timestamp) -> ResolvedEntity | Unresolved: ...
        # deterministic (LEI/CIK/FIGI/CUSIP) -> probabilistic -> embedding; precision > recall
```

**Dependencies.** `core` (domain primitives, ports), `data` (raw feeds), Rust `intel_decoders` (XBRL/news hot path). Writes to `knowledge/` via `KnowledgeGraphPort`. Imported by domain **only** through `features/` with a mandatory `asof`.

**Failure Modes.**
- **Timestamp-integrity hazard.** Publication vs ingestion vs dissemination time must not be conflated. For SEC filings the platform distinguishes the submissions-API `acceptanceDateTime` (the exact accept timestamp, to the second, ET) from `filingDate` (the legal filing date) from `reportDate`/`period` (the fiscal period the document covers — **never** an availability time). Per SEC.gov, "Indexes incorporating the current business day's filings are updated nightly starting about 10:00 p.m., ET; the process is usually completed within a few hours," and "Some filing submissions that begin after 5:30 p.m. ET—or 10:00 p.m. for Ownership forms 3, 4, 5—will be disseminated the next business day." Accordingly `available_ts` is set to the earliest *public dissemination* time: the acceptance time when accepted at/before 5:30 p.m. ET, otherwise ≈6:00 a.m. ET the next business day for most forms, with Forms 3/4/5 (and listed MEF forms) the same-day-to-10 p.m. exception. Violations are rejected by the leakage guard.
- **Macro revision look-ahead.** Using revised macro values is look-ahead. Each ALFRED observation carries `realtime_start`, `realtime_end`, and `date`, so the exact value known on a past date can be reconstructed; the adapter defaults to first-release-as-of, and a "latest" read is a hard error, mirroring §6.3's no-`latest`-default law.
- **Syndicated-news duplication** inflates apparent signal; dedup by content hash + near-duplicate clustering before any feature emission.
- **Entity mis-resolution** poisons every downstream join; a false-positive match is worse than a miss, so the resolver is tuned for precision and emits `Unresolved` rather than guess.
- **Vendor/ToS and stability risk** (see §19.1) — an admitted source that later changes licensing must be quarantined without breaking the pipeline.

**Testing.** Golden-master extraction fixtures; property-based tests (Hypothesis) asserting `available_ts >= event_ts` for every artifact and that no artifact with `available_ts > asof` is ever returned; entity-resolution precision/recall harness against a labelled identifier set; ALFRED vintage regression (reconstruct the exact value known on a past date); dedup recall tests on known syndication chains. Required leakage test to merge (§16).

**Performance.** Batch backfill throughput dominated by XBRL parse (Rust crate). Streaming news path target: dissemination-stamp and entity-resolve within seconds of receipt (mid-frequency, not HFT). EDGAR access respects the SEC fair-access limit of **10 requests/second per IP** (in force since July 27, 2021; exceeding it triggers a temporary block lifted automatically after ~10 minutes) with a mandatory descriptive `User-Agent`, local caching, and bulk-file use.

### 19.1 Data-source selection (2025–2026 status, honest tradeoffs)

- **News/NLP.** RavenPack's **Bigdata.com** is the leading commercial option, with entity resolution over a large business-entity knowledge graph. On **December 1, 2025** RavenPack announced a strategic partnership with the Financial Times "that includes an investment from FT Ventures and a landmark content licensing agreement," integrating the FT's premium feed and a "historical archive dating back to 2012, fully licensed for GenAI" — materially expanding its licensed corpus. LSEG/Refinitiv News Analytics and Benzinga are alternatives. **GDELT** and Common Crawl News are the open baselines for coverage and backtest breadth. We treat commercial analytics as *convenience*, not ground truth, and re-derive `available_ts` ourselves.
- **SEC filings.** EDGAR APIs are free, keyless, and authoritative; the binding constraints are the 10 req/s fair-access limit, the `User-Agent` requirement, and the acceptance/filing/period timestamp distinctions above. Amendments and restatements are handled bitemporally (a restatement is a new row with a later `tx_ts`, never a destructive overwrite).
- **Macro.** FRED for latest, **ALFRED for vintage** — mandatory for PIT correctness.
- **Supply chain.** FactSet Revere (relationships back to 2003; direct vs reverse disclosure) and Bloomberg SPLC are the institutional sources; both are noisy and their edges must be dated at disclosure time. Relationship edges are unstable and are modelled as assert/retract events (§6.4), never as current-state truth.
- **Entity identifiers.** OpenFIGI (MIT-licensed, free) is the canonical symbology anchor; GLEIF LEI and SEC CIK provide issuer-level keys; CUSIP carries licensing constraints. The resolver is a three-stage cascade: deterministic on standard ids → probabilistic string similarity → embedding-based for subsidiary/parent linking.

---

## SECTION 20 — Knowledge Graph Engine (Module 4.28)

> **AMENDED 2026-08-12 — ADR-0021, ratified by Founder (S. Kodli), Tier 4.**
> **The as-of projection is SQL. Apache AGE is installed as an exploration tool
> and is NOT load-bearing.**
>
> Where the text below describes the projection as Apache AGE, read: an indexed
> **SQL** projection over the append-only edge log, in the same PostgreSQL 17
> instance. AGE remains installed for Cypher exploration; **nothing in the
> platform may depend on it.**
>
> **The measured basis.** A 2-hop as-of traversal over a recursive CTE took
> **0.95 ms** median at 100k nodes / 1M edges. Apache AGE took **39.27 ms** at
> **one-hundredth** that scale — roughly 40× slower on 1/100th the data. The
> §20 performance target of sub-100 ms 2-hop traversals is met by the SQL path by
> two orders of magnitude and was not met by AGE at any tested scale.
>
> **This amendment does not authorise `edgelog.kg_edge_events`.** Under
> `governance.md` §4.2.2 a schema named inside a ratified architecture section
> still requires its own Tier 3 record, on the ADR-0012 precedent. M3.3 carries
> that prerequisite.
>
> The AGE-specific failure mode recorded below — Cypher incompleteness, index
> bypass, no default indexes — is **why** this amendment exists, and is retained
> as the evidence rather than deleted.

**Purpose.** Maintain a reusable, bitemporally-versioned property graph of relationships among companies, sectors, commodities, currencies, interest rates, earnings, suppliers, customers, macro indicators, and news events — so that any consumer (features, research, backtest) can query market context **as of a decision date**, never the latest graph. This is the structural defence against look-ahead entering through the graph.

**Responsibilities.**
- Ingest relationship assertions/retractions from the Market Intelligence Layer into an append-only edge log.
- Materialize an as-of property-graph projection for fast traversal.
- Serve `asof`-mandatory traversal queries (n-hop context, exposure paths, peer sets).
- Preserve full bitemporal history (valid-time and transaction-time) for audit and reproducibility.

**Inputs.** Edge assertions from `intelligence/` (supply chain, ownership, index membership, sector), each carrying `event_ts`, `available_ts`, source, weight.

**Outputs.** As-of subgraphs and context features; bitemporal edge history; graph-derived features exposed to `features/` with a mandatory `asof`.

**Interfaces (ports in `knowledge/ports.py`):**
```python
class KnowledgeGraphPort(Protocol):
    def neighbors_asof(self, node: NodeId, edge_types: set[EdgeType],
                       asof: Timestamp, max_hops: int = 1) -> Subgraph: ...
        # resolves against available_ts <= asof; NO "latest" overload exists
    def paths_asof(self, src: NodeId, dst: NodeId, asof: Timestamp) -> list[Path]: ...

class EdgeLogPort(Protocol):
    def assert_edge(self, e: EdgeAssertion) -> EventId: ...    # append-only
    def retract_edge(self, e: EdgeRetraction) -> EventId: ...  # logical, never physical delete
    def replay_asof(self, asof: Timestamp, tx_asof: Timestamp | None) -> GraphSnapshot: ...
```

**Dependencies.** `core`; the append-only `edgelog` (system-of-record) and the Apache AGE projection (query accelerator). No dependency on any live-trading package.

**Failure Modes.**
- **Look-ahead through the graph.** The single largest hazard. Mitigated structurally: `KnowledgeGraphPort` has *no* "latest" method; every read requires `asof`, and the projection filters `available_ts <= asof`. The AGE projection is treated as a cache — if it and the edge log disagree, the edge log wins and the projection is rebuilt.
- **Cypher incompleteness / index bypass in AGE.** Apache AGE does not support some openCypher constructs (e.g. `MERGE … ON CREATE/ON MATCH SET`, `datetime()`), variable-length path queries can bypass indexes entirely, and by AGE's own documentation "By default, Apache AGE doesn't create indexes for newly created graphs." Mitigation: hot traversals are expressed as native SQL over `agtype` with explicit GIN/btree indexes (AGE stores properties as agtype and supports BTree/Hash/GIN like a JSONB column); Cypher is used for exploratory work only. This is a flagged tradeoff, not a silent assumption.
- **Relationship instability.** Edges churn; treating a stale edge as current is a data-quality defect. Assert/retract semantics with `available_ts` dating contain it.
- **Projection/edge-log divergence** on crash — recovered by deterministic replay from the edge log.

**Testing.** As-of replay determinism (rebuild the graph as known on date D and byte-compare); property-based tests that no edge with `available_ts > asof` appears in any `*_asof` result; bitemporal correction tests (a late restatement changes `tx`-time views but not the historical `available_ts` view); performance tests on n-hop traversals with and without indexes.

**Performance.** Target sub-100 ms 2-hop as-of traversals on the indexed SQL path for the liquid universe; batch replay throughput sufficient to rebuild the full graph nightly. The graph is co-located in the existing PostgreSQL 17, avoiding a network hop.

### 20.1 Graph-store selection (2025–2026, decision + tradeoffs)

**Decision (SUPERSEDED by ADR-0021, 2026-08-12): Apache AGE on the existing PostgreSQL 17 as primary, with an append-only edge log as the bitemporal source of truth; Neo4j sanctioned as the escape hatch if graph workload outgrows AGE.** The append-only edge log and the Neo4j escape hatch stand. **The primary projection is now SQL, not AGE** — see the amendment note at the head of §20 and its measured basis. The original text is retained because the reasoning that was superseded is the evidence for what replaced it. `KnowledgeGraphPort` isolates the choice so migration is a bounded adapter swap.

| Option | 2025–2026 status | Verdict for QRP |
|--------|------------------|-----------------|
| **Apache AGE** | ASF **top-level project since May 2022**; v1.6.0 (Sep 2025) supports PG16/PG17; the **Jan 21, 2026** release added "Row Level Security support" and "index on id columns" and PG18 support (AGE now supports Postgres 11–18); Apache-2.0 | **Chosen.** Keeps the graph inside the system-of-record under one transaction manager; no new licence risk. Accept the Cypher/index limitations above. |
| **KuzuDB** | **Rejected.** Apple agreed to acquire Kùzu Inc. on **Oct 9, 2025** (surfaced via an EU DMA filing in Feb 2026); the GitHub repo was **archived Oct 10, 2025**, the same day the final release (v0.11.3) shipped; the on-disk format was never stabilized | Disqualified by project death and format instability despite excellent analytics. |
| **Neo4j** | Calendar-versioned (YYYY.MM) since 2025; Community GPLv3, Enterprise commercial; most mature ecosystem | **Sanctioned alternative.** Best if we outgrow AGE; licensing/operational cost is the price. |
| **Memgraph** | BSL 1.1 (source-available, not OSS), in-memory, fast; commercial tier | Fast but licence + memory footprint + maturity concerns. |
| **ArangoDB** | Relicensed Apache-2.0 → **BSL 1.1 in 2024**, free tier capped | Licence rug-pull risk noted. |
| **Amazon Neptune** | Managed; cloud lock-in | Conflicts with the §2 self-hosted posture. |
| **RDF/SPARQL** | Mature standards | Property-graph model fits our relationship data better; rejected for impedance. |

**Bitemporal modelling.** We use an **event-sourced edge log** (assert/retract with `event_ts`/`available_ts`/`tx_ts`) as the authoritative bitemporal store and AGE as a rebuildable as-of projection — rather than trying to bolt valid-time/transaction-time intervals directly onto property-graph edges. This mirrors the bitemporal discipline of dedicated engines (XTDB's partially-persistent / fully-retroactive indexes; the AeonG line of bitemporal-graph research that adds valid- and transaction-time to a property graph) while keeping storage in PostgreSQL. The event log gives us the immutable audit spine §6.3 already requires; the projection gives us traversal speed.

---

## SECTION 21 — Outcome Evaluation Engine (4.29) & Learning & Research Engine (4.30)

### 21.1 Outcome Evaluation Engine (Module 4.29)

**Purpose.** Track **every** prediction to resolution and answer, for each, the `skill.md` §21 questions: was direction correct; was timing correct; was confidence calibrated; which features contributed; which failed; which external events mattered; was the regime different; should this become new research. Emit an immutable structured learning record per prediction.

**Responsibilities.**
- Persist each emitted prediction immutably (`prediction_history`) at emit time — with emit-timestamp, PIT feature-snapshot hash, model version and code commit, predicted probability/return and confidence.
- On label maturity, resolve it (`prediction_outcomes`) — handling delayed, out-of-order, and revised labels; record realized outcome and realization timestamp, net-of-cost PnL, calibration contribution, per-feature attribution vector, event overlay, regime label (with a revised flag), and the promote-to-research boolean.
- Compute directional accuracy, timing error, calibration (Brier with Murphy decomposition into reliability/resolution/uncertainty; reliability diagrams; ECE as an advisory, non-proper metric), feature attribution (SHAP with its correlated-feature caveat; permutation/MDA under purged CV; ablation), Brinson-style and factor-based performance attribution, event attribution, regime attribution, and error decomposition.
- Assemble the learning record and hand it to the Knowledge/Evidence stores.

**Inputs.** `prediction_history`, fills/confirmations from the event log, PIT feature snapshots, KG as-of context, `event_impact_database`.

**Outputs.** `prediction_outcomes`, `feature_importance_history`, calibration artifacts, and learning records → Research Memory.

**Interfaces (`evaluation/ports.py`):**
```python
class OutcomeEvaluationPort(Protocol):
    def resolve(self, prediction_id: UUID, outcome: RealizedOutcome) -> LearningRecord: ...
class AttributionPort(Protocol):
    def attribute(self, prediction_id: UUID) -> AttributionVector: ...   # SHAP + MDA
class CalibrationPort(Protocol):
    def calibrate(self, model_version: str, window: Window) -> CalibrationReport: ...  # Brier/Murphy
```

**Dependencies.** `core`, Research Memory, Knowledge Graph (read-only, as-of). On the **Learning plane** — may not write models or place orders.

**Failure Modes.**
- **Delayed-label problem.** Financial labels mature over days-to-weeks; the engine must never block, must join late outcomes correctly, and must treat unresolved predictions as pending, not as failures.
- **Calibration matters more than accuracy** because Kelly sizing (§9) consumes probabilities; a miscalibrated-but-accurate classifier still mis-sizes. Brier is the gate metric; ECE is advisory because it is not a proper scoring rule.
- **SHAP unreliability under correlated features** is flagged in every attribution vector's metadata; MDA under purged CV is the cross-check.
- **Outcome revision** (restated fundamentals) — a new `prediction_outcomes` row with `revised_flag=1`, never an overwrite.

**Testing.** Property-based tests that resolution is idempotent and order-independent; calibration harness on synthetic mixtures with known reliability; attribution stability tests under feature permutation; golden-master learning records. Required look-ahead test: attribution may read only the PIT snapshot referenced by `feature_snapshot_hash`.

**Performance.** Resolution is asynchronous and batched; attribution (SHAP) is the cost driver and runs on the Learning plane off the hot path. No latency SLO on the live path — this engine never sits in front of an order.

### 21.2 Learning & Research Engine (Module 4.30)

**Purpose.** Continuously analyze historical performance to detect concept drift, feature drift, regime change, alpha decay, and execution degradation; and, when a pre-committed threshold is crossed, **launch research automatically** — enqueue a reproducible experiment. It **never deploys**. This is the enforcement point of `skill.md` §18–§19.

**Responsibilities.**
- Run drift detectors as **early-warning producers**: PSI, KS/Wasserstein, ADWIN, DDM/EDDM, Page-Hinkley/CUSUM, KSWIN, and NannyML CBPE/DLE performance estimation under delayed labels. Distinguish data vs concept vs label drift and sudden/gradual/incremental/recurring change.
- Discriminate **alpha decay from ordinary drawdown** (Chow, CUSUM, Bai-Perron, SPRT, BOCPD; expected underwater duration on the order of 1/S²).
- Generate hypotheses from Research Memory (optionally LLM-assisted — see §22.7 governance).
- Enqueue research jobs (`research_queue`) with a pre-committed `trial_count_budget`; schedule via the Research Scheduler; route results to Validation.

**Inputs.** `prediction_outcomes`, `feature_importance_history`, `model_drift_history`, Research Memory.

**Outputs.** Drift/decay statistics, Learning-Queue items, enqueued research jobs, negative results (persisted with evidence and reason).

**Interfaces (`learning/ports.py`):**
```python
class DriftDetectorPort(Protocol):
    def evaluate(self, model_version: str, window: Window) -> list[DriftSignal]: ...
        # every signal is is_early_warning=True; NONE triggers a production change
class ResearchSchedulerPort(Protocol):
    def enqueue(self, job: ResearchJob) -> JobId: ...   # idempotent on dedup_key
```

**Dependencies.** `core`, Outcome Evaluation, Research Memory. On the **Learning/Research planes**; structurally cannot import `strategies`, `risk`, or `execution`.

**Failure Modes.**
- **Trigger-happy detectors inflate the trial count.** False alarms are costly because each spurious experiment consumes multiple-testing budget and pollutes DSR/PBO. Detectors are tuned conservative and gated behind severity thresholds; the `research_queue` `dedup_key` blocks re-running falsified hypotheses.
- **Delayed-label inapplicability of supervised detectors.** Because labels lag, supervised drift detectors are inapplicable in real time; unsupervised P(X) monitoring is only an **early-warning proxy**. **Flagged disagreement:** whether unsupervised drift detection is actionable in finance at all is genuinely contested — see `skill.md` Contested-Findings Register entry 7. All unsupervised signals are therefore advisory; a human research decision is required before any experiment is prioritised, and never an automatic action. **Automatic deployment** is the forbidden failure. Enforced by the §18 plane boundaries and import-linter.

**Testing.** Detector sensitivity/specificity harness on injected drift; SPRT/CUSUM decay tests on synthetic regime breaks; idempotency test that a falsified `dedup_key` cannot re-enter the queue; an **anti-deployment test** asserting the engine has no code path that writes a registry alias.

**Performance.** Runs on schedule (not on the tick path). Detector batch latency is a research-plane SLO (§11.4), not a trading SLO.

### 21.3 Research orchestration (2025–2026 selection)

**Decision: Dagster as the primary research orchestrator; Temporal for durable, long-running governance/promotion workflows; Airflow 3.x sanctioned.**

- **Dagster (primary).** Its software-defined **asset** model makes "which model came from which data/features" auditable by construction — assets carry lineage, partitions, and freshness, which is exactly what reproducible, auditable research requires. Research experiments are assets; backfills and re-materializations are first-class. Best fit for the reproducibility-by-construction mandate (§1.2).
- **Temporal (governance/promotion).** Champion→challenger→shadow→canary→promotion is a long-running, failure-prone, human-gated workflow. Temporal's durable execution and deterministic replay guarantee exactly-once progression and crash-survival; non-deterministic steps (LLM calls, external APIs) are isolated in Activities. Operational caveat: per Temporal's docs, "Support for the experimental Worker Versioning method before 2025 will be removed from Temporal Server in March 2026," so we standardize on the current versioning/patching APIs.
- **Airflow 3.x** is sanctioned (the 3.x line, GA 2025, added asset-aware scheduling and DAG versioning) but its heavier operational footprint and weaker native lineage make it the fallback, not the default.
- **Prefect** considered; weaker native lineage than Dagster for our audit needs.

---

## SECTION 22 — Continuous-Research Services

Six services expose the loop over stable contracts. All respect the PIT law (every historical read takes `asof`), the dependency-direction rules (§3.2), and the plane boundaries (§18). All mutating endpoints are **idempotent** (deterministic keys) and **versioned** (`/v1`), and every write carries `run_id`/`config_hash`/`correlation_id` for OpenTelemetry lineage (§16).

### 22.1 Knowledge Service
Serves as-of graph context and evidence.
```
POST /v1/knowledge/neighbors           { node_id, edge_types[], asof, max_hops } -> Subgraph
POST /v1/knowledge/paths               { src, dst, asof } -> [Path]
POST /v1/knowledge/evidence            { subject_entity, asof } -> [EvidenceRef]
```
- Idempotent reads; `asof` mandatory (400 if absent). No "latest" endpoint exists. Point-in-time: rejects any node/edge with `available_ts > asof`. Dependency-safe: read-only, no live-path imports.

### 22.2 Research Scheduler
Enqueues and tracks reproducible research jobs.
```
POST /v1/research/jobs                 { hypothesis_id, evidence_refs[], trial_count_budget, dedup_key } -> { job_id, state }
GET  /v1/research/jobs/{job_id}        -> { state, lineage, verdict? }
```
- **Idempotency:** `dedup_key` is UNIQUE; re-submitting a falsified hypothesis returns the existing terminal job (409-with-body), never a new run — the anti-forgetting contract. Versioned; state machine `queued→running→validating→shadow→canary→promoted|rejected`.

### 22.3 Evidence Store
Immutable append of learning records and validation evidence.
```
POST /v1/evidence/records              { learning_record } -> { evidence_id }   (append-only)
GET  /v1/evidence/records?entity&asof  -> [record]                              (as-of)
```
- Writes are content-addressed (hash of payload) → idempotent; corrections are new records referencing the prior hash. Bitemporal.

### 22.4 Learning Coordinator
Owns drift/decay triage and the Learning Queue; the boundary between the Learning and Research planes.
```
POST /v1/learning/signals              { model_version, window } -> [DriftSignal]   (all early-warning)
POST /v1/learning/triage               { signal_id, decision } -> { queued_job_id? }
```
- **May not deploy.** No endpoint reassigns a registry alias. Triage decisions are logged immutably; automatic actions are structurally impossible.

### 22.5 Prediction Tracker
Records and resolves predictions.
```
POST /v1/predictions                   { prediction_id, feature_snapshot_hash, model_version, code_commit,
                                         predicted_prob, predicted_return, confidence, emit_ts } -> 201 (append-only)
POST /v1/predictions/{id}/resolve      { realized_outcome, realized_ts, net_pnl } -> 200
```
- **Idempotency:** `prediction_id` is deterministic from `(model_version, feature_snapshot_hash, emit_ts)`; a duplicate POST is a no-op 200. Resolution is idempotent and order-independent (delayed labels). Inference plane may POST predictions; only the Learning plane may resolve.

### 22.6 Market Context Engine
The read API in front of the Market Intelligence Layer and Knowledge Graph for `features/`.
```
POST /v1/context/features              { universe[], asof, kinds[] } -> ArrowTable   (available_ts <= asof enforced)
```
- Zero-copy Arrow out (§16 memory guidance); `asof` mandatory; returns only artifacts the platform could have known — the single choke point that keeps intelligence data leakage-free.

### 22.7 LLM placement (governance)
LLMs are permitted **only** on the Research plane, and only for: hypothesis generation, filing/news extraction, and literature/evidence triage. An LLM **may never** sit in validation, promotion, sizing, or the Risk Engine veto. Rationale: LLM outputs are non-deterministic and unauditable as decision authorities; the §8 statistical gates and the §18 four-eyes governance are the only bodies that may authorize a production change. LLM calls are wrapped as Temporal Activities (non-deterministic, retried, isolated) and their outputs are treated as *candidate hypotheses/evidence*, never as verdicts.

### 22.8 Vector-store decision (research memory)
**Decision: pgvector inside the existing PostgreSQL, not a dedicated vector DB.** Semantic recall over past experiments/evidence adds real value (dedup of hypotheses, analogue retrieval), but at our corpus size it sits well under the practical ~1M-vectors-per-16GB-node line (≈1536-dim embeddings) where a dedicated engine (Qdrant/Weaviate/Pinecone) becomes warranted. Keeping embeddings next to their relational evidence gives single-transaction consistency and one fewer service to secure and monitor — decisive given the §14 security posture. HNSW index on `research_memory.embedding`. We revisit only if the memory crosses ~10M vectors or vector queries dominate the workload; the `ResearchMemoryPort` isolates the swap.

---

### Appendix A — Sourcing & uncertainty notes
- **Time-series DB benchmarks** cited from vendors (QuestDB, KX) are directional, not neutral; QuestDB itself cautions that "small changes to the setup reshuffle the rankings." The ClickHouse+ArcticDB split is a judgment call, not a benchmarked optimum. Re-benchmark on representative tick workloads before committing capital.
- **Messaging latency claims** (Redpanda "10× lower p99 than Kafka") originate partly from Redpanda-affiliated material; validate on target hardware.
- **Statistical thresholds** (t>3.0; 26%/58% decay; 316 factors) are drawn from the primary papers (Harvey/Liu/Zhu 2016 RFS; McLean & Pontiff 2016 JoF) and should be treated as the binding go/no-go standard.
- **Vendor/corporate events** (CoreWeave–W&B close May 5, 2025; Databricks–Tecton Aug 2025; Polygon→Massive rebrand Oct 2025; Databento live-data subscription shift 2025; Astral acquisition announcement 2026) are current as of this document's date and should be re-verified before procurement.
- **Python free-threading** is evolving; treat no-GIL as opportunistic, not load-bearing, until the ecosystem stabilizes (community estimates put broad stability several minor releases out — plan accordingly rather than betting the architecture on it).

**Key research-grounded decisions for the continuous-research layer (§18–§22):**

- **Graph store: Apache AGE** (Apache-2.0, PG16/17/18 support as of the Jan 2026 release, TLP since May 2022) over KuzuDB (**dead** — Apple acquisition Oct 9 2025, repo archived Oct 10 2025), Memgraph/ArangoDB (BSL licence risk), Neptune (lock-in). Neo4j is the sanctioned escape hatch.
- **Bitemporal graph** via event-sourced edge log (source of truth) + AGE as-of projection (accelerator).
- **Orchestration: Dagster** (asset lineage) + **Temporal** (durable governance workflows; mind the March 2026 Worker-Versioning removal) + Airflow 3.x sanctioned.
- **Drift: NannyML CBPE** for label-free performance estimation as the actionable core, with PSI/ADWIN/DDM/PH/KSWIN as advisory early-warning; unsupervised drift treated as proxy-only given the genuine finance-domain dispute.
- **Registry: MLflow aliases** (`@champion`/`@challenger`); stages deprecated since 2.9.
- **Vector store: pgvector** in PostgreSQL, not a dedicated DB, at current corpus scale.
- **PIT integrity: SEC `acceptanceDateTime`/dissemination logic** (post-5:30pm ET ⇒ next-business-day availability; Forms 3/4/5 exception), **ALFRED vintages** for macro, 10 req/s EDGAR limit.
- **Governance: SR 11-7's "effective challenge,"** superseded April 17 2026 by SR 26-2/OCC 2026-13; we retain organizational separation of the independent reviewer plus four-eyes as the conservative implementation.
- **The invariant above all:** five independent planes; the production system never modifies itself; every improvement passes CPCV/WF/DSR/PBO/t>3.0 before promotion.
