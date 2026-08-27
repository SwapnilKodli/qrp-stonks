# ADR-0005: Import-contract mutation gate

- **Status:** Accepted
- **Tier:** 2 (`governance.md` §4.2)
- **Date:** 2026-08-02
- **Proposed by:** Architecture Authority
- **Requires:** tri-Authority ratification (`contributing.md` §2.4) before the gate
  can be considered one of the mandatory CI gates
- **Milestone:** Hardening addendum to `roadmap.md` P0 M0.1 — **not** a roadmap
  amendment and **not** a new roadmap phase


> **Retro-accepted under [ADR-0018](0018-governance-model.md).** This record is Tier 2 by the `governance.md` §4.2 gating test, and Tier 1-2 records self-accept at authorship. Its decision is unchanged; only its status is. The original authorship date above stands.
## Context

`roadmap.md` P0 M0.1 states its acceptance criterion as "`lint-imports` passes
with all contracts". Verification of that milestone showed the criterion is
satisfiable by contracts that enforce nothing.

**The defect.** Contracts 2 and 5 were authored using `:` as the delimiter
intended to mark sibling packages as independent. import-linter's semantics are
the reverse: `|` denotes independence, while `:` *permits* siblings to import one
another. Both contracts reported `KEPT` while constraining nothing. They passed CI.
They passed the contract test. They were exposed only because an engineer manually
injected a forbidden import during verification.

**Why an exit-code assertion is not enough.** That same manual probe
(`qrp.strategies → qrp.risk`) broke **four** contracts at once — 2, 3, 5 and 6. A
test asserting only "`lint-imports` exited non-zero" would therefore have passed
with contracts 2 and 5 still permissive, because contract 3 caught the edge on
their behalf. Coarse assertion reproduces the original blind spot rather than
closing it.

**Why this is high severity.** Contract 8 isolates `evaluation`, `learning` and
`research_memory` from `strategies`, `risk`, `execution`, `live` and `paper`. It
is the software encoding of `skill.md` Core Axiom 6 and `architecture.md` §18: the
production trading system never modifies itself. A silently-permissive contract 8
would leave the platform's central guarantee unenforced while CI displayed green —
the most expensive failure available in this repository, and one that would be
discovered only after a feedback path from live outcomes into live behaviour had
already been built.

**Why a manual probe is insufficient.** Per `contributing.md` §17, a test never
observed to fail is unverified. The M0.1 probe was a single unrepeatable act by
one engineer. Any future edit to `.importlinter` can reintroduce permissiveness,
and nothing would catch it.

## Decision

Add a **contract mutation gate**: `tests/architecture/test_contract_mutations.py`,
backed by the private harness `tests/architecture/_mutation.py`.

For every forbidden edge in `architecture.md` §3.2, the suite copies the package
tree to a scratch directory, injects that single import into the copy, runs
`lint-imports` against the copy, and asserts that **the named contract governing
that edge** reports `BROKEN`. Other contracts may also break; that is expected and
does not fail the test.

Specific decisions:

1. **Per-contract assertion, not exit code.** This is the entire point. Each case
   names the contract identifier it defends.
2. **Sibling-independence cases are mandatory.** Edges joining packages in the
   *same* layer (`live → paper`, `intelligence → knowledge`,
   `dashboard → reporting`) are caught only by the `|` delimiter and by nothing
   else in the contract set. Without them, inverting a delimiter would leave the
   suite green — reproducing the original blind spot inside the very gate meant to
   prevent it.
3. **Negative controls.** Permitted imports must leave all contracts kept.
   Over-restriction is as costly as permissiveness; it blocks legitimate work in a
   later milestone and surfaces late.
4. **Strict parsing.** An unrecognised report raises `LintImportsReportError`
   rather than returning an empty mapping, and matched contracts are cross-checked
   against the report's own `Contracts: N kept, M broken.` totals. A parser that
   degraded to "no contracts found" would make every mutation test vacuously pass.
5. **Subprocess isolation.** `lint-imports` runs as a subprocess against the copy.
   In-process invocation would resolve `qrp` from the already-imported real
   package in `sys.modules` and silently check the wrong tree.
6. **The real tree is never mutated.** A dedicated test asserts this.
7. **This proposes a sixth mandatory CI gate** against the five enumerated in
   `architecture.md` §12 (leakage, as-of graph replay determinism,
   prediction-resolution idempotency, anti-deployment, no-order-bypasses-Risk).
   `architecture.md` is **not** edited by this ADR.

## Consequences

### Positive

