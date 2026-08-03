# QRP documentation

The **Quantitative Research Platform** is a quantitative research operating
system: the industrialised pipeline that continuously researches, evaluates,
deploys, monitors and retires strategies while making look-ahead bias, data
leakage, overfitting and cost-blind backtesting structurally impossible.

!!! note "Current state"
    `ROADMAP.md` **P3 M3.1**. Phase 2 is complete — the bitemporal store (P2.1),
    non-destructive cleaning and the platform-wide leakage guard (P2.2), and
    real-time ingestion plus the `ExecutionPort` conformance suite (P2.3) — and
    Phase 3 opens with SEC EDGAR point-in-time ingestion (P3.1). Every
    architectural boundary has been enforced since commit #1. The Redpanda
    transport is deferred by decision, not omission — see
    [ADR-0015](adr/0015-kafka-client-selection.md).

## Guides

- **[Domain glossary](domain.md)** — the ubiquitous language and every kernel
  invariant.
- **[Configuration](configuration.md)** — layering order, `config_hash`, secret
  references.
- **[Logging](logging.md)** — mandatory lineage fields and the redaction
  guarantee.
- **[Historical store](historical_store.md)** — the bitemporal model and the two
  temporal axes.
- **[Data cleaning and the leakage guard](data_cleaning.md)** — why cleaning
  annotates rather than mutates, and the guard every later producer reuses.
- **[Real-time ingestion](realtime_ingestion.md)** — receipt versus venue time,
  backpressure, and why a detected gap is never repaired.
- **[The execution contract](execution_contract.md)** — the conformance suite
  that makes backtest, paper and live provably interchangeable.
- **[EDGAR point-in-time ingestion](edgar_ingestion.md)** — why a filing's
  availability is derived rather than read, and how SEC fair access is enforced.

## Start here

- **[Architecture Decision Records](adr/README.md)** — every structural decision,
  in Nygard format, never deleted.
- **[ADR-0001: Architecture baseline](adr/0001-architecture-baseline.md)** — the
  decisions taken at commit #1.

## The constitutions

Four immutable documents govern this repository. Amending any of them requires an
ADR plus tri-Authority sign-off (`CONTRIBUTING.md` §2.4).

| Document | Governs |
|---|---|
| `skill.md` | Research constitution — what an edge is, statistical hurdles, the Learning Loop |
| `ARCHITECTURE.md` | Engineering blueprint — stack, module tree, dependency contracts, the Five Planes |
| `ROADMAP.md` | Execution plan — 13 phases, ~70 milestones |
| `CONTRIBUTING.md` | Engineering constitution — standards, review policy, Definition of Done |
| `TECH_STACK.md` | Technology constitution — approved tools, maturity tiers, tripwires |

## The enforcement gates

The platform's guarantees are mechanical, not cultural.

1. **import-linter contracts** — nine named contracts in `.importlinter` encoding
   `ARCHITECTURE.md` §3.2. Active now; a violation fails the build.
2. **Contract mutation gate** — injects every forbidden edge and asserts the
   *named* contract breaks, so a permissive contract cannot hide behind another
   that happens to catch the same edge. Active; see
   [ADR-0005](adr/0005-contract-mutation-gate.md) (Proposed).
3. **Anti-deployment test** — no research-side package writes an MLflow registry
   alias. Collected and skipped; activates at `ROADMAP.md` P12.6.
4. **No-order-bypasses-Risk test** — every order path traverses the Risk Engine.
   Collected and skipped; activates at `ROADMAP.md` P7.1.

The most important of these is dependency contract 8: the production trading
system can never modify itself. Generative models may **propose but never
dispose**.

## API reference

Not applicable at P0 M0.1 — there is no public API yet. `qrp/core` declares the
domain kernel and its ports at `ROADMAP.md` P1.1; API documentation begins there.
