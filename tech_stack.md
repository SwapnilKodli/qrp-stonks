# TECH_STACK.md — The Technology Constitution of the Quantitative Research Platform (QRP)

> **Status:** Accepted (v1.0) · **Owner:** CTO / Distinguished Architect / Principal Infrastructure Engineer / Quant Platform Lead · **Date:** 2 August 2026
> **Binding on:** all contributors and Claude Code. Subordinate to `skill.md`, `ARCHITECTURE.md`, `ROADMAP.md`, `CONTRIBUTING.md`. This document is the **evidence base *behind* `ARCHITECTURE.md §2`**, not a licence to contradict it; where independent research indicates a presumptive choice is suboptimal, this document says so plainly and recommends a specific ADR rather than silently substituting.

---

## TL;DR

- **The stack is validated, with two material amendments flagged for ADR.** The `ARCHITECTURE.md §2` presumptive choices (Python 3.12 + Rust/PyO3, PostgreSQL 17, ClickHouse + ArcticDB, Valkey, Redpanda + NATS, Polars/DuckDB, PyTorch + sklearn/XGBoost/LightGBM baselines, self-hosted MLflow with `@champion`/`@challenger` aliases, Apache AGE + pgvector, Dagster + Temporal, Keycloak, Vault, OTel/Prometheus/Grafana/Loki) are objectively defensible on 2025–2026 evidence. The two changes requiring an ADR are (1) **Dagster Labs' acquisition by Prefect, announced 13 July 2026**, and (2) **ArcticDB's paid-production-licence requirement**.
- **Every category ships with a pre-documented fallback because the base rate of disruption is high.** In the last 24 months Redis relicensed, KuzuDB was acquired by Apple and archived (10 Oct 2025), Tecton was absorbed by Databricks (22 Aug 2025), Weights & Biases was bought by CoreWeave for **$1.7 billion** (closed 5 May 2025), and Astral (uv/Ruff/ty) was acquired by OpenAI (19 Mar 2026). This document treats those as the empirical justification for the three-tier structure, not as edge cases.
- **The load-bearing hedges are reversibility seams, not latency bets.** Redpanda is chosen for operational simplicity and is reversible via the Kafka API; Valkey/OpenBao/OpenTofu are license-safe forks; Apache AGE co-locates the knowledge graph in Postgres so a fallback to recursive CTEs is cheap. Contested vendor benchmarks are explicitly discounted throughout.

---

## Key Findings

1. **License risk is now the dominant selection criterion, ahead of raw performance.** The Redis→Valkey, Terraform→OpenTofu, and Vault→OpenBao patterns show that a permissive licence with a credible fork is worth more than a few percent of throughput. We prefer BSD/Apache/MIT and reject BSL/SSPL as *bundled* dependencies.
2. **Single-vendor embedded engines are the highest-risk category.** KuzuDB's archival on 10 October 2025 (after Apple's acquisition) is the canonical proof; it directly validates choosing **Apache AGE as a PostgreSQL extension** over any embedded graph engine, because the fallback (Postgres recursive CTEs over our own append-only edge log) is already in-house.
3. **Vendor benchmarks conflict and must be discounted.** Redpanda claims "at least 10x faster tail latencies than Apache Kafka—with up to 3x fewer nodes," but Confluent's Jack Vanlightly found Redpanda's p99.99 latency spiked "as high as 26s" after 12 hours of sustained load and concluded it "all depends on the workload." QuestDB warns to treat all such numbers — including its own — with caution. We select on operational simplicity and reversibility, not contested latency claims.
4. **Two presumptive choices need governance action.** Dagster remains the Primary data/ML orchestrator, but the Prefect acquisition (announced 13 July 2026) requires **ADR-0007** with Airflow 3.x as the armed fallback. ArcticDB requires **ADR-0003** to resolve its paid-production-license cost, with an Iceberg+Parquet migration path documented.
5. **Regulatory alignment is favourable.** **SR 26-2** (issued 17 April 2026 by the Fed, OCC and FDIC, superseding SR 11-7) is risk-based and proportional and **explicitly excludes generative and agentic AI from scope** — which aligns cleanly with the `skill.md` axiom that *generative models may propose but never dispose*.

---

## Details

### 1. Purpose, Scope & Governing Principles

This is a **hedging document, not a preference list**. Every category carries three tiers — **Primary**, **Approved Alternative(s)**, **Rejected** — so a license change, acquisition, abandonment, or superior new entrant has a pre-documented fallback with rationale already written.

**Selection philosophy (`CONTRIBUTING.md`):** correctness > cleverness; architecture before implementation; evidence before opinion. No technology is selected for popularity, familiarity, trendiness, or GitHub stars. Every selection solves a stated engineering problem traced to a constitution section.

**Two orthogonal axes.** The **Primary / Approved-Alternative / Rejected** axis answers *"which tool for this job?"*. The **maturity tier** axis (§8: Production Approved · Conditionally Approved · Experimental · Research Only · Deprecated · Prohibited) answers *"how far into the Five Planes may it run?"*. A Primary Choice for a research-only category can be only Conditionally/Research-tier in production (e.g., Python free-threading).

### 2. Confirmed 2025–2026 Ecosystem Events (independently verified)

