# contributing.md — The Engineering Handbook of the Quantitative Research Platform (QRP)

> This document governs **how to make a well-formed change** — human, Claude Code, future AI agent, open-source contributor, internal team. Its single objective: **ten years from now, this codebase must still read as though one disciplined engineering organization wrote it.** Every rule below is derived from the immutable constitutions — `skill.md` (research), `architecture.md` (engineering blueprint), `roadmap.md` (execution plan) — and may never contradict them. Where a rule is load-bearing, its primary source is cited.
>
> **Who decides what, and what must be proved first, lives in [`governance.md`](governance.md)** — authority, decision tiers, the ADR lifecycle, the standing verification disciplines, and the two non-delegable production-safety red lines. That document supersedes this one on those subjects and only those (§2).

---

## 1. Engineering Philosophy

We optimize for **code that stays correct for a decade**, never for code written quickly. In a quant system a silent bug does not crash — it loses money slowly and invisibly (`skill.md §17`). Correctness therefore dominates every other value.

Ordered priorities, in strict precedence:

1. **Correctness over cleverness.** A clear, slow, correct implementation beats a clever, fast, subtly-wrong one every time. Optimize only the measured bottleneck (§19).
2. **Quality over speed.** Velocity is a lagging output of quality, not a competing goal.
3. **Architecture before implementation.** No code before the affected `architecture.md` section and `roadmap.md` milestone are read.
4. **Research before optimization.** Establish that an edge exists and survives validation before tuning anything (`skill.md §1`).
5. **Evidence before opinion.** Live performance is evidence, never proof (`skill.md` Axiom 6). Claims carry statistical justification.
6. **Readability over brevity.** Code is read far more than written. Explicit over implicit.
7. **Composition over inheritance.** Deep hierarchies are forbidden; inject collaborators.
8. **Determinism whenever practical.** Reproducibility by construction (`architecture.md §1`).

Every architectural decision must be justified (ADR). Every feature must have a measurable purpose. If you cannot state the measurable value of a change, do not make it.

---

## 2. Repository Governance

**Governance lives in [`governance.md`](governance.md), not here.** This document
is the mechanical engineering handbook: how to make a well-formed change.
`governance.md` answers who has authority and what must be proved before a
decision takes effect. The split is load-bearing — the two answer different
questions, change at different rates, and sit at different tiers.

This section is a pointer, not a summary. Where the two documents disagree on
authority, ADR lifecycle, or verification discipline, **`governance.md` wins**.

| Question | Answered in |
|---|---|
| Who decides what, and who may act without waiting | `governance.md §5` (ownership map) |
| What tier is my change, and what does that require | `governance.md §4` (decision tiers and the gating test) |
| When do I need an ADR, and does it self-accept | `governance.md §7` (ADR lifecycle) |
| Who challenges my work, and how | `governance.md §6` (adversarial review) |
| Which verification disciplines are mandatory | `governance.md §8` — **the load-bearing section** |
| What may never be delegated to an AI | `governance.md §9` (production-safety red lines) |
| How do I amend a constitution | `governance.md §11` (Tier 4, Founder ratifies) |

### 2.1 What this means for a change in flight

- **Tier 1** (implementation, no boundary change) — proceed. Standing gates are
  the control.
- **Tier 2** (boundary-preserving but non-trivial) — an `Accepted` ADR is filed
  at authorship; no waiting.
- **Tier 3–4** (boundary, schema, `as_of`, Primary technology, `skill.md`,
  production safety, live capital) — a `Proposed` ADR carrying a **measured**
  reversal cost, ratified by the Founder before code depends on it.

Every ADR carries the three-lens checklist (`governance.md §4.3`): **Boundaries ·
Scientific guarantee · Maintainability.** Any "no" or "unsure" escalates one
tier.

### 2.2 Escalation and appeal

Two rungs: **agent adversarial review → Founder.** A contributor who believes a
rule is wrong files an ADR proposing the amendment; rules change by evidence and
argument, never by exception. **No rule is waived silently.**

### 2.3 Reviewer routing

`CODEOWNERS` is retained solely as a **machine-readable review router**: it
assigns Claude Chat as mandatory reviewer on every path. It does not encode
ownership separation — there is one owner (`governance.md §2`) — and it must not
be read as if it did.

---

## 3. Required Reading

Every contributor — human or AI — must read all three constitutions before their first contribution. This is not ceremony; each governs a distinct failure mode.

| Document | Why it is mandatory | What breaks if skipped |
|---|---|---|
| **`skill.md`** (research constitution) | Defines what an edge *is*, the t-stat ≥ 3.0 hurdle (Harvey, Liu & Zhu 2016), the decay reality (McLean & Pontiff 2016), the non-bypassable Learning Loop, and the "generative models may propose but never dispose" law. | You build a technically elegant system that trades noise. You overfit, leak test data, chase CAGR, ship a strategy with no economic rationale, or let an LLM into the risk path — all catastrophic and all invisible until capital is lost. |
| **`architecture.md`** (blueprint) | Fixes the stack, the `§3` module tree, the import-linter dependency contracts, the Five Independent Planes (`§18`), and the structural impossibility of look-ahead (`§8.3`). | You introduce a circular dependency, let `strategies` import `risk`, add a "latest" read that leaks the future, or blur a plane boundary — silently defeating the guarantees the whole platform is built to enforce. |
| **`roadmap.md`** (execution plan) | Sequences 13 phases / ~70 milestones on a dependency spine, each sized for one Claude Code session, each with Acceptance Criteria and a Definition of Done. | You implement a future phase early against dependencies that do not yet exist, duplicate a module a later milestone will build, or ship a milestone that fails its own acceptance criteria. |

An AI agent that has not loaded the relevant sections into context **must decline the task and say so** rather than guess.

---

## 4. Contribution Principles

