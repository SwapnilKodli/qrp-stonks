# CLAUDE.md — working agreement for the QRP repository

Kept deliberately short. An oversized instruction file degrades signal and cannot
be held in context while doing real work (contributing.md 13).

## What this repository is

A **quantitative research operating system**, not a trading bot. It industrialises
research → validation → deployment → monitoring → retirement while making
look-ahead, leakage, overfitting and cost-blind backtests structurally impossible.

## Commands

**These are the exact commands CI runs.** A weaker local variant is how a
coverage floor that could not pass in CI went unexercised for two milestones —
`uv run pytest` alone never writes `coverage.json`, so the floors check never
runs. `scripts/check_gate_parity.py` now fails if this block drifts from CI.

```bash
# Environment. --locked is required: without it a sync may re-resolve onto
# versions CI never saw. The second form skips the Rust build for Python-only
# work; it is the one CI uses.
uv sync --locked --no-install-project   # Python tooling only, no Rust required
uv sync --locked                        # full env (needs a Rust toolchain)

# The gate chain, in CI order.
uv run ruff check .
uv run ruff format --check .
uv run mypy --strict
uv run lint-imports
uv run pytest --cov=qrp --cov=scripts --cov-branch --cov-report=json:coverage.json
uv run python scripts/check_critical_coverage.py
uv run python scripts/check_tier_gating.py
uv run python scripts/check_gate_parity.py
uv run python scripts/check_doc_integrity.py
uv run python scripts/check_gate_coverage.py
uv run python scripts/check_contract_pin.py
uv run pytest tests/architecture/test_failure_paths.py tests/architecture/test_relative_path_fallbacks.py -q
uv run pytest tests/architecture/test_unfailable_probes.py tests/architecture/test_self_defeating_assertions.py -q
uv run pytest tests/architecture/test_var_cannot_bind_a_limit.py -q
uv run pytest tests/architecture/test_event_engine_surface.py -q
uv run pytest tests/architecture/test_leakage_gate.py -q
uv run pytest tests/architecture/test_kfold_is_unavailable.py -q
uv run pytest tests/architecture/test_tracking_endpoints_are_loopback.py -q
uv run pytest tests/architecture/test_champion_is_unwritable.py -q
uv run pytest tests/architecture/test_citations_resolve_case_sensitively.py -q
uv run pytest tests/architecture/test_tier_gate_scope.py -q
uv run pytest tests/architecture/test_baseline_search_is_marked_uncounted.py -q
uv run pytest tests/architecture/test_baseline_comparison_is_required.py -q
uv run pytest tests/architecture/test_untyped_numerics_stay_off_surfaces.py -q
uv run pytest tests/backtesting/test_conversion.py -q
uv run pytest tests/optimization/test_counting.py -q
uv run pytest tests/data/market/test_ecb.py -q
uv run pytest tests/architecture/test_survivorship_mark_travels.py -q
uv run pytest tests/architecture/test_paper_cannot_name_a_live_host.py -q
uv run pytest tests/architecture/test_g1_claims.py -q
uv run pytest tests/architecture/test_activation_points_are_factual.py -q
uv run pytest tests/ml/test_registry_client.py -q
uv run pytest tests/architecture/test_no_latest_read.py -q
uv run pytest tests/architecture/test_raw_sharpe_cannot_decide.py -q
uv run pytest tests/architecture/test_order_fsm_matches_the_diagram.py -q
uv run pytest tests/execution/test_reconciliation.py -q
uv run pytest tests/execution/test_algorithms.py -q
uv run pytest tests/architecture/test_composition_is_port_parameterised.py -q
uv run pytest tests/architecture/test_reporting_computes_nothing.py -q
uv run pytest tests/monitoring/test_slo.py -q
uv run pytest tests/architecture/test_anti_deployment.py -q
uv run pytest tests/architecture/test_evaluation_proposes_never_disposes.py -q
uv run pytest tests/architecture/test_no_llm_in_the_learning_plane.py -q
uv run pytest tests/evaluation/test_retirement.py -q
uv run pytest tests/ml/test_labelling.py -q
uv run pytest tests/evaluation/test_prediction_records.py -q
uv run pytest tests/learning/test_decay.py -q
uv run pytest tests/evaluation/test_calibration.py -q
uv run pytest tests/evaluation/test_attribution.py -q
uv run python scripts/check_golden_master.py
uv run python scripts/generate_sbom.py --check
uv run mkdocs build --strict
cd rust && cargo fmt --all --check
cd rust && cargo clippy --all-targets --all-features -- -D warnings
cd rust && cargo test --all-features

# On demand, not in the default chain.
uv run pytest --benchmark-only --benchmark-json=benchmarks.json
uv run python scripts/check_performance_budgets.py  # single-machine; refuses elsewhere
uv run python scripts/scan_dependencies.py          # reports findings, does not gate
uv run python scripts/verify_cold_clone.py --cache cold
uv run pre-commit install                           # ruff + mypy + lint-imports + gitleaks
uv run maturin develop
docker compose up -d          # Postgres 17, ClickHouse, Valkey, Redpanda, NATS, MinIO
uv run python scripts/migrate.py             # PostgreSQL, needs a container
uv run python scripts/migrate_clickhouse.py  # ClickHouse, needs a container
```

