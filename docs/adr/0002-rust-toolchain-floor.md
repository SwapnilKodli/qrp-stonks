# ADR-0002: Rust toolchain floor

- **Status:** Accepted
- **Tier:** 2 (`GOVERNANCE.md` §4.2)
- **Date:** 2026-08-02
- **Raised at:** `ROADMAP.md` P0 M0.1; verified at Phase 1 closeout
- **Decision requested:** *Amend `ROADMAP.md` P0 M0.1 Failure Modes to read "pin Rust ≥1.83/manylinux2014" instead of "≥1.64".*


> **Retro-accepted under [ADR-0018](0018-governance-model.md).** This record is Tier 2 by the `GOVERNANCE.md` §4.2 gating test, and Tier 1-2 records self-accept at authorship. Its decision is unchanged; only its status is. The original authorship date above stands.
## Context

Two governing documents disagree on the minimum Rust toolchain.

| Document | Statement |
|---|---|
| `ROADMAP.md` P0 M0.1 → *Failure Modes* | "maturin/PyO3 toolchain mismatch (**pin Rust ≥1.64**/manylinux2014)" |
| `TECH_STACK.md` §3.1 (Primary) | "Rust hot paths via PyO3/maturin (**PyO3 0.29+ requires Rust ≥1.83**)" |

`TECH_STACK.md` §9 restates it as a load-bearing compatibility chain: "Python 3.12
↔ PyO3 0.29+/maturin (abi3) ↔ Rust ≥1.83".

The two cannot both be satisfied by a project using PyO3 0.29. A toolchain at
1.64 cannot compile it; a toolchain at 1.83 satisfies both figures.

**Now verified rather than assumed.** At Phase 1 closeout the workspace was built
for the first time. `pyo3 = "0.29"` resolves to **pyo3 v0.29.0**, and it compiles
under **rustc 1.97.1**. The "≥1.64" figure appears to predate the PyO3 0.29
selection in `TECH_STACK.md` §3.1 and is not achievable alongside it.

## Decision

Pin `rust-version = "1.83"` in `rust/Cargo.toml` — already applied as the interim
resolution at P0 M0.1, being the stricter constraint and the only value that
cannot violate either document.

Ask the Authorities to amend `ROADMAP.md` P0 M0.1 *Failure Modes* to "≥1.83" so
the two constitutions agree.

## Consequences

### Positive

- The constitutions stop contradicting each other on a build-blocking constraint.
- The pin matches what has now been empirically shown to work.

### Negative — accepted

- Excludes toolchains between 1.64 and 1.83. No evidence suggests any contributor
  or CI image is on one; CI installs 1.83 explicitly.
- If PyO3 is ever downgraded below 0.29, this floor becomes stricter than
  necessary and should be revisited rather than silently lowered.

### Neutral

- `.github/workflows/ci.yml` already sets `RUST_TOOLCHAIN: "1.83"`, and the dev
  `Dockerfile` pins `RUST_VERSION=1.83.0`. No code change follows from
  ratification; only `ROADMAP.md`'s prose changes.

## References

- `ROADMAP.md` P0 M0.1 *Failure Modes*
- `TECH_STACK.md` §3.1, §9
- `CONTRIBUTING.md` §2.4 (tri-Authority sign-off to amend a constitution)
