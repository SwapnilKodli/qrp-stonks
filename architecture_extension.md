# architecture.md — Continuous Research Extension (§18–§22 + Amendments)

> **Scope of this document.** This is an *extension* to `architecture.md`. It preserves §1–§17 unchanged except where a surgical AMENDMENT is explicitly labelled. It implements `skill.md` §18–§22 and Core Axiom 6 in software. The governing invariant of the entire extension: **the production trading system never modifies itself.** Live performance is evidence, never proof. Every learned improvement traverses the same statistical gates already defined in §8 (CPCV, walk-forward, Deflated Sharpe, PBO, t > 3.0) before it can touch a production model.

## Insertion Map

| # | Addition | Type | Insert AFTER anchor | Insert BEFORE anchor |
|---|----------|------|---------------------|----------------------|
| 1 | AMENDMENT §3.1 — new packages in `qrp/` tree | Tree amendment | end of §3.1 tree listing (`rust/`) | §3.2 heading |
| 2 | AMENDMENT §3.2 — dependency-graph nodes | Mermaid amendment | §3.2 dependency Mermaid graph | §4 heading |
| 3 | AMENDMENT §4 — module list rows 4.27–4.30 | Table amendment | §4.26 Experiment Tracking | §5 heading |
| 4 | AMENDMENT §5.1 — closed-loop data-flow flowchart | Mermaid amendment | §5.1 canonical pipeline flowchart | §5.2 heading |
| 5 | NEW §5.4 — learning-path sequence diagram | Mermaid | §5.3 backtest sequenceDiagram | §6 heading |
| 6 | AMENDMENT §6.4 — new schemas | Schema tables | §6.3 correctness properties | §7 heading |
| 7 | AMENDMENT §7 — ML architecture flowchart + stores | Mermaid + bullets | §7 drift/rollback bullets | §8 heading |
| 8 | AMENDMENT §11.4 — new SLO rows | SLO table | §11.3 escalation | §12 heading |
| 9 | AMENDMENT §17 — Future Expansion rows | Table amendment | §17 table last row | Appendix A |
| 10 | NEW §18 — The Five Independent Planes | Section | §17 Future Expansion | §19 |
| 11 | NEW §19 — Market Intelligence Layer (module 4.27) | Section | §18 | §20 |
| 12 | NEW §20 — Knowledge Graph Engine (module 4.28) | Section | §19 | §21 |
| 13 | NEW §21 — Outcome Evaluation & Learning/Research Engines (modules 4.29–4.30) | Section | §20 | §22 |
| 14 | NEW §22 — Continuous-Research Services | Section | §21 | Appendix A |

---

## AMENDMENT §3.1 — Repository Structure (surgical; add-only)

Insert the following packages into the `qrp/` tree, immediately after the `rust/` entry. No existing directory is renamed or moved.