## Ubiquitous language (DDD — use these terms verbatim, never a synonym)

`Instrument` · `Order` · `Fill` · `Bar` · `Event` · `Money` · `Clock`

They live in `qrp/core` and are defined in roadmap.md P1.1. Do not invent
`Trade` for `Fill`, `Candle` for `Bar`, or `Price` for `Money`.

## The enforcement gates

1. **import-linter contracts** (`.importlinter`, 9 contracts) — ACTIVE.
2. **Contract mutation gate** (`tests/architecture/test_contract_mutations.py`) —
   injects every forbidden edge from `architecture.md §3.2` and asserts the
   **named** contract breaks. ACTIVE. Adding a contract without a mutation case
   leaves it unverified.
3. **Anti-deployment test** — no `evaluation`/`learning`/`research_memory` code
   writes an MLflow registry alias. **ACTIVE, activated at M12.A U3**, corrected
   from P12.6 on measured evidence: the scope was 12 docstring-only files and
   **zero call expressions** until M12.A U2 put real code in `qrp/evaluation`,
   taking `candidate_count()` from **0 to 63**. It was then observed *failing* on
   a learning-plane module calling `set_registered_model_alias` and *passing* on
   the real tree. P12.4 U2 strengthened the probe further: it now copies the
   shipped `qrp/ml/registry/client.py` rather than a hand-written fixture.
   `governance.md` §9.3 was corrected at P12.4 U3 under G1 claim 0001.
4. **No-order-bypasses-Risk test** — every order path traverses the Risk Engine.
   **ACTIVE, activated at P8.1c**, corrected from P7.1 at P7.1b on measured
   evidence: the guard's scope is `live | paper | backtesting | execution`, and
   `qrp/backtesting/execution.py` was the first `ExecutionPort`-referencing code
   inside it. `governance.md` §9.3 was corrected at P12.4 U3 under G1 claim 0001.
5. **Gate-integrity meta-test** (`tests/architecture/test_gate_integrity.py`) —
   asserts every gate still exists, still blocks, and still has a firing probe.
   ACTIVE. A gate it cannot probe is declared in `UNPROBED_GATES` with a reason.
6. **Tier-gating check** (`scripts/check_tier_gating.py`) — a boundary change
   must carry a ratified Tier 3+ ADR. ACTIVE.
7. **Coverage floors** (`scripts/check_critical_coverage.py`) — per-path, pinned
   at measured values. ACTIVE.
8. **Gate invocation parity** (`scripts/check_gate_parity.py`) — every gate must
   be invoked identically in CI, the cold-clone harness and this file. ACTIVE.

Gates 3 and 4 were authored before the code they guard and stayed
**skipped-but-collected** for eight milestones, which was the point. Both are now
**live**. Deleting either is a `governance.md` §10 tripwire — and so is
re-skipping one, which `test_gate_integrity.py::test_activated_guard_is_present_and_carries_no_skip`
now asserts against.

## Governance

`governance.md` decides **who decides what**: four tiers keyed to measured
reversal cost, the ADR lifecycle (`Accepted` at authorship; only Tier 3–4 wait for
the Founder), the nine standing verification disciplines (§8), and the two
non-delegable red lines — production safety and deployment to live capital (§9).
`contributing.md` is now mechanical process only. Adopted by ADR-0018.

Claude Code is autonomous at **Tier 1** and escalates anything touching a public
interface, a dependency contract, a dependency, stored-data schema, `as_of`
semantics, a `skill.md` guarantee, or risk/promotion/sizing. Weakening a standing
gate is never permitted at any tier.

