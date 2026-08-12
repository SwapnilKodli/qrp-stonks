# PROJECT STONKS — Master Reference

> **Codename:** STONKS · **Platform name in documents:** Quantitative Research Platform (QRP)
> **Status:** Phase 6 of 13 · `main` at `cac9d38` · 1,690 tests passing / 9 skipped · **48 recorded defects** · **ten ADRs await the Founder**
> **Blocked on signatures, not on work.** The twelve-milestone hardening arc is complete as specified; M3.3 needs ADR-0021, M6.1b needs ADR-0024, and P7.1's red-line guard needs ADR-0028.
> **This document:** a single consolidated reference. It is *derived from* the constitutions, not a replacement for them. Where this file and a constitution disagree, **the constitution wins.**

---

## 0. What This Is In One Paragraph

STONKS is an institutional-grade quantitative research and trading platform built by one founder with two AI roles. It is not a trading bot and not a backtesting library — it is a continuously improving research operating system whose central claim is that **the production trading system can never modify itself**. Every strategy must state why an edge exists before any backtest is trusted; every metric is reported net of all frictions with its trial count; every historical read requires an explicit as-of instant so look-ahead is structurally impossible rather than merely discouraged. The platform is mid-frequency (seconds-to-days), explicitly not HFT and explicitly not a discretionary trading GUI.

---

## 1. The Constitutional Stack

Nine governing documents. The first five were written before implementation began; `governance.md` was added mid-build by ADR-0018. The two `_extension.md` files carry §18–§22 of their parents and are easy to miss — they hold the Learning Loop and the self-modification prohibition.

| Document | Governs | Status |
|---|---|---|
| `skill.md` | Research constitution — statistics, philosophy, what counts as evidence | Immutable, byte-identical since authoring |
| `architecture.md` | Engineering blueprint — modules, planes, contracts, data model | Immutable except ratified amendments |
| `roadmap.md` | 13 phases, ~70 milestones, dependency spine | Immutable |
| `contributing.md` | Mechanical engineering process (post-restructure) | Amended by ADR-0018 |
| `tech_stack.md` | Technology constitution — Primary/Approved/Rejected tiers | Immutable |
| `governance.md` | Authority, decision tiers, verification disciplines | Added by ADR-0018 |
| `skill_extension.md` | §18–§22 — Adaptive Intelligence, the Learning Loop, register entries 6–9 | Immutable |
| `architecture_extension.md` | §18–§22 in software, plus labelled surgical amendments | Immutable except ratified amendments |
| `frontend.md` | UX blueprint (Phase 13) | Blueprint, unimplemented |

### 1.1 The Six Core Axioms (`skill.md`)

1. **The objective is not price prediction.** It is statistically repeatable inefficiencies with positive expected value **net of all frictions** — brokerage, taxes, spread, slippage, market impact, latency, financing, sizing, risk, operator psychology.
2. **Every strategy must state WHY an edge exists** before any backtest is trusted. A backtest curve is not a rationale.
3. **EV is primary; prediction accuracy is secondary.**
4. **The system must NEVER** rely on luck, chase historical profits, overfit, use future information, leak test data, optimize solely for CAGR or Sharpe, ignore drawdowns, ignore transaction costs, ignore liquidity, or ignore regime change.
5. **Every recommendation carries** assumptions, statistical justification, limitations, failure modes, the conditions under which it stops working, and a validation methodology.
6. **The platform learns continuously but never trusts itself.** Every prediction becomes evidence; every learned improvement passes the full validation gauntlet before deployment; **the production system never modifies itself directly**; live performance is evidence, never proof; knowledge including negative results is accumulated, never discarded; **generative models may propose but never dispose** — no LLM sits in validation, promotion, sizing, or the risk veto.

### 1.2 Binding Statistical Standards

| Standard | Rule | Source |
|---|---|---|
| Factor discovery hurdle | **t-statistic ≥ 3.0**, not 2.0 | Harvey, Liu & Zhu (2016), *RFS* 29(1):5–68 |
| Decay assumption | Post-publication decay is the default | McLean & Pontiff (2016), *JoF* 71(1):5–31 — 26% lower OOS, 58% post-publication |
| Validation method | **CPCV only** — purged k-fold with embargo; standard k-fold is structurally unavailable in the API | `skill.md` §11 |
| Overfitting gates | **Deflated Sharpe Ratio** + **PBO via CSCV** | Bailey & López de Prado |
| Risk measure | **CVaR / Expected Shortfall**, never VaR as the binding constraint (VaR is not sub-additive, therefore not coherent) | Artzner et al. 1999; Rockafellar-Uryasev 2000 |
| Portfolio construction | **HRP + Ledoit-Wolf shrinkage**; mean-variance optimization is **disallowed** ("Markowitz's curse") — *implemented M6.1a, and MVO is unrepresentable by signature rather than merely banned* | López de Prado 2016 |
| Position sizing | **Fractional Kelly (½ or ¼), never full**, with hard caps — *not built: **who owns it** is contested between `portfolio` and `risk`, see ADR-0024* | `skill.md` §9 |
| Market impact | Square-root law `I ≈ Y·σ·√(Q/V)`, exponent ≈ 0.5 | Sato & Kanazawa 2024 (TSE, 8 years) |
| Execution benchmark | Arrival-price / implementation shortfall, **not** VWAP/TWAP (self-influenceable) | `skill.md` §12 |
| Metric reporting | Always net-of-cost, always the distribution, **always the trial count** | `skill.md` §13 |
| ML posture | Default to parsimonious regularized linear baselines; adopt complex ML **only when it beats them under purged CV** | `skill.md` §6 |

### 1.3 The Contested-Findings Register

`skill.md` maintains nine explicitly contested findings rather than manufacturing certainty:

1. Factor replication crisis (Hou/Xue/Zhang vs Jensen/Kelly/Pedersen)
2. Post-publication alpha decay magnitude
3. ML vs regularized linear models in low signal-to-noise
4. Kelly sizing practicality under parameter uncertainty
5. Cointegration stability
6. Whether online/continual learning is ever safe in finance
7. Whether drift detectors add value net of false alarms
8. Whether alt-data/options/analyst/insider signals survive costs and decay
9. Whether knowledge-graph relationships are stable enough to trade

---

## 2. Architecture

### 2.1 Shape

**Modular monolith** with seams pre-cut for service extraction. Clean Architecture + Domain-Driven Design + Hexagonal (ports and adapters) + SOLID.

**Non-goals (explicit):** not an HFT co-located matching engine; not a discretionary trading GUI; not a data vendor or brokerage; not a price-prediction system. Target frequency: **seconds to days**.

### 2.2 The Five Independent Planes

The platform is organized as five planes with hard process boundaries, distinct service accounts, secrets scopes, and network policies:

| Plane | May read | May write | May NOT |
|---|---|---|---|
| **Inference** | production model, online features, PIT data as-of decision_ts | orders, prediction_history, fills, audit | modify any model; read research-side packages |
| **Learning** | prediction/outcome stores, drift history, research memory | learning records, drift stats, negative results | write to any model or registry alias; place orders |
| **Research** | research memory, evidence store, KG as-of, versioned frames | experiments, candidate models, research queue | touch live capital; promote a model |
| **Validation** | candidate model + frozen datasets bound to hashes | `validation_history` (immutable), verdicts, trial counts | design its own experiments; promote a model |
| **Deployment** | validation verdicts, governance approvals | registry alias reassignments, rollback | approve its own proposals; bypass four-eyes |

`intelligence/` and `knowledge/` are **shared read-only substrate, not a plane.**

**The only legal path from Research to Production:** Validation writes an immutable `validation_history` row → Governance Gate with an independent reviewer and four-eyes → alias moves to `@challenger` → shadow → canary → `@champion`, with armed rollback.

