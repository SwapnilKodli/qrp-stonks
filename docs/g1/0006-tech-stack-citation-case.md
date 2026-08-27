# G1-0006: `tech_stack.md` cites constitutions in a case that names no file

- **Ruling:** `governance.md` §4.2.1 clause 3 — correction of fact
- **File:** tech_stack.md
- **Reversion-Test:** tests/architecture/test_citations_resolve_case_sensitively.py
- **Measurement:** `ls` of the repository root shows the constitutions are lower-case on disk: architecture.md, architecture_extension.md, contributing.md, governance.md, roadmap.md, skill.md, skill_extension.md, tech_stack.md. The upper-case spellings corrected below name no file. This was invisible on NTFS, which resolves both, and was measured by the first CI run this repository ever executed -- GitHub Actions run 33057577883 on ubuntu-latest -- where check_doc_integrity reported five constitutions as referenced paths that do not exist, and twelve tests in job 5 failed with FileNotFoundError.

## Why this qualifies under clause 3

Clause 3 reaches a correction of a constitution's **statement of fact** to
match measured reality, makes it Tier 2 and self-accepting, and states that
file class does not escalate it. A citation asserts that a file by that name
exists; `ls` says it does not. Correcting the spelling changes which characters
name the document and nothing else — the document referred to is the same one.

**Clause 1 does not apply.** Nothing here weakens, widens or alters what is
enforced. `scripts/_g1_claims.py`'s normative-invariance check confirms it
mechanically: every pair below carries an identical multiset of normative
tokens, so no rule, threshold, tier or delegation boundary moves.

**Clause 2 does not apply.** Nothing is weakened, skipped or removed.

## Corrections (39)

### 1

- **Was:** `# TECH_STACK.md — The Technology Constitution of the Quantitative Research Platform (QRP)`
- **Now:** `# tech_stack.md — The Technology Constitution of the Quantitative Research Platform (QRP)`

### 2

- **Was:** ``> **Binding on:** all contributors and Claude Code. Subordinate to `skill.md`, `ARCHITECTURE.md`, `ROADMAP.md`, `CONTRIBUTING.md`. This document is the **evidence base *behind* `ARCHITECTURE.md §2`**, not a licence to contradict it; where independent research indicates a presumptive choice is suboptimal, this document says so plainly and recommends a specific ADR rather than silently substituting.``
- **Now:** ``> **Binding on:** all contributors and Claude Code. Subordinate to `skill.md`, `architecture.md`, `roadmap.md`, `contributing.md`. This document is the **evidence base *behind* `architecture.md §2`**, not a licence to contradict it; where independent research indicates a presumptive choice is suboptimal, this document says so plainly and recommends a specific ADR rather than silently substituting.``

### 3

- **Was:** ``- **The stack is validated, with two material amendments flagged for ADR.** The `ARCHITECTURE.md §2` presumptive choices (Python 3.12 + Rust/PyO3, PostgreSQL 17, ClickHouse + ArcticDB, Valkey, Redpanda + NATS, Polars/DuckDB, PyTorch + sklearn/XGBoost/LightGBM baselines, self-hosted MLflow with `@champion`/`@challenger` aliases, Apache AGE + pgvector, Dagster + Temporal, Keycloak, Vault, OTel/Prometheus/Grafana/Loki) are objectively defensible on 2025–2026 evidence. The two changes requiring an ADR are (1) **Dagster Labs' acquisition by Prefect, announced 13 July 2026**, and (2) **ArcticDB's paid-production-licence requirement**.``
- **Now:** ``- **The stack is validated, with two material amendments flagged for ADR.** The `architecture.md §2` presumptive choices (Python 3.12 + Rust/PyO3, PostgreSQL 17, ClickHouse + ArcticDB, Valkey, Redpanda + NATS, Polars/DuckDB, PyTorch + sklearn/XGBoost/LightGBM baselines, self-hosted MLflow with `@champion`/`@challenger` aliases, Apache AGE + pgvector, Dagster + Temporal, Keycloak, Vault, OTel/Prometheus/Grafana/Loki) are objectively defensible on 2025–2026 evidence. The two changes requiring an ADR are (1) **Dagster Labs' acquisition by Prefect, announced 13 July 2026**, and (2) **ArcticDB's paid-production-licence requirement**.``

