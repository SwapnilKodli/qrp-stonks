# Gate invocation parity

A gate is invoked from up to four places. **If two of them run it differently,
the gate enforces two different things — and the weaker one is the one that
passes.**

```bash
uv run python scripts/check_gate_parity.py       # compare all four sites
uv run python scripts/check_critical_coverage.py # floors, incl. invocation match
```

## The defect this closes

M-GATE.1 pinned a coverage floor on `scripts/check_tier_gating.py`, measured with
a bare `--cov`. CI ran `--cov=qrp`, which does not measure `scripts/` at all.
**The floor could not pass in CI, and nothing noticed for two milestones.**

It survived because the two checks that should have caught it both looked
slightly past it:

- The cold-clone harness's drift check asserts every CI job *has* a harness
  stage. It compared **presence, not commands**.
- Nothing recorded which invocation a floor's percentage came from, so the number
  looked like a measurement of the thing being enforced when it was a measurement
  of something else.

This is the project's most-repeated defect class at its **sixth** instance — a
gate reporting green while measuring something other than what it claims. The
others: the `|` vs `:` delimiter inversion, a CI check matching the job *name*
`"mypy --strict"` rather than running it, the tier check blind to untracked
files, the tier regex matching prose, and the two dormant guards collected but
never observed.

## The audit result

All 27 floors were re-measured under CI's exact invocation
(`--cov=qrp --cov=scripts --cov-branch`). **None failed.**

That is a weaker result than it sounds, and the reason matters: **24 of the 27
floors are pinned at 100%**, and 100% is invocation-insensitive. Only the three
`scripts/` floors sit below 100, and one of those was the defect. The class was
latent everywhere else purely because nothing else had room to differ.

| Floors | Pinned at | Sensitive to invocation? |
|---|---|---|
| 24 (`qrp/**`) | 100.00 | No — 100% is 100% under any flags |
| 3 (`scripts/**`) | 60–74 | **Yes** — and one of them was wrong |

## What is enforced now

### Floors carry the invocation that produced them

`CriticalPath` has a required, keyword-only `measured_under`. Blank is refused
and omission is a `TypeError` — **not a default**, because a default is precisely
how the original went unrecorded.

The live invocation is **read from `.github/workflows/ci.yml`** rather than
restated, so a constant claiming to match CI cannot silently drift from it. A
mismatch fails:

```
check_critical_coverage: COVERAGE INVOCATION MISMATCH.

  floors were measured under: --cov=qrp --cov=scripts --cov-branch
  CI now runs:                --cov=qrp --cov-branch

  Every floor below is a percentage produced by the first command. Under a
  different one they measure something else.
  Re-measure and re-pin; do not assume they carry over (GOVERNANCE.md 8.8).
```

**Changing CI's coverage flags breaks this on purpose.** The floors must be
re-measured, not assumed to carry over.

### The parity check compares commands, not presence

`scripts/check_gate_parity.py` extracts the actual command from each site and
compares token by token. A difference is a finding. Deliberate ones are declared
with a reason; an **undeclared** difference fails — the `UNPROBED_GATES` idiom, so
a new divergence has to be argued for rather than merely arriving.

## The six declared differences

| Gate | Site | Why it is deliberate |
|---|---|---|
| `1a` sync | harness | CI uses `--no-install-project` for the Python jobs; the harness does a **full** sync because it exists to prove the repo builds from nothing. |
| `7` maturin | harness | CI builds `--release` via `PyO3/maturin-action` — a `uses:` step with no command to compare. The harness runs a local debug build. |
| `pytest` | `CLAUDE.md` | **A real divergence.** See below. |
| `uv sync` | `CLAUDE.md` | Documented without `--locked`. |
| `cargo clippy` | `CLAUDE.md` | Documented without `--all-features`. |
| `cargo test` | `CLAUDE.md` | Documented without `--all-features`. |

## `CLAUDE.md` diverged from CI in four places — corrected at M-DOC.1