### 2.3 Structural Invariants

These are enforced mechanically, not by convention:

- **ONE execution abstraction.** `Strategy`, `Portfolio`, `Risk`, and `ExecutionPort` are byte-identical across backtest, paper, and live. Only the adapter and event source differ. This is the single most effective defense against research-to-production skew.
- **The Risk Engine can always say no** and is never in the strategy code path. `strategies` cannot import `risk` or `execution` — enforced by import-linter contract 3.
- **`asof ≡ decision_ts`.** Every historical read requires an explicit as-of; there is no "latest" default anywhere, including the knowledge graph, which has no "latest" method by design.
- **Bitemporality.** Every stored row carries `event_ts` (when it happened), `available_ts` (when the platform could have known), `tx_ts` (when recorded).
- **Look-ahead is structurally impossible.** Single monotonic event clock; no forward-peek API; `available_ts > decision_ts` rejected at the boundary.
- **Immutable append-only audit.** Corrections are new rows, never updates. Amendments and restatements are new versions.
- **Survivorship-free universes**, reconstructed from membership history including delisted names.
- **Corporate actions as as-of factor transformations**, never destructive rewrites.

### 2.4 Repository Structure

```
qrp/
├── core/              # domain primitives + ports. Imports NOTHING internal or external.
├── data/
│   ├── market/ historical/ realtime/ cleaning/ validation/
├── intelligence/      # news, filings, macro, events, entities, altdata, confidence
├── knowledge/         # graph, edgelog, queries  (bitemporal, as-of only)
├── features/          # feature store, transforms, parity, redundancy
├── strategies/        # signal generation — P5.1 DONE
├── portfolio/         # covariance, HRP, Black-Litterman — M6.1a DONE (no sizing)
├── risk/ execution/
├── backtesting/ optimization/
├── live/ paper/
├── ml/ evaluation/ learning/ research_memory/
├── monitoring/ reporting/ analytics/ dashboard/ experiment_tracking/
config/ tests/ scripts/ docs/ assets/ examples/ rust/
```

### 2.5 The Nine Dependency Contracts

Enforced by `import-linter` in CI, and each proven to fire by the mutation gate:

1. `core` imports nothing internal
2. Domain layers import only `core`
3. **`strategies` may NOT import `risk` or `execution`**
4. Adapters implement ports declared in `core`; the domain never imports an adapter
5. No circular dependencies (exhaustive contract — a new top-level package cannot arrive without declaring its layer)
6. `risk` is import-isolated from strategy code paths
7. `intelligence` + `knowledge` import only `core` and `data`
8. **`evaluation`, `learning`, `research_memory` may NOT be imported by `strategies`, `risk`, `execution`, `live`, `paper`** — the software encoding of Axiom 6
9. All the above enforced in CI, not by convention

---

## 3. Technology Stack

Selected on evidence, with three tiers per category (Primary / Approved Alternative / Rejected) so a license change or acquisition has a pre-documented fallback.

### 3.1 Primary Selections

| Layer | Choice | Deciding reason |
|---|---|---|
| Language | Python 3.12+ control plane, **Rust ≥1.83** hot paths via PyO3/maturin | Safety + ecosystem; free-threading treated as Research Only |
| Relational | **PostgreSQL 17** (+ Apache AGE, pgvector) | Single system of record; hosts graph and vectors |
| Analytical | **ClickHouse** | Wide aggregation over history |
| Versioned PIT store | **ArcticDB** on S3/MinIO | Bitemporal, versioned, Pandas-native (⚠ licensing open — ADR-0003) |
| Cache | **Valkey** | License-safe BSD fork after Redis relicensing |
| Streaming | **Redpanda** (Kafka API) + **NATS** | Ops simplicity; Kafka API is the reversibility seam |
| DataFrame | **Polars** primary, pandas at boundaries, **DuckDB** SQL-on-Parquet | ~order of magnitude over pandas; no GIL bottleneck |
| ML | **PyTorch** + sklearn/XGBoost/LightGBM baselines | Baselines are mandatory, not optional |
| Tracking/Registry | **Self-hosted MLflow** with `@champion`/`@challenger` **aliases** | Stages deprecated since MLflow 2.9 |
| Config | **Pydantic Settings + Hydra** | Typed, layered, content-hashed |
| Orchestration | **Dagster** (assets) + **Temporal** (durable governance) | Lineage + durable human-in-the-loop |
| Observability | **OpenTelemetry → Prometheus / Loki / Tempo / Grafana** | Vendor-neutral |
| Secrets / Auth | **Vault** (OpenBao sanctioned) / **Keycloak** OIDC + RBAC | Self-hosted, four-eyes capable |
| CI / Packaging | **GitHub Actions** + **uv** | 8–115× faster than pip |
| Quality | **Ruff + mypy --strict + import-linter** | One fast tool; boundaries enforced |
| Testing | **pytest + Hypothesis + pytest-benchmark** | Property tests mandatory for `core` |
| Frontend | **React + TypeScript + Vite**; Plotly / TradingView Lightweight Charts / Perspective | Phase 13 |

### 3.2 Notable Rejections

| Rejected | Why | When it would win |
|---|---|---|
| **kdb+** | DeWitt clause forbids published benchmarks; licensing | True HFT tick analytics |
| **Redis 8.x** | AGPLv3/SSPL/RSALv2 relicensing | If a Redis-Ltd-only module were mandated |
| **KuzuDB** | Acquired by Apple Oct 2025; repo archived Oct 10 2025 | Pre-archival, embedded OLAP graph |
| **Neo4j / Memgraph / ArangoDB** | GPLv3 / BSL licensing + separate ops domain | Graph-first product needing GDS |
| **Tecton** | Databricks acquisition + SaaS lock-in | Databricks-native shop |
| **Weights & Biases** | CoreWeave acquisition ($1.7B, May 2025); SaaS residency | Best hosted UX outside regulatory constraints |
| **Mean-variance optimization** | Error-maximizer; "Markowitz's curse" | Never, in this platform |
| **Any LLM in validation/promotion/sizing/risk-veto** | Axiom 6 | Never — **Prohibited** |

---

## 4. Governance Model

Restructured at ADR-0018 after the original model — three Authorities, tri-signature ratification, CODEOWNERS, four-eyes, PR-review SLAs — proved to be written for an engineering organization that does not exist. **The ratification process had a 0% completion rate across 15 milestones.**

### 4.1 The Team

| Role | Who | Authority |
|---|---|---|
| Founder | Human | Final authority; sole signatory on non-delegable red lines |
| Claude Chat | AI | CTO / Chief Architect / Head of Research / Eng Manager |
| Claude Code | AI | Implementation engineer |

### 4.2 Decision Tiers

| Tier | Name | Decides | ADR? |
|---|---|---|---|
| **1** | Implementation | Claude Code autonomous | No |
| **2** | Engineering | Claude Chat autonomous | Yes — filed `Accepted` |
| **3** | Structural | Claude Chat drafts, **Founder ratifies** | Yes — `Proposed` |
| **4** | Constitutional / Safety | **Founder, non-delegable** | Yes — `Proposed` |

**Gating test — escalate if ANY is true:**
1. **Irreversibility** — cannot be undone by `git revert` + redeploy
2. **Measured reversal cost** > 50 lines OR > 5 files OR any schema migration (*measured*, never estimated)
3. **Scientific-guarantee blast radius** — could weaken a `skill.md` standard
4. **Production-safety surface** — risk veto, promotion, sizing, self-modification, live deployment

Boundary changes (module tree, a Plane, an import-linter contract, a Primary technology) are **always at least Tier 3**.

### 4.3 The Two Non-Delegable Red Lines