```
qrp/
  ...                          # (existing packages unchanged)
  intelligence/                # NEW — Market Intelligence Layer (§19). Sits BETWEEN data/ and features/
    news/                      #   ingestion, dedup, dissemination-time stamping
    filings/                   #   EDGAR submissions/XBRL/EFTS parsers, PIT acceptance-time logic
    macro/                     #   FRED/ALFRED vintage adapters, economic calendar
    events/                    #   NER, relation/event extraction, event typing
    entities/                  #   entity resolution to CIK/LEI/FIGI/CUSIP (survivorship-safe)
    altdata/                   #   alternative-data adapters + 7-gate admission harness
    confidence/                #   per-artifact confidence estimation
    ports.py                   #   IntelligencePort, EventExtractionPort, EntityResolverPort
  knowledge/                   # NEW — Knowledge Graph Engine (§20)
    graph/                     #   bitemporal property-graph adapter (Apache AGE) + edge-log source
    edgelog/                   #   append-only event-sourced edge log (system-of-record for edges)
    queries/                   #   as-of traversal library (asof mandatory, no "latest" default)
    ports.py                   #   KnowledgeGraphPort, EdgeLogPort
  learning/                    # NEW — Learning & Research Engine (§21.2)
    drift/                     #   ADWIN/DDM/PH/KSWIN/PSI/KS + NannyML CBPE/DLE wiring
    decay/                     #   alpha-decay vs drawdown discriminators (Chow/CUSUM/Bai-Perron/SPRT)
    scheduler/                 #   research-experiment queue (Dagster assets + Temporal governance)
    hypotheses/                #   hypothesis generation from research memory (LLM-assisted, gated)
    ports.py                   #   DriftDetectorPort, ResearchSchedulerPort
  evaluation/                  # NEW — Outcome Evaluation Engine (§21.1)
    attribution/               #   SHAP/MDA/ablation, Brinson/factor attribution
    calibration/               #   Brier/Murphy, reliability diagrams, Platt/isotonic
    records/                   #   structured learning-record assembler (skill.md §21)
    ports.py                   #   OutcomeEvaluationPort, AttributionPort, CalibrationPort
  research_memory/             # NEW — Research Memory (§7 amendment, §22 Evidence Store)
    store/                     #   symbolic, versioned knowledge base + pgvector semantic index
    negatives/                 #   retired strategies + falsified hypotheses (anti-forgetting)
    ports.py                   #   ResearchMemoryPort, EvidenceStorePort
  rust/                        # (existing) — add crate: intel_decoders (news/XBRL fast parse)
```

Rationale: `intelligence/` and `knowledge/` are **data-side** packages placed upstream of `features/`; `learning/`, `evaluation/`, `research_memory/` are **research-side** packages that live on the Research/Learning planes (§18) and are *never* importable by any live-trading path. The Rust `intel_decoders` crate is added because XBRL and syndicated-news dedup are hot paths at ingestion volume.

## AMENDMENT §3.2 — Dependency Direction (surgical; add-only nodes/edges)

Add these nodes and edges to the existing §3.2 Mermaid dependency graph. The existing rules are preserved verbatim; the additions state exactly where the new packages sit and encode the hard prohibition that keeps the learning loop out of the live path.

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

  %% HARD PROHIBITIONS (enforced by import-linter in CI)
  STRAT -. FORBIDDEN .-x LEARN
  STRAT -. FORBIDDEN .-x EVAL
  STRAT -. FORBIDDEN .-x RMEM
  EXE   -. FORBIDDEN .-x LEARN
  RISK  -. FORBIDDEN .-x LEARN
```

Enforced contracts (added to `import-linter` config):
- `intelligence` and `knowledge` import only `core` and `data`; they implement ports declared in `core`. Domain layers read them **only** through `features` and **only** with an `asof` argument.
- `evaluation`, `learning`, `research_memory` import only `core` (plus each other as shown). **They may not be imported by `strategies`, `risk`, `execution`, `live`, or `paper`.** This is the software encoding of `skill.md` §18 ("the production system never modifies itself directly").
- No circular dependencies; `risk` remains import-isolated from every research-side package.

## AMENDMENT §4 — Core Modules list (add rows 4.27–4.30)

Append to the §4 module table, after 4.26 Experiment Tracking:

| # | Module | One-line purpose |
|---|--------|------------------|
| 4.27 | Market Intelligence Layer | Convert unstructured/alt data into PIT-stamped, entity-resolved intelligence artifacts (§19) |
| 4.28 | Knowledge Graph Engine | Bitemporal property graph of entity relationships, queried strictly as-of (§20) |
| 4.29 | Outcome Evaluation Engine | Track every prediction to resolution; emit structured learning records (§21.1) |
| 4.30 | Learning & Research Engine | Detect drift/decay; launch research automatically; deploy never (§21.2) |

Full specifications follow in §19–§21 using the fixed template (Purpose · Responsibilities · Inputs · Outputs · Interfaces · Dependencies · Failure Modes · Testing · Performance).

---

## AMENDMENT §5.1 — Data Flow becomes a closed loop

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
  RSCHED --> VP[Scientific Validation Pipeline<br/>CPCV/WF/DSR/PBO]
  VP -->|passes gates + governance| REG[(Model Registry MLflow)]
  VP -->|fails| RMEM
  REG -.four-eyes promotion.-> STR
```

