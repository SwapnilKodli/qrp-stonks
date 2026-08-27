# ADR-0001: Architecture baseline

- **Status:** Accepted
- **Date:** 2026-08-02
- **Deciders:** Architecture Authority, Research Authority, Engineering Authority
- **Milestone:** roadmap.md P0 M0.1

## Context

The Quantitative Research Platform (QRP) is a greenfield system whose stated
purpose is to industrialise the discovery, validation, deployment, monitoring and
retirement of statistically repeatable inefficiencies with positive expected value
net of all frictions (architecture.md 1.1).

The motivating evidence is that research-to-production skew and backtest
overfitting destroy more institutional capital than bad ideas do. McLean & Pontiff
(2016) found predictor portfolio returns "26% lower out-of-sample and 58% lower
post-publication" across 97 predictors; Harvey, Liu & Zhu (2016) catalogued at
least 316 factors and concluded a new factor "needs to clear a much higher hurdle,
with a t-ratio greater than 3.0". The platform therefore has to treat epistemic
discipline as an engineering property rather than a cultural aspiration.

Three failure modes are specifically fatal and specifically invisible:

1. **Look-ahead and leakage** — a backtest that silently consults the future.
2. **Strategy code reaching around risk** — an order placed without the veto.
3. **A production system that modifies itself** — live outcomes feeding back into
   live behaviour without passing independent validation.

Each is cheap to make structurally impossible now and expensive to retrofit later.
This ADR records the baseline decisions taken at commit #1, before any business
logic exists.

## Decision

We adopt the following as the architectural baseline. None may be changed without
a superseding ADR and Architecture Authority approval (contributing.md 2.2, 2.3).

### 1. A modular monolith with seams pre-cut for extraction

The system is one deployable Python control plane with Rust hot paths, organised
into the package tree of architecture.md 3.1, not a set of microservices.
Kubernetes and service extraction are deferred (architecture.md 2.13). The cost
accepted is coarser independent scaling initially (architecture.md 1.5).

### 2. Clean Architecture + DDD + Hexagonal ports and adapters + SOLID

`qrp/core` holds the domain primitives and the ports; it imports nothing internal.
All I/O — brokers, data vendors, databases, queues — sits behind ports implemented
by adapters at the edges. Dependencies point inward. The ubiquitous language
(`Instrument`, `Order`, `Fill`, `Bar`, `Event`, `Money`, `Clock`) is the code's
vocabulary and is used verbatim.

### 3. Dependency rules enforced mechanically, not by convention

The nine dependency rules of architecture.md 3.2 are encoded as nine named
import-linter contracts in `.importlinter`, and are a blocking CI gate from commit
number one. The load-bearing contracts are:

- **Contract 3** — `strategies` may not import `risk` or `execution`, so a
  strategy can never reach around the independent Risk Engine.
- **Contract 8** — `evaluation`, `learning` and `research_memory` may never be
  imported by `strategies`, `risk`, `execution`, `live` or `paper`. This is the
  software encoding of skill.md Core Axiom 6 and architecture.md 18: the
  production trading system can never modify itself.

Contracts were authored against empty packages deliberately. Authoring them now
costs one session; retrofitting them onto a populated codebase means unwinding
real violations.

### 4. Two standing CI gates exist before the code they guard

`tests/architecture/test_anti_deployment.py` and
`tests/architecture/test_no_order_bypasses_risk.py` are committed now as
**skipped-but-collected** tests, carrying the citation of the rule they enforce
and the milestone that activates them (P12.6 and P7.1 respectively). Their
existence at commit #1 is the deliverable; they are not deleted for "doing nothing
yet".

### 5. A fixed, evidence-based technology stack

Python 3.12+ control plane with Rust hot paths via PyO3/maturin; uv and Cargo for
dependency management; Ruff, mypy `--strict` and import-linter for static
analysis; pytest with Hypothesis and pytest-benchmark; GitHub Actions; Docker and
Compose provisioning PostgreSQL 17, ClickHouse, Valkey, Redpanda, NATS and MinIO;
MkDocs Material for documentation. Substitutions require an ADR
(tech_stack.md 10). Valkey is used rather than Redis on licensing grounds
(tech_stack.md 3.14).

### 6. Trunk-based development with Conventional Commits and SemVer 2.0.0

Short-lived branches, squash-merge through a merge queue, trunk always green
(contributing.md 14).

## Consequences

### Positive

- Architectural violations become **impossible to merge** rather than discouraged
  by convention. A boundary breach fails CI with a message naming the rule.
- The self-modification failure mode is closed structurally, satisfying the
  independent-validation and "effective challenge" principles of SR 11-7 and its
  successor SR 26-2 (architecture.md 18.2).
- Strict typing costs almost nothing on a greenfield repo and compounds
  thereafter; the expensive path of retrofitting strictness is avoided
  (contributing.md 25.5).
- Ports and adapters mean a broker or data vendor can be swapped without the
  domain noticing, which is the structural mitigation for vendor concentration
  risk (tech_stack.md 3.23).

### Negative — accepted knowingly

- **Polyglot build complexity.** A mixed Python/Rust build needs maturin, a Rust
  toolchain in CI and in the dev image, and a manylinux wheel matrix.
- **Contract friction.** Legitimate future imports will occasionally be blocked by
  a contract and require an ADR to unblock. This is the intended cost: the
  alternative is silent drift.
- **Coarser scaling initially.** The monolith runs on a few large nodes; genuine
  multi-node scale requires the deferred Kubernetes migration.
- **Empty packages now exist.** The tree carries ~22 top-level packages with no
  code, which reads as over-structure until P1–P13 populate them. The alternative
  — growing the tree organically — is what produces `utils/` and God-modules
  (contributing.md 23).

### Neutral

- The layer ordering among packages that architecture.md 3.2 does not explicitly
  constrain (for example `optimization` above `backtesting`, and
  `experiment_tracking` below `ml`) was chosen to match the module descriptions in
  architecture.md 4.14 and 3.1. These placements are the most likely to need an
  amending ADR as real code arrives.

## Open items

- **ADR-0002 (proposed, not yet authored): Rust toolchain floor.** roadmap.md P0
  M0.1 *Failure Modes* says "pin Rust >= 1.64"; tech_stack.md 3.1 says PyO3 0.29+
  requires Rust >= 1.83. The workspace pins **1.83**, the only value that cannot
  violate either document. Amending roadmap.md requires tri-Authority sign-off
  (contributing.md 2.4) and is out of scope for this milestone. See
  `docs/adr/README.md`.
- ADR-0003 (ArcticDB licensing), ADR-0007 (Dagster to Prefect), ADR-0011 (SR 26-2
  citations), ADR-0014 (Astral vendor risk) and ADR-0016 (secrets/IaC posture) are
  flagged by tech_stack.md *Recommendations* and are not blocked by this ADR.

## References

- `skill.md` — Core Axiom 6, 16, 17, 18
- `architecture.md` — 1.3, 1.4, 2, 3.1, 3.2, 9, 12, 18
- `roadmap.md` — P0 M0.1, section 3 (Learning-Safety Lifecycle)
- `contributing.md` — 1, 2.3, 6.2, 7, 12, 14, 17, 22
- `tech_stack.md` — 3.1, 3.2, 3.14, 3.19, 3.20, 3.21, 3.26, 10