**Production safety** and **deployment to live capital**. No AI may execute either, under any tier, ever.

### 4.4 Effective Challenge

Organizational separation is impossible with one human. It is replaced by **mandatory adversarial review**: for every Tier 2+ change, the role that did not author it produces a written challenge. Claude Code challenges Claude Chat's specifications; Claude Chat reviews Claude Code's diffs.

**Stated limitation:** two AI roles from the same model family are not statistically independent. A shared blind spot will not be caught by cross-review. Mitigations: mechanical model-independent gates; the Founder on the two red lines; the standing prohibition on generative models making validation or promotion decisions.

### 4.5 ADR Lifecycle

- **Tier 1–2 ADRs are filed `Accepted` at authorship.** A decision record is memory, not an approval gate.
- **Tier 3–4 ADRs are filed `Proposed`** and require Founder ratification before code depends on them.
- **Superseding, never deletion.**
- **No ADR for Tier 1 items** — folder structure, formatting, naming, utilities, boilerplate.
- Every ADR carries the **three-lens checklist**: Boundaries · Scientific guarantee · Maintainability. Any "no" or "unsure" escalates one tier.

---

## 5. The Nine Verification Disciplines

**These caught every real defect in the project.** They are codified in `governance.md` §8, with honest enforcement status.

| # | Discipline | Status | Mechanism |
|---|---|---|---|
| 8.1 | **Prove the gate fires** — every gate observed to fail on a known-bad input before it is trusted | **Enforced** | Gate-integrity meta-test (**27 gates**) + **33 contract mutation cases**; plus completeness (4i), pin (4j), failure paths (4k), unfailable probes (4l) |
| 8.2 | **Genuine 100% coverage on critical paths** | **Enforced** | **35** per-path floors, each recording the invocation it was measured under |
| 8.3 | **Verbatim self-verification** — report actual output, never a claim of success | Behavioural | — |
| 8.4 | **Zero network calls in the default suite** | **Enforced, but narrower than stated** ⚠ | Root `conftest.py`, destination-scoped on `urlopen`. `requests`, `urllib3` and ArcticDB's C++ S3 client all escape it — **ADR-0027** |
| 8.5 | **Fresh-clone Definition of Done** | Partial → harness exists | `scripts/verify_cold_clone.py`; moving the row to *Enforced* is **ADR-0026**, unratified |
| 8.6 | **Report conflicts, do not resolve them** | Behavioural | — |
| 8.7 | **Verify, do not assume** — read the source of truth, not memory | Behavioural | — |
| 8.8 | **Measure, do not estimate** | Partial (form only) | `check_tier_gating.py` requires a countable field; cannot verify truth |
| 8.9 | **Deliberate investigation tasks** | Behavioural | — |

**Why the four behavioural ones cannot be mechanised:** each requires noticing that a *premise* is wrong, not checking that a rule is met. A check can compare a value to a threshold; it cannot notice the wrong question is being asked. These four caught the subtlest defects in the project's record.

---

## 6. Build History

### Phase 0 — Foundation

| Milestone | Commit | Delivered |
|---|---|---|
| **0.1** | `23b85b5` | Repo skeleton (139 files), full package tree, Rust workspace, uv/Ruff/mypy/import-linter, Docker compose (6 services), CI, `CLAUDE.md`, ADR-0001, **nine import-linter contracts**, two skipped guard tests |
| **0.2** | — | **Contract mutation gate** — 21 mutation cases + 5 negative controls + baseline, proving each contract fails by name |

### Phase 1 — Core Infrastructure

| Milestone | Delivered |
|---|---|
| **1.1** | `qrp/core` domain kernel: `Money`, `Instrument`, `Order`, `Fill`, `Bar`, `Event`, `Clock`, exception hierarchy, **25 ports as Protocols**. 100% statement and branch coverage. Zero dependencies, verified by AST scan. |
| **1.2** | Hydra + Pydantic layered config, `config_hash`, DI container with entry-point discovery, OTel structured logging with `run_id`/`config_hash`/`correlation_id`, Vault-reference secret resolver, fail-closed redaction filter, test harness |
| **Closeout** | Rust 1.97.1 + maturin verified; `maturin develop` builds abi3 wheel; all six containers up; gitleaks 8.30.1 installed; first commit |

### Phase 2 — Market Data Platform

| Milestone | Commit | Delivered |
|---|---|---|
| **2.1** | — | ArcticDB bitemporal PIT store on MinIO; **`asof` (knowability) separated from `tx_asof` (transaction time)**; survivorship-free universes; corporate actions as as-of factors; append-only audit |
| **2.2** | `2967a2d` | Non-destructive cleaning (annotations, never mutations); **the reusable leakage guard**; schema/range/monotonicity/freshness validation; causal `TrailingDeviationRule` |
| **2.3** | `5f607ba` | Real-time ingestion, sequencing, bounded queues (block policy), gap detection that **never fabricates**; deterministic replay; **`ExecutionPort` conformance suite** |

### Phase 3 — Market Intelligence

| Milestone | Commit | Delivered |
|---|---|---|
| **3.1** | `27ba732` | SEC EDGAR PIT ingestion; **dissemination-time derivation** (5:30pm ET cutoff, next-business-day roll, Forms 3/4/5 exception); token-bucket rate limiter at 10 req/s; CIK resolution; computed federal holiday calendar (1971+) |
| **3.2** | `787e570` | News ingestion with **receipt-based knowability** and full provenance retention; ALFRED macro vintages (revisions as new versions); near-duplicate clustering that annotates but never merges |
| **3.3** | — | **BLOCKED** — knowledge graph, awaiting ADR-0012 + ADR-0017 |
| **3.4** | — | **Deferred** — extraction has nowhere to write until 3.3 exists |

### Governance Interlude

| Task | Commit | Delivered |
|---|---|---|
| Ratification Brief | `bee842d` | All ten open ADRs made decidable in one sitting; corrected ADR-0004's cost estimate (37× overstated) |
| ADR-0012 Decision Brief | `18daa59` | Driver/toolkit/migration decided on measured AGE-specific evidence |
| ADR-0017 | `88db373` | The PG17/AGE/pgvector collision **dissolved** — PGDG packages, not images |
| Governance restructure | — | `governance.md`, ADR-0018, tier model, discipline codification |
| ADR-0019 | `166d0b5` | Cross-links resolved; discipline enforcement audited honestly |
| ADR-0020 | `c4b1b30`, `fd350e6` | Three discipline gaps closed; coverage/network/reversal-cost gates made mechanical |

### Phase 4 — Feature Store

| Milestone | Commit | Delivered |
|---|---|---|
| **4.1** | `e582e18` | Feature store with **structurally guaranteed offline/online parity** (one `transform` field, single call site proven by AST walk, `ExecutionContext` provably ignored); fractional differentiation; information-driven bars (tick/volume/dollar); causal rolling statistics; redundancy reporting; **100% branch across the entire package** |

### Phase 5 — Strategy Framework

| Milestone | Commit | Delivered |
|---|---|---|
| **ADR-0010 ratified** | `4b7c976` | `VETOED` added as a distinct terminal reachable from `VALIDATED` and `RISK_APPROVED`, so a risk veto has a legal transition instead of stranding the order. Test matrix 81 → 100 ordered pairs. **Unblocks P7.1.** Gap 2 (the `PARTIALLY_FILLED` self-loop) deliberately **not** taken — successive fills change accumulated quantity, which is data, not state — with the reasoning recorded for P9.1 |
| **5.1** | `316276a` | Plugin strategy framework. `edge_rationale` and retirement criteria are **constructor invariants**, so no code path registers a strategy without them; 20 placeholder forms refused. `RetirementCriteria` is frozen with `tighten()` as its **only** mutator — there is no relax method to guard. Signals are pure causal functions of features at a mandatory `asof`, with `available_ts` as max-of-inputs. Entry-point discovery returns declarations and **never imports plugin code** |