The feedback arc is drawn with dotted "research/learning plane" edges deliberately: **no solid control edge runs from `LRE` back into the live path.** Promotion into `STR` occurs only through the Model Registry under the four-eyes governance gate (§14.2, §18).

## NEW §5.4 — Learning-Path Sequence Diagram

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

## AMENDMENT §6.4 — New Schemas (Continuous Research)

Insert as §6.4 after §6.3. All schemas obey the §6.3 correctness properties: append-only, corrections are new rows, every historical read requires `asof`, and intelligence/graph artifacts carry `available_ts` distinct from `event_ts`.

### Store-placement summary and justification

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
| promote_to_research | UInt8 | boolean flag (skill.md §21) |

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
| detector | LowCardinality(String) | 'psi'\|'adwin'\|'ddm'\|'page_hinkley'\|'kswin'\|'nannyml_cbpe' |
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
| trial_count | INT | — | mandatory (§6.2 parity) |
| verdict | TEXT | btree | pass\|fail |
| reviewer_id | TEXT | btree | independent reviewer (four-eyes) |
| created_ts | TIMESTAMPTZ | btree | |

- Rows are **append-only**; a re-validation is a new row referencing the same `candidate_model`. This is the auditable spine of the governance gate.

---

## AMENDMENT §7 — Machine Learning Architecture (closed-loop extension)

Extend the §7 flowchart. The existing nodes (`RAW → FS → TRN → VAL → REG → INF → DRIFT → RB`) are preserved; the additions wire the learning loop and its stores.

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
  RSCHED --> SVP[Scientific Validation Pipeline<br/>CPCV/WF/DSR/PBO/t>3.0]
  SVP --> MCE[Model Comparison Engine<br/>shadow/canary/interleaving]
  MCE -->|four-eyes| REG
  SVP -->|fail| RMEM
  DRIFT -->|drift| REG
  REG --> RBK[Rollback]
