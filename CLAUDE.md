# CLAUDE.md — working agreement for the QRP repository

Kept deliberately short. An oversized instruction file degrades signal and cannot
be held in context while doing real work (CONTRIBUTING.md 13).

## What this repository is

A **quantitative research operating system**, not a trading bot. It industrialises
research → validation → deployment → monitoring → retirement while making
look-ahead, leakage, overfitting and cost-blind backtests structurally impossible.

## Commands

```bash
uv sync                       # full env (needs a Rust toolchain: maturin backend)
uv sync --no-install-project  # Python tooling only, no Rust required
uv run ruff check . && uv run ruff format --check .
uv run mypy --strict
uv run lint-imports           # ARCHITECTURE.md 3.2 dependency contracts
uv run pytest
uv run pre-commit install     # ruff + mypy + lint-imports + gitleaks
cd rust && cargo fmt --all --check && cargo clippy --all-targets -- -D warnings && cargo test
uv run maturin develop        # build the placeholder PyO3 extension
docker compose up -d          # Postgres 17, ClickHouse, Valkey, Redpanda, NATS, MinIO
```

## Ubiquitous language (DDD — use these terms verbatim, never a synonym)

`Instrument` · `Order` · `Fill` · `Bar` · `Event` · `Money` · `Clock`

They live in `qrp/core` and are defined in ROADMAP.md P1.1. Do not invent
`Trade` for `Fill`, `Candle` for `Bar`, or `Price` for `Money`.

## The enforcement gates

1. **import-linter contracts** (`.importlinter`, 9 contracts) — ACTIVE now.
2. **Contract mutation gate** (`tests/architecture/test_contract_mutations.py`) —
   injects every forbidden edge from `ARCHITECTURE.md §3.2` and asserts the
   **named** contract breaks. ACTIVE. Adding a contract without a mutation case
   leaves it unverified. ADR-0005 is *Proposed*, awaiting ratification.
3. **Anti-deployment test** — no `evaluation`/`learning`/`research_memory` code
   writes an MLflow registry alias. Skipped-but-collected; activates in P12.6.
4. **No-order-bypasses-Risk test** — every order path traverses the Risk Engine.
   Skipped-but-collected; activates in P7.1.

5. **Gate-integrity meta-test** (`tests/architecture/test_gate_integrity.py`) —
   asserts every gate above still exists, still blocks, and still has a probe.
   ACTIVE. Proved to fire on six known-bad inputs.
6. **Tier-gating check** (`scripts/check_tier_gating.py`) — a boundary change
   must carry a ratified Tier 3+ ADR. ACTIVE.

Gates 3 and 4 must stay **collected**. Do not delete them for "doing nothing yet";
their existence before the code they guard is the point.

## Governance

`GOVERNANCE.md` decides **who decides what**: four tiers keyed to measured
reversal cost, the ADR lifecycle (`Accepted` at authorship; only Tier 3–4 wait for
the Founder), the nine standing verification disciplines (§8), and the two
non-delegable red lines — production safety and deployment to live capital (§9).
`CONTRIBUTING.md` is now mechanical process only. Adopted by ADR-0018.

Claude Code is autonomous at **Tier 1** and escalates anything touching a public
interface, a dependency contract, a dependency, stored-data schema, `as_of`
semantics, a `skill.md` guarantee, or risk/promotion/sizing. Weakening a standing
gate is never permitted at any tier.

## Non-negotiable invariants

- **`core` imports nothing internal.** Everything depends inward on `core`.
- **`strategies` may not import `risk` or `execution`.** Risk is applied *around*
  strategies, never *by* them. The veto must always be able to say no.
- **Production never modifies itself.** `evaluation`, `learning` and
  `research_memory` are import-isolated from `strategies`/`risk`/`execution`/
  `live`/`paper`. Generative models may **propose but never dispose**.
- **No "latest" read exists.** Every historical, intelligence and knowledge-graph
  read takes an `asof`, and `asof ≡ decision_ts`.
- **One execution abstraction.** `Strategy`, `Portfolio`, `Risk` and
  `ExecutionPort` are byte-identical across backtest, paper and live.
- **No LLM** in validation, promotion, sizing or the risk veto.

## Citation convention

Reference sections by number: `skill.md §N` (research constitution),
`ARCHITECTURE.md §N` (blueprint), `ROADMAP.md P#.M#`, `CONTRIBUTING.md §N`,
`TECH_STACK.md §N`. A bare `§N` in `ARCHITECTURE.md` means that document.

## Forbidden shortcuts

- Weakening, commenting out or deleting an import-linter contract.
- `select = ["ALL"]` in Ruff; relaxing `mypy --strict`.
- Adding `# type: ignore`, `# noqa` or `#[allow(...)]` to silence a tool. Fix the
  cause instead.
- Creating `utils/`, `common/`, `helpers/` or `shared/` packages.
- Hardcoding configuration; committing any secret, key or credential.
- `print` in library code; bare `except:`; swallowing an error.
- `unwrap`/`expect`/`panic` in non-test Rust; `unsafe` without an ADR.
- Introducing a "temporary" hack without a linked tracking issue.
- Mean-variance optimization (`portfolio`), plain k-fold (`ml`), full Kelly.
- Building abstractions "for later" — YAGNI.
- Substituting a technology outside `TECH_STACK.md` (no Redis-for-Valkey, no
  Poetry-for-uv, no black-for-Ruff).

## Session discipline

- **One session = one ROADMAP milestone.** Do not implement a future phase early.
- Read the milestone and the affected `ARCHITECTURE.md` sections into context
  **before** editing. Search the tree for an existing module before adding one.
- **Declare uncertainty rather than invent.** If a section is not in context, an
  interface is ambiguous, or two documents conflict — say so and stop. Do not
  fabricate an architecture or resolve a conflict by assumption.
- Every change ships with tests, docstrings and doc updates (CONTRIBUTING.md 22).
- Conventional Commits: `type(scope): description`. Trunk-based, short-lived
  branches, squash-merge, trunk always green.

## Gotchas

- **import-linter layer delimiters are counter-intuitive.** In a `layers`
  contract, `|` makes siblings **independent** (may not import each other) and
  `:` makes them **non-independent** (may). Using `:` where you meant `|` yields a
  silently permissive contract that still reports `KEPT`. This shipped as a real
  defect in P0 M0.1; the mutation gate now catches it.
- Use regular packages with `__init__.py`, never implicit namespace packages:
  import-linter yields false negatives on namespace packages.
- `uv sync` builds the Rust extension via the maturin backend, so it needs a Rust
  toolchain. Use `--no-install-project` for Python-only work.