### Phase 6 — Portfolio Engine

| Milestone | Commit | Delivered |
|---|---|---|
| **6.1a** | `11d7069` | Ledoit-Wolf and factor-model covariance; **HRP**; Black-Litterman posteriors. **MVO is unrepresentable**: no function accepting expected returns returns weights, proven by AST walk. **An unshrunk covariance cannot be constructed** — shrinkage is the only path to the type. `TargetWeights.available_ts` is max-of-signals. 100% measured coverage across all four modules |
| **6.1b** | — | **BLOCKED on ADR-0024** — fractional Kelly, volatility targeting, exposure and correlation limits. The milestone was split rather than guessing which module owns sizing |

### Phase 3 (resumed) — Database Substrate

| Milestone | Commit | Delivered |
|---|---|---|
| **3.0** | `5aaadd7` | Custom **PG17 image with AGE 1.7.0~rc0 and pgvector 0.8.6** via PGDG packages (6 instruction lines, matching ADR-0017's estimate); versioned-SQL migration runner with **four guards each observed to fire** — non-vacuous, idempotent, gap-refusing, immutable-once-applied; `schema_version` ledger. **No domain schema**: `edgelog.kg_edge_events` is named in no ratified ADR and `architecture.md` §20 still contradicts ratified 0017 |

### The Hardening Arc — twelve milestones on the gates themselves

**No feature code.** Every milestone below asks a different question about the gates, and each was prompted by the previous one's finding. This arc produced defects 31–48.

| Milestone | Commit | The question it asked, and what it found |
|---|---|---|
| **M-GATE.1** | — | Tier-gating hardening. Found the tier regex matching prose (defect 29) and the inline `**Tier: 3**` form never matching at all, so ADR-0013 and 0017 escaped the reversal-cost check entirely |
| **M-CI.1** | — | Cold-clone harness. The harness **built** an isolated environment and never passed it to `subprocess.run` — cold cache held **0 files**; after the fix, 28,394, and cold `uv sync` went 38.9 s → 152.1 s (defect 42) |
| **M-SEC.1** | — | CycloneDX SBOM + `osv-scanner`. 104 components across both lockfiles |
| **M-GATE.3** | — | Gate invocation parity. Four extractor defects in one session (34, 35, 36, 44), each found by running the checker rather than trusting it |
| **M-PERF.1** | — | Benchmark budgets derived from measured variance, `p95 × (1 + 3·CV)`, refusing to compare across machines. Three budgets carried truncated names (39) |
| **M-DOC.1** | — | Documented chain made identical to the enforced one; `CLAUDE.md` refreshed to 176 lines |
| **M-GATE.2** | `6dabf58` | *Can a dormant guard fail?* **Both red-line guards passed vacuously** — 12 and 4 files scanned, **zero** candidates examined (37). Also characterised the no-order guard's substring discovery (38) and refused to fix it |
| **M-AUDIT.1** | `168fd51` | *Would a recorded defect recur?* 45 defects mapped as data. **The mutation gate was blind to its own founding defect** — inverting the P0 delimiter left all 26 cases green. Mechanised Class A (41) and Class B |
| **M-GATE.4** | `69f46fb` | *Does a gate cover its claimed surface?* Claim surface enumerated from `architecture.md` §3.2 and `.importlinter`, never the tests. Contract 5's `live\|paper` group had **no case at all** |
| **M-GATE.5** | `c1afe5d` | *Have the contracts changed?* Canonical semantic pin, cross-validated against §3.2 before being trusted. Established empirically that the tier gate guards the **transition**, not the state |
| **M-GATE.6** | `45c07eb` | *When a gate fails, does it report?* Nine hostile-input cells produced tracebacks. `relative_to` mechanised at its **fourth** occurrence. Defect 43's rendering half closed |
| **M-AUDIT.2** | `cac9d38` | *Which probes cannot fail?* Six instances inventoried, two rules shipped, one reported undetectable with mypy evidence. **Defect 38 filed as ADR-0028** |

---

## 7. The Defect Log

**Every real defect found, and the mechanism that caught it.** This is the project's most valuable artifact — it is the empirical case for the verification disciplines.

| # | Defect | Caught by | Consequence if missed |
|---|---|---|---|
| 1 | **import-linter `:` vs `|` delimiter inverted** — two contracts reported `KEPT` while enforcing nothing | Deliberate-violation probe (8.1) | Architectural boundaries unenforced while CI showed green |
| 2 | **ArcticDB `as_of` is transaction-time, not valid-time** — driving it from decision instant made backfills invisible | Smoke test + spec challenge (8.6) | Silent look-ahead OR silent data loss |
| 3 | **Token bucket reset to zero instead of consuming the reserved token** — 20 requests in 0.5s against a legally-binding 10 req/s SEC ceiling | Verbatim self-verification (8.3) | IP block from a public data source the platform depends on |
| 4 | **Hydra `_self_` last in defaults** — `env=live` silently resolved to dev values | End-to-end smoke test | Production running dev configuration |
| 5 | **`available_ts >= event_ts` wrong for scheduled announcements** — splits are announced weeks before ex-date | Test failure + domain reasoning | Every correctly-announced corporate action unstorable |
| 6 | **MinIO URI malformed** (`s3://host:port:bucket`, non-existent params) — 70-second retry storm, opaque error | Discharging a 3-milestone-old skip | Storage layer unusable, discovered under pressure |
| 7 | **`"mypy --strict"` matched the CI job *name*** — gate reported present while nothing ran it | Probe M2 failing to fire (8.1) | Type checking silently absent |
| 8 | **Tier-gating check blind to untracked files** — `git diff` cannot see them | Testing the gate on its own commit | New boundary files bypass governance |
| 9 | **ADR-0020's own reversal-cost field said 13 files; actual was 23** (77% off) | Measurement (8.8) | The "measure don't estimate" ADR shipped with an estimate |
| 10 | **ADR-0004 claimed a `src/` move touches "every import"** (298 statements); measured cost was **8 lines in 5 files** | Reversal-cost measurement (8.8) | Decision deferred on a 37× overstated cost |
| 11 | **Apache AGE is ~40× slower than plain SQL recursive CTEs** (39.3ms vs 0.95ms median, at 1/100th scale) | Deliberate investigation (8.9) | A blueprint-mandated technology chosen without evidence |
| 12 | **No PG17 image carries both AGE and pgvector — but PGDG *packages* do** | Probing packages, not images (8.7) | A three-way constitutional collision, dissolved by a two-line Dockerfile |
| 13 | **`StrEnum` members ARE `str`** — an enum branch was never reached | Pushing to genuine 100% (8.2) | Untested code path in serialization |
| 14 | **Polars refuses to compare differently-*named* timezones** — opaque `SchemaError` instead of a leakage verdict | New-consumer test | Future producers get errors instead of verdicts |
| 15 | **pandas silently drops timezone** on ArcticDB round-trip | Type assertion | Naive timestamps meaning nothing downstream |
| 16 | **`pl.corr` returns NaN, not null, for a constant column** | Coverage-to-100% | NaN in the redundancy report |
| 17 | **Real-host literal in a test file** (twice, different milestones) | Zero-network gate (8.4) | Live API call from the default suite |
| 18 | **`mypy.ini` `files = qrp,tests`** — gate scripts were never type-checked | Extending a gate | Governance tooling unchecked |
| 19 | **LMDB preallocates its map non-sparsely on Windows** — ~40 stores exhausted the disk | Full-suite run | Test suite unrunnable at scale |
| 20 | **§10.1 FSM has no risk-veto edge** — a vetoed order is stranded with no legal transition | Transcribing the diagram exactly (8.6) | Discovered at P7 under pressure, requiring a `core` change |
| 21 | **Dedup docstring overclaimed** — exact token matching cannot catch rewordings | Fixture design | False confidence in duplicate detection |
| 22 | **Fracdiff τ=1e-5 buys 1.8% more memory for a 5× longer window** | Measurement (8.8) | Transform null until 1,458 bars exist |
| 23 | **Shortlist wrongly listed ADR-0017 as unmeasured** | Reading ADRs, not summaries (8.7) | Decision deferred on false grounds |
| 24 | **Conversational ADR numbering was wrong** — 0003 reserved for ArcticDB licensing, not layout | Reading the index (8.7) | Number collision, overwritten reservation |
| 25 | **Writing `GOVERNANCE.md` on a case-insensitive filesystem** would have destroyed the 37KB review that justified it | Filename check | Loss of the governance review |
| 26 | **A coverage floor was already red at HEAD** — `filings/client.py` at 97.87% against a 98.00% floor, and the floor's own note cited 98.22% against a statement count that had since changed. The prior session's commit claimed "17 floors" green | Running the gate instead of trusting the previous report (8.7) | A red gate inherited silently, and a false green in the record |
| 27 | **`docs/strategy_framework.md` was orphaned from the mkdocs nav** — `mkdocs --strict` builds anyway, reporting it only at INFO | Reading build output rather than its exit code (8.3) | A milestone's documentation unreachable from the site |
| 28 | **Textbook HRP is not permutation-invariant** — recursive bisection splits the quasi-diagonal ordering at its *positional* midpoint, so the same universe in a different column order gives different clusters. Measured worst case **0.61 in absolute weight** on five assets | A Hypothesis property that failed in the full suite and **passed in isolation**, chased rather than re-run (8.9) | Backtest and live holding different portfolios for the same universe — breaking the one-execution-abstraction premise |
| 29 | **`check_tier_gating.py`'s tier regex matches prose** — the line `**Tier 3 or 4** *and*…` inside ADR-0023's body matched before its header, and `re.search` takes the first hit, so a Tier 2 record self-reported as Tier 3 | The gate refusing a correct change (8.6) | Any ADR that discusses tiers in prose mis-tiers itself |
| 30 | **`PortfolioConstructorPort` and `SignalPort` presuppose sizing** — both take or return `SizedIntent`, so neither can be implemented before ADR-0024 is decided | Reading the port before implementing it (8.7) | Sizing chosen by accident, in the module that happened to build first |

### Defects 31–48 — the hardening arc

**These are defects in the gates, not in the platform.** Every one was found by a gate examining another gate.

| # | Defect | Caught by | Consequence if missed |
|---|---|---|---|
| 31 | **A coverage floor pinned under an invocation CI does not use** — measured with a bare `--cov` against CI's `--cov=qrp` | The cold-clone harness, on its first cold run | A floor that cannot pass where it is enforced |
| 32 | **`ci.yml` measured only `qrp`**, so every `scripts/` floor was unsatisfiable in CI | The same cold run | Two milestones of unexercised floors |
| 33 | **`check_gate_parity` reported "0 undeclared" having compared an EMPTY LIST** — a prose paragraph broke its extractor | Adding prose to `CLAUDE.md` and re-reading the output (8.3) | A parity check reporting parity it never established |
| 34 | **Gate names derived by truncating a joined string** — `cargo clippy --all-targets -- -D warnings` became `cargo clippy warning` and failed to match its own declaration | Running the checker rather than trusting it | Every Rust gate reported as drift |
| 35 | **Stripping a bare leading `uv`** turned `uv sync` into `sync`, so a declared difference reported as undeclared | The same run | A correct configuration failing the gate |
| 36 | **`cd rust && …` compared whole**, hiding three Rust gates behind one command, so `cargo clippy`'s missing `--all-features` never surfaced | The same run | Clippy enforcing less than it claimed |
| 37 | **BOTH red-line guards passed VACUOUSLY** — 12 and 4 files scanned, **zero** call expressions and **zero** `ExecutionPort` references examined | Measuring what each guard *examines* rather than how many files it opens | Two `governance.md` §9 red lines reporting green having checked nothing |
| 38 | **The no-order-bypasses-Risk guard discovers by RAW SUBSTRING MATCH** — `RiskPort` in a docstring satisfies the risk half | Characterising the discovery mechanism (8.7) | A red-line guard enforcing a property it does not check. **Filed as ADR-0028, Tier 4, unratified** ⚠ |
| 39 | **Three performance budgets carried benchmark names truncated** by the study table's column width | The budget gate refusing rather than enforcing 22 of 25 | Three budgets silently unenforced |
| 40 | **The migration-statement parser truncated at four words**, so `CREATE TABLE IF NOT EXISTS schema_version` lost its own table name | The test failing on a correct migration | A structural assertion about the ledger that could never hold |
| 41 | **THE SELF-DEFEATING ASSERTION STRING, three times** — a test asserting a token's absence whose own assertion text contains that token | The test failing on itself, each time | A test that can only pass by accident. **Mechanised as Class A** |
| 42 | **The cold-clone harness built an isolated environment and never passed it to `subprocess.run`** — every stage inherited the developer's `VIRTUAL_ENV` and warm cache | The cold cache directory containing **zero files** | Cold and warm measuring the same thing; the M0.1 cold-CI criterion unanswerable |
| 43 | **Windows cp1252 encoding faults** — subprocess output undecodable, and a box-drawing character crashed the report **while reporting a failure** | The harness crashing on its first real run | A finding replaced by a traceback |
| 44 | **`check_gate_parity` paired a harness stage with the FIRST CI command sharing a head**, so `pytest --benchmark-only` was compared against `pytest --cov=…` | Adding the benchmark stage and watching parity fail | False drift reports that get the gate ignored |
| 45 | **The harness's Docker-dependent stage set was pinned at exactly one entry** and silently became three | The pinned-set test failing when M3.0 added two stages | Container-dependent stages counted as ran |
| 46 | **A patch onto an attribute the module does not define** — `setattr(mod, "COVERAGE_JSON", …)` when the name is `DEFAULT_REPORT`; `"UV_LOCK"` when it is `PYTHON_LOCK` | Noticing two "wrong verdict" findings were too convenient (8.3) | **Two findings MANUFACTURED, not merely missed** |
| 47 | **An assertion that its own substitution took effect** — `assert "\|" in row.replace("\|", "\|")`, which tests `str.replace` | Re-reading an assertion that could not fail | Coverage on paper only |
| 48 | **Three unfailable probes rest on domain facts no static rule sees** — cp1252 mojibake, `isinstance` under `text=True`, an import appearing in `co_names` as its full dotted string | Each caught by reading, after the fact | **Not mechanisable.** Mutation testing priced at ~217 h naive; not adopted |

**Pattern:** the mechanical gates (8.1, 8.2, 8.4) caught silent enforcement failures. The behavioural disciplines (8.3, 8.6, 8.7, 8.8) caught wrong premises — including several in specifications I authored. Neither class substitutes for the other.

**The dominant class, at nine instances: a gate reporting green while measuring something other than what it claims.** Defects 1, 7, 31, 32, 33, 34, 37, 41 and the mutation gate's blindness to its own founding defect all share it. Three of the nine were found *inside* the gate built to prevent the first.

**Defects 46 and 47 are the sharpest in the arc.** An unfailable probe does not merely miss defects — it can **manufacture** them. Both were within a sentence of being reported as wrong-verdict findings against gates that were behaving correctly.

**Defect 28 is the sharpest case in the log.** A property test failed in the full suite and passed on its own. Re-running until green would have taken thirty seconds and hidden a real allocator defect; chasing it took an hour and found that the textbook algorithm is order-dependent. **A flaky test is a hypothesis, not an inconvenience** — and defects 26 and 29 also surfaced only because a gate's output was read rather than its exit code.

---

## 8. ADR Register

| ADR | Subject | Tier | Status |
|---|---|---|---|
| 0001 | Architecture baseline | — | **Accepted** |
| 0002 | Rust toolchain floor ≥1.83 | 2 | **Accepted** (retro) |
| **0003** | **ArcticDB production licensing** | — | **RESERVED, unauthored** ⚠ |
| 0004 | Repository layout (flat vs `src/`) | 2 | **Accepted** (retro) |
| 0005 | Mutation gate + `dashboard → reporting` | 2 | **Accepted** (retro) |
| 0006 | Config code/data split | 3 | **Open** |
| 0007 | — | — | Reserved |
| 0008 | Ports/adapters split pattern | 3 | **Open** |
| 0009 | Value-object idiom (stdlib dataclasses) | 3 | **Open** |
| **0010** | **Order FSM — `VETOED` terminal** | **4** | **Accepted** — ratified 2026-08-04, **unblocked P7.1** |
| 0011 | — | — | Reserved |
| 0012 | Postgres tooling — psycopg3, no toolkit, versioned SQL | 3 | **Accepted** |
| **0013** | **Leakage-guard reachability** | **3** | **Open** (blocks P12) ⚠ |
| 0014 | — | — | Reserved |
| 0015 | Kafka client (deferral) | 2 | **Accepted** (retro) |
| 0016 | — | — | Reserved |
| 0017 | PG17 + AGE + pgvector image | 3 | **Accepted** |
| 0018 | Governance model | 4 | **Accepted** |
| 0019 | Governance cleanup | 4 | **Accepted** |
| 0020 | Discipline gap closure | 4 | **Accepted** |
| 0021 | `architecture.md` §20 amendment request | 3 | **Proposed** |
| 0022 | Record of the 0012 / 0017 ratification sitting | 4 | **Accepted** |
| 0023 | scikit-learn + SciPy for portfolio allocation | 2 | **Accepted** (self-accepted — not a technology selection) |
| **0024** | **Who owns position sizing — `portfolio` or `risk`?** | **4** | **Proposed** (blocks M6.1b + P7.1's sizing row) ⚠ |
| 0025 | `BOUNDARY_FILES` gates whole files; the tier model gates changes | 3 | **Proposed** |
| 0026 | Move §8.0's discipline-8.5 row from Partial to Enforced | 4 | **Proposed** |
| 0027 | `refuse_network`'s stated bound is breached | 4 | **Proposed** |
| **0028** | **No-order guard discovers order paths by substring** | **4** | **Proposed** (P7.1 activates it) ⚠ |

**Next free number: 0029. Ten await the Founder:** **0013**, **0024**, **0028**, 0021, 0025, 0026, 0027, 0009, 0008, 0006. Three bear on scheduled work.

### 8.0 The three that matter, and why 0024 and 0028 go together

**0024** decides who owns sizing and unblocks P7.1. **0028** decides whether the red-line guard P7.1 activates checks what it claims to. Signing the first without the second lets that guard go live weak — and it does so quietly, which is the failure mode of all nine *green-while-measuring-nothing* defects.

The guard is safe **only** because `qrp/risk`, `qrp/execution`, `qrp/live` and `qrp/paper` are empty, so `require_non_vacuous` refuses a zero scope. That protection expires the moment P7.1 writes a module.

**0025 and 0026 are coupled.** 0025 records that any edit to a boundary file demands a ratified Tier 3+ ADR, so a Tier 2 dependency addition cannot record itself — `tech_stack.md` §3.9 still does not mention SciPy. 0026 asks to amend `governance.md`, which **is** a boundary file, so it is an instance of the problem 0025 describes. Decide 0025 first.

**0028 was carried as a defect-map entry, not a record, for two milestones.** It became the tenth because an unrecorded obligation is not a smaller one — it is one nothing surfaces at decision time.

### 8.1 ADR-0024 — A Duplicated Safety Control

`architecture.md` §4.9 assigns fractional Kelly, hard caps and volatility targeting to `portfolio`. §9.2's pre-trade row assigns the same controls to `risk`. Five citations across three documents, three one way and two the other.

This is not a documentation tidy-up. **Two implementations of one cap do not raise when they disagree** — they size wrong, and every downstream number stays plausible while resting on a position neither module believes it authorised. `governance.md` §4.2 clause 4 makes sizing Tier 4 and §9 makes it non-delegable.

M6.1a was **split** rather than guessing: it stops at relative risk weights that make no claim on capital, so **the reversal cost is nil today**. It rises sharply the moment M6.1b or P7.1 lands, because the losing module will have computed sizes it was never entitled to compute.

### 8.2 ADR-0013 — Not Rising, Receding

The leakage guard lives in `qrp/data`. Contract 9 forbids `evaluation`/`learning`/`research_memory` from importing it. It cannot move to `core` because it depends on Polars against `core`'s stdlib-only purity contract. Two constitutional rules are in genuine tension.

**The framing has changed since this was last written.** The record used to describe a guard whose import sites were multiplying. Two milestones later the opposite is true, and it matters for how the decision should be taken.

**Import-site count: 12 production + 4 test = 16 total**, counted by AST walk over every `import` statement. The earlier figure of 13 carried in briefs was never reproducible and is **corrected here** — the progression `7 → 8 → 9 → 10` was grep-based and the method was never stated, which is exactly what discipline 8.8 asks for.

**The tension has now surfaced three times, and the third instance is the sharpest.** Neither `qrp.strategies` (M5.1) nor `qrp.portfolio` (M6.1a) *can* import the guard — contract 4 forbids a domain package importing an adapter. Both added **zero** production import sites, because both were forbidden to. The guard is not spreading into the domain; it is becoming **unreachable** from it. Each milestone instead passed the knowability column name in as a parameter and enforced the invariant core-side on the value object.

That changes the shape of the decision: the question is less "where does the guard live" than "what does a domain package that cannot reach it do instead" — and the answer so far has been the same pattern twice, unblessed by any record.

---

## 9. Measured Benchmarks

All recorded, none budgeted. Hardware and method stated in the source.

### Domain kernel
| Operation | Min | Mean |
|---|---|---|
| `Money` construction | 900 ns | 1,284 ns |
| `Money.__add__` | 1,300 ns | 1,711 ns |
| `Bar` construction | 4,300 ns | 5,736 ns |

*`Bar` is ~4.5× `Money` because it pays the timestamp guard, currency check, and OHLC ordering check per construction — the cost of the leakage guarantee on the hottest replay path.*

### Data plane
| Operation | Median |
|---|---|
| Single-symbol as-of read (500 bars) | 2.34 ms |
| Universe reconstruction (500 events) | 6.70 ms |
| Gap detection (2,000 arrivals) | 9.53 ms |
| Ingestion throughput (2,000-record burst) | 35.08 ms |

### Intelligence
| Operation | Median |
|---|---|
| Submissions parse (one filer) | 383 µs |
| End-to-end ingestion (fetch→store) | 30.5 ms |
| Dissemination derivation (5,000 filings) | 37.3 ms (≈7 µs/filing) |

### Features
| Operation | Median |
|---|---|
| Online lookup, cache hit | 12.5 µs |
| Online lookup, cache miss | 1.37 ms |
| Offline batch (2×500 bars) | 2.97 ms |
| Dollar bars (2,000 ticks) | 5.62 ms |
| Fracdiff (2,000 rows) | 124.6 ms |

### Strategies (M5.1)
| Operation | Mean |
|---|---|
| Definition fingerprinting | 5.8 µs |
| Signal knowability over a universe | 71.0 µs |
| Strategy registration | 289.6 µs |

### Portfolio (M6.1a)
| Operation | Mean |
|---|---|
| Black-Litterman blend | 262 µs |
| Ledoit-Wolf estimation | 2,213 µs |
| Full HRP allocation | 2,420 µs |

*50 assets × 504 observations. HRP costs ~9× the blend because clustering and recursive bisection dominate — a backtester reallocating each rebalance multiplies this by the rebalance count, which is why the figure is recorded now rather than guessed at P8.*

### Graph engine investigation (ADR-0017)
| Scale | Recursive CTE (targeted) | AGE 1.7.0 |
|---|---|---|
| 10k nodes / 50k edges | 1.25 ms median | — |
| 50k / 250k | 3.53 ms median | — |
| **100k / 1M** | **0.95 ms median, 1.45 ms p95** | — |
| 2k / 10k (1/100th scale) | — | **39.27 ms median, 69.27 ms p95** |
| Edge ingest | COPY 118,473 rows/s | 178 edges/s |

*AGE meets the sub-100ms budget but consumes 39% of it at 1% of the scale — ~40× slower than plain SQL. Decision: keep AGE installed for Cypher exploration; build the projection in SQL.*

---

## 10. Current State

```
main                    cac9d38  (M-AUDIT.2 — ADR-0028 filed, unfailable probes)
Tests                   1,690 passed / 9 skipped
Type checking           mypy --strict clean, 260 files
Linting                 ruff clean, ruff format clean
Dependency contracts    lint-imports 9 kept / 0 broken
Mutation gate           33 cases (44 tests)
Contract pin            9 contracts; 5 architecture edges cross-validated
Claim surface           172 ordered pairs — 28 firing proof + pin, 144 pin only
Coverage floors         35 enforced, per-path, each with its invocation
Gate-integrity meta     27 standing gates
Defect map              48 entries, meta-tested
Supply chain            SBOM 104 components, current
Docs                    51 pages in nav; mkdocs --strict builds
Rust                    fmt + clippy -D warnings + test, green
```

**The 9 skips, all by design:**
- `test_anti_deployment` — activates at P12.6
- `test_no_order_bypasses_risk` — activates at P7.1
- Live EDGAR call — opt-in via `QRP_EDGAR_LIVE=1`
- MinIO / Redpanda — container-dependent
- Postgres ×3 + migrations — need `QRP_POSTGRES_DSN`

**Every figure above is green *locally only*.** There is still no git remote and **no CI run has ever executed**, so none of these gates has been observed in a clean-checkout environment. Twelve CI jobs are wired and unproven, and job 9 will report an environment mismatch on its first run **by design** — budgets were measured here and CI runs elsewhere.

### 10.0 What the gates do *not* establish

Stated here rather than implied absent:

- **144 of 172 ordered pairs have no firing proof.** They are pin-protected, which proves the contract file has not changed — a weaker and different guarantee.
- **4 of `architecture.md` §3.2's 9 rules are unvalidated** against the contracts, because they are quantified prose rather than drawn edges. Counted, not resolved.
- **Three unfailable-probe instances remain outside any rule's reach** (defect 48). Mutation testing would catch them at ~217 h naive against this suite; priced and not adopted.
- **Anchor-fragment link resolution** stays `mkdocs --strict`'s job; `check_doc_integrity` resolves inline links but not `#section` targets.
- **`scan_dependencies.py` failure paths are unexercised** — it is on-demand and outside the default chain.

### 10.1 Open Items

| Item | Impact | Status |
|---|---|---|
| **ADR-0024** | **Blocks M6.1b and P7.1's pre-trade sizing row** | Open — cheapest it will ever be to decide |
| **ADR-0028** | **Decides the red-line guard P7.1 activates** | Open — take with 0024, not after it |
| **ADR-0021** | **Blocks M3.3 entirely** | Open — every infrastructure prerequisite is now built and waiting |
| **ADR-0013** | Blocks P12 | Open, 12 production / 16 total import sites; **receding, not rising** |
| **ADR-0025 → 0026** | `tech_stack.md` currency; §8.5 to Enforced | Open, coupled — decide 0025 first |
| **ADR-0027** | The zero-network guarantee is narrower than §8.4 claims | Open — blocks nothing scheduled |
| **`tech_stack.md` §3.9 clarification** | Naming SciPy as scikit-learn's substrate | **Not made** — any edit trips the tier gate. This is exactly ADR-0025 |
| **M3.3 / M3.4** | Phase 3 half-open | **M3.0 delivered the image, the migration runner and the ledger.** M3.3 now needs only the SQL projection, blocked on ADR-0021 |
| **ADR-0003** | ArcticDB production licensing | Reserved, unauthored; trigger not fired |
| **No Valkey client** | Online cache is in-process, single-node, non-shared | Seam built, client deferred |
| **`select_order` has no ADF test** | Stationarity selection uses a computable proxy | `statsmodels` unapproved; overlaps the M6.1 numerical-dependency question |
| **No git remote** | No CI run has ever executed | Cold-CI time is unmeasured |
| **ADRs 0006, 0008, 0009, 0021** | Block nothing | Open |

---

## 11. Roadmap

### 11.1 The Dependency Spine

```
P0 Foundation → P1 Core Infra → P2 Market Data → P3 Intelligence + KG
   → P4 Feature Store → P5 Strategy → P6 Portfolio → P7 Risk
   → P8 Backtesting + Scientific Validation → P9 Execution + Broker
   → P10 Paper → P11 Live → P12 Learning Arc → P13 Monitoring
```

**Hard sequencing laws:** never build ML before data quality · never build execution before risk · never build live before paper · never build adaptation before scientific validation.

### 11.2 Phase Status

| Phase | Status |
|---|---|
| P0 Foundation | ✅ Complete |
| P1 Core Infrastructure | ✅ Complete |
| P2 Market Data Platform | ✅ Complete |
| P3 Market Intelligence | ⚠ Half-open (3.0, 3.1, 3.2 done; **3.3 blocked on ADR-0021**, 3.4 behind it) |
| P4 Feature Store | ✅ 4.1 done |
| P5 Strategy Framework | ✅ 5.1 done |
| P6 Portfolio Engine | ⚠ 6.1a done; **6.1b blocked on ADR-0024** |
| P7 Risk Engine | Not started — veto/CVaR/kill-switch clear, pre-trade sizing row blocked on ADR-0024, **and its red-line guard's discovery mechanism on ADR-0028** |
| P8–P13 | Not started |
| **Hardening arc** | ✅ Twelve milestones, no feature code. **Complete as specified** — the next session starts from a signature, not a prompt |

### 11.3 Completion Thresholds

**Minimum viable institutional platform = end of P11.** Ingests data, builds intelligence, computes features, generates signals, constructs portfolios, enforces an independent risk veto, backtests under CPCV with DSR/PBO gates, paper trades, executes live with four-eyes promotion. **What it cannot do is learn** — it is a static system whose edge decays on a known schedule.

**Fully mature platform = end of M13.1.** Adds the closed learning loop and self-monitoring. This is the system `skill.md` §18 describes.

**Optional beyond that:** M13.2 future-expansion seams (options, futures, crypto, forex, multi-broker, HFT, GPU, Kubernetes). Also arguably optional: M12.4's ML platform, since `skill.md` §6 makes complex ML conditional on beating linear baselines under purged CV — a learning loop that re-fits a linear baseline is a complete loop.

**Recommended roadmap amendment (unratified):** split P13 into P13 Monitoring (core, critical path) and P14 Future Expansion (optional); insert an explicit "System Complete" gate whose criterion is that all Five Planes are operational and the learning loop executes end to end; move monitoring to precede or parallel P11, since the current ordering permits live capital before self-monitoring.

---

## 12. Working Method

### 12.1 The Loop

1. **Claude Chat** writes a milestone prompt from the constitutions — scope, forbidden shortcuts, self-verifications, DoD.
2. **Claude Code** implements, reporting conflicts rather than resolving them, and measuring rather than estimating.
3. **Claude Chat** reviews the report, accepts or rejects, and records findings.
4. **Founder** decides Tier 3–4 items and holds the two red lines.

### 12.2 Prompt Anatomy

Every milestone prompt carries: a `§0 PRE-FLIGHT` (carried-forward state, blocking conflicts, directed resolutions) · Objective · Why (traced to constitution sections) · Relevant Sections table · Scope IN/OUT · numbered Requirements (T1…Tn) · Files to create/modify · Constraints · Testing Requirements with **mandatory self-verifications reported verbatim** · Deliverables · Definition of Done · **Forbidden Shortcuts**.

### 12.3 Conventions Learned

- **One session = one milestone.** `CLAUDE.md` stays under 200 lines.
- **Conventional Commits**, trunk-based, short-lived branches.
- **Report, don't resolve.** Inter-document conflicts go to the human.
- **Measure, don't estimate.** Especially reversal costs.
- **Never bypass a gate.** ADR-0019 exists because the tier-gating check refused a change and the record was written rather than the check weakened.
- **Stop at the budget boundary** and report rather than rushing the tests that justify the milestone.

**Learned during the hardening arc (defects 31–48):**

- **A gate that passes is not a gate that works.** Ask, in order: *can* it fail (M-GATE.2) · does it cover its **claimed surface** (M-GATE.4) · has the thing it guards **changed** (M-GATE.5) · when it fails does it **report** (M-GATE.6) · and can the probe **itself** fail (M-AUDIT.2).
- **Under-reporting is worse than over-reporting.** Nobody goes looking for what a checker did not say. Function-scoped bindings over module-wide maps; comprehensions are not `ast.For`.
- **Every detection rule needs a negative control before it counts.** Two checkers shipped first versions with false positives; a rule with no clean control is **reported as undetectable**, not shipped.
- **A pinned number carries its invocation.** A percentage or a duration without the command that produced it is not a measurement of what is enforced.
- **`setattr` on a missing name silently succeeds.** That silence nearly produced two fabricated findings.
- **Price the residual; do not hide it.** "Mutation testing is expensive" is an adjective. "~217 hours naive against 4,784 covered statements and a 163 s suite" is a decision.
- **File the obligation even when it grows the backlog.** Defect 38 sat in a map for two milestones. An unrecorded obligation is not a smaller one.

---

## 13. Anti-Patterns

### 13.1 Research
Bare Sharpe without trial count · point estimates instead of distributions · gross-of-cost figures · standard k-fold on time series · in-sample optimization · reporting the max over a grid without deflation · treating an outlier as automatically erroneous (returns are fat-tailed) · mean-variance optimization · full Kelly · VaR as the binding constraint.

### 13.2 Data
Any read without `asof` · a "latest" method · using `filingDate` or `reportDate` as `available_ts` · using revised macro values where a vintage is required · destructive cleaning · fabricating a missing event · merging near-duplicates · overwriting an amendment onto its original · `datetime.now()` in an adapter.

### 13.3 Engineering
Two implementations of one feature (train/serve skew) · **a duplicated safety control** (ADR-0024) · a second leakage guard · a strategy importing `risk` or `execution` · **a portfolio module computing a position size** · an adapter type crossing a port boundary · unbounded queues · inline `# noqa` or `# type: ignore` · retry logic to mask flakiness · **re-running a flaky test instead of chasing it** · lowering a coverage floor to pass · weakening a gate to ship.

### 13.4 Governance
Deciding a Tier 4 item without the Founder · an AI in validation, promotion, sizing, or the risk veto · ratifying an ADR one authored · widening a risk limit intraday · any manual override outside the documented kill switch · treating a gate that has never been observed to fire as trustworthy.

---

## 14. The Five Things That Matter Most

1. **The production system never modifies itself.** Enforced by import-linter contract 8 and the anti-deployment CI test, not by policy.
2. **Look-ahead is structurally impossible**, not merely discouraged. No `asof`, no read.
3. **One execution abstraction** across backtest, paper, and live — the single most effective defense against research-to-production skew.
4. **The Risk Engine can always say no**, and lives outside the strategy code path.
5. **Every gate must be observed to fire.** A gate that has never failed on a known-bad input is not a gate; it is a comment.

### 14.1 The House Pattern — make it structural, not tested-for

M4.1, M5.1 and M6.1a each delivered their central guarantee by **removing the affordance** rather than testing for its absence. A test proves a property on the paths someone thought to test; a type that cannot express the mistake proves it on the paths nobody thought of.

| Milestone | The mistake, made unspellable |
|---|---|
| **4.1** | A feature cannot *hold* two implementations — `FeatureDefinition` has exactly one `transform` field |
| **5.1** | A strategy cannot be registered without a rationale — it is a constructor invariant; `RetirementCriteria` has no relax *method* to guard |
| **6.1a** | MVO has no signature to be written against — no function taking expected returns returns weights; an unshrunk covariance cannot be constructed |

Ask for this shape by name when writing a milestone prompt. It is the most transferable thing the project has learned.

---

## 15. Glossary

| Term | Meaning |
|---|---|
| **`asof`** | The decision instant. `asof ≡ decision_ts`. Mandatory on every historical read. |
| **`available_ts`** | When the platform could first have known a fact. The leakage guard. |
| **`event_ts`** | When a fact became true in the world (valid time). |
| **`tx_ts`** | When a fact was recorded (transaction time). |
| **CPCV** | Combinatorial Purged Cross-Validation — the only permitted validation method. |
| **DSR** | Deflated Sharpe Ratio — Sharpe corrected for the number of trials. |
| **PBO** | Probability of Backtest Overfitting, via CSCV. |
| **HRP** | Hierarchical Risk Parity — requires no covariance inversion. |
| **CVaR / ES** | Conditional VaR / Expected Shortfall — coherent, unlike VaR. |
| **The Five Planes** | Inference · Learning · Research · Validation · Deployment. |
| **Champion / Challenger** | MLflow aliases; the only promotion mechanism. |
| **Effective challenge** | Independent critical review (SR 11-7 / SR 26-2 lineage). |
| **Four-eyes** | Two independent approvers for risk, promotion, sizing, deployment. |
| **Tier 1–4** | Decision authority levels (implementation → constitutional). |
| **Mutation gate** | The test suite proving each import-linter contract fails by name. |
| **Gate-integrity probe** | A test proving a CI gate itself still fires. |

---

## 16. Reading Order for a New Contributor

1. **`skill.md` Core Axioms** — five minutes; everything else follows from them.
2. **`governance.md` §2–§4** — who decides what, and the two red lines.
3. **`architecture.md` §3.2** — the nine dependency contracts.
4. **`architecture.md` §18** — the Five Planes and the promotion path.
5. **`architecture.md` §6.3** — the point-in-time law.
6. **`governance.md` §8** — the verification disciplines and their honest enforcement status.
7. **`roadmap.md`** — where the build is and what comes next.
8. **This document §7** — the defect log, which is the empirical argument for all of the above.

---

*Compiled from the project record at `cac9d38` (M-AUDIT.2), `main`. Derived document — the constitutions are authoritative, and §8.7 says read them rather than this. Defects 31–48 are reconstructed from `tests/architecture/defect_map.py`, which a meta-test keeps honest; defects 1–30 are the written record this file already carried.*
