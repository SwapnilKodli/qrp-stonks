# QRP documentation

The **Quantitative Research Platform** is a quantitative research operating
system: the industrialised pipeline that continuously researches, evaluates,
deploys, monitors and retires strategies while making look-ahead bias, data
leakage, overfitting and cost-blind backtesting structurally impossible.

!!! note "Current state"
    `roadmap.md` **P3 M3.1**. Phase 2 is complete — the bitemporal store (P2.1),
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

## Operational history

Facts about how the repository came to be in its current state that are not
recoverable from the code, the ADRs or a commit message alone.

- **M-DATA.1 was fast-forwarded onto `main` at M13.1 U0**, unsquashed, so the
  seven commits `5052a47 … 31c7e4f` remain individually visible. A fast-forward
  leaves no merge commit, so this line is the merge's record — the third time,
  and the pattern is now expected rather than a correction.

  The tree merged is exactly the one CI validated: run `33392492968` ran against
  `31c7e4fd6ae24129a2d34de1a0d227ba036d4df4`, **15 of 15 jobs green**, which is
  the second consecutive fully green run.

- **M-CONV.1 was fast-forwarded onto `main` at M-DATA.1 U0**, unsquashed, so the
  four commits `b7b3774 … c2de512` remain individually visible. **A fast-forward
  leaves no merge commit**, so the unit that performed it has no commit of its
  own and this line is its record — the same correction the Founder made at
  M-BASELINE.1 U0.3, and the second time the specification assumed a merge commit
  that a fast-forward does not produce.

  The tree merged is exactly the one CI validated: run `33380134520` ran against
  `c2de5121944a7553a0bed87ed3988b4f266c7604`, which is byte-identical to the
  `main` that resulted. Nothing new went red — job 9 was already failing on
  `main` before the merge.

  A stale `feat/m-data.1-free-source` pointed at `7a58c3e` (an M-INFRA.1 commit)
  and held **no unique commits**, verified with `git log --not main` before
  acting. It was **deleted**, not reset; no remote copy existed.

- **Commit `57147c6`** ("chore(gates): register the registry and G1 gates —
  P12.4 U4") carried P12.4 U4's registration edits to `ci.yml`, `CLAUDE.md`,
  `scripts/verify_cold_clone.py` and `tests/architecture/test_gate_integrity.py`,
  and was **authored by a concurrent session working in the same tree** rather
  than by the session that wrote units U1–U3; the resulting end state — 48
  standing gates, parity 0 undeclared — was verified on HEAD afterwards, and
  P12.4 was fast-forwarded onto `main` unsquashed so the split remains visible.

- **The interpreter was unpinned until M-BASELINE.1.** `pyproject.toml` declared
  `requires-python = ">=3.12"`, which is a floor rather than a pin, and no
  `.python-version` existed. Every local run therefore used **3.13.7** and the
  first CI run ever executed used **3.12.3** — a divergence nothing in the
  repository recorded and no gate could have caught, because there was nothing
  to compare against. It surfaced only because that run printed a traceback.
  `.python-version` now holds `3.13.7`; uv discovers it with no workflow input,
  the one place that named a version instead reads the file, and a CI step
  reports the resolved version and **fails if it is not the pinned one**. The
  floor in `pyproject.toml` is deliberately left as a floor: it states what the
  package supports, while `.python-version` states what this repository is
  developed and tested on. They answer different questions.

!!! warning "Milestones do not run concurrently in one working tree"
    Every milestone's registration unit edits those same four files, so parallel
    branches collide there **by construction**. That collision produced the
    commit above, a branch checkout under a running test suite, and a merge
    performed mid-milestone. Confirm sole occupancy of the working tree before
    starting a milestone.

    It also produced a defect worth naming, because it is invisible until a
    merge: P12.4 U4 wrote tests that diffed `governance.md` against **`main`**.
    They passed while `main` sat behind the branch carrying the §9.3 correction,
    and began failing the moment `main` caught up — the diff became empty and the
    claim appeared to declare corrections the diff did not make. **A test whose
    meaning changes as a branch pointer moves is not measuring a fixed
    property.** `tests/architecture/test_g1_claims.py::correction_base` now finds
    the base by content (`git log -S`) rather than by branch name.

## The constitutions

Four immutable documents govern this repository. Amending any of them requires an
ADR plus tri-Authority sign-off (`contributing.md` §2.4).

| Document | Governs |
|---|---|
| `skill.md` | Research constitution — what an edge is, statistical hurdles, the Learning Loop |
| `architecture.md` | Engineering blueprint — stack, module tree, dependency contracts, the Five Planes |
| `roadmap.md` | Execution plan — 13 phases, ~70 milestones |
| `contributing.md` | Engineering constitution — standards, review policy, Definition of Done |
| `tech_stack.md` | Technology constitution — approved tools, maturity tiers, tripwires |

## The enforcement gates

The platform's guarantees are mechanical, not cultural.

1. **import-linter contracts** — nine named contracts in `.importlinter` encoding
   `architecture.md` §3.2. Active now; a violation fails the build.
2. **Contract mutation gate** — injects every forbidden edge and asserts the
   *named* contract breaks, so a permissive contract cannot hide behind another
   that happens to catch the same edge. Active; see
   [ADR-0005](adr/0005-contract-mutation-gate.md) (Proposed).
3. **Anti-deployment test** — no research-side package writes an MLflow registry
   alias. Collected and skipped; activates at `roadmap.md` P12.6.
4. **No-order-bypasses-Risk test** — every order path traverses the Risk Engine.
   Collected and skipped; activates at `roadmap.md` P7.1.

The most important of these is dependency contract 8: the production trading
system can never modify itself. Generative models may **propose but never
dispose**.

## API reference

Not applicable at P0 M0.1 — there is no public API yet. `qrp/core` declares the
domain kernel and its ports at `roadmap.md` P1.1; API documentation begins there.