### 4

- **Was:** ``**Selection philosophy (`CONTRIBUTING.md`):** correctness > cleverness; architecture before implementation; evidence before opinion. No technology is selected for popularity, familiarity, trendiness, or GitHub stars. Every selection solves a stated engineering problem traced to a constitution section.``
- **Now:** ``**Selection philosophy (`contributing.md`):** correctness > cleverness; architecture before implementation; evidence before opinion. No technology is selected for popularity, familiarity, trendiness, or GitHub stars. Every selection solves a stated engineering problem traced to a constitution section.``

### 5

- **Was:** ``| **MLflow stages deprecated** | Deprecated since MLflow 2.9.0 in favour of aliases/tags. | We use `@champion`/`@challenger` aliases (`ARCHITECTURE.md §18`). |``
- **Now:** ``| **MLflow stages deprecated** | Deprecated since MLflow 2.9.0 in favour of aliases/tags. | We use `@champion`/`@challenger` aliases (`architecture.md §18`). |``

### 6

- **Was:** ``| **Dagster Labs → Prefect** | Acquisition announced 13 Jul 2026; products keep names/licenses/roadmaps; combined company under the Prefect name from Aug 2026. | **Material change vs `ARCHITECTURE.md §21`** → ADR-0007 required. |``
- **Now:** ``| **Dagster Labs → Prefect** | Acquisition announced 13 Jul 2026; products keep names/licenses/roadmaps; combined company under the Prefect name from Aug 2026. | **Material change vs `architecture.md §21`** → ADR-0007 required. |``

### 7

- **Was:** ``**Purpose/Requirements:** control-plane (Python), latency-critical hot paths (Rust), vendor-mandated SDKs (C++) — `ARCHITECTURE.md §2, §8`; `skill.md §17` (correctness > speed; vectorize then compile only where profiling proves a bottleneck). **Confidence: High.**``
- **Now:** ``**Purpose/Requirements:** control-plane (Python), latency-critical hot paths (Rust), vendor-mandated SDKs (C++) — `architecture.md §2, §8`; `skill.md §17` (correctness > speed; vectorize then compile only where profiling proves a bottleneck). **Confidence: High.**``

### 8

- **Was:** ``- **Rejected:** **Julia** (thin production-ops ecosystem — *would win* for a research-only numerics shop); **Go** (weak ML/numeric ecosystem — *would win* for a network-services-first platform); **pure-C++ platform** (unsafe-by-default contradicts correctness-first — *would win* only in true HFT co-location, out of scope per `ARCHITECTURE.md §1`).``
- **Now:** ``- **Rejected:** **Julia** (thin production-ops ecosystem — *would win* for a research-only numerics shop); **Go** (weak ML/numeric ecosystem — *would win* for a network-services-first platform); **pure-C++ platform** (unsafe-by-default contradicts correctness-first — *would win* only in true HFT co-location, out of scope per `architecture.md §1`).``

### 9

- **Was:** ``**Purpose/Requirements:** reproducible lockfile-pinned envs binding to `config_hash` (`ARCHITECTURE.md §13`; `CONTRIBUTING.md`). **Confidence: High** (function), **Medium** (uv vendor independence post-OpenAI).``
- **Now:** ``**Purpose/Requirements:** reproducible lockfile-pinned envs binding to `config_hash` (`architecture.md §13`; `contributing.md`). **Confidence: High** (function), **Medium** (uv vendor independence post-OpenAI).``

### 10

- **Was:** ``**Requirements:** `/v1`-versioned, idempotent, `asof`-mandatory services across the Five Planes (`ARCHITECTURE.md §18, §22`). **Confidence: High.**``
- **Now:** ``**Requirements:** `/v1`-versioned, idempotent, `asof`-mandatory services across the Five Planes (`architecture.md §18, §22`). **Confidence: High.**``

### 11

- **Was:** ``**Requirements:** research/monitoring/governance-gate UI, not a discretionary trading GUI (`ARCHITECTURE.md §1`). **Confidence: High.**``
- **Now:** ``**Requirements:** research/monitoring/governance-gate UI, not a discretionary trading GUI (`architecture.md §1`). **Confidence: High.**``