Every contribution must satisfy **all nine**:

1. **Solves exactly one problem.** One PR = one concern (see §14, §15).
2. **Respects architecture.** No boundary violations; import-linter must pass.
3. **Independently testable.** New logic ships with tests that fail without it.
4. **Independently reviewable.** Small enough for one reviewer to hold in working memory (see §16 for the size science).
5. **Documented.** Docstrings, and updates to affected docs/ADRs/examples.
6. **Adds no technical debt.** Or, if unavoidable, debt is logged as a tracked issue with an owner and a payoff plan — never a silent "temporary" hack.
7. **Duplicates no logic.** Search first; reuse or refactor (§5, §23).
8. **Remains modular.** High cohesion, loose coupling.
9. **Has measurable value.** Stated in the PR problem statement.

---

## 5. General Rules — Contributors Must NEVER

- Skip tests or documentation.
- Modify architecture casually (without an ADR).
- Introduce circular dependencies.
- Hardcode configuration or secrets.
- Ignore logging, edge cases, failure modes, or performance implications.
- Duplicate utilities or create hidden coupling.
- Implement multiple roadmap milestones in one change unless explicitly requested.
- **Bypass scientific validation** (the `skill.md §5` workflow and `§19` Learning Loop).
- Introduce "temporary" hacks. In this codebase, temporary is a synonym for permanent; the CI and review process treat any `# TEMP`/`# HACK` without a linked tracking issue as a merge blocker.

These are not stylistic preferences. Each maps directly to a way quant systems lose money or rot.

---

## 6. Repository Structure

### 6.1 Directory responsibilities

The canonical tree is `architecture.md §3`. Summary of the `qrp/` package:

- `core/` — domain primitives (Instrument, Order, Fill, Bar, Event, Money, Clock) and **ports**. Imports nothing internal.
- `data/{market,historical,realtime,cleaning,validation}/`, `features/`, `strategies/`, `ml/`, `portfolio/`, `risk/`, `execution/`, `backtesting/`, `optimization/`, `live/`, `paper/`, `monitoring/`, `reporting/`, `dashboard/`, `analytics/`, `experiment_tracking/`.
- `intelligence/{news,filings,macro,events,entities,altdata,confidence}/`, `knowledge/{graph,edgelog,queries}/`.
- `evaluation/{attribution,calibration,records}/`, `learning/{drift,decay,scheduler,hypotheses}/`, `research_memory/{store,negatives}/`.
- `config/`, `tests/`, `scripts/`, `docs/`, `assets/`, `examples/`, and `rust/` (PyO3 crates: `event_engine`, `order_book`, `decoders`, `intel_decoders`).

### 6.2 Dependency rules (enforced by import-linter in CI)

These reproduce the `architecture.md §3` contracts. Violation fails the build.

| Rule | Contract type | Rationale |
|---|---|---|
| `core` imports nothing internal | *layers* (top layer) | Domain purity; everything depends inward (Clean Architecture). |
| Domain layers import only `core` | *layers* | Enforces the dependency-inversion direction. |
| `strategies` may NOT import `risk` or `execution` | *forbidden* | A strategy can never reach around the independent Risk Engine or place an order directly (`skill.md §16`; `architecture.md §9`). |
| `risk` is import-isolated from strategy paths | *independence* | The risk veto is never in the strategy code path and can always say no. |
| Adapters implement ports in `core`; domain never imports an adapter | *forbidden* | Hexagonal ports/adapters; swap brokers/data vendors without touching domain. |
| `intelligence` + `knowledge` import only `core` and `data`; read by domain only via `features` with an `asof` | *forbidden* + *layers* | Prevents look-ahead through the intelligence/graph substrate (`§8.3`). |
| `evaluation`, `learning`, `research_memory` may NOT be imported by `strategies`, `risk`, `execution`, `live`, `paper` | *forbidden* | The software encoding of `skill.md §18`: the learning plane observes production but production never depends on it. |
| No circular dependencies | *cycles* enforcement | Cycles destroy modularity and testability. |

Illustrative `importlinter` contract (convention, not app code):

```ini
[importlinter:contract:strategies-isolation]
name = strategies must not import risk or execution
type = forbidden
source_modules = qrp.strategies
forbidden_modules = qrp.risk, qrp.execution
```

### 6.3 Layer boundaries in one line

Dependencies point **inward toward `core`**; side-effecting adapters sit at the edges; the learning/evaluation plane is a read-only observer of production, never a dependency of it.

---

## 7. Coding Standards

### 7.1 Python (3.12+)

- **Style:** PEP 8 layout and naming; PEP 257 docstrings; PEP 484/526 type annotations on every public signature. Google Python Style Guide conventions govern docstring sections (Args/Returns/Raises) and import grouping.
- **Formatter + linter:** **Ruff** is the single source of truth, replacing flake8, isort, pydocstyle, pyupgrade, and Black. Per Astral's official docs, "Ruff supports over 900 lint rules, many of which are inspired by popular tools like Flake8, isort, pyupgrade, and others… Ruff re-implements every rule in Rust as a first-party feature." Rule selection is **explicit via `select`** (not `ALL`, which silently enables new rules on upgrade). Baseline rule set: `E, W` (pycodestyle), `F` (pyflakes), `I` (isort), `N` (pep8-naming), `D` (pydocstyle, `convention = "google"`), `UP` (pyupgrade), `B` (flake8-bugbear), `C4` (comprehensions), `SIM` (simplify), `S` (bandit), `PT` (pytest-style), `RUF`. `tests/*` may ignore `S101`; `__init__.py` may ignore `F401`.
- **Typing:** **mypy `--strict`** on all new code. Strict mode bundles `--disallow-untyped-defs`, `--disallow-any-generics`, `--warn-return-any`, `--no-implicit-reexport`, `--strict-equality`, and more; per the mypy docs the exact set "may change over time," so pin the mypy version in the lockfile. Because this is a greenfield repo, strict typing is mandatory from Phase 0 — the cheap moment. Retrofitting strictness onto a large untyped codebase is the expensive path we are deliberately avoiding.
- **Naming:** `snake_case` functions/variables, `PascalCase` classes, `UPPER_SNAKE` constants, `_leading_underscore` for private. Ubiquitous-language terms from DDD (`Order`, `Fill`, `Bar`) are used verbatim — no synonyms.
- **Configuration & constants:** never hardcode. Config via Pydantic Settings + Hydra; secrets via Vault references. Magic numbers become named constants with a comment citing their source.
- **Interfaces & DI:** program to `core` ports (Protocols/ABCs); inject collaborators through constructors. No global singletons for stateful services.
- **Error handling:** raise specific exceptions; never bare `except:`; never swallow errors silently. A caught-and-suppressed error in a quant path is a money leak.
- **Logging:** structured JSON via OpenTelemetry (§21). No `print` in library code (`T20`).

