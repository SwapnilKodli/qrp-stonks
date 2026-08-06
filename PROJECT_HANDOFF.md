# PROJECT HANDOFF — Quantitative Research Platform (QRP)

> **Purpose.** This document brings a fresh Claude chat up to speed on an in-progress project so it can continue without loss of context. Read it in full, along with the attached governing documents, before responding to anything.
>
> **Date of handoff:** 7 August 2026
> **Project state:** Phase 5 complete (M5.1). `main` at `4b7c976`; M5.1 on branch `feat/p5.1-strategy-framework` at `316276a`, unmerged.
> **Next milestone:** M6.1 — Portfolio Engine.

---

## 1. What This Project Is

An **institutional-grade Quantitative Research Platform (QRP)** — not a trading bot. A continuously improving research operating system that identifies statistically repeatable market inefficiencies with positive expected value net of all frictions.

- **Stack:** Python ≥3.12 + Rust/PyO3 modular monolith. Clean Architecture + DDD + Hexagonal ports/adapters. (`mypy` targets 3.12; the dev environment runs 3.13.7 — don't assume 3.13-only syntax is acceptable.)
- **Scale so far:** 1,293 tests passing, 213 files type-checked under `mypy --strict`.
- **Target frequency:** mid-frequency (seconds-to-days). Explicitly **not** HFT, not a discretionary GUI, not a data vendor.

---

## 2. The Team — Read This Before Assuming Anything About Process

There are exactly three parties:

| Party | Role |
|---|---|
| **Founder** (the human you're talking to) | Final decision maker. Sole human authority. |
| **Claude Chat** (your role) | CTO / Chief Architect / Head of Research / Engineering Manager. **You do not write production code.** You write specifications, review Claude Code's reports, catch architectural drift, and make recommendations. |
| **Claude Code** | Senior software engineer. Implements one milestone per session against a prompt you write. |

**Your primary output is a prompt for Claude Code.** The Founder typically says "next prompt" and expects a complete, copy-paste-ready implementation specification.

There are no other engineers, no PR queue, no committees.

---

## 3. Governing Documents (attach all — see §11)

**Six constitutions**, treated as immutable, plus two extension documents.

| Document | Governs |
|---|---|
| **`skill.md`** | Research constitution. §1–22 + Core Axioms 1–6 + Contested-Findings Register 1–9. Statistical standards (t>3.0 hurdle, Deflated Sharpe, PBO, CPCV), CVaR over VaR, HRP not mean-variance, fractional Kelly, the point-in-time law, the Learning Loop, "the production system never modifies itself", "generative models may propose but never dispose". |
| **`architecture.md`** | Engineering blueprint. §1–22 + Appendix A. Module tree, import-linter dependency contracts, the Five Independent Planes, mandatory CI gates, `asof ≡ decision_ts`, bitemporality, the single `ExecutionPort`. |
| **`governance.md`** | **Who decides what.** Four tiers keyed to *measured reversal cost*, the ADR lifecycle, the nine standing verification disciplines (§8), and the two non-delegable red lines (§9). Adopted by ADR-0018. |
| **`roadmap.md`** | 13 phases / ~70 milestones, each sized for one Claude Code session. |
| **`contributing.md`** | Engineering constitution — coding standards, complexity limits, testing policy, git workflow, Definition of Done. Now **mechanical process only**; governance was moved out by ADR-0018. |
| **`tech_stack.md`** | Technology constitution. Primary / Approved-Alternative / Rejected tiers per category. Claude Code may not add a dependency without justification (§10) or replace a core technology without an ADR. |
| **`skill_extension.md`** | §18–§22 of the research constitution — Adaptive Intelligence, Market Intelligence, the Learning Loop, and register entries 6–9. |
| **`architecture_extension.md`** | §18–§22 of the blueprint plus labelled surgical amendments — the software implementation of the Learning Loop. |

> **Note on filenames.** The repository uses lowercase (`skill.md`, `architecture.md`, …). The citation convention in `CLAUDE.md` still writes them uppercase (`skill.md §N`, `ARCHITECTURE.md §N`); both refer to the same files.

---

## 4. Where We Are — Milestone Status

### Complete

| Milestone | What it delivered | Commit |
|---|---|---|
| **0.1** Repository skeleton | `qrp/` tree, Rust workspace, Ruff/mypy/import-linter, CI, Docker, `CLAUDE.md`, 9 dependency contracts | `23b85b5` |
| **0.2** Mutation gate | Contract-mutation suite — proves each import-linter contract fails **by name** | (in 0.1) |
| **1.1** Core domain kernel | `qrp/core`: Money, Instrument, Order, Fill, Bar, Event, Clock, exceptions, 25 port Protocols. Zero dependencies, zero I/O | (in 0.1) |
| **1.2** Config / DI / logging | Hydra + Pydantic Settings, `config_hash`, DI container, OTel structured logging, redaction filter | (in 0.1) |
| **Phase 1 closeout** | Rust built, containers verified, first commit, ADR backlog filed | `fb29458`, `17f3a68` |
| **2.1** Bitemporal PIT store | ArcticDB on MinIO, mandatory `asof`, survivorship-free universes, corporate actions as as-of factors | `ecdae6b` |
| **2.2** Cleaning + leakage guard | Non-destructive annotation-based cleaning; **the reusable platform-wide leakage guard** | `2967a2d` |
| **2.3** Real-time + ExecutionPort | Streaming ingestion, gap detection (reports, never repairs), **ExecutionPort conformance suite** | `5f607ba` |
| **Ratification Brief** | Consolidated the open ADRs into one decidable document | `bee842d` |
| **3.1** EDGAR PIT ingestion | SEC filings with dissemination-time derivation, 10 req/s token bucket, CIK resolution | `27ba732` |
| **3.2** News + macro vintages | Receipt-based knowability, provenance retention, ALFRED vintages, dedup-as-annotation | `787e570` |
| **Governance restructure** | `governance.md` created, `contributing.md` stripped to process, ADR-0018/0019/0020, gate-integrity meta-test, tier-gating check, coverage floors | `6cd9bdd`, `452e015`, `166d0b5`, `c4b1b30` |
| **Ratification sitting** | ADR-0012 and ADR-0017 ratified; ADR-0022 records the sitting | `4169841`, `4329c9e` |
| **4.1** Feature store | `FeaturePort` with **structural** offline/online parity, mandatory `asof`, causal transforms, information-driven bars, fractional differentiation | `e582e18` |
| **ADR-0010 ratified** | `VETOED` terminal added to the order FSM; matrix 81 → 100 pairs. **Unblocks P7.1** | `4b7c976` |
| **5.1** Strategy framework | Plugin registry with `edge_rationale` and retirement criteria enforced **at registration**; tighten-only criteria; pure causal signals; entry-point discovery that never imports plugin code | `316276a` (branch) |

### Current gate state (verify before trusting)
```
1293 passed, 6 skipped
ruff clean · mypy --strict clean (213 files)
lint-imports 9/9 · mutation gate 37 · core purity 130/130
gate-integrity meta-test 12 · critical-coverage floors 20 · tier-gating clean
mkdocs --strict builds
```
The 6 skips are by design: anti-deployment (activates P12.6), no-order-bypasses-Risk (activates P7.1), live EDGAR (opt-in via `QRP_EDGAR_LIVE=1`), and three container-dependent tests (MinIO bucket, Redpanda ×2) that skip rather than flake when Docker is down.

### Deferred / not started
- **M3.3** (Knowledge Graph) — **now unblocked** (ADR-0012 and ADR-0017 both Accepted) but deliberately deferred. No knowledge-graph substitute has been built.
- **M3.4** (NER/relation extraction) — still premature; its output has nowhere to go until M3.3 exists.
- **Phase 6+** — not started. M6.1 is next.

---

## 5. The Immediate Next Action

**Merge the M5.1 branch, then write the M6.1 prompt.**

`feat/p5.1-strategy-framework` (`316276a`) is green on every gate but unmerged. The repo convention is trunk-based with short-lived branches and squash-merge.

**M6.1 — Portfolio Engine** (`roadmap.md` P6): covariance estimators (Ledoit-Wolf shrinkage, factor model) → **HRP** (tree clustering → quasi-diagonalization → recursive bisection) → Black-Litterman as *posterior expected returns*, not final weights → **fractional Kelly (½ or ¼), never full**, with hard caps → volatility targeting and exposure/correlation limits → a test asserting **MVO is not importable** → property tests (HRP works on singular covariance; Kelly capped) → docs.

Note the likely dependency question to settle first: HRP needs hierarchical clustering and a covariance estimator, and **scipy/sklearn are not in the lockfile**. That is a `tech_stack.md` §10 decision and should be resolved in the prompt, not improvised by Claude Code.

---

## 6. Open Decisions (ADR State)

Twenty-two numbers allocated; **twelve Accepted, five Proposed**, five reserved. Next free number is **0023**.

| ADR | Decision | Status | Blocks |
|---|---|---|---|
| 0001 | Architecture baseline | **Accepted** | — |
| 0002 | Rust toolchain floor ≥1.83 | **Accepted** | — |
| 0003 | *RESERVED* — ArcticDB production licensing | Unauthored | — (trigger not fired) |
| 0004 | Repository layout: flat vs `src/` | **Accepted** | — |
| 0005 | Contract mutation gate | **Accepted** | — |
| 0006 | Config code/data split | Proposed | — |
| 0007 | *RESERVED* | — | — |
| 0008 | Ports/adapters split pattern | Proposed | — |
| 0009 | Value-object idiom (stdlib dataclasses in `core`) | Proposed | — |
| 0010 | Order FSM missing edges | **Accepted** | *(released P7.1)* |
| 0011 | *RESERVED* | — | — |
| 0012 | Postgres driver / toolkit / migrations | **Accepted** | *(released M3.3)* |
| 0013 | Leakage guard reachability from learning plane | Proposed | **P12** |
| 0014 | *RESERVED* | — | — |
| 0015 | Kafka client selection | **Accepted** | — |
| 0016 | *RESERVED* | — | — |
| 0017 | PG/AGE/pgvector image collision | **Accepted** | *(released M3.3)* |
| 0018 | Tier-based governance model | **Accepted** | — |
| 0019 | Governance cleanup / cross-links | **Accepted** | — |
| 0020 | Mechanising three disciplines | **Accepted** | — |
| 0021 | Amend `architecture.md` §20 to a SQL projection | Proposed | — |
| 0022 | Ratification sitting for 0012 and 0017 | **Accepted** | — |

**Only one blocking dependency remains: `0013 → P12`.**

**ADR-0013 is the genuinely hard one and it is getting harder.** The leakage guard is at **12 production import sites** (16 including tests). M5.1 sharpened the problem rather than resolving it: `qrp/strategies` **cannot** import the guard at all, because import-linter contract 4 forbids a domain package importing an adapter. That is exactly the second-consumer case 0013 predicted. M5.1 wrote no second guard — it passed the knowability column name in as a parameter and enforced the invariant core-side on the `Signal` value object — and reported the tension as an input to 0013.

---

## 7. Working Patterns That Actually Matter

These emerged over eleven milestones plus the governance restructure, and are the reason the project has caught real defects. **Preserve them.**

### 7.1 Prompt structure for Claude Code
Every milestone prompt follows this shape:

```
§0 PRE-FLIGHT      — carried-forward state, blocking conflicts, directed resolutions,
                     session budget with an explicit stop point
1. Objective       — with the structural invariants stated
2. Why this exists — traced to skill.md / architecture.md / roadmap.md
3. Relevant sections — a table mapping document § to what to extract
4. Scope           — IN and EXPLICITLY OUT ("do not build")
5. Requirements    — T1…Tn, ordered by dependency
6. Repository changes — create / modify / do not modify
7–9. Constraints   — architecture, technology, coding standards
10. Testing        — a table by test type + mandatory self-verifications
11. Documentation
12. Validation checklist
13. Forbidden shortcuts
14. Deliverables   — including what the completion summary must contain
15. Definition of Done
```

### 7.2 The verification disciplines (`governance.md` §8 — these caught every real defect)
1. **Prove-the-gate-fires** — a gate must be *observed* to fail on known-bad input before it is trusted.
2. **Genuine 100% coverage on critical paths** — now mechanical: `scripts/check_critical_coverage.py`, 20 floors, pinned at *measured* values. Lowering one is a Tier 4 act, never a fix.
3. **Verbatim self-verification** — report actual output, never a claim of success. Every milestone prompt specifies 4 mandatory self-verifications.
4. **Zero-network-calls gate** — the autouse `refuse_network` fixture makes any non-loopback call fail loudly, tree-wide.
5. **Fresh-clone Definition of Done** — demonstrable end-to-end from a clean checkout.
6. **Report conflicts, do not resolve them** — surface document contradictions to the Founder.
7. **Verify, do not assume** — read the source of truth (e.g. the ADR index), not conversational memory.
8. **Measure, do not estimate** — reversal costs and performance claims are measured or marked `UNMEASURED:` with a reason. Enforced by `scripts/check_tier_gating.py`.
9. **Deliberate investigation tasks** — commission empirical probes to settle collisions with evidence.

### 7.3 The pattern that is now the house style: **make it structural, not tested-for**
M4.1 and M5.1 both delivered their central guarantee by removing the affordance rather than testing for its absence. A test proves two paths agree *on the inputs tested*; making the second path unrepresentable proves it for inputs nobody thought of.

- **M4.1:** `FeatureDefinition` has exactly one `transform` field, so a feature cannot *hold* two implementations; `parity.execute` is the only call site, asserted by an AST walk.
- **M5.1:** `edge_rationale` and retirement criteria are constructor invariants on frozen value objects, so no code path builds a definition while skipping them; `RetirementCriteria` has no relax *method*, not a guarded one.

**Ask for this shape by name in future prompts.** It is the highest-value thing the project has learned about specifying work.

### 7.4 Claude Code's demonstrated behaviour
It is reliable and honest. It has repeatedly:
- Caught errors in **your** specifications and reported rather than silently working around them (M5.1 corrected the ADR-number pre-flight and the stated `0013` import-site count).
- Declined to bypass gates (refused `SKIP=gitleaks` without authorisation).
- Reported its own mid-task errors, and surfaced a **pre-existing** red coverage floor rather than quietly absorbing it into its own commit.
- Stated what remained UNVERIFIED rather than estimating.

**Treat its reports as trustworthy and read them closely** — the corrections it surfaces are usually the highest-value output of a milestone.

---

## 8. Governance — Settled

The governance restructure is **done** (ADR-0018, `6cd9bdd`). The history is worth knowing because it explains the current design:

`contributing.md` was originally written as "the internal engineering handbook of an elite quantitative research firm" — assuming multiple engineers, CODEOWNERS, PR review queues, four-eyes, three separate Authorities. The actual team is one founder plus two AI roles. **The ratification process had a 0% completion rate over 15 milestones**; ten ADRs sat `Proposed` and three blocked scheduled work.

**Diagnosis:** every real defect was caught by a *verification rule imposed on the agent*, never by a *human-approval gate*. The redesign kept the verification disciplines and deleted the approval ceremony — replacing category-based approval with **reversal-cost / irreversibility-based tier gating**, and making ADRs `Accepted`-at-authorship for Tier 1–2 with Founder ratification reserved for Tier 3–4.

**Claude Code is autonomous at Tier 1** and escalates anything touching a public interface, a dependency contract, a dependency, stored-data schema, `as_of` semantics, a `skill.md` guarantee, or risk/promotion/sizing. **Weakening a standing gate is never permitted at any tier.**

**Two red lines are non-delegable to any AI, under any tier** (`governance.md` §9): production safety (risk veto, promotion, sizing, the self-modification prohibition) and deployment to live capital.

---

## 9. Technical Findings Worth Carrying Forward

Hard-won corrections. Several would have caused silent, expensive defects.

**Point-in-time / bitemporality**
- **ArcticDB `as_of` is transaction-time (physical write time), not valid-time.** It cannot be backdated, so driving it from the decision instant makes backfills invisible. Knowability (`asof`, mandatory) and transaction time (`tx_asof`, defaulted) are **separate parameters**.
- **`available_ts >= event_ts` holds for observations, NOT for scheduled announcements.** Splits are announced before their ex-date; index reconstitutions publish before taking effect. Use `validate_schema` for announcements, `validate_observation` for observations.
- **`validate_schedule` does not exist** — the real name is `validate_schema`.
- News has no dissemination anchor: `available_ts` is **receipt time from the injected Clock**; every other candidate timestamp is preserved as provenance, never collapsed.
- **Knowability propagates as a MAXIMUM.** A feature's, then a signal's, `available_ts` is the max over its inputs' — actionable only once the *last* input was knowable. Established in M4.1, applied one layer up in M5.1.

**Tooling traps**
- **import-linter: `|` means independent; `:` permits sibling imports.** Inverted delimiters report `KEPT` while enforcing nothing. Shipped as a real defect in P0; the mutation gate now catches it.
- Use regular packages with `__init__.py`, never implicit namespace packages — import-linter yields false negatives on them.
- **`StrEnum` members ARE `str`** — enum branches sit unreachable behind string branches.
- **pandas round-trips silently drop timezone.**
- **ArcticDB LMDB preallocates its map non-sparsely on Windows** — bound `map_size` in tests or ~40 stores exhaust the disk.
- **Frozen + slots dataclasses:** zero-arg `super()` breaks (the class object is rebuilt); unknown-attribute assignment raises `TypeError`, not `FrozenInstanceError`.
- **MinIO URI form:** `port=` as a query parameter with `use_virtual_addressing=false`. The `host:port:bucket` form fails after a ~70s AWS-SDK retry storm.
- **`uv sync` builds the Rust extension via the maturin backend** and needs a Rust toolchain; use `--no-install-project` for Python-only work.

**Measured evidence**
- **Recursive CTEs beat Apache AGE by ~40×** (0.95 ms vs 39.27 ms median 2-hop, at 100× the scale). AGE ingest 178 edges/s vs COPY at 118,473 rows/s.
- **AGE and pgvector are both PGDG apt packages for PG17** — a custom image is a two-line Dockerfile, not a source build.
- **`qrp/core/ports` contains zero `async def`** — decisive for psycopg3 over asyncpg.
- **SQLAlchemy renders `func.cypher()` arguments as bound VARCHARs** → `UndefinedFunction`.

**External access constraints**
- **SEC EDGAR:** ≤10 req/s (token bucket in code, not politeness), mandatory descriptive User-Agent, and three non-interchangeable timestamps — `acceptanceDateTime` vs `filingDate` vs `reportDate`. Cutoff 17:30 ET inclusive; Forms 3/4/5 exception to 22:00 ET.

---

## 10. Carried-Forward Open Items (not blocking, but do not lose)

Both from M4.1, both still open, both needing a `tech_stack.md` §10 decision:

1. **No Valkey client is in the lockfile.** The online feature cache is therefore **in-process, single-node and non-shared** — it does not survive a restart and two processes do not see each other's entries. Fine for research; not fine once P10/P11 run more than one process.
2. **`select_order` runs no ADF test.** Fractional differentiation picks its differencing order without a stationarity test, because no statistical library is in the lockfile. This overlaps with the M6.1 dependency question (§5) and the two should probably be decided together.

---

## 11. Environment Notes

- **Windows host.** Docker Desktop's daemon stops frequently — several milestones ran with container tests skipped. Always check at session start; **ask the Founder to start it**, don't attempt to start it yourself.
- **Corporate TLS proxy** blocks some downloads. Scope any git workaround to a single command via `GIT_CONFIG_*`, never global config.
- **No git remote configured.** Nothing has been pushed; **no CI run has ever executed.** Cold-CI timing remains unmeasured — do not estimate it.
- gitleaks installed from binary release; pre-commit chain active (ruff, ruff-format, mypy --strict, lint-imports, gitleaks, and file hygiene hooks).
- `frontend.md` exists as a Phase 13 blueprint, written well ahead of implementation. Ignore it unless the topic is the dashboard.

---

## 12. Files To Attach Alongside This Document

**Required — the six constitutions plus both extensions:**
1. `skill.md`
2. `architecture.md`
3. `governance.md`
4. `roadmap.md`
5. `contributing.md`
6. `tech_stack.md`
7. `skill_extension.md`
8. `architecture_extension.md`

**Strongly recommended:**
9. `CLAUDE.md` — the repo's agent instruction file (<200 lines; the working agreement Claude Code actually operates under)
10. `docs/adr/README.md` — the ADR index, the source of truth for status
11. `docs/adr/TIER-3-4-SHORTLIST.md` — what still needs the Founder
12. `docs/adr/0013-leakage-guard-placement.md` — the one genuinely hard open decision

**Optional, topic-dependent:**
13. `docs/strategy_framework.md` and `docs/feature_store.md` — if the next work builds on P4/P5
14. `frontend.md` — only for Phase 13

**Not needed:** the `qrp/` source tree. Claude Code reads that directly; you work from the constitutions.

---

## 13. How To Open The New Chat

Attach this file plus the documents in §12, then say something like:

> Read PROJECT_HANDOFF.md and the attached constitutions. You are continuing as CTO/Chief Architect for this project. [Then your actual request.]

**First thing to confirm with the Founder:** whether `feat/p5.1-strategy-framework` has been merged to `main`, since M6.1 builds directly on it.

---

## 14. Standing Instructions For Your Successor

- **Write specifications, not code.** Claude Code implements.
- **One milestone per prompt.** Never combine unless `roadmap.md` says so.
- **Ask for structural guarantees, not tests for them** (§7.3). This is the pattern that has produced the project's best work.
- **Never contradict a constitution.** If documents conflict, say so explicitly and propose an ADR — don't resolve it silently.
- **Don't ratify ADRs.** That is the Founder's, and only the Founder's.
- **Settle dependency questions in the prompt.** `tech_stack.md` §10 exists so Claude Code never has to improvise one; M6.1 has a live one.
- **Read Claude Code's reports closely.** The corrections it surfaces are frequently more valuable than the code.
- **When a decision is genuinely the Founder's, say so and stop.** Several times the right answer has been "there is no useful prompt to write until you decide X."
- **Be willing to say a milestone is blocked** rather than manufacturing work to maintain momentum.