### 12

- **Was:** ``**Requirements:** bitemporal SoR; hosts AGE, pgvector, `research_memory`, `validation_history`, `model_drift_history`, `research_queue`; append-only audit; `asof` mandatory (`ARCHITECTURE.md §6, §6.4`). **Confidence: High.**``
- **Now:** ``**Requirements:** bitemporal SoR; hosts AGE, pgvector, `research_memory`, `validation_history`, `model_drift_history`, `research_queue`; append-only audit; `asof` mandatory (`architecture.md §6, §6.4`). **Confidence: High.**``

### 13

- **Was:** ``**Requirements:** versioned PIT DataFrames with time-travel (`ARCHITECTURE.md §6`; `skill.md §8, §15`). **License caution:** ArcticDB uses a BSL-style Software License Agreement; **production/commercial use requires a paid license** (it powers Man Group's front-office analytics) → **ADR-0003**. **Confidence: High** (fit), **Medium** (licensing cost).``
- **Now:** ``**Requirements:** versioned PIT DataFrames with time-travel (`architecture.md §6`; `skill.md §8, §15`). **License caution:** ArcticDB uses a BSL-style Software License Agreement; **production/commercial use requires a paid license** (it powers Man Group's front-office analytics) → **ADR-0003**. **Confidence: High** (fit), **Medium** (licensing cost).``

### 14

- **Was:** ``**Requirements:** feature transforms with offline/online parity from one code path (`ARCHITECTURE.md §7`). Polars/DuckDB are an order of magnitude faster than Dask/PySpark on Polars' PDS-H (TPC-H-derived) benchmark; independent ETL tests report ~3–10× over pandas. **Confidence: High.**``
- **Now:** ``**Requirements:** feature transforms with offline/online parity from one code path (`architecture.md §7`). Polars/DuckDB are an order of magnitude faster than Dask/PySpark on Polars' PDS-H (TPC-H-derived) benchmark; independent ETL tests report ~3–10× over pandas. **Confidence: High.**``

### 15

- **Was:** ``**Requirements:** complex ML only if it beats parsimonious regularized linear baselines under purged CV (`skill.md §6`); no LLM in validation/promotion/sizing/risk-veto (`skill.md`, `ARCHITECTURE.md §22.7`). **Confidence: High.**``
- **Now:** ``**Requirements:** complex ML only if it beats parsimonious regularized linear baselines under purged CV (`skill.md §6`); no LLM in validation/promotion/sizing/risk-veto (`skill.md`, `architecture.md §22.7`). **Confidence: High.**``

### 16

- **Was:** ``**Requirements:** `@champion`/`@challenger` aliases feeding the Governance Gate (`ARCHITECTURE.md §18`); stages deprecated since MLflow 2.9.0. **Confidence: High.**``
- **Now:** ``**Requirements:** `@champion`/`@challenger` aliases feeding the Governance Gate (`architecture.md §18`); stages deprecated since MLflow 2.9.0. **Confidence: High.**``

### 17

- **Was:** ``**Requirements:** offline/online parity from one transformation module; PIT-correct, leakage-tested; CPCV structurally enforced (`ARCHITECTURE.md §7`; `skill.md §8`). **Confidence: High** (build-on-primitives), **Medium** (Feast fit).``
- **Now:** ``**Requirements:** offline/online parity from one transformation module; PIT-correct, leakage-tested; CPCV structurally enforced (`architecture.md §7`; `skill.md §8`). **Confidence: High** (build-on-primitives), **Medium** (Feast fit).``

### 18

- **Was:** ``**Requirements:** as-of projection over an append-only event-sourced edge log; **no "latest" method exists**; sub-100ms 2-hop as-of traversal (`ARCHITECTURE.md §20, §6.4`). AGE supports PG 11–18; parent Bitnine → "SKAI Worldwide" pivot (2025) is a cadence risk. **Confidence: High** (fit/license), **Medium** (cadence).``
- **Now:** ``**Requirements:** as-of projection over an append-only event-sourced edge log; **no "latest" method exists**; sub-100ms 2-hop as-of traversal (`architecture.md §20, §6.4`). AGE supports PG 11–18; parent Bitnine → "SKAI Worldwide" pivot (2025) is a cadence risk. **Confidence: High** (fit/license), **Medium** (cadence).``

### 19

- **Was:** ``> fired, before AGE was ever load-bearing. Moves with `ARCHITECTURE.md` §20.``
- **Now:** ``> fired, before AGE was ever load-bearing. Moves with `architecture.md` §20.``

### 20

- **Was:** ``**Requirements:** similarity search over `research_memory` at current corpus scale; pgvector chosen over a dedicated vector DB (`ARCHITECTURE.md §22.8`). **Confidence: High** at current scale.``
- **Now:** ``**Requirements:** similarity search over `research_memory` at current corpus scale; pgvector chosen over a dedicated vector DB (`architecture.md §22.8`). **Confidence: High** at current scale.``

### 21

- **Was:** ``**Requirements:** durable replayable event log (crash recovery, order-lifecycle FSM — `ARCHITECTURE.md §5, §10`) + low-latency control signals. **Benchmark conflict:** Redpanda claims "at least 10x faster tail latencies…with up to 3x fewer nodes," but Vanlightly found Redpanda's p99.99 spiked "as high as 26s" after 12h of sustained load (NVMe write degradation) and concluded "Apache Kafka might deliver higher throughput and lower end-to-end latency…It all depends on the workload"; an April 2026 identical-VM test found Kafka higher throughput (211K vs 89K rec/s) in that config. **We select Redpanda for operational simplicity (single C++ binary, no JVM/ZooKeeper/GC) and Kafka-API reversibility, not latency claims.** **Confidence: High** (roles), **Medium** (Redpanda vs Kafka pick — reversible).``
- **Now:** ``**Requirements:** durable replayable event log (crash recovery, order-lifecycle FSM — `architecture.md §5, §10`) + low-latency control signals. **Benchmark conflict:** Redpanda claims "at least 10x faster tail latencies…with up to 3x fewer nodes," but Vanlightly found Redpanda's p99.99 spiked "as high as 26s" after 12h of sustained load (NVMe write degradation) and concluded "Apache Kafka might deliver higher throughput and lower end-to-end latency…It all depends on the workload"; an April 2026 identical-VM test found Kafka higher throughput (211K vs 89K rec/s) in that config. **We select Redpanda for operational simplicity (single C++ binary, no JVM/ZooKeeper/GC) and Kafka-API reversibility, not latency claims.** **Confidence: High** (roles), **Medium** (Redpanda vs Kafka pick — reversible).``

### 22

- **Was:** ``**Requirements:** launch research automatically, **deploy never** (`ARCHITECTURE.md §21`); durable governance workflows; data-lineage-aware ML pipelines. **Confidence: High** (role split), **Medium** (Dagster post-acquisition).``
- **Now:** ``**Requirements:** launch research automatically, **deploy never** (`architecture.md §21`); durable governance workflows; data-lineage-aware ML pipelines. **Confidence: High** (role split), **Medium** (Dagster post-acquisition).``

### 23

- **Was:** ``**Requirements:** content-hashed composable configs binding `config_hash`; Vault-referenced secrets with per-plane scopes (`ARCHITECTURE.md §13, §18`). **Confidence: High.**``
- **Now:** ``**Requirements:** content-hashed composable configs binding `config_hash`; Vault-referenced secrets with per-plane scopes (`architecture.md §13, §18`). **Confidence: High.**``

### 24

- **Was:** ``**Requirements:** structured JSON logs carrying `run_id`/`config_hash`/`correlation_id`; SLOs incl. continuous-research; burn-rate alerting (`ARCHITECTURE.md §11, §16`). **Confidence: High.**``
- **Now:** ``**Requirements:** structured JSON logs carrying `run_id`/`config_hash`/`correlation_id`; SLOs incl. continuous-research; burn-rate alerting (`architecture.md §11, §16`). **Confidence: High.**``

### 25

- **Was:** ``**Requirements:** reproducible deployment of separate process groups per plane; Kubernetes deferred (`ARCHITECTURE.md §2, §18`). **Confidence: High.**``
- **Now:** ``**Requirements:** reproducible deployment of separate process groups per plane; Kubernetes deferred (`architecture.md §2, §18`). **Confidence: High.**``

### 26

- **Was:** ``**Requirements:** mandatory gates — leakage, as-of graph replay determinism, prediction-resolution idempotency, anti-deployment, no-order-bypasses-Risk (`ARCHITECTURE.md §12`; `CONTRIBUTING.md`); coverage as a gap-finder not a KPI (Inozemtseva & Holmes 2014). **Confidence: High.**``
- **Now:** ``**Requirements:** mandatory gates — leakage, as-of graph replay determinism, prediction-resolution idempotency, anti-deployment, no-order-bypasses-Risk (`architecture.md §12`; `contributing.md`); coverage as a gap-finder not a KPI (Inozemtseva & Holmes 2014). **Confidence: High.**``

### 27

- **Was:** ``**Requirements:** Ruff (explicit `select`), mypy `--strict`, import-linter contracts, complexity limits, Rust clippy `-D warnings` (`CONTRIBUTING.md`; `ARCHITECTURE.md §3`). **Confidence: High** (function), **Medium** (Astral vendor independence).``
- **Now:** ``**Requirements:** Ruff (explicit `select`), mypy `--strict`, import-linter contracts, complexity limits, Rust clippy `-D warnings` (`contributing.md`; `architecture.md §3`). **Confidence: High** (function), **Medium** (Astral vendor independence).``

### 28

- **Was:** ``**Requirements:** two-tier — vectorized screen (never for go/no-go) + event-driven high-fidelity Rust engine; structural impossibility of look-ahead; ONE execution abstraction across backtest/paper/live (`ARCHITECTURE.md §8, §5`; `skill.md §16`). **Confidence: High.**``
- **Now:** ``**Requirements:** two-tier — vectorized screen (never for go/no-go) + event-driven high-fidelity Rust engine; structural impossibility of look-ahead; ONE execution abstraction across backtest/paper/live (`architecture.md §8, §5`; `skill.md §16`). **Confidence: High.**``

### 29

- **Was:** ``**Requirements:** PIT-correct ingestion (`skill.md §8`; `ARCHITECTURE.md §19` — SEC EDGAR 10 req/s + mandatory User-Agent, ALFRED vintages, CIK/LEI/FIGI resolution) and order routing behind a Hexagonal port. **Confidence: High.**``
- **Now:** ``**Requirements:** PIT-correct ingestion (`skill.md §8`; `architecture.md §19` — SEC EDGAR 10 req/s + mandatory User-Agent, ALFRED vintages, CIK/LEI/FIGI resolution) and order routing behind a Hexagonal port. **Confidence: High.**``

### 30

- **Was:** ``**Requirements:** one reproducible build across Python+Rust; Hexagonal ports as the plugin seam; import-linter enforces boundaries (`ARCHITECTURE.md §3`). **Confidence: High.**``
- **Now:** ``**Requirements:** one reproducible build across Python+Rust; Hexagonal ports as the plugin seam; import-linter enforces boundaries (`architecture.md §3`). **Confidence: High.**``

### 31

- **Was:** ``**Requirements:** OIDC/MFA, RBAC with separation of duties, four-eyes for live promotion, immutable hash-chained audit (`ARCHITECTURE.md §14`). **Confidence: High.**``
- **Now:** ``**Requirements:** OIDC/MFA, RBAC with separation of duties, four-eyes for live promotion, immutable hash-chained audit (`architecture.md §14`). **Confidence: High.**``

### 32

- **Was:** ``**Requirements:** immutable append-only audit; crash recovery from the event log; reproducibility by construction (`ARCHITECTURE.md §5, §10, §14`). **Confidence: High.**``
- **Now:** ``**Requirements:** immutable append-only audit; crash recovery from the event log; reproducibility by construction (`architecture.md §5, §10, §14`). **Confidence: High.**``

### 33

- **Was:** ``- **Scope creep to HFT:** if scope ever expands to true HFT (contradicting `ARCHITECTURE.md §1`), re-open TSDB and language decisions.``
- **Now:** ``- **Scope creep to HFT:** if scope ever expands to true HFT (contradicting `architecture.md §1`), re-open TSDB and language decisions.``

### 34

- **Was:** ``- **Breaking changes:** SemVer 2.0.0; deprecation ≥ 2 MINOR releases overlap, removal only on MAJOR (`CONTRIBUTING.md`). An ADR is required to change any core technology.``
- **Now:** ``- **Breaking changes:** SemVer 2.0.0; deprecation ≥ 2 MINOR releases overlap, removal only on MAJOR (`contributing.md`). An ADR is required to change any core technology.``

### 35

- **Was:** ``**Seams:** Arrow/Parquet is the universal zero-copy data boundary (Polars ↔ DuckDB ↔ ArcticDB ↔ PyTorch ↔ ClickHouse). Databento **DBN** normalizes market data at ingest; entity resolution to CIK/LEI/FIGI (`ARCHITECTURE.md §19`). The Kafka wire protocol is the streaming seam (Redpanda↔Kafka interchangeable). OIDC (Keycloak) + OTel are cross-cutting. Every historical read requires `asof` (`ARCHITECTURE.md §6`).``
- **Now:** ``**Seams:** Arrow/Parquet is the universal zero-copy data boundary (Polars ↔ DuckDB ↔ ArcticDB ↔ PyTorch ↔ ClickHouse). Databento **DBN** normalizes market data at ingest; entity resolution to CIK/LEI/FIGI (`architecture.md §19`). The Kafka wire protocol is the streaming seam (Redpanda↔Kafka interchangeable). OIDC (Keycloak) + OTel are cross-cutting. Every historical read requires `asof` (`architecture.md §6`).``

### 36

- **Was:** ``### 10. Claude Code Guidance (binding, per `CONTRIBUTING.md`)``
- **Now:** ``### 10. Claude Code Guidance (binding, per `contributing.md`)``

### 37

- **Was:** `- Engineering problem solved (cite skill.md/ARCHITECTURE.md/ROADMAP.md/CONTRIBUTING.md §):`
- **Now:** `- Engineering problem solved (cite skill.md/architecture.md/roadmap.md/contributing.md §):`

### 38

- **Was:** ``**Stage 0 — enforce from Phase 0 (per `ROADMAP.md`, `ARCHITECTURE.md §12`).** Wire import-linter dependency contracts, the anti-deployment CI test, and the no-order-bypasses-Risk CI test before any feature work. These are non-negotiable and cheap to add first. *Benchmark that changes this: none — these are permanent invariants.*``
- **Now:** ``**Stage 0 — enforce from Phase 0 (per `roadmap.md`, `architecture.md §12`).** Wire import-linter dependency contracts, the anti-deployment CI test, and the no-order-bypasses-Risk CI test before any feature work. These are non-negotiable and cheap to add first. *Benchmark that changes this: none — these are permanent invariants.*``

### 39

- **Was:** ``**Stage 2 — build order (follows `ROADMAP.md` P0→P13).** Stand up PostgreSQL 17 (with AGE + pgvector) + S3/MinIO + Valkey + Redpanda/NATS first (Core Infra); then market data (Databento/Norgate adapters) and the Market-Intelligence/KG layer; then the feature store (in-house on primitives), strategies, portfolio, risk, the two-tier backtester (Rust engine), execution/broker adapters, paper, live-small, and finally the continuous-research/monitoring planes. *Benchmark that changes ordering: none — the spine is fixed by architecture; only tool substitutions inside a category are ADR-driven.*``
- **Now:** ``**Stage 2 — build order (follows `roadmap.md` P0→P13).** Stand up PostgreSQL 17 (with AGE + pgvector) + S3/MinIO + Valkey + Redpanda/NATS first (Core Infra); then market data (Databento/Norgate adapters) and the Market-Intelligence/KG layer; then the feature store (in-house on primitives), strategies, portfolio, risk, the two-tier backtester (Rust engine), execution/broker adapters, paper, live-small, and finally the continuous-research/monitoring planes. *Benchmark that changes ordering: none — the spine is fixed by architecture; only tool substitutions inside a category are ADR-driven.*``