### 7.2 Complexity and size limits

These are guardrails informed by evidence, not laws of nature — we state where the evidence is contested (§25).

| Metric | Limit (warn / block) | Basis |
|---|---|---|
| Cyclomatic complexity (McCabe) per function | 10 / 15 | McCabe's original recommendation is 10; NIST 500-235 endorses 10, allowing up to 15 for teams with "operational advantages" (experienced staff, structured programming, comprehensive tests). |
| Cognitive complexity (SonarSource) per function | 15 | SonarSource default threshold (SonarQube rule S3776, `defaultValue "15"`). |
| Function length | ≤ 50 lines (guideline) | Readability; aligns with widely used "small function" guidance. |
| File length | ≤ 500 lines (guideline) | Prevents God-modules; forces cohesion. |
| Parameters per function | ≤ 5 | Beyond this, pass a typed config/dataclass. |

Honesty clause: cyclomatic complexity is partly a proxy for size, and whether it predicts defects *beyond* raw LOC is contested in the literature. We use it as a **conversation trigger for refactoring**, never as an automated quality verdict. **Cognitive Complexity** — introduced by G. Ann Campbell of SonarSource (white paper, 2018, presented at TechDebt '18) — is the better readability signal: it "breaks from the use of mathematical models" to "more accurately reflect the relative difficulty of understanding" code, penalizing deeply nested logic while not incrementing for shorthand a human reads at a glance (e.g., a sequence of binary logical operators, or a `switch` taken in at a glance).

### 7.3 Rust / PyO3 (hot paths only)

Rust is reserved for profiled bottlenecks (§19), exposed to Python via PyO3/maturin.

- **Format & lint:** `cargo fmt --check` and `cargo clippy -- -D warnings` are mandatory CI gates (warnings are errors).
- **`unsafe` policy:** `#![deny(unsafe_code)]` by default in every crate. Any `unsafe` block requires (a) a crate-level opt-out carried by an ADR at the tier it earns under `governance.md §4`, and (b) a `// SAFETY:` comment documenting every invariant the caller must uphold — per the Rust API Guidelines' rule that unsafe functions carry a "Safety" section.
- **Panics:** deny `clippy::unwrap_used`, `clippy::expect_used`, `clippy::panic` in non-test code. A panic across the FFI boundary is a process risk.
- **Error handling across FFI:** return `Result<T, PyErr>`; map domain errors to typed Python exceptions. Do not return bare `Option` where an error is meaningful.
- **CI:** maturin builds wheels in the same GitHub Actions matrix as the Python package; Rust unit tests (`cargo test`) run alongside pytest.

### 7.4 TypeScript (dashboard)

- Strict `tsconfig` (`strict: true`, `noUncheckedIndexedAccess`). ESLint + Prettier. React + Vite. No `any` without an inline justification comment. The dashboard is read-only over the platform; it never places orders or mutates production state.

---

## 8. Software Design Principles — what they mean *in this repo*

- **SOLID.** *SRP:* a module changes for one reason (a `strategy` changes when the signal changes, never when a broker API changes). *OCP/DIP:* depend on `core` ports; add a broker by writing an adapter, not by editing the domain. *LSP:* every `ExecutionPort` implementation is substitutable across backtest/paper/live (`architecture.md §5`). *ISP:* narrow ports, not god-interfaces.
- **Clean + Hexagonal + DDD.** Dependencies point inward; adapters at the edges; the ubiquitous language is the code's vocabulary.
- **DRY** — but not premature abstraction. Duplicated *knowledge* is the enemy; two lines that look alike but change for different reasons are not duplication.
- **KISS / YAGNI.** Build the current milestone, not the imagined future one. Seams for future extraction are pre-cut in `architecture.md §17`; you do not build the extraction until the roadmap says so.
- **Composition over inheritance; DI everywhere; high cohesion, loose coupling.** The single most important structural rule: **the `Strategy`, `Portfolio`, `Risk`, and `ExecutionPort` abstractions are byte-identical across backtest, paper, and live** (`skill.md §16`, `architecture.md §5`). One execution abstraction, no path-specific forks.

---

## 9. Machine Learning Standards

Default to **parsimonious regularized linear baselines**; adopt complex ML only when it beats them under purged CV (`skill.md §6`). Every ML contribution must define, in a **model card** (Mitchell et al. 2019) committed beside the model:

1. Training methodology and data window.
2. Validation methodology — **CPCV or purged/embargoed walk-forward only**. Standard k-fold is structurally unavailable in the API (`architecture.md §7`); it leaks because labels overlap in time. CPCV (López de Prado, *Advances in Financial Machine Learning*, 2018) generates many backtest paths and empirically shows lower PBO and higher Deflated Sharpe than walk-forward.
3. Feature definitions (point-in-time, from the same transformation code offline and online).
4. **Random seed**, and control of nondeterminism.
5. Model version (MLflow) and dataset version (ArcticDB).
6. Experiment ID and **trial count** (recorded — omitting it inflates the Deflated Sharpe Ratio; DSR deflates by the number of configurations searched, per Bailey & López de Prado 2014).
7. Evaluation metrics, each reported net-of-cost, as a distribution, with the trial count (`skill.md §13`).
8. Concept-drift handling and detectors (`skill.md §19.1`).
9. Rollback plan (armed rollback per `§19.2`).
10. Monitoring strategy (calibration, drift SLOs — §21).

**Reproducibility of training** follows a checklist discipline (Pineau et al. ML reproducibility checklist; the NeurIPS checklist). Seed management must control the known sources of nondeterminism. Per the PyTorch "Reproducibility" docs: set `torch.use_deterministic_algorithms(True)` (which "throw[s] an error if an operation is known to be nondeterministic and without a deterministic alternative"); for the cuDNN backend "two further options must be set: `torch.backends.cudnn.deterministic = True; torch.backends.cudnn.benchmark = False`"; be aware that GPU **atomic operations** (e.g., `index_add_`, `scatter_add_`, embedding-bag/CTC/interpolate backward kernels) have "currently no simple way of avoiding nondeterminism"; and seed the DataLoader via `worker_init_fn` + a seeded `generator`, plus Python `random`, NumPy, and `torch.manual_seed`/`cuda.manual_seed_all` and `CUBLAS_WORKSPACE_CONFIG=:4096:8`. Document explicitly that PyTorch "does not guarantee reproducibility across different hardware, PyTorch versions or versions of upstream dependencies such as CUDA."

**Promotion via MLflow aliases.** Per MLflow docs, "As of MLflow 2.9.0, Model Stages have been deprecated and will be removed in a future major release"; use **aliases** `@champion` / `@challenger` instead. The only legal promotion path is `architecture.md §18`: Validation writes an immutable `validation_history` row → Governance Gate (automated promotion gate + agent adversarial review + **the Founder's signature**, which is non-delegable per `governance.md §9`) → alias moves to `@challenger` → shadow → canary → `@champion`, with armed rollback. **No research-side package may write a registry alias** — enforced by the anti-deployment CI test (§12, §17).

Datasets ship with a **datasheet** (Gebru et al.) describing provenance, PIT timestamping, survivorship treatment, and known biases.

---

## 10. Quantitative Research Standards

No strategy may bypass the `skill.md §5` workflow: Idea + economic rationale → hypothesis + **pre-registration** → features → PIT cleaning → vectorized screen → purged/embargoed CV + CPCV → walk-forward → stress + Monte Carlo → DSR/PBO gate → paper → live small → monitoring → retirement.

Every strategy must carry a machine-checked `edge_rationale` field and a committed pre-registration defining, **before any backtest is trusted**:

1. Research hypothesis and the **market inefficiency** (why the edge exists — Axiom 2).
2. Expected edge and Expected Value analysis, **net of all frictions** (brokerage, taxes, spread, slippage, market impact, latency, financing, sizing) — Axiom 1.
3. Assumptions, limitations, and **failure conditions** (when it stops working).
4. Risk analysis (CVaR/ES preferred to VaR; Risk of Ruin as master constraint — `skill.md §10`).
5. Transaction-cost model, including the square-root impact law `I ≈ Y·σ·√(Q/V)` (`skill.md §12`).
6. Validation methodology: t-stat > 3.0 (Harvey, Liu & Zhu 2016: "a newly discovered factor needs to clear a much higher hurdle, with a t-ratio greater than 3.0"), Deflated Sharpe Ratio, PBO via CSCV (`skill.md §11`, `architecture.md §8.4`).
7. Promotion criteria and **retirement criteria — fixed pre-deployment** (`skill.md §14`), never renegotiated after a drawdown.

**Strategy pre-registration template** (`examples/preregistration.md`):

```markdown
# Pre-Registration: <strategy-name>
edge_rationale: <one sentence: why this inefficiency exists>
hypothesis: <falsifiable statement>
market_inefficiency: <structural / behavioral / informational source>
universe: <survivorship-free definition + asof>
features: <PIT definitions, transformation module ref>
expected_edge: <bps, net of all frictions>
ev_analysis: <EV net of brokerage/tax/spread/slippage/impact/financing>
transaction_cost_model: <I ≈ Y·σ·√(Q/V) params; slippage assumptions>
risk_analysis: <CVaR/ES; Risk of Ruin; sizing = fractional Kelly ½ or ¼>
validation: <CPCV folds/paths; t>3.0; DSR; PBO; trial_count_budget>
failure_conditions: <regimes / conditions under which edge dies>
promotion_criteria: <thresholds to reach @challenger → @champion>
retirement_criteria: <FIXED pre-deployment; drawdown / decay triggers>
```

The governing question for any signal is always **"Does this information historically improve expected value?"** — never "Is this bullish?" (`skill.md §20`). Everything decays: McLean & Pontiff (2016) document that predictor "portfolio returns are 26% lower out-of-sample and 58% lower post-publication" — budget for it.

---

## 11. Knowledge Graph Standards

The Knowledge Graph is an **append-only, event-sourced, as-of-projected** store (`architecture.md §21`). Rules:

- **Assert/retract, never delete.** Edges are added via events in `edgelog.kg_edge_events`; a relationship that ceases to hold is *retracted* with a new event. History is immutable.
- **Every edge carries the temporal triple** `event_ts` (when it happened), `available_ts` (when we could have known), `tx_ts` (when we recorded it). Reads are **as-of only** — there is no "latest" method by design (`§8.3`, `§21`).
- **Entity resolution favors precision over recall** — a wrong link is worse than a missing one, because it silently corrupts every downstream feature.
- **Relationship confidence** is stored, versioned, and surfaced to consuming features.
- **Evidence traceability:** every asserted relationship links to its source document/timestamp.
- **Research memory** (`research_memory/`) preserves negative results and retired strategies with evidence and reason, preventing re-run of falsified experiments (`skill.md §22`).

Reads by the domain occur only through `features` with an explicit `asof ≡ decision_ts`.

---

## 12. Continuous Learning Standards

**Production models never learn directly.** The lifecycle is mandatory and one-directional:

```mermaid
flowchart LR
    P[Live prediction] --> E[Evidence]
    E --> R[Research experiment]
    R --> V["Validation (CPCV/WF, DSR/PBO)"]
    V --> PT[Paper trading]
    PT --> G["Governance gate (automated gate + adversarial<br/>review + Founder signature — governance.md §9)"]
    G --> D[Production promotion]
    D -.armed rollback.-> G
```

Live predictions generate **evidence, never weight updates**. Evidence generates research; research generates experiments; experiments generate *validated* improvements; only validated improvements reach production (`skill.md §6, §19`). The production system never modifies itself (SR 11-7 / SR 26-2 precedent — the Federal Reserve/OCC 2011 model-risk guidance requires **independent validation** organizationally separate from model development, via conceptual-soundness review, outcomes analysis, and ongoing monitoring).

CI gates that make violation impossible (from Phase 0, `roadmap.md`):

1. **Anti-deployment test** — asserts no package under `evaluation/`, `learning/`, or `research_memory/` writes an MLflow registry alias.
2. **No-order-bypasses-Risk test** — asserts every order path traverses the Risk Engine.
3. **import-linter contracts** — enforce the plane isolation of §6.2.

No LLM sits in validation, promotion, sizing, or the risk veto: **generative models may propose but never dispose** (`skill.md` Axiom 6).

---

## 13. Claude Code Guidelines

Claude Code and future AI agents are first-class contributors bound by every rule here, plus:

**MUST**

- Read the relevant `roadmap.md` milestone and affected `architecture.md` sections **first**, into context, before editing.
- Search for existing modules/utilities before creating new ones (grep the tree; reuse or extend).
- Maintain modularity, documentation, tests, and architecture consistency.
- Scope one session to **one milestone** — the roadmap is sized for exactly this.
- **Declare uncertainty rather than invent.** If a section is not in context or an interface is ambiguous, say so and stop; do not fabricate an architecture.

**MUST NEVER**

- Invent architecture, ignore roadmap dependencies, or implement future phases early.
- Create duplicate abstractions.
- Skip validation, tests, or documentation.
- Modify production behavior without corresponding tests.

**`CLAUDE.md` hygiene.** The repo's `CLAUDE.md` is kept high-signal and short — build/test/lint commands, the three CI enforcement gates, and pointers into the constitutions — because agent instruction files degrade in effectiveness as they grow and the model cannot hold an oversized rule file while doing real work (community practice converges on keeping it well under ~200 lines). Failure modes discovered in sessions are added as a "Gotchas" section rather than as ever-longer prose — the highest-signal content is the record of past mistakes. Lazily-loaded rule files under `.claude/rules/*.md` carry path-scoped detail. Use plan mode (explore → plan → code, per Anthropic's Claude Code best practices) before editing; large independent work is fanned out to subagents.

---

## 14. Git Workflow

**Position: trunk-based development with short-lived branches**, not GitFlow. GitFlow's own author, Vincent Driessen, added a 2020 reflection to the original nvie.com post: "If your team is doing continuous delivery of software, I would suggest to adopt a much simpler workflow (like GitHub flow) instead of trying to shoehorn git-flow into your team." Atlassian labels GitFlow a legacy workflow, and DORA research treats a branch living beyond ~24 hours as a smell. Our CI, review culture, and staged promotion make trunk-based the right fit.

- **Branches:** `type/short-description` (e.g., `feat/triple-barrier-labeling`, `fix/order-idempotency`). Live hours-to-days, never weeks.
- **Commits:** Conventional Commits — `type(scope): description`. Types: `feat`, `fix`, `docs`, `refactor`, `test`, `perf`, `build`, `ci`, `chore`. `feat` → MINOR, `fix` → PATCH, `BREAKING CHANGE:` footer or `!` → MAJOR.
- **Versioning:** Semantic Versioning 2.0.0 — `MAJOR.MINOR.PATCH`. `0.x` during initial development.
- **Merge strategy:** squash-merge to trunk via a **merge queue**; trunk is always releasable and green. Direct pushes to trunk are blocked; branch protection requires passing CI + required reviews.
- **Releases:** tag `vX.Y.Z` (annotated); changelog auto-generated from Conventional Commits.
- **Hotfix:** `fix/...` branch off the release tag, expedited four-eyes review, patch-version bump, tag, deploy, then forward-merge.
- **Rollback:** production rollback is an **alias/deploy operation** (revert `@champion`, armed rollback per §9), plus a `git revert` of the offending commit — never a force-push or history rewrite on trunk.

Commit examples:
```
feat(risk): add CVaR limit to independent risk engine veto
fix(execution): make client_order_id deterministic for idempotent retries
refactor(features)!: change asof signature to require decision_ts

BREAKING CHANGE: all feature reads must now pass decision_ts explicitly.
```

---

## 15. Pull Request Process

Small PRs are policy, not preference — and the justification has been re-founded. The original reason was review-queue fairness, which is meaningless with one human and an on-demand AI reviewer. **The real reason is batch size.** DORA's small-batch finding is that large changes degrade both throughput and stability, and this becomes *more* important under AI-assisted development, not less: DORA's *2024* report found a 25% increase in AI adoption associated with an estimated 1.5% decrease in delivery throughput and a 7.2% decrease in delivery stability, driven substantially by larger batch sizes as AI inflates change volume. An agent can produce a 2,000-line change as easily as a 200-line one; the ceiling is what stops it.

The defect-detection evidence points the same way. SmartBear's Cisco Systems study (2,500 reviews, 3.2M LOC, 50 developers) found developers "should review no more than 200 to 400 lines of code at a time… beyond 400 LOC, the ability to find defects diminishes," with "a significant drop in defect density at rates faster than 500 LOC per hour"; a 200–400 LOC review over 60–90 minutes yields 70–90% defect discovery. Google's guidance concurs: "100 lines is usually a reasonable size for a CL, and 1000 lines is usually too large," with ~200 lines the strong target. Keep PRs focused and under ~400 lines of substantive change where practical — and track median change size as a first-class metric, because a rising trend is a `governance.md §10` tripwire.

**PR template (verbatim — copy into `.github/pull_request_template.md`):**

```markdown
## Problem Statement
<!-- One problem. Why does this change exist? What measurable value? -->

## Solution Summary
<!-- What you did and why this approach. -->

## Architecture Impact
- [ ] No boundary/dependency change  ⟶ import-linter passes
- [ ] ADR added/updated: docs/adr/NNNN-*.md

## Research Impact
<!-- Does this touch signals, validation, sizing, or promotion? Link pre-registration / edge_rationale. -->

## Performance Impact
<!-- Benchmarks (pytest-benchmark). Latency/throughput/memory deltas. Was Rust justified by a profile? -->

## Security Impact
<!-- Secrets, credentials, RBAC, plane scoping. -->

## Risk Assessment
<!-- What can this break in prod? Blast radius. -->

## Testing Evidence
<!-- Unit/integration/property/golden-master. Leakage & look-ahead tests. Coverage delta. -->

## Documentation Updates
<!-- README, API docs, examples, migration notes, diagrams. -->

## Roadmap Milestone
<!-- roadmap.md P#.M# this satisfies. One milestone per PR. -->

## Expected Future Work
<!-- Follow-ups, tracked-debt issue links. -->
```

---

## 16. Code Review Checklist

Every review answers, explicitly:

- Does this follow `skill.md`? `architecture.md`? `roadmap.md`?
- Is it modular, testable, documented?
- Does it increase technical debt, introduce hidden coupling, duplicate logic, or violate a boundary?
- Are edge cases and failure modes handled and logged?
- Are performance implications measured, not guessed?

**Review rules:**

- Review ≤ 200–400 LOC per sitting, ≤ 60–90 minutes per session, ≤ 500 LOC/hour — the SmartBear/Cisco findings.
- **Mandatory adversarial review for every Tier 2+ change** (`governance.md §6`): the role that did *not* author it produces a **written** challenge. Claude Chat reviews Claude Code's diffs **in a fresh context** — seeing the diff and the criteria, not the reasoning that produced them.
- **Four-eyes, as redesigned** (`governance.md §6`) for anything touching `risk/`, promotion, sizing, live credentials, or a constitution: eye 1 = the author; eye 2 = the other agent's written adversarial review; **plus** a mechanical gate that must be *observed to fire*; **plus** the Founder's signature for the promotion or deployment act itself. **No AI reviewer discharges four-eyes on a production-safety or deployment decision.**
- Use comment-weight labels (`Nit:`, `Consider:`, `FYI:`) so non-blocking feedback does not stall merges.

There is no review-response SLA. The reviewer is available on demand; a
business-day deadline addressed a human queue that does not exist here.

```mermaid
flowchart TD
    PR[Change opened] --> CI{CI green?}
    CI -- No --> Fix[Author fixes]
    Fix --> CI
    CI -- Yes --> Tier{"Tier? (governance.md §4)"}
    Tier -- "Tier 1" --> Gates[Standing gates are the control]
    Tier -- "Tier 2" --> Adv["Written adversarial review<br/>+ Accepted ADR auto-filed"]
    Tier -- "Tier 3–4" --> Sign["Written adversarial review<br/>+ Proposed ADR with measured reversal cost<br/>+ Founder ratification"]
    Gates --> MQ[Merge queue]
    Adv --> MQ
    Sign --> MQ
    MQ --> Trunk[Squash to trunk]
```

---

## 17. Testing Policy

We run a **pyramid-with-a-fat-integration-band** (a pragmatic blend of the classic pyramid and the testing trophy). We deliberately do not chase a single coverage number: the evidence that coverage percentage predicts defect-detection is weak. Inozemtseva & Holmes ("Coverage is Not Strongly Correlated with Test Suite Effectiveness," ICSE 2014, an ACM Distinguished Paper) found "a low to moderate correlation between coverage and effectiveness when the number of test cases in the suite is controlled for, and… stronger forms of coverage do not provide greater insight." Coverage is a floor and a gap-finder, not a target to be gamed.

| Layer | Emphasis | Target coverage (guide) |
|---|---|---|
| Unit | Domain logic in `core`, features, math | ≥ 90% |
| Integration | Cross-module + adapters (data, broker, DB) | ≥ 80% of paths |
| Property-based (Hypothesis) | Numerical robustness, invariants (e.g., order FSM, money arithmetic) | Required for `core` + `risk` |
| Golden-master / approval | Backtest reproducibility, report outputs | Required |
| Simulation / E2E | Closed-loop backtest↔live parity | Required for `§5` data-flow |
| Performance (pytest-benchmark) | Hot paths with budgets | Required where a budget exists |
| Chaos / failure injection | Broker disconnects, partial fills, crash recovery | Required for `live`, `execution` |

**Mandatory CI gates (non-negotiable):**

- **Leakage / look-ahead tests** — assert `available_ts > decision_ts` is rejected and no "latest" read exists (`architecture.md §8.3`, §12).
- **As-of graph replay determinism** — same `asof` ⟹ same projection.
- **Prediction-resolution idempotency.**
- **Anti-deployment test** — no research-side alias writes.
- **No-order-bypasses-Risk test.**

**Every bug fix ships with a regression test that fails before the fix.** No exceptions. **Flaky-test policy:** a test that fails intermittently is quarantined within one business day and either fixed or deleted within a week — a permanently-ignored flaky test is worse than no test.

---

## 18. Documentation Policy

Every contribution updates, as applicable: README, architecture docs, API docs, examples, migration notes, developer docs, and diagrams.

- **Docstring standard:** PEP 257 + Google sections (Args/Returns/Raises/Examples), enforced by Ruff `D` (`convention = "google"`). Every public function, class, and module has a docstring stating purpose, not restating the signature.
- **ADR format:** Nygard (Status · Context · Decision · Consequences), numbered, immutable once Accepted (§2.3).
- Diagrams as Mermaid in-repo so they version with the code.
- Rust public items documented with `///`; `unsafe` functions carry a `# Safety` section.

**Model card template** (`examples/model_card.md`), after Mitchell et al. 2019:

```markdown
# Model Card: <model-name> @<version>
## Model details
owner / date / architecture / baseline it must beat (linear)
## Intended use
signal(s), universe, horizon; out-of-scope uses
## Training
data window, dataset version (ArcticDB), features (PIT), random seed
## Validation
CPCV folds/paths; t-stat; Deflated Sharpe; PBO; trial_count
## Metrics
net-of-cost, as distribution, with trial count; calibration (Brier)
## Ethical / risk considerations
regime dependence; failure modes; drift detectors
## Caveats
reproducibility limits (hardware/CUDA/version); known nondeterminism
```

---

## 19. Performance Policy

**Correctness first, then optimize the measured bottleneck.** The sequence is fixed:

1. Make it correct and tested.
2. **Benchmark** (pytest-benchmark) and **profile** to *locate* the bottleneck — never optimize on intuition (`skill.md §17`).
3. Vectorize with Polars/NumPy at the research boundary.
4. Only if a profile proves a hot path is still the bottleneck, **reach for Rust** via PyO3 — with a benchmark in the PR quantifying the win.

Document algorithmic complexity for non-trivial functions. Measure memory, latency, and throughput; hot paths carry explicit budgets enforced in CI. Premature optimization is an anti-pattern (§23): a fast wrong number is worthless.

---

## 20. Security Policy

**NEVER commit:** secrets, broker credentials, API keys, private certificates, passwords, tokens, or PII.

**REQUIRE:** input validation at every boundary; principle of least privilege; secret rotation; encrypted storage (at rest and in transit); immutable, hash-chained audit logging (`architecture.md §14`).

**Controls:**

- **Secret scanning:** `gitleaks` as a fast, offline **pre-commit hook** (blocks the leak before it enters history) and in CI; `trufflehog` on a schedule for verified history sweeps (it validates whether a detected credential is still live via provider API calls). Rotate first, then scrub — deleting from history does not invalidate a leaked credential.
- **Pre-commit hooks:** Ruff, mypy, gitleaks, and the leakage test run before every commit.
- **Supply chain:** pinned dependencies via `uv` lockfile; SBOM generated per release; SLSA provenance on build artifacts; dependency/vulnerability scanning in CI.
- **Secrets management:** HashiCorp Vault dynamic secrets; Keycloak OIDC/MFA; RBAC with **separation of duties** and **four-eyes for live promotion** as redesigned in `governance.md §6` — the Founder's signature on the promotion act is non-delegable.
- **Per-plane credential scoping:** each of the Five Planes (Inference, Learning, Research, Validation, Deployment) has its own service account, secrets scope, and network policy (`architecture.md §18`); broker credentials are scoped and rotated per environment.

OWASP Top 10 and OWASP ASVS inform input-handling and auth standards even for an internal platform.

---

## 21. Observability

Structured JSON logging via **OpenTelemetry**; every log line carries `run_id`, `config_hash`, and `correlation_id` (trace/span IDs propagated across services and into structured logs, per OTel semantic conventions). Metrics to Prometheus; traces via OTel; dashboards in Grafana; logs in Loki.

**Required log fields:** timestamp, level, service, `run_id`, `config_hash`, `correlation_id`/`trace_id`, event name, and domain keys (`instrument`, `order_id`, `model_version`, `code_commit`) where relevant.

**Per-prediction immutable record (`skill.md §21`):** emit-timestamp, PIT feature-snapshot hash, model version, code commit, predicted prob/return, confidence, realized outcome + timestamp, net-of-cost PnL, calibration contribution, attribution vector, event overlay, regime label (with revised flag), promote-to-research boolean.

**SLOs with Warn/Page thresholds** (`architecture.md §11`) cover both system health (latency, throughput, error rate — the golden signals) and **continuous-research SLOs**: prediction accuracy, calibration (Brier/ECE), concept drift (CBPE), regime-detection latency, knowledge growth, research throughput, learning-queue depth/oldest-item age, and challenger-vs-champion health. Alerting uses **burn-rate / error-budget** logic (Google SRE): dual short/long windows so a brief spike does not page while a slow steady degradation still does — the discipline that prevents alert fatigue. Health checks on every service; error reporting wired to the audit trail.

---

## 22. Definition of Done

A change is Done only when **all** hold:

- [ ] Tests pass (unit, integration, property, golden-master as applicable); new bug fix has a regression test.
- [ ] Lint passes (Ruff), formatting clean, `cargo clippy -D warnings` for Rust.
- [ ] Type checking passes (mypy `--strict`; strict `tsc`).
- [ ] Documentation updated (docstrings, README, API docs, examples, migration notes, diagrams).
- [ ] Architecture respected (import-linter green; ADR if a boundary changed).
- [ ] Logging added with required fields.
- [ ] Security reviewed (no secrets; least privilege; scanning clean).
- [ ] Performance considered (benchmarks where a budget exists).
- [ ] Roadmap milestone satisfied; acceptance criteria met.
- [ ] All mandatory CI gates green (leakage, as-of replay, resolution idempotency, anti-deployment, no-order-bypasses-Risk).

---

## 23. Anti-Patterns

General, with detection and remedy:

| Anti-pattern | Detection | Remedy |
|---|---|---|
| God object / massive utility file | File > 500 LOC; class with many unrelated methods | Split by responsibility (SRP); move to cohesive modules |
| Copy-paste code | Duplicate-detection in CI; review | Extract shared function; but confirm it's duplicated *knowledge* |
| Circular dependencies | import-linter cycles contract | Introduce a `core` port; invert the dependency |
| Global mutable state | grep for module-level mutables | Inject state; use explicit ownership |
| Magic numbers | Ruff / review | Named constant with sourced comment |
| Premature optimization | Complexity with no profile in PR | Revert to clear version; profile first (§19) |
| Feature creep | PR solves >1 problem | Split PR (§15) |
| Architecture drift | Boundary violation; missing ADR | Block merge; require ADR |
| Hidden coupling | Shared mutable/temporal coupling in review | Make dependencies explicit via ports |

**Quant-specific (the expensive ones):**

| Anti-pattern | Detection | Remedy |
|---|---|---|
| Research/data leakage | Leakage CI test; feature uses future info | Enforce `asof ≡ decision_ts`; PIT snapshots |
| Look-ahead via restated data | `available_ts` audit; ALFRED vintages | Timestamp when *you* could have received it (`skill.md §8`) |
| "Latest" reads | Grep for latest-defaults; graph API has none | As-of-only reads by construction |
| Survivorship bias | Universe construction review | Survivorship-free universes (`architecture.md §6.3`) |
| Trial-count omission | validation_history requires trial_count | Record every trial; deflate Sharpe accordingly |
| Backtest overfitting | DSR/PBO gate; CPCV | Enforce `t>3.0`, DSR, PBO before promotion |
| Model overfitting | Purged CV; MDA/SHAP; complexity vs linear baseline | Prefer linear unless ML beats it under CPCV |
| Unvalidated learning | Anti-deployment test | Learning plane cannot write aliases (§12) |
| Self-modifying production | Plane isolation; import-linter | Production never retrains itself (SR 11-7) |

---

## 24. Future Maintenance

- **Refactor safely:** golden-master tests pin behavior; refactor under green tests; small CLs.
- **Deprecation policy:** mark with a typed `DeprecationWarning` (Python's own precedent), a `@deprecated`-style annotation, and a changelog entry naming the replacement and the removal version. Minimum **two MINOR releases** of overlap before removal; breaking removals only on a MAJOR bump (SemVer). Document the migration in `docs/migrations/`.
- **Replace dependencies:** ADR justifying the swap; adapter-isolated so the domain is untouched; lockfile + SBOM updated.
- **Retire strategies / models:** retirement criteria were fixed pre-deployment (§10); on trigger, move to `research_memory/negatives` with evidence and reason, revert the `@champion` alias, and archive the experiment — knowledge is preserved, never discarded (`skill.md §22`).
- **Archive experiments:** immutable `validation_history` and MLflow runs are retained; nothing is deleted.
- **Backward compatibility & breaking changes:** public APIs are `/v1`-versioned; breaking changes require a MAJOR bump, a migration note, and a deprecation window.

```mermaid
flowchart LR
    A[Active] --> B["Deprecated (warning + replacement named)"]
    B --> C[Overlap ≥ 2 MINOR releases]
    C --> D[Removed on MAJOR bump]
    B -.migration guide.-> E[docs/migrations]
```

---

## 25. Contested Standards

In the discipline of `skill.md`'s Contested-Findings Register, we record where engineering evidence genuinely disagrees, so future contributors inherit calibrated uncertainty rather than false certainty.

1. **Test pyramid vs testing trophy.** The pyramid (many unit tests) optimizes fast feedback; the trophy (integration-heavy, Kent C. Dodds 2018) argues integration tests catch more real failures per unit of effort. Evidence is context-dependent (architecture, team size). *Our stance:* pyramid base for `core`/math, fat integration band for adapters and closed-loop parity — chosen deliberately, revisited if incident post-mortems show a mismatch.
2. **Coverage targets.** High line-coverage does not reliably predict defect detection (Inozemtseva & Holmes 2014). *Our stance:* coverage is a gap-finder and a floor, never a KPI to maximize; mutation-style scrutiny on `core`/`risk` matters more than the percentage.
3. **Cyclomatic complexity as a defect predictor.** Contested whether it adds signal beyond raw size. *Our stance:* use it and cognitive complexity as refactoring triggers, not automated verdicts.
4. **Trunk-based vs GitFlow.** *Our stance:* trunk-based, justified in §14; GitFlow retained only as a mental model for the rare case of supporting multiple released majors in the wild.
5. **Strict typing cost/benefit.** Strict mypy has real upfront cost on untyped code, and even mypy's maintainers note `--strict` is strict enough that mypy itself does not fully use it. *Our stance:* on a greenfield repo the cost is near-zero and the payoff compounds — strict from day one.
6. **Whether online/continual learning is ever safe in finance, and whether drift detectors add value net of false alarms.** Open questions per `skill.md`'s register. *Our stance:* production never learns online; detectors inform *research*, never auto-deploy, and must not be trigger-happy (`skill.md §19.1`).

---

*This document is versioned and amendable through the ADR process of `governance.md §7`, at the tier the change earns under `governance.md §4` — most amendments here are Tier 1–2. Live practice is evidence for improving it — never a licence to bypass it. The measure of our success is singular: a decade from now, a new engineer should open any file and recognize the same disciplined hand that wrote the first commit.*