| Event | Verified status (Aug 2026) | Governance impact |
|---|---|---|
| **Redis relicensing** | Redis 7.4+ moved from BSD-3 to dual RSALv2/SSPLv1 (March 2024); AGPLv3 added in Redis 8.0 (May 2025); 7.2.4 last BSD release. | Redis 8.x **Prohibited** as a bundled cache; Valkey is Primary. |
| **Valkey fork** | The **Linux Foundation announced Valkey on 28 March 2024**, backed by named "Industry participants, including Amazon Web Services (AWS), Google Cloud, Oracle, Ericsson, and Snap Inc.", forked from Redis 7.2.4 under BSD-3. | License-safe Primary cache; adopted by ElastiCache/Memorystore. |
| **KuzuDB** | Company acquired by Apple; GitHub repo **archived 10 Oct 2025** with a final release; site down. MIT persists; community forks unbacked. | **Canonical case study.** Validates AGE-in-Postgres over embedded graph engines. |
| **Tecton → Databricks** | **Announced 22 August 2025** ("Tecton is Joining Databricks to Power Real-Time Data for Personalized AI Agents"); structured as an asset acquisition; reportedly based on Tecton's ~$900M valuation. | Managed feature-store SaaS carries lock-in/roadmap risk. |
| **Weights & Biases → CoreWeave** | Completed **5 May 2025** per CoreWeave's investor release; **$1.7 billion** price per CoreWeave's March 2025 S-1 (vs W&B's prior ~$1.25B valuation). | W&B **Rejected** as tracker; reinforces self-hosted MLflow. |
| **Astral (uv/Ruff/ty) → OpenAI** | Announced 19 Mar 2026; tools remain MIT/Apache-2.0; regulatory approval pending at announcement. | uv/Ruff remain Primary with a named vendor tripwire (§6). |
| **ArangoDB → BSL 1.1 / Memgraph BSL / Neo4j GPLv3** | ArangoDB relicensed at v3.12; Memgraph BSL 1.1; Neo4j Community GPLv3/AGPLv3 + commercial Enterprise. | All **Rejected** as embedded KG for a permissively-licensed monolith. |
| **kdb+ DeWitt clause** | Licence forbids publishing benchmarks. | **Rejected** for TSDB — benchmark opacity + licensing violate our transparency requirement. |
| **MLflow stages deprecated** | Deprecated since MLflow 2.9.0 in favour of aliases/tags. | We use `@champion`/`@challenger` aliases (`ARCHITECTURE.md §18`). |
| **Polygon.io → Massive** | Rebrand effective 30 Oct 2025; `api.polygon.io` and `api.massive.com` run in parallel; old endpoints to be phased out with notice. | Refer to "Massive (formerly Polygon.io)". |
| **Databento live-data model** | Usage-based pricing discontinued for **live** data (US equities 13 Jan 2025; CME 16 Apr 2025; OPRA 3 Jun 2025); live now subscription-only, historical remains usage-based; **DBN** is the normalized default encoding across all APIs. | Budget live as fixed subscription; historical as usage-based. |
| **Temporal Worker Versioning** | Pre-2025 experimental Worker Versioning removed from Temporal Server March 2026; new Worker Versioning GA'd (changelog 30 Mar 2026). | Use the new GA Worker Versioning + patching only. |
| **Airflow 3.x GA** | 3.0.0 GA 22 Apr 2025; latest 3.3.0 (6 Jul 2026); SubDAGs & SLAs removed; Task Execution API, DAG versioning, FastAPI `/api/v2`. | Sanctioned alternative orchestrator. |
| **Dagster Labs → Prefect** | Acquisition announced 13 Jul 2026; products keep names/licenses/roadmaps; combined company under the Prefect name from Aug 2026. | **Material change vs `ARCHITECTURE.md §21`** → ADR-0007 required. |
| **Apache AGE PG18** | AGE supports PostgreSQL 11–18; PG18 support added 2025; Azure offers AGE managed. | AGE on PG17/18 viable. |
| **SR 26-2** | Issued 17 Apr 2026 by Fed/OCC/FDIC; supersedes SR 11-7 and SR 21-8; risk-based/proportional; **GenAI & agentic AI explicitly out of scope**; most relevant to banks > $30B assets. | Update model-risk references SR 11-7 → SR 26-2. |
| **Python free-threading** | 3.13 experimental; **3.14 (Oct 2025) officially supported (PEP 779)**; single-thread penalty cut from ~40% (3.13) to ~5–10% (3.14); not default until later this decade. | Free-threaded builds **Research Only**; default GIL build is Production. |

### 3. Per-Category Evaluations

Each category follows the required schema (Purpose · Requirements · Criteria · Candidates · Advantages/Disadvantages · Performance · Scalability · Ops · Community · Licensing · Security · Maintenance · Migration · Why selected · Why rejected · Future risks · Confidence) and terminates in the three tiers. Abbreviated for density; the tier decisions and rationale are complete.

#### 3.1 Programming Language(s) & Runtime
**Purpose/Requirements:** control-plane (Python), latency-critical hot paths (Rust), vendor-mandated SDKs (C++) — `ARCHITECTURE.md §2, §8`; `skill.md §17` (correctness > speed; vectorize then compile only where profiling proves a bottleneck). **Confidence: High.**
- **Primary:** Python 3.12+ control plane + **Rust** hot paths via PyO3/maturin (PyO3 0.29+ requires Rust ≥1.83; supports abi3 and free-threaded abi3t).
- **Approved Alternatives:** **C++** only behind a mandated vendor SDK adapter (Primary *for that adapter only*; migration low — already port-isolated). **Cython/Numba** for small numeric hot paths (preferred when a full Rust crate is unjustified; lower perf ceiling).
- **Rejected:** **Julia** (thin production-ops ecosystem — *would win* for a research-only numerics shop); **Go** (weak ML/numeric ecosystem — *would win* for a network-services-first platform); **pure-C++ platform** (unsafe-by-default contradicts correctness-first — *would win* only in true HFT co-location, out of scope per `ARCHITECTURE.md §1`).

#### 3.2 Package & Dependency Management
**Purpose/Requirements:** reproducible lockfile-pinned envs binding to `config_hash` (`ARCHITECTURE.md §13`; `CONTRIBUTING.md`). **Confidence: High** (function), **Medium** (uv vendor independence post-OpenAI).
- **Primary:** **uv** (Python) + **Cargo** (Rust). Per Astral's benchmark, "uv is 8-10x faster than pip and pip-tools without caching, and 80-115x faster when running with a warm cache"; independent Real Python testing measured ~8× (JupyterLab install: pip 21.4s vs uv 2.6s). Lockfiles committed; resolved digests feed `config_hash`.
- **Approved Alternatives:** **Poetry** — becomes Primary if uv governance degrades post-acquisition (license change or agent-agenda skew); migration moderate. **Pixi** for CUDA/native scientific stacks.
- **Rejected:** **pip+pip-tools alone** (too slow at CI scale — *would win* for a tiny zero-tooling project); **Conda/mamba as primary** (channel-license ambiguity — *would win* for GPU/CUDA-first science); **PDM** (smaller community).

#### 3.3 Backend & API Framework
**Requirements:** `/v1`-versioned, idempotent, `asof`-mandatory services across the Five Planes (`ARCHITECTURE.md §18, §22`). **Confidence: High.**
- **Primary:** **FastAPI** + Pydantic v2 (Uvicorn/Gunicorn).
- **Approved Alternatives:** **Litestar** (Primary if DI/msgspec throughput becomes a measured bottleneck; migration moderate, shared Pydantic models ease it); **Rust `axum`** for APIs on a Rust hot path.
- **Rejected:** **Django REST** (ORM-monolith conflicts with our adapter split — *would win* for batteries-included CRUD/admin); **Flask** (sync-first, manual OpenAPI).

#### 3.4 Frontend, Desktop & Mobile
**Requirements:** research/monitoring/governance-gate UI, not a discretionary trading GUI (`ARCHITECTURE.md §1`). **Confidence: High.**
- **Primary:** **React + TypeScript + Vite**.
- **Approved Alternatives:** **SvelteKit** (Primary if bundle/render latency dominate; migration high — rewrite); **Vue 3**; **Tauri** for any future desktop shell. Mobile out of scope (responsive web + Grafana).
- **Rejected:** **Electron** (RAM/security surface — *would win* for deep-OS-integration desktop apps); **Angular** (heavier for a small UI team); native mobile (no requirement).

#### 3.5 Relational Database (System of Record)
**Requirements:** bitemporal SoR; hosts AGE, pgvector, `research_memory`, `validation_history`, `model_drift_history`, `research_queue`; append-only audit; `asof` mandatory (`ARCHITECTURE.md §6, §6.4`). **Confidence: High.**
- **Primary:** **PostgreSQL 17** (single SoR hosting AGE + pgvector).
- **Approved Alternatives:** **PostgreSQL 18** — promote once all extensions are green in CI (tripwire); migration low (`pg_upgrade`). **TimescaleDB-on-Postgres** if tiers consolidate.
- **Rejected:** **MySQL/MariaDB** (no AGE/pgvector — *would win* for simple OLTP with existing MySQL ops); **CockroachDB/Yugabyte** (BSL/complexity — *would win* for global multi-writer OLTP); **Oracle/SQL Server** (cost/lock-in).

#### 3.6 Time-Series / Analytical Tier
**Benchmark conflict:** QuestDB's own posts claim up to 4.8× faster ingest and 27× faster last-point vs ClickHouse *while conceding ClickHouse wins large range/aggregation scans*, and warn to distrust all such benchmarks including their own; KX's TSBS post is vendor-authored; ClickBench is ClickHouse-authored but open/reproducible. **We discount vendor numbers**; our dominant pattern (wide feature aggregation over history) favours ClickHouse, ingest is bounded (mid-frequency). **Confidence: High** on the split; **Medium** on the exact crossover.
- **Primary:** **ClickHouse** (Apache-2.0).
- **Approved Alternatives:** **QuestDB** (sanctioned; Primary if sustained ingest/last-point latency becomes binding; migration moderate); **TimescaleDB** (Primary if collapsing the tier into Postgres for ops simplicity; tripwire: within single-node headroom).
- **Rejected:** **kdb+/KDB-X** (DeWitt clause + licensing — *would win* in HFT tick analytics, out of scope); **InfluxDB** (v3 churn, weaker SQL — *would win* for pure DevOps metrics); **DuckDB as the TSDB** (embedded, not concurrent server — but Primary for SQL-on-Parquet).

#### 3.7 Versioned PIT Research Store, Data Lake & Object Storage
**Requirements:** versioned PIT DataFrames with time-travel (`ARCHITECTURE.md §6`; `skill.md §8, §15`). **License caution:** ArcticDB uses a BSL-style Software License Agreement; **production/commercial use requires a paid license** (it powers Man Group's front-office analytics) → **ADR-0003**. **Confidence: High** (fit), **Medium** (licensing cost).
- **Primary:** **ArcticDB** on **S3/MinIO** with **Parquet/Arrow**; relational SoR in Postgres.
- **Approved Alternatives:** **Apache Iceberg + Parquet on S3 via DuckDB/Polars** — Primary if ArcticDB's licence terms are unacceptable or vendor risk materializes (tripwire: quote > budget or cadence stall); migration moderate-high (reimplement versioning via Iceberg snapshots + catalog). **LanceDB/Lance** (versioned columnar + embeddings; Conditionally Approved). **Delta Lake** where Spark exists.
- **Rejected:** **home-grown Parquet versioning** (reinvents the above poorly); **HDFS** (anachronism — *would win* only in legacy Hadoop estates); **legacy Arctic (MongoDB-backed)** (superseded — ArcticDB has no MongoDB dependency).

#### 3.8 DataFrame / Compute Engine
**Requirements:** feature transforms with offline/online parity from one code path (`ARCHITECTURE.md §7`). Polars/DuckDB are an order of magnitude faster than Dask/PySpark on Polars' PDS-H (TPC-H-derived) benchmark; independent ETL tests report ~3–10× over pandas. **Confidence: High.**
- **Primary:** **Polars** (primary engine) + **DuckDB** (SQL-on-Parquet) + **pandas** (research boundary/interop only).
- **Approved Alternatives:** **DuckDB as primary transform** where naturally SQL (migration trivial — both Arrow-native); **Dask/Ray** only past single-node memory that streaming can't handle (tripwire).
- **Rejected:** **pandas as primary compute** (single-threaded, no optimizer, OOM — *would win* for small-data prototyping); **PySpark** (JVM cluster overhead — *would win* for genuine multi-TB distributed ETL); **Vaex** (stagnant).

#### 3.9 Machine Learning Framework & Baselines
**Requirements:** complex ML only if it beats parsimonious regularized linear baselines under purged CV (`skill.md §6`); no LLM in validation/promotion/sizing/risk-veto (`skill.md`, `ARCHITECTURE.md §22.7`). **Confidence: High.**
- **Primary:** **PyTorch** + **scikit-learn + XGBoost + LightGBM** as mandatory
  baselines.
- **SciPy** ships as scikit-learn's required substrate and is used directly by
  `qrp/portfolio` for hierarchical clustering (ADR-0023, Tier 2, Accepted).
  **Recorded here on 2026-08-12 under ruling G1** (`governance.md` §4.2.1): a
  correction of a constitution's statement of fact to match measured reality is
  Tier 2 and self-accepts. The measurement that makes the old text false is
  `uv.lock`, which has carried scipy since ADR-0023. This is the deadlock
  ADR-0025 named — a Tier 2 dependency addition that could not record itself.
- **Approved Alternatives:** **JAX** (Primary for a specific research program needing composable transforms; isolated migration); **CatBoost** for categorical-heavy features.
- **Rejected:** **TensorFlow/Keras** (declining research mindshare/API churn — *would win* for TPU/TF-Serving shops); **any LLM in validation/promotion/sizing/risk-veto** (**Prohibited** — generative models propose, never dispose).

#### 3.10 Experiment Tracking & Model Registry
**Requirements:** `@champion`/`@challenger` aliases feeding the Governance Gate (`ARCHITECTURE.md §18`); stages deprecated since MLflow 2.9.0. **Confidence: High.**
- **Primary:** **Self-hosted MLflow** with aliases; registry on our Postgres.
- **Approved Alternatives:** **Aim** or **Neptune (self-hosted)** (Primary if MLflow registry ergonomics block us; moderate migration); **DVC** for pointer-based data/model versioning.
- **Rejected:** **Weights & Biases** (SaaS + CoreWeave acquisition, $1.7B, → residency/roadmap risk — *would win* for best hosted UX outside regulatory constraints); **Comet/ClearML SaaS** (lock-in).

#### 3.11 Feature Store
**Requirements:** offline/online parity from one transformation module; PIT-correct, leakage-tested; CPCV structurally enforced (`ARCHITECTURE.md §7`; `skill.md §8`). **Confidence: High** (build-on-primitives), **Medium** (Feast fit).
- **Primary:** **In-house feature store on our own primitives** (offline: ArcticDB/ClickHouse; online: Valkey; one transformation code path) — maximizes control over non-negotiable PIT/leakage semantics.
- **Approved Alternatives:** **Feast** (Apache-2.0, PIT-correct joins, contributors from NVIDIA/Shopify/Walmart) — Primary if in-house maintenance exceeds Feast integration and its PIT passes our leakage CI; moderate migration.
- **Rejected:** **Tecton** — Databricks acquisition (22 Aug 2025) + SaaS lock-in conflict with on-prem governance; **would win** for a Databricks-native shop needing turnkey serving (Databricks cites "Sub-10 ms latency, sub-100ms freshness, and 99.99% uptime"). **Hopsworks** (heavier footprint).

#### 3.12 Knowledge Graph Database
**Requirements:** as-of projection over an append-only event-sourced edge log; **no "latest" method exists**; sub-100ms 2-hop as-of traversal (`ARCHITECTURE.md §20, §6.4`). AGE supports PG 11–18; parent Bitnine → "SKAI Worldwide" pivot (2025) is a cadence risk. **Confidence: High** (fit/license), **Medium** (cadence).
> **AMENDED 2026-08-12 — ADR-0021, ratified by Founder (S. Kodli), Tier 4.**
> **The Primary and the Approved Alternative below are SWAPPED.** The as-of
> projection is **Postgres SQL over the append-only edge log**; **Apache AGE is
> installed as an exploration tool and is NOT load-bearing.** Measured basis: a
> 2-hop as-of traversal took **0.95 ms** via recursive CTE at 100k nodes / 1M
> edges, against AGE's **39.27 ms** at one-hundredth that scale. The §3.12
> tripwire below — *"2-hop as-of traversal misses sub-100ms SLO"* — is what
> fired, before AGE was ever load-bearing. Moves with `ARCHITECTURE.md` §20.

- **Primary:** **Postgres recursive CTEs** over the append-only edge log, in the
  same PostgreSQL 17 instance. Measured 0.95 ms median, 2-hop, 1M edges.
- **Exploration only, not load-bearing:** **Apache AGE**, installed on the PG17
  image (`1.7.0~rc0`) for Cypher exploration. **Nothing in the platform may
  depend on it**, and no AGE Cypher exists anywhere in the tree.
- **Approved Alternatives:** **Apache AGE** as the projection, should the SQL path
  ever miss the sub-100 ms SLO (it does not, by two orders of magnitude). **ArcadeDB (Apache-2.0)** if graph analytics outgrow AGE (tripwire: sub-100ms SLO miss under load).
- **Rejected:** **KuzuDB** (archived 10 Oct 2025 — dead for new work; *would have won* for embedded OLAP graph pre-archival — its fate is why we default to a Postgres extension); **Neo4j** (GPLv3/commercial, JVM, separate ops — *would win* for a graph-first product needing GDS's 500+ algorithms); **Memgraph/ArangoDB** (BSL, not OSI-open — *would win* for in-memory ultra-low-latency or multi-model where BSL is acceptable); **Neptune/TigerGraph** (managed lock-in).

#### 3.13 Vector Database
**Requirements:** similarity search over `research_memory` at current corpus scale; pgvector chosen over a dedicated vector DB (`ARCHITECTURE.md §22.8`). **Confidence: High** at current scale.
- **Primary:** **pgvector** with HNSW (co-located in the SoR — one datastore, transactional consistency with `research_memory` rows).
- **Approved Alternatives:** **Qdrant** (Apache-2.0) — Primary if corpus/ANN latency exceeds pgvector's envelope (tripwire: HNSW recall/latency SLO breach); migration moderate (dual-write, backfill). **LanceDB** for vectors + versioned columnar.
- **Rejected:** **Milvus** (ops heft — *would win* at billions of vectors with GPU ANN); **Pinecone** (SaaS lock-in — *would win* for zero-ops managed scale); any dedicated DB now (contradicts §22.8 at current scale).

#### 3.14 Caching
**Confidence: High.**
- **Primary:** **Valkey** (BSD-3, Linux Foundation; multi-threaded I/O in 8.x; adopted by ElastiCache/Memorystore).
- **Approved Alternatives:** **Dragonfly** (Primary if single-node vertical throughput dominates and license remains acceptable; migration low — Redis-wire compatible); **Memcached** for pure ephemeral caching.
- **Rejected:** **Redis 8.x** (AGPLv3/SSPL/RSALv2 — *would win* only if a Redis-Ltd-only module were mandated and licensed); **Hazelcast** (JVM, heavier).

#### 3.15 Message Queue & Streaming Platform
**Requirements:** durable replayable event log (crash recovery, order-lifecycle FSM — `ARCHITECTURE.md §5, §10`) + low-latency control signals. **Benchmark conflict:** Redpanda claims "at least 10x faster tail latencies…with up to 3x fewer nodes," but Vanlightly found Redpanda's p99.99 spiked "as high as 26s" after 12h of sustained load (NVMe write degradation) and concluded "Apache Kafka might deliver higher throughput and lower end-to-end latency…It all depends on the workload"; an April 2026 identical-VM test found Kafka higher throughput (211K vs 89K rec/s) in that config. **We select Redpanda for operational simplicity (single C++ binary, no JVM/ZooKeeper/GC) and Kafka-API reversibility, not latency claims.** **Confidence: High** (roles), **Medium** (Redpanda vs Kafka pick — reversible).
- **Primary:** **Redpanda** (durable Kafka-API log) + **NATS** (control signals).
- **Approved Alternatives:** **Apache Kafka (KRaft, Apache-2.0)** — Primary if we need the full ecosystem (Connect/ksqlDB), if Redpanda's BSL feature-gating blocks us, or if sustained throughput/stability regresses (tripwire, per Vanlightly); **migration low precisely because Redpanda is Kafka-API compatible — this compatibility is the core hedge**. **Valkey Streams** for lightweight intra-service queues.
- **Rejected:** **RabbitMQ** (not a replayable log — *would win* for task-queue/RPC routing); **Pulsar** (ops complexity — *would win* for geo-replicated multi-tenant messaging); **NATS as the durable log** (JetStream durability weaker than a log-structured broker for our audit/replay needs).

#### 3.16 Workflow Orchestration
**Requirements:** launch research automatically, **deploy never** (`ARCHITECTURE.md §21`); durable governance workflows; data-lineage-aware ML pipelines. **Confidence: High** (role split), **Medium** (Dagster post-acquisition).
- **Primary:** **Dagster** (asset-based Software-Defined Assets → lineage/freshness/partitions first-class; excellent local dev) for data/ML pipelines + **Temporal** (event-sourced durable execution) for governance workflows (Research→Production gate, four-eyes, armed rollback). **ADR-0007 required** to record the Prefect acquisition (announced 13 Jul 2026) and re-affirm.
- **Approved Alternatives:** **Apache Airflow 3.x** (Apache-2.0, ASF-governed; 3.0 GA 22 Apr 2025, latest 3.3.0; Task Execution API, DAG versioning, FastAPI `/api/v2`; SubDAGs/SLAs removed) — Primary orchestrator if Dagster's post-Prefect roadmap/licensing degrades (tripwire: OSS license change, cadence stall, or forced Dagster+ dependency); migration moderate-high (SDA→DAG re-modelling). **Prefect** as a lighter dynamic-flow alternative.
- **Rejected:** **Airflow as the *lineage* tool** (task-centric — *would win* as Primary for pure scheduled batch ETL with the largest hiring pool); **Temporal for data pipelines** (not a data orchestrator); **cron/Argo Workflows** (no lineage/durability — *would win* for simple K8s-native job scheduling).

#### 3.17 Configuration & Secrets Management
**Requirements:** content-hashed composable configs binding `config_hash`; Vault-referenced secrets with per-plane scopes (`ARCHITECTURE.md §13, §18`). **Confidence: High.**
- **Primary:** **Hydra + Pydantic Settings** (config) + **HashiCorp Vault** (secrets, referenced not inlined).
- **Approved Alternatives:** **OpenBao** (MPL-2.0 Vault fork) — Primary if Vault's BSL terms become unacceptable; migration low (API-compatible). **SOPS + age**; **Dynaconf** (config).
- **Rejected:** **raw .env as SoR** (no composition/audit — *would win* for a single-container toy); **AWS Secrets Manager as sole store** (cloud lock-in — *would win* in an all-AWS deployment); **Consul KV for secrets** (not purpose-built).

#### 3.18 Observability (Logging · Metrics · Tracing · Monitoring · Alerting)
**Requirements:** structured JSON logs carrying `run_id`/`config_hash`/`correlation_id`; SLOs incl. continuous-research; burn-rate alerting (`ARCHITECTURE.md §11, §16`). **Confidence: High.**
- **Primary:** **OpenTelemetry** → **Prometheus** (metrics) + **Loki** (logs) + **Tempo/Jaeger** (traces) + **Grafana** (dashboards) + **Alertmanager** (burn-rate).
- **Approved Alternatives:** **VictoriaMetrics** (Primary if Prometheus cardinality/retention costs dominate; migration low — Prometheus-compatible); **Grafana Mimir**; **SigNoz** (ClickHouse-backed; Conditionally Approved since we already run ClickHouse).
- **Rejected:** **Datadog/New Relic/Splunk** (SaaS cost/residency — *would win* for turnkey ops); **Elasticsearch/ELK** (SSPL + heavy — *would win* for full-text-log-search-heavy needs; OpenSearch Apache-2.0 fork noted).

#### 3.19 Containerization, Orchestration, IaC & Cloud
**Requirements:** reproducible deployment of separate process groups per plane; Kubernetes deferred (`ARCHITECTURE.md §2, §18`). **Confidence: High.**
- **Primary:** **Docker** (+ compose) now; **OpenTofu** (MPL-2.0) for IaC; **cloud-neutral** with S3/MinIO as the portability seam (AWS/GCP/Azure/on-prem).
- **Approved Alternatives:** **Kubernetes** (+ Helm/Argo CD) — promote past single-node/compose limits (tripwire: autoscaling, multi-node HA, or the Temporal Worker Controller K8s operator); migration moderate. **Terraform** if enterprise tooling forces it (accept BSL). **Nomad** as a lighter scheduler.
- **Rejected:** **Kubernetes now** (premature complexity per §2 — *would win* immediately at multi-team/multi-node scale); **Terraform as default** (BSL — OpenTofu preferred); **serverless-first** (stateful-plane mismatch — *would win* for spiky stateless workloads); **Podman** (fine, Docker's ecosystem parity keeps it Primary).

#### 3.20 CI/CD, Testing, Property Testing & Benchmarking
**Requirements:** mandatory gates — leakage, as-of graph replay determinism, prediction-resolution idempotency, anti-deployment, no-order-bypasses-Risk (`ARCHITECTURE.md §12`; `CONTRIBUTING.md`); coverage as a gap-finder not a KPI (Inozemtseva & Holmes 2014). **Confidence: High.**
- **Primary:** **GitHub Actions + uv**; **pytest + Hypothesis + pytest-benchmark**; **cargo test + criterion** (Rust); gitleaks pre-commit + trufflehog scheduled; SBOM + SLSA provenance.
- **Approved Alternatives:** **GitLab CI / self-hosted runners / Dagger** (Primary on residency/cost grounds; migration moderate); **nox/tox** for local matrices.
- **Rejected:** **Jenkins** (plugin maintenance — *would win* for complex on-prem legacy); **unittest-only** (no property testing); **Travis/CircleCI** (no advantage here).

#### 3.21 Static Analysis, Formatting, Linting, Type Checking, Docs
**Requirements:** Ruff (explicit `select`), mypy `--strict`, import-linter contracts, complexity limits, Rust clippy `-D warnings` (`CONTRIBUTING.md`; `ARCHITECTURE.md §3`). **Confidence: High** (function), **Medium** (Astral vendor independence).
- **Primary:** **Ruff** + **mypy --strict** + **import-linter** + **clippy** (Rust) + **MkDocs Material** (docs); ADRs in Nygard format.
- **Approved Alternatives:** **Pyright** (Primary if mypy speed/inference blocks us; low migration); **ty** once GA (Conditionally Approved); **Sphinx** for autodoc/PDF; **flake8+black** as an emergency fallback if Ruff governance degrades (tripwire; low migration — Ruff is a superset).
- **Rejected:** **Pylint as primary** (slow — *would win* where its unique checks are mandated); **black+isort+flake8 stack** (Ruff replaces all three faster); **no import-linter** (non-negotiable).

#### 3.22 Backtesting Engine
**Requirements:** two-tier — vectorized screen (never for go/no-go) + event-driven high-fidelity Rust engine; structural impossibility of look-ahead; ONE execution abstraction across backtest/paper/live (`ARCHITECTURE.md §8, §5`; `skill.md §16`). **Confidence: High.**
- **Primary:** **In-house Rust event-driven engine** (via PyO3) + **Polars-based vectorized screen** (screen never gates go/no-go).
- **Approved Alternatives:** **NautilusTrader** (Rust/Python, event-driven, LGPL) — Primary for the event engine if in-house maintenance exceeds its integration cost *and* it can wrap behind our single `ExecutionPort` (tripwire); migration high. **vectorbt** for research-only exploration.
- **Rejected:** **backtrader** (unmaintained, look-ahead footguns — *would win* for quick retail prototyping); **Zipline/zipline-reloaded** (dated, US-equity-centric — *would win* for classic daily US-equity research); **any engine with a separate live path** (violates the single-execution-abstraction rule).

#### 3.23 Market-Data & Broker Interfaces
**Requirements:** PIT-correct ingestion (`skill.md §8`; `ARCHITECTURE.md §19` — SEC EDGAR 10 req/s + mandatory User-Agent, ALFRED vintages, CIK/LEI/FIGI resolution) and order routing behind a Hexagonal port. **Confidence: High.**
- **Primary (data):** **Databento** (DBN normalized encoding; live subscription, historical usage-based) + **Norgate** (survivorship-free EOD), all behind adapters. **Primary (broker/exec):** **Interactive Brokers**; **Alpaca** (equities); **CCXT** (crypto).
- **Approved Alternatives:** **Massive (formerly Polygon.io)** — Primary data vendor if Databento's subscription economics or coverage don't fit (tripwire); migration low (adapter swap). **Refinitiv** where mandated (accept C++ SDK). Multiple broker adapters coexist by design.
- **Rejected as *sole* dependency:** any single vendor (concentration risk); **kdb+-tick** (licensing). Vendor lock-in is mitigated structurally by ports/adapters — no vendor is "rejected" so much as **isolated**.

#### 3.24 GPU & Distributed Computing
**Requirements:** accelerate training only where baselines are beaten under purged CV; scale only past single-node (`skill.md §17`). **Confidence: High.**
- **Primary:** **CUDA-backed PyTorch** for GPU training; single-node Polars/DuckDB otherwise.
- **Approved Alternatives:** **Ray** or **Dask** (Primary only past single-node limits — tripwire: dataset/model exceeds node capacity and isn't streamable); **JAX+XLA on TPU** for specific research.
- **Rejected:** **Spark MLlib** (JVM, dated ML — *would win* for Spark-native feature+train); **defaulting to a cluster** (contradicts §17 and ops simplicity).

#### 3.25 Visualization, Dashboards, Charting, Notebooks
**Confidence: High.**
- **Primary:** **Plotly** + **TradingView Lightweight Charts** + **Perspective**; **JupyterLab**.
- **Approved Alternatives:** **Marimo** (Primary notebook if reactive/reproducible, no-hidden-state notebooks better serve research hygiene per `skill.md`; low-moderate migration); **Bokeh/HoloViews**; **Streamlit/Dash** for quick internal tools.
- **Rejected:** **matplotlib as primary interactive** (static — retained for publication figures); **Tableau/PowerBI** (SaaS/licensing, weak code-first reproducibility — *would win* for analyst self-serve BI).

#### 3.26 Build System (Mixed Python + Rust) & Plugin Architecture
**Requirements:** one reproducible build across Python+Rust; Hexagonal ports as the plugin seam; import-linter enforces boundaries (`ARCHITECTURE.md §3`). **Confidence: High.**
- **Primary:** **maturin + Cargo + uv**; plugins via entry points + `typing.Protocol` adapters behind ports.
- **Approved Alternatives:** **setuptools-rust** (Primary if a complex mixed C/C++/Rust build outgrows maturin; moderate migration); **pluggy** for a richer plugin registry.
- **Rejected:** **Bazel** (hermetic but heavy for our size — *would win* at multi-language megascale monorepos); **hand-rolled build scripts** (non-reproducible).

#### 3.27 Authentication & Authorization
**Requirements:** OIDC/MFA, RBAC with separation of duties, four-eyes for live promotion, immutable hash-chained audit (`ARCHITECTURE.md §14`). **Confidence: High.**
- **Primary:** **Keycloak** (OIDC + OAuth2 + RBAC + MFA; Apache-2.0), with app-level four-eyes and hash-chained audit.
- **Approved Alternatives:** **Ory (Hydra/Kratos)** (Primary for headless API-first identity; moderate migration); **Authentik** (lighter).
- **Rejected:** **Auth0/Okta/Cognito** (SaaS lock-in/residency — *would win* for cloud-first zero-ops identity); **home-grown auth** (never — security anti-pattern).

#### 3.28 Backup & Disaster Recovery
**Requirements:** immutable append-only audit; crash recovery from the event log; reproducibility by construction (`ARCHITECTURE.md §5, §10, §14`). **Confidence: High.**
- **Primary:** **pgBackRest** (Postgres WAL + PITR) + **versioned S3/MinIO with Object Lock (WORM)** + **Redpanda tiered storage** (replayable recovery source) + **mandatory scheduled restore drills** (a backup is not a backup until a restore is tested); documented RPO/RTO.
- **Approved Alternatives:** **Barman** (Postgres backup alt; low migration); **Velero** if/when Kubernetes is adopted; **restic** for file-level.
- **Rejected:** **pg_dump as sole strategy** (no PITR — *would win* only for small dev DBs); **snapshot-only with no restore testing**; **single-region only** (no DR).

### 4. Technology Evaluation Matrices (★ = judgement call)

**4.1 Time-Series / Analytical**

| Candidate | Ingest | Analytical scan | Scalability | Community | License risk | Future | DX |
|---|---|---|---|---|---|---|---|
| ClickHouse (Primary) | H | **H** | H | H | L (Apache-2.0) | H | M★ |
| QuestDB (Alt) | **H** | M | M | M | L (Apache-2.0) | M★ | H |
| TimescaleDB (Alt) | M | M | M | H | M (Timescale Lic) | H | H |
| kdb+ (Rejected) | H | H | H | L | **H (DeWitt/comm.)** | M★ | L |

**4.2 Streaming**

| Candidate | Throughput | Tail latency | Ops simplicity | Ecosystem | License | Future |
|---|---|---|---|---|---|---|
| Redpanda (Primary) | H★ | H★ (contested) | **H** (no JVM) | H (Kafka API) | M (BSL feats) | H |
| Kafka/KRaft (Alt) | **H** | M★ | M (JVM) | **H** | L (Apache-2.0) | H |
| NATS (control) | H | H | H | M | L | H |
| RabbitMQ (Rejected) | M | M | M | H | L (MPL) | M |

**4.3 DataFrame/Compute**

| Candidate | Perf | Lazy opt | Arrow | Ecosystem | License |
|---|---|---|---|---|---|
| Polars (Primary) | **H** | Yes | Native | M (growing) | L (MIT) |
| DuckDB (Primary/SQL) | **H** | Yes | Native | H | L (MIT) |
| pandas (boundary) | L | No | Partial | **H** | L (BSD) |
| PySpark (Rejected) | M (dist) | Yes | Partial | H | L (Apache) |

**4.4 Knowledge Graph**

| Candidate | Append-only fit | Latency | Ops (co-loc) | License | Future |
|---|---|---|---|---|---|
| Apache AGE (Primary) | **H** | M★ | **H** (in PG) | L (Apache-2.0) | M★ (parent pivot) |
| PG recursive CTE (Alt) | H | M | H | L | H |
| KuzuDB (Rejected) | M | H | M | L (MIT) but **archived** | **Dead** |
| Neo4j (Rejected) | M | H | L (JVM, separate) | **M (GPLv3/comm.)** | H |
| Memgraph/Arango (Rejected) | M | H | M | **M (BSL)** | M |

**4.5 Orchestration**

| Candidate | Lineage | Durability | Local test | Corporate stability | License |
|---|---|---|---|---|---|
| Dagster (Primary) | **H** (assets) | M | H | **M** (→Prefect 13 Jul 2026) | L (Apache-2.0) |
| Temporal (Primary/gov) | L | **H** (event-sourced) | M | H | L (MIT) |
| Airflow 3.x (Alt) | M | M | M | **H** (ASF) | L (Apache-2.0) |
| Prefect (Alt) | M | M | H | M (now parent) | L (Apache-2.0) |

### 5. Rejection Log (institutional memory)

1. **kdb+/KDB-X** — considered for tick analytics; rejected for DeWitt-clause benchmark opacity + prohibitive licensing; **would win** in latency-critical HFT tick research (out of scope); trade-off: forgo the fastest tick engine for transparency/license safety.
2. **Redis 8.x** — considered as cache; rejected on AGPLv3/SSPL/RSALv2; **would win** if a Redis-Ltd-only module were mandated; trade-off: none material (Valkey is wire-compatible).
3. **KuzuDB** — considered as embedded OLAP graph; rejected because archived post-Apple (10 Oct 2025); **would have won** for in-process multi-hop analytics pre-archival; trade-off: lose embedded-graph speed for AGE's co-located durability. *The canonical justification for this whole document.*
4. **Neo4j / Memgraph / ArangoDB** — considered as KG; rejected on GPLv3/commercial (Neo4j) and BSL (Memgraph/Arango) + separate ops domain; **would win** for a graph-first product needing GDS algorithms or in-memory graph latency; trade-off: fewer native algorithms vs one security/backup domain.
5. **Tecton** — considered as feature store; rejected on Databricks acquisition (22 Aug 2025) + SaaS lock-in; **would win** for a Databricks-native shop needing turnkey sub-10ms serving; trade-off: own more plumbing for PIT/leakage control.
6. **Weights & Biases** — considered as tracker; rejected on CoreWeave acquisition ($1.7B, closed 5 May 2025) + SaaS residency; **would win** for best hosted UX outside regulatory constraints; trade-off: MLflow's plainer UX for self-hosting.
7. **PySpark / Dask (as default)** — rejected as unjustified at single-node mid-frequency scale; **would win** at genuine multi-TB distributed ETL; trade-off: a re-architecture step if we outgrow one node.
8. **Kubernetes (now)** — rejected as premature complexity; **would win** at multi-node HA/autoscaling; trade-off: a compose→manifests migration when scale arrives.
9. **Terraform / Vault (BSL)** — using **OpenTofu**/**OpenBao** forks where possible; **would win** where enterprise-only features force them; trade-off: slightly smaller fork ecosystems.
10. **TensorFlow** — rejected for declining research mindshare/API churn; **would win** for TPU/TF-Serving-centric or existing-TF shops; trade-off: fewer TPU-first conveniences.
11. **backtrader / Zipline** — rejected for maintenance/look-ahead risk; **would win** for quick retail/daily-equity prototyping; trade-off: build cost of our Rust engine.
12. **Datadog / Elastic (SSPL)** — rejected on cost/residency/license; **would win** for turnkey ops or full-text-log-search-heavy needs; trade-off: run more of our own observability stack.
13. **Julia / Go (as core language)** — rejected on ecosystem/hiring fit; **Julia would win** for a research-only numerics shop, **Go** for a network-services-first platform; trade-off: accept Python's GIL + Rust's learning curve.

### 6. Future Re-Evaluation, Tripwires & Cadence

**Cadence:** full stack review **quarterly**; license/CVE watch **continuous** (automated SBOM diff + advisory feeds); each ADR carries a review-by date.

**Named tripwires (auto-open an ADR):**
- **uv/Ruff/ty (Astral→OpenAI):** any future license change, feature-prioritization skew, or governance signal → evaluate Poetry/Pyright/flake8 fallbacks.
- **Dagster (→Prefect):** OSS license change, cadence stall, or forced Dagster+ dependency → migrate Primary to Airflow 3.x (ADR-0007 open).
- **ArcticDB:** license quote > budget or upstream cadence stall → migrate to Iceberg+Parquet versioning (ADR-0003).
- **Apache AGE:** PG18+ support lags > 2 minor PG releases, or 2-hop as-of traversal misses sub-100ms SLO → fall back to Postgres recursive CTEs / ArcadeDB.
- **Redpanda:** sustained-throughput/stability regression under load (per Vanlightly-style tests) or BSL feature-gating blocks us → switch to Kafka (KRaft) via the shared Kafka API.
- **pgvector:** HNSW recall/latency SLO breach at target corpus → adopt Qdrant.
- **Valkey:** governance/cadence regression → evaluate Dragonfly.
- **Python free-threading:** promote from Research Only when the full C-extension set (NumPy, PyArrow, PyTorch, Polars, PyO3 modules) is verified GIL-free and the single-thread penalty is negligible.
- **Scope creep to HFT:** if scope ever expands to true HFT (contradicting `ARCHITECTURE.md §1`), re-open TSDB and language decisions.

### 7. Versioning Policy

- **Pinning:** uv lockfile + `Cargo.lock` committed; images pinned by digest. Resolved lock digests feed `config_hash`, so a result is reproducible from (code, data `asof`, model, config, **trial count**) per `skill.md §15`.
- **Updates:** Renovate/Dependabot PRs batched weekly; security patches expedited.
- **Breaking changes:** SemVer 2.0.0; deprecation ≥ 2 MINOR releases overlap, removal only on MAJOR (`CONTRIBUTING.md`). An ADR is required to change any core technology.
- **LTS bias:** prefer LTS/stable channels for production planes; experimental builds confined to Research Only.
- **Reproducibility binding:** any dependency change that alters `config_hash` invalidates cached validation results and requires re-running the promotion gate.

### 8. Experimental Technology Tiers (maturity axis — orthogonal to Primary/Alt/Rejected)

| Tier | Definition | Examples (Aug 2026) | Promotion requirement |
|---|---|---|---|
| **Production Approved** | May run in Inference/Deployment planes | Python (GIL build), Rust, PostgreSQL 17, ClickHouse, Valkey, Redpanda, NATS, FastAPI, MLflow, Keycloak, Vault/OpenBao, OTel/Prometheus/Grafana/Loki, Polars, DuckDB, PyTorch, sklearn/XGBoost/LightGBM, Apache AGE, pgvector, Dagster, Temporal | n/a |
| **Conditionally Approved** | Production with constraints/waiver | QuestDB, TimescaleDB, Airflow 3.x, ty, SigNoz, Marimo, PostgreSQL 18 | Passes CI gates on our workloads + owner sign-off |
| **Experimental** | Non-production planes; time-boxed spikes | LanceDB, Dragonfly, ArcadeDB, NautilusTrader | Benchmarked vs incumbent + ADR |
| **Research Only** | Research plane only, never production | Python 3.14 free-threaded build, JAX-on-TPU spikes | Full C-extension GIL-free verification |
| **Deprecated** | Scheduled removal (≥2 MINOR overlap) | MLflow *stages* API | Replacement migrated |
| **Prohibited** | Never permitted | Redis 8.x (as dependency); **any LLM in validation/promotion/sizing/risk-veto**; kdb+ (license); unmaintained backtesters with look-ahead | n/a |

**Interaction rule:** a Primary Choice that is only *Research Only* on the maturity axis (e.g., free-threaded Python) may **not** be used in production even though it is the "best tool"; a Rejected tool is simply absent from all tiers.

### 9. Interoperability, Topology & Diagrams

**Seams:** Arrow/Parquet is the universal zero-copy data boundary (Polars ↔ DuckDB ↔ ArcticDB ↔ PyTorch ↔ ClickHouse). Databento **DBN** normalizes market data at ingest; entity resolution to CIK/LEI/FIGI (`ARCHITECTURE.md §19`). The Kafka wire protocol is the streaming seam (Redpanda↔Kafka interchangeable). OIDC (Keycloak) + OTel are cross-cutting. Every historical read requires `asof` (`ARCHITECTURE.md §6`).

**Compatibility matrix (load-bearing):** Python 3.12 ↔ PyO3 0.29+/maturin (abi3) ↔ Rust ≥1.83; Apache AGE ↔ PostgreSQL 11–18; pgvector ↔ PostgreSQL 13+; Polars/DuckDB ↔ Arrow; MLflow registry ↔ Postgres backend.

**9.1 Integrated stack**

```mermaid
flowchart TB
  subgraph Ingest["Market Intelligence (ARCHITECTURE §19)"]
    DB[Databento DBN]; MASS[Massive ex-Polygon]; NG[Norgate]; EDGAR[SEC EDGAR PIT]
  end
  subgraph Store["Storage (ARCHITECTURE §6)"]
    PG[(PostgreSQL 17 SoR + AGE + pgvector)]; CH[(ClickHouse)]; ADB[(ArcticDB on S3/MinIO)]; OBJ[(S3/MinIO Parquet)]
  end
  subgraph Compute["Compute / Features (§7,§8)"]
    POL[Polars]; DUCK[DuckDB]; RUST[Rust event engine via PyO3]; PT[PyTorch/sklearn/XGB/LGBM]
  end
  subgraph Bus["Event/Control (§5,§10)"]
    RP[[Redpanda log]]; NATS[[NATS signals]]
  end
  subgraph Plane["Five Planes (§18)"]
    INF[Inference]; LRN[Learning]; RES[Research]; VAL[Validation]; DEP[Deployment/Gate]
  end
  subgraph Ops["Platform"]
    MLF[MLflow @champion/@challenger]; DAG[Dagster]; TMP[Temporal governance]; KC[Keycloak]; VAULT[Vault/OpenBao]; OTEL[OTel to Prom/Loki/Tempo/Grafana]
  end
  Ingest --> Store --> Compute --> Bus --> Plane
  Compute --> MLF; DAG --> Compute; TMP --> DEP; Plane --> OTEL
  KC -.authz.-> Plane; VAULT -.secrets.-> Plane
```

**9.2 Data-format boundaries**

```mermaid
flowchart LR
  RAW[Vendor feeds] -->|DBN normalize| ARROW[(Apache Arrow in-memory)]
  ARROW -->|zero-copy| POL[Polars]
  ARROW -->|zero-copy| DUCK[DuckDB]
  POL -->|Parquet| OBJ[(S3/MinIO)]
  OBJ -->|Parquet| ADB[(ArcticDB versioned)]
  ADB -->|Arrow| PT[PyTorch tensors]
  DUCK -->|Arrow| CH[(ClickHouse)]
  POL -->|Arrow| RUST[Rust hot path via PyO3]
```

### 10. Claude Code Guidance (binding, per `CONTRIBUTING.md`)

Claude Code **must**: (1) use only technologies approved here; (2) never introduce a new dependency without a written justification (template below); (3) never replace a core technology without updating this document via an **ADR** (Nygard format, Proposed→Accepted; never deleted); (4) always evaluate existing approved solutions before proposing new ones.

**10.1 Dependency-addition decision tree**

```mermaid
flowchart TD
  A[Need a capability] --> B{Approved tech already covers it?}
  B -- Yes --> C[Use it. No new dependency.]
  B -- No --> D{Covered by an Approved Alternative here?}
  D -- Yes --> E[Use the Alternative; note rationale in PR]
  D -- No --> F{Solves a stated engineering problem traced to a constitution section?}
  F -- No --> G[Reject. Document in PR.]
  F -- Yes --> H{License OSI-permissive and no acquisition/abandonment red flag?}
  H -- No --> I[Reject or find fork/alternative]
  H -- Yes --> J{Beats incumbent on measured criteria?}
  J -- No --> G
  J -- Yes --> K[Open ADR + fill justification template + add tests/SBOM]
  K --> L[Assign maturity tier; four-eyes review]
```

**10.2 New-dependency justification template**

```markdown
## New Dependency Justification
- Dependency & version:
- Category (this doc §):
- Engineering problem solved (cite skill.md/ARCHITECTURE.md/ROADMAP.md/CONTRIBUTING.md §):
- Why existing approved tech is insufficient:
- License (OSI? copyleft? BSL/SSPL?) & acquisition/abandonment risk:
- Alternatives considered (incl. Approved Alternatives here) & why rejected:
- Benchmarks/evidence (note if vendor-authored; state uncertainty):
- Maturity tier requested (Prod/Conditional/Experimental/Research):
- Migration/rollback plan & tripwire to revisit:
- Security review (CVEs, supply chain, SBOM impact):
- ADR link:
- Four-eyes reviewer:
```

---

## Recommendations

**Stage 0 — enforce from Phase 0 (per `ROADMAP.md`, `ARCHITECTURE.md §12`).** Wire import-linter dependency contracts, the anti-deployment CI test, and the no-order-bypasses-Risk CI test before any feature work. These are non-negotiable and cheap to add first. *Benchmark that changes this: none — these are permanent invariants.*

**Stage 1 — open the five flagged ADRs now (this week):**
- **ADR-0003 — ArcticDB licensing:** obtain a production-use license quote; if it exceeds budget or terms are unacceptable, execute the Iceberg+Parquet fallback. *Trigger to switch: quote > allocated data-infra budget, or upstream release cadence stalls > 2 quarters.*
- **ADR-0007 — Dagster→Prefect:** re-affirm Dagster as Primary with Airflow 3.x armed. *Trigger to switch: OSS-license change, Dagster+ forced dependency, or > 2 quarters without a maintenance release.*
- **ADR-0011 — SR 26-2:** update all SR 11-7 citations to SR 26-2; note the GenAI/agentic exclusion supports the "propose-not-dispose" axiom.
- **ADR-0014 — Astral vendor risk:** record OpenAI ownership; confirm MIT/Apache-2.0 fork viability; set the governance tripwire.
- **ADR-0016 — Secrets/IaC posture:** adopt OpenBao/OpenTofu as defaults; Vault/Terraform only on enterprise-feature necessity.

**Stage 2 — build order (follows `ROADMAP.md` P0→P13).** Stand up PostgreSQL 17 (with AGE + pgvector) + S3/MinIO + Valkey + Redpanda/NATS first (Core Infra); then market data (Databento/Norgate adapters) and the Market-Intelligence/KG layer; then the feature store (in-house on primitives), strategies, portfolio, risk, the two-tier backtester (Rust engine), execution/broker adapters, paper, live-small, and finally the continuous-research/monitoring planes. *Benchmark that changes ordering: none — the spine is fixed by architecture; only tool substitutions inside a category are ADR-driven.*

**Stage 3 — promotion/demotion discipline.** Keep free-threaded Python, LanceDB, Dragonfly, and ArcadeDB in Experimental/Research Only until they pass the §8 promotion requirements on *our* workloads. Promote PostgreSQL 18 the moment AGE + pgvector + our extension set are green in CI. *Threshold to promote free-threading: full C-extension GIL-free verification + negligible single-thread penalty.*

**Stage 4 — quarterly review.** Re-run the tripwire checklist (§6), diff the SBOM for new license/CVE events, and confirm every "Medium/Low" confidence item either improved or has an owner. *Threshold that escalates an item to an ADR: any tripwire condition met, or a confidence downgrade.*

---

## Caveats & Calibrated Uncertainty (Contested Standards Register extract)

- **Streaming latency claims are contested.** Redpanda vs Kafka vendor benchmarks disagree with independent tests (Vanlightly documented Redpanda p99.99 spiking to ~26s after 12h sustained load and harness bugs); our pick rests on operational simplicity + Kafka-API reversibility, **not** latency superiority. Confidence **Medium** on the pick, **High** on the reversibility hedge.
- **TSDB crossover point** (ClickHouse vs QuestDB) is workload-shaped; the exact break-even is uncertain (**Medium**).
- **ArcticDB licensing** for production/commercial use requires paid terms — a real cost/risk pending ADR-0003 (**Medium**).
- **Apache AGE cadence** depends on a parent (SKAI Worldwide, formerly Bitnine) that has pivoted focus; monitor releases (**Medium**).
- **Dagster trajectory** post-Prefect acquisition is unproven; Airflow 3.x is the armed fallback (**Medium**).
- **Python free-threading** is officially supported (3.14) but not production-default; C-extension ecosystem still maturing — keep Research Only (**Medium**).
- **Databento/Massive pricing** figures move; verify live before budgeting (**Medium**).
- **Vendor-authored benchmarks are explicitly discounted throughout.** Where only vendor numbers exist (Tecton's "sub-10 ms latency, sub-100ms freshness, 99.99% uptime"; Redpanda's "10x"), uncertainty is stated rather than resolved. Several secondary sources cited for corporate events (blog aggregators) were cross-checked against primary press releases/filings where possible; the W&B price ($1.7B) and the Valkey backer list are taken from CoreWeave's S-1 and the Linux Foundation's own announcement respectively.
- **Dates verified against primary sources** where available (Federal Reserve SR 26-2 letter; MLflow docs; Temporal docs; Databricks/CoreWeave/OpenAI announcements; Apache AGE/Airflow project pages). Items I could not independently confirm to a primary source — notably exact current Databento per-tier pricing and the precise Dagster post-acquisition license commitments — are flagged Medium and assigned tripwires rather than asserted as settled.