```

New bullets (append to §7):
- **Prediction Store / Outcome Store** — the immutable `prediction_history` / `prediction_outcomes` pair (§6.4). The delayed-label join is first-class: outcomes arrive days-to-weeks after emission, so the store is designed for late, out-of-order resolution, never in-place update.
- **Evidence Store** — the durable substrate feeding `Research Memory`; binds each learning record to its PIT feature-snapshot hash, model version, code commit, and attribution vector.
- **Research Memory** — symbolic, versioned, queryable (PostgreSQL + pgvector), holding relationships, patterns, negatives, and retired strategies with their retirement reason. Motivated by catastrophic forgetting; prevents re-running falsified experiments.
- **Learning Queue / Retraining Queue** — the Learning Queue holds drift/decay signals awaiting triage; the Retraining Queue holds *approved* research jobs. Drift detectors are **early-warning producers only** — they populate the Learning Queue and never trigger a production change.
- **Scientific Validation Pipeline** — identical CPCV+purge+embargo, DSR, PBO, t>3.0 gates as §8; standard k-fold remains structurally unavailable in the API.
- **Model Comparison Engine** — champion/challenger via MLflow **aliases**. Registry *stages* are deprecated since MLflow 2.9; the supported mechanism is model-version aliases such as `@champion`/`@challenger`, applied with `client.set_registered_model_alias(...)` and referenced in URIs as `models:/<name>@champion`. Promotion is a governed alias reassignment, not a redeploy, and it supports shadow deployment, canary, and interleaving.
- **Research Scheduler** — orchestrates reproducible, auditable research jobs (§21.3, §22). Online learning remains permitted only behind these same gates.

> **Disagreement flagged (carried from §7).** The heavyweight-feature-store debate is unresolved; we keep the offline/online parity discipline but avoid a dedicated feature-store product. Separately, we flag a *new* disagreement: whether unsupervised P(X) drift detection is actionable in finance at all — see §21.2 Failure Modes.

---

## AMENDMENT §11.4 — Monitoring SLOs (Continuous Research)

Append to the §11.1 SLO table. Same format; Warn and Page thresholds.

| Metric | Warn | Page | Notes |
|--------|------|------|-------|
| Prediction accuracy (rolling directional hit-rate) | < baseline − 3σ | < baseline − 5σ | vs pre-committed baseline per model |
| Calibration (Brier / ECE) | ECE > 0.05 | ECE > 0.10 | ECE advisory (not a proper score); Brier is the gate metric |
| Feature drift (PSI) | 0.10 | 0.25 | matches existing §11.1 model-drift bands |
| Concept drift (NannyML CBPE est. perf. drop) | −5% | −10% | performance *estimate* under delayed labels; advisory |
| Regime detection latency | > 2 bars | > 5 bars | bars at strategy frequency |
| Knowledge growth (net validated edges/week) | < 50% of trailing median | 0 for 2 weeks | stall implies ingestion or resolution failure |
| Research throughput (validated experiments/week) | < 50% of plan | 0 for 1 week | detects a stalled learning loop |
| Learning-queue depth | > 200 | > 1000 | backlog implies triage starvation |
| Learning-queue oldest item age | > 7 d | > 21 d | delayed-label-aware; stale signals decay in value |
| Model health (challenger-vs-champion shadow delta) | challenger −2% | champion drawdown breach | shadow-only; never auto-promotes |

All breaches emit immutable `risk_events` (§11.3) and may transition the kill-switch (§9.3) **only** for live-trading metrics; research-plane breaches page the research on-call and never touch live capital.

---

## AMENDMENT §17 — Future Expansion (add rows)

| Future capability | Enabling seam |
|-------------------|---------------|
| Multi-hop causal graph reasoning | `knowledge/` edge-log + AGE projection already bitemporal |
| Cross-asset intelligence transfer | `intelligence/entities` canonical FIGI/LEI mapping |
| Autonomous hypothesis generation at scale | `learning/hypotheses` LLM adapter behind the §18 Research-plane gate |
| Graph-store migration (AGE → Neo4j/Memgraph) | `KnowledgeGraphPort` isolates the engine choice |

---

# §18 The Five Independent Planes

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

## §18.1 Plane rights matrix — may read · may write · may NOT

| Plane | May READ | May WRITE | May NOT |
|-------|----------|-----------|---------|
| **1 · Inference** | production model (`@champion`), online feature store, PIT market/intelligence data as-of `decision_ts` | orders, `prediction_history`, fills, audit log | modify any model; read research-side packages; disable Risk Engine |
| **2 · Learning** | `prediction_*`, `feature_importance_history`, `model_drift_history`, Research Memory | learning records, drift/decay stats, Learning Queue, negative results | write to any model or registry alias; place orders; read live broker credentials |
| **3 · Research** | Research Memory, Evidence Store, KG as-of, ArcticDB versioned research frames | experiments, candidate models, `research_queue`, Retraining Queue | touch live capital; read live order flow in real time; promote a model |
| **4 · Validation** | candidate model + frozen datasets bound to hashes | `validation_history` (immutable), verdicts, trial counts | design its own experiments (separation of duties); promote a model itself |
| **5 · Deployment** | validation verdicts, governance approvals | registry alias reassignments (`@challenger`→`@champion`), rollback | approve its own proposals; bypass four-eyes; write model weights directly |

## §18.2 Process boundaries and promotion gate

- Each plane runs as a **separate process group** with its own service account, secrets scope (Vault, §14), and network policy. The Inference plane's credentials cannot read research stores; research credentials cannot reach a live broker.
- The **only** legal path from Research → Production is: Validation plane writes an immutable `validation_history` row (pass, with DSR/PBO/t-stat/trial_count) → Deployment plane's Governance Gate requires an **independent reviewer, organizationally separate from the proposer** and **four-eyes** (§14.2) → alias moves to `@challenger` → shadow → canary → `@champion`. One-click armed rollback (§7) reverts the alias.
- **Regulatory grounding.** This encodes the "effective challenge" principle of interagency model-risk guidance. The original Fed/OCC guidance SR 11-7 (issued April 4, 2011; OCC Bulletin 2011-12) was superseded on April 17, 2026 by **SR 26-2 / OCC Bulletin 2026-13**, issued jointly by the Federal Reserve, OCC, and FDIC. SR 26-2 modernizes the framework and emphasizes the *quality* of the challenge over strict structural separation from model developers; we retain organizational separation of the reviewer as the conservative implementation because it is the cleanest way to guarantee challenge quality in an autonomous loop. The point stands under both regimes: detectors and research **launch** work; they never **deploy** it.

---

# §19 Market Intelligence Layer (Module 4.27)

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

## §19.1 Data-source selection (2025–2026 status, honest tradeoffs)

- **News/NLP.** RavenPack's **Bigdata.com** is the leading commercial option, with entity resolution over a large business-entity knowledge graph. On **December 1, 2025** RavenPack announced a strategic partnership with the Financial Times "that includes an investment from FT Ventures and a landmark content licensing agreement," integrating the FT's premium feed and a "historical archive dating back to 2012, fully licensed for GenAI" — materially expanding its licensed corpus. LSEG/Refinitiv News Analytics and Benzinga are alternatives. **GDELT** and Common Crawl News are the open baselines for coverage and backtest breadth. We treat commercial analytics as *convenience*, not ground truth, and re-derive `available_ts` ourselves.
- **SEC filings.** EDGAR APIs are free, keyless, and authoritative; the binding constraints are the 10 req/s fair-access limit, the `User-Agent` requirement, and the acceptance/filing/period timestamp distinctions above. Amendments and restatements are handled bitemporally (a restatement is a new row with a later `tx_ts`, never a destructive overwrite).
- **Macro.** FRED for latest, **ALFRED for vintage** — mandatory for PIT correctness.
- **Supply chain.** FactSet Revere (relationships back to 2003; direct vs reverse disclosure) and Bloomberg SPLC are the institutional sources; both are noisy and their edges must be dated at disclosure time. Relationship edges are unstable and are modelled as assert/retract events (§6.4), never as current-state truth.
- **Entity identifiers.** OpenFIGI (MIT-licensed, free) is the canonical symbology anchor; GLEIF LEI and SEC CIK provide issuer-level keys; CUSIP carries licensing constraints. The resolver is a three-stage cascade: deterministic on standard ids → probabilistic string similarity → embedding-based for subsidiary/parent linking.

---

# §20 Knowledge Graph Engine (Module 4.28)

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

## §20.1 Graph-store selection (2025–2026, decision + tradeoffs)

**Decision: Apache AGE on the existing PostgreSQL 17 as primary, with an append-only edge log as the bitemporal source of truth; Neo4j sanctioned as the escape hatch if graph workload outgrows AGE.** `KnowledgeGraphPort` isolates the choice so migration is a bounded adapter swap.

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

# §21 Outcome Evaluation Engine (4.29) & Learning & Research Engine (4.30)

## §21.1 Outcome Evaluation Engine (Module 4.29)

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

## §21.2 Learning & Research Engine (Module 4.30)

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
- **Delayed-label inapplicability of supervised detectors.** Because labels lag, supervised drift detectors are inapplicable in real time; unsupervised P(X) monitoring is only an **early-warning proxy**. **Flagged disagreement:** the literature is genuinely split on whether unsupervised drift detection is actionable in finance at all — KS tests can be "highly statistically significant yet operationally meaningless," and fully unsupervised detectors cannot detect a posterior P(Y|X) change unless it is accompanied by a covariate shift. We therefore treat all unsupervised signals as advisory and require NannyML-style performance *estimation* (CBPE estimates performance without ground-truth labels, directly addressing the delayed-label problem) plus a human research decision before any experiment is prioritized — never an automatic action. Tooling note: Evidently AI is the low-friction choice for general data-drift reporting; Alibi Detect suits embeddings/online detection but can run one-to-two orders of magnitude slower.
- **Automatic deployment** is the forbidden failure. Enforced by the §18 plane boundaries and import-linter.

**Testing.** Detector sensitivity/specificity harness on injected drift; SPRT/CUSUM decay tests on synthetic regime breaks; idempotency test that a falsified `dedup_key` cannot re-enter the queue; an **anti-deployment test** asserting the engine has no code path that writes a registry alias.

**Performance.** Runs on schedule (not on the tick path). Detector batch latency is a research-plane SLO (§11.4), not a trading SLO.

## §21.3 Research orchestration (2025–2026 selection)

**Decision: Dagster as the primary research orchestrator; Temporal for durable, long-running governance/promotion workflows; Airflow 3.x sanctioned.**

- **Dagster (primary).** Its software-defined **asset** model makes "which model came from which data/features" auditable by construction — assets carry lineage, partitions, and freshness, which is exactly what reproducible, auditable research requires. Research experiments are assets; backfills and re-materializations are first-class. Best fit for the reproducibility-by-construction mandate (§1.2).
- **Temporal (governance/promotion).** Champion→challenger→shadow→canary→promotion is a long-running, failure-prone, human-gated workflow. Temporal's durable execution and deterministic replay guarantee exactly-once progression and crash-survival; non-deterministic steps (LLM calls, external APIs) are isolated in Activities. Operational caveat: per Temporal's docs, "Support for the experimental Worker Versioning method before 2025 will be removed from Temporal Server in March 2026," so we standardize on the current versioning/patching APIs.
- **Airflow 3.x** is sanctioned (the 3.x line, GA 2025, added asset-aware scheduling and DAG versioning) but its heavier operational footprint and weaker native lineage make it the fallback, not the default.
- **Prefect** considered; weaker native lineage than Dagster for our audit needs.

---

# §22 Continuous-Research Services

Six services expose the loop over stable contracts. All respect the PIT law (every historical read takes `asof`), the dependency-direction rules (§3.2), and the plane boundaries (§18). All mutating endpoints are **idempotent** (deterministic keys) and **versioned** (`/v1`), and every write carries `run_id`/`config_hash`/`correlation_id` for OpenTelemetry lineage (§16).

## §22.1 Knowledge Service
Serves as-of graph context and evidence.
```
POST /v1/knowledge/neighbors           { node_id, edge_types[], asof, max_hops } -> Subgraph
POST /v1/knowledge/paths               { src, dst, asof } -> [Path]
POST /v1/knowledge/evidence            { subject_entity, asof } -> [EvidenceRef]
```
- Idempotent reads; `asof` mandatory (400 if absent). No "latest" endpoint exists. Point-in-time: rejects any node/edge with `available_ts > asof`. Dependency-safe: read-only, no live-path imports.

## §22.2 Research Scheduler
Enqueues and tracks reproducible research jobs.
```
POST /v1/research/jobs                 { hypothesis_id, evidence_refs[], trial_count_budget, dedup_key } -> { job_id, state }
GET  /v1/research/jobs/{job_id}        -> { state, lineage, verdict? }
```
- **Idempotency:** `dedup_key` is UNIQUE; re-submitting a falsified hypothesis returns the existing terminal job (409-with-body), never a new run — the anti-forgetting contract. Versioned; state machine `queued→running→validating→shadow→canary→promoted|rejected`.

## §22.3 Evidence Store
Immutable append of learning records and validation evidence.
```
POST /v1/evidence/records              { learning_record } -> { evidence_id }   (append-only)
GET  /v1/evidence/records?entity&asof  -> [record]                              (as-of)
```
- Writes are content-addressed (hash of payload) → idempotent; corrections are new records referencing the prior hash. Bitemporal.

## §22.4 Learning Coordinator
Owns drift/decay triage and the Learning Queue; the boundary between the Learning and Research planes.
```
POST /v1/learning/signals              { model_version, window } -> [DriftSignal]   (all early-warning)
POST /v1/learning/triage               { signal_id, decision } -> { queued_job_id? }
```
- **May not deploy.** No endpoint reassigns a registry alias. Triage decisions are logged immutably; automatic actions are structurally impossible.

## §22.5 Prediction Tracker
Records and resolves predictions.
```
POST /v1/predictions                   { prediction_id, feature_snapshot_hash, model_version, code_commit,
                                         predicted_prob, predicted_return, confidence, emit_ts } -> 201 (append-only)