M-GATE.3 found four commands in the Commands block weaker than the ones CI
enforces, and **printed them every run without closing them**, which is
`governance.md` §8.1's definition of not-enforcement. M-DOC.1 corrected all four
**in the strengthening direction**.

| | was | now |
|---|---|---|
| tests | `uv run pytest` | `pytest --cov=qrp --cov=scripts --cov-branch --cov-report=json:coverage.json` |
| sync | `uv sync` | `uv sync --locked --no-install-project` |
| clippy | `cargo clippy --all-targets -- -D warnings` | `+ --all-features` |
| cargo test | `cargo test` | `cargo test --all-features` |

**The first row was the root cause of the M-GATE.1 floor defect.** Anyone
following the Commands block ran `pytest` with no coverage flags, never wrote
`coverage.json`, and therefore **never ran the floors check at all** — so a floor
that could not pass in CI was never exercised locally either.

!!! danger "The direction is not symmetric"
    Never reconcile by trimming a CI flag. A documented command weaker than the
    enforced one means a developer is green locally and red in CI; weakening CI
    to match is Tier 4 under `governance.md` §8.10 and is never available.

One declared variant remains: `CLAUDE.md` documents the full `uv sync --locked`
alongside CI's `--no-install-project` form, because work needing the Rust
extension requires it. It does *more* than CI's, not less.

## Documentation integrity

`scripts/check_doc_integrity.py` runs four audits, each stating its method rather
than asserting a result.

| Audit | Method | Result |
|---|---|---|
| **Orphans** | Parse the nav's `path.md` values, glob `docs/`, compare both directions | 43 docs, all listed |
| **Dead references** | Regex over *inline-code spans only* in the constitutions, `CLAUDE.md` and every ADR; suffix matching so `filings/client.py` resolves | 78 paths, all resolve |
| **ADR cross-links** | Index against disk both ways, reserved numbers, next-free claim | 21 ADRs consistent |
| **Status agreement** | Each ADR's own header against the index — **the ADR wins** (§8.7) | no disagreements |

Two documentation defects were previously caught by hand and none by a gate:
`docs/strategy_framework.md` shipped orphaned from the nav at M5.1 — `mkdocs
--strict` reports an unlisted page only at INFO level — and a coverage comment
claimed four floors were pinned when three were.

### Declared absences

Some cited paths are legitimately not on disk and are declared with reasons
rather than silently skipped: `ARCHITECTURE.md`'s forward-looking
`evaluation/ports.py` and siblings for packages still empty at P12, the
`NNNN-title.md` filename template, and `qrp/core/ports.py` which became a package
at M1.1.

**Three are real gaps, not false positives.** `CONTRIBUTING.md` cites
`.github/pull_request_template.md`, `examples/model_card.md` and
`examples/preregistration.md`; none exists and `examples/` is empty. They are
declared so the audit stays green on everything else, and reported here because
closing them means either editing a constitution or authoring new documentation —
neither of which was M-DOC.1's to do.

## The standing rule on correcting a wrongly-measured floor

Lowering a floor is a Tier 4 act and remains forbidden. **A floor measured under
a demonstrably wrong invocation is a different thing:** it is not an existing
floor being lowered, it is a wrong number being corrected.

Correcting one downward is permitted **only** with both the old and the new
invocation printed and the discrepancy explained. Silent lowering stays
forbidden.

In practice M-SEC.1 took the other route for the one floor that failed — it
raised coverage with real tests (51.09% → 74.46%) rather than correcting the pin
downward. That is the preferred move where it is available.

## What remains open

- **No CI run has ever executed.** Every parity claim here compares files, not
  observed runs. The `8. supply chain` job in particular remains wired and
  unproven.
- **`CLAUDE.md` is not corrected**, only recorded. Four divergences stand.
- Parity is checked for commands, not environments. Two sites running the same
  command under different Python or tool versions would still diverge, and
  nothing checks that.