- The contract set is now itself under test. A permissive contract fails CI with a
  message naming the contract and pointing at the delimiter semantics.
- **Observed to fire.** Reproducing the original defect (inverting
  `qrp.live | qrp.paper` to `qrp.live : qrp.paper`) leaves plain `lint-imports`
  reporting "9 kept, 0 broken" while the mutation gate fails, naming
  `2-dependencies-point-inward`. The gate detects what the linter cannot.
- Negative controls give later milestones evidence that a contract will not block
  legitimate work.
- No new dependency. Standard library plus pytest and import-linter only.

### Negative — accepted knowingly

- **Runtime.** The suite invokes `lint-imports` ~27 times and copies the tree per
  test: ~17 s locally today. It grows roughly linearly with the mutation matrix,
  and the tree copy will grow as packages fill with real code in P1+. If it
  becomes material against the 10-minute cold-CI budget, the documented
  remediations are a session-scoped tree copy, or `pytest-xdist` — the latter
  requiring justification under `tech_stack.md` §10.
- **Maintenance coupling.** Adding a contract or renaming a contract identifier
  requires updating this matrix. That is intentional friction: a new contract
  without a mutation case is an unverified contract.
- **A scoped Ruff ignore was added.** `ruff.toml` gains
  `"tests/architecture/_mutation.py" = ["S603"]` because the harness must invoke a
  subprocess. It is configuration, scoped to one file, with the rationale recorded
  inline — not an inline `# noqa`, which `contributing.md` §13 forbids.

### Coupling to open decision D2

`architecture.md` §3.1 is ambiguous about whether `qrp/` denotes the repository
root or the Python package, and therefore whether `config/`, `tests/`, `scripts/`,
`docs/`, `assets/`, `examples/` and `rust/` sit inside or beside it. **That
ambiguity is unresolved and pending ADR-0003.**

This ADR does not resolve it. The harness hard-codes `PACKAGE_DIR_NAME = "qrp"`
and `CONFIG_FILE_NAME = ".importlinter"`, both resolved relative to
`Path(__file__).resolve().parents[2]`. **If D2 resolves toward relocation,
`.importlinter`, `_mutation.py` and this test suite must be updated in the same
commit**, or the harness will copy the wrong tree and the gate will silently
degrade to checking nothing — the failure mode this ADR exists to prevent.

### Neutral

- The sibling-independence cases assert the *stricter* reading of
  `architecture.md` §3.2 adopted in ADR-0001, under which `live`/`paper`,
  `intelligence`/`knowledge` and the outer-shell packages may not import one
  another. §3.2 does not state this explicitly. If the Architecture Authority
  prefers the permissive reading, both `.importlinter` and these cases change
  together — which is precisely the reviewable coupling this gate creates.

## Addendum (Phase 1 closeout) — one sibling pair needs an explicit answer

The stricter reading above was adopted as a default. One case under it is likely
to be contested, and should be decided deliberately rather than inherited from a
delimiter character:

**May `dashboard` import `reporting`?**

`architecture.md` §3.2 places `dashboard`, `reporting` and `monitoring` in a
single layer (`K[dashboard/reporting/monitoring] --> J`) and says nothing about
whether they may import one another. Contract 5 currently uses `|`, which forbids
it, and `test_forbidden_edge_breaks_its_named_contract[dashboard-imports-reporting]`
asserts that.

That is defensible on SRP grounds, but a `roadmap.md` P13.1 dashboard rendering a
tearsheet almost certainly wants what `reporting` already produces (`architecture.md`
§4.25: tearsheets, DSR/PBO reports). Under the current contract it would have to
duplicate that logic or route it through `live`/`paper`, and duplicated knowledge
is the anti-pattern `contributing.md` §23 names first.

**Decision requested:** either

- **confirm the strict reading** — the outer-shell packages stay mutually
  independent, and P13 composes them at a runtime root rather than by import; or
- **relax that one layer to `:`** — permitting sibling imports among
  `dashboard`, `reporting`, `monitoring` and `analytics`, and updating the
  corresponding mutation case in the same commit.

Deciding now is cheap; deciding at P13, with a dashboard already written against
whichever assumption its author made, is not.

## References

- `skill.md` — Core Axiom 6, §18
- `architecture.md` — §3.1, §3.2, §12, §18
- `contributing.md` — §2.4, §7.1, §7.2, §13, §17, §22, §23
- `roadmap.md` — P0 M0.1 acceptance criteria
- `tech_stack.md` — §3.20, §3.21, §10
- [ADR-0001](0001-architecture-baseline.md) — architecture baseline