POST /v1/predictions/{id}/resolve      { realized_outcome, realized_ts, net_pnl } -> 200
```
- **Idempotency:** `prediction_id` is deterministic from `(model_version, feature_snapshot_hash, emit_ts)`; a duplicate POST is a no-op 200. Resolution is idempotent and order-independent (delayed labels). Inference plane may POST predictions; only the Learning plane may resolve.

## §22.6 Market Context Engine
The read API in front of the Market Intelligence Layer and Knowledge Graph for `features/`.
```
POST /v1/context/features              { universe[], asof, kinds[] } -> ArrowTable   (available_ts <= asof enforced)
```
- Zero-copy Arrow out (§16 memory guidance); `asof` mandatory; returns only artifacts the platform could have known — the single choke point that keeps intelligence data leakage-free.

## §22.7 LLM placement (governance)
LLMs are permitted **only** on the Research plane, and only for: hypothesis generation, filing/news extraction, and literature/evidence triage. An LLM **may never** sit in validation, promotion, sizing, or the Risk Engine veto. Rationale: LLM outputs are non-deterministic and unauditable as decision authorities; the §8 statistical gates and the §18 four-eyes governance are the only bodies that may authorize a production change. LLM calls are wrapped as Temporal Activities (non-deterministic, retried, isolated) and their outputs are treated as *candidate hypotheses/evidence*, never as verdicts.

## §22.8 Vector-store decision (research memory)
**Decision: pgvector inside the existing PostgreSQL, not a dedicated vector DB.** Semantic recall over past experiments/evidence adds real value (dedup of hypotheses, analogue retrieval), but at our corpus size it sits well under the practical ~1M-vectors-per-16GB-node line (≈1536-dim embeddings) where a dedicated engine (Qdrant/Weaviate/Pinecone) becomes warranted. Keeping embeddings next to their relational evidence gives single-transaction consistency and one fewer service to secure and monitor — decisive given the §14 security posture. HNSW index on `research_memory.embedding`. We revisit only if the memory crosses ~10M vectors or vector queries dominate the workload; the `ResearchMemoryPort` isolates the swap.

---

## Summary of key research-grounded decisions (for reviewers)

- **Graph store: Apache AGE** (Apache-2.0, PG16/17/18 support as of the Jan 2026 release, TLP since May 2022) over KuzuDB (**dead** — Apple acquisition Oct 9 2025, repo archived Oct 10 2025), Memgraph/ArangoDB (BSL licence risk), Neptune (lock-in). Neo4j is the sanctioned escape hatch.
- **Bitemporal graph** via event-sourced edge log (source of truth) + AGE as-of projection (accelerator).
- **Orchestration: Dagster** (asset lineage) + **Temporal** (durable governance workflows; mind the March 2026 Worker-Versioning removal) + Airflow 3.x sanctioned.
- **Drift: NannyML CBPE** for label-free performance estimation as the actionable core, with PSI/ADWIN/DDM/PH/KSWIN as advisory early-warning; unsupervised drift treated as proxy-only given the genuine finance-domain dispute.
- **Registry: MLflow aliases** (`@champion`/`@challenger`); stages deprecated since 2.9.
- **Vector store: pgvector** in PostgreSQL, not a dedicated DB, at current corpus scale.
- **PIT integrity: SEC `acceptanceDateTime`/dissemination logic** (post-5:30pm ET ⇒ next-business-day availability; Forms 3/4/5 exception), **ALFRED vintages** for macro, 10 req/s EDGAR limit.
- **Governance: SR 11-7's "effective challenge,"** superseded April 17 2026 by SR 26-2/OCC 2026-13; we retain organizational separation of the independent reviewer plus four-eyes as the conservative implementation.
- **The invariant above all:** five independent planes; the production system never modifies itself; every improvement passes CPCV/WF/DSR/PBO/t>3.0 before promotion.