**The constitutions are boundary files** (`skill.md`, `architecture.md`,
`governance.md`, `tech_stack.md`, and both extension documents). An edit normally
demands a ratified Tier 3+ ADR — so a Tier 2 dependency addition cannot record
itself in `tech_stack.md`. Report the gap; do not escalate a Tier 2 record to get
around it.

**ADR-0025 is `Resolved`**, by ruling G1 (`governance.md` §4.2.1, 2026-08-12).
A **correction of fact** to a constitution is Tier 2 and self-accepts: file a G1
claim under `docs/g1/` quoting every changed line and citing the measurement that
makes the old text false. `docs/g1_claims.md` has the four bounds. This line
previously read "Open as ADR-0025" and that staleness cost three milestones.

**ADR headers use the parseable list form** (`- **Tier:** 3` on its own line).
Prose mentioning a tier has been misread by a header parser before.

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
- **A pinned number carries its context.** A coverage floor records the
  invocation it was measured under; a performance budget records the invocation
  *and* the environment, and refuses to compare across machines. A percentage or
  a duration without its command is not a measurement of what is enforced.

## Citation convention

Reference sections by number: `skill.md §N` (research constitution),
`architecture.md §N` (blueprint), `roadmap.md P#.M#`, `contributing.md §N`,
`tech_stack.md §N`. A bare `§N` in `architecture.md` means that document.

**Cite them in lower case, exactly as they are on disk.** The canonical case is
whatever `ls` shows — not a house style, and not negotiable by preference. Every
constitution is lower-case, and a citation spelled otherwise names no file.

This convention previously mandated the upper-case form while the files were
lower-case, and NTFS resolved both, so **1,659 citations across 317 tracked
files** were wrong for the repository's entire history. The first CI run ever
executed (M-CI.2, run 33057577883, ubuntu-latest) failed four jobs on it:
`check_doc_integrity` reported five constitutions as paths that do not exist,
and twelve tests died on `FileNotFoundError`. No local run on Windows could have
found it. `tests/architecture/test_citations_resolve_case_sensitively.py` now
fails on the machine that types the next one.

## Forbidden shortcuts

- Weakening, commenting out or deleting an import-linter contract.
- `select = ["ALL"]` in Ruff; relaxing `mypy --strict`.
- Adding `# type: ignore`, `# noqa` or `#[allow(...)]` to silence a tool. Fix the
  cause instead; a scoped per-file ignore with a recorded reason is the idiom.
- Creating `utils/`, `common/`, `helpers/` or `shared/` packages.
- Hardcoding configuration; committing any secret, key or credential.
- `print` in library code; bare `except:`; swallowing an error.
- `unwrap`/`expect`/`panic` in non-test Rust; `unsafe` without an ADR.
- Introducing a "temporary" hack without a linked tracking issue.
- Mean-variance optimization (`portfolio`), plain k-fold (`ml`), full Kelly.
- Building abstractions "for later" — YAGNI.
- Substituting a technology outside `tech_stack.md` (no Redis-for-Valkey, no
  Poetry-for-uv, no black-for-Ruff).
- Weakening a CI command to make a local one match. Strengthen the local one.
- `git add -A`. It sweeps untracked reference files into the commit. Stage paths.

## Session discipline

- **One session = one ROADMAP milestone.** Do not implement a future phase early.
- Read the milestone and the affected `architecture.md` sections into context
  **before** editing. Search the tree for an existing module before adding one.
- **Declare uncertainty rather than invent.** If a section is not in context, an
  interface is ambiguous, or two documents conflict — say so and stop. Do not
  fabricate an architecture or resolve a conflict by assumption.
- **Make it structural, not tested-for.** Remove the affordance rather than test
  for its absence: one `transform` field, no relax method, no MVO signature.
- Every change ships with tests, docstrings and doc updates (contributing.md 22).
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
- **A test that passes in isolation and fails in a full run is a finding.** Hunt
  it deterministically. HRP was order-dependent: correct alone, wrong in
  aggregate, 0.61 absolute weight divergence. Order-dependent algorithms need a
  canonical ordering before clustering.
- **A test whose assertion string contains the token it asserts absent cannot
  pass.** Inspect signatures or the AST, not the module's own source text.
- **`uv sync` builds the Rust extension** via the maturin backend, so it needs a
  Rust toolchain. Use `--no-install-project` for Python-only work.
