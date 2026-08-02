# Architecture Decision Records

ADRs live in `docs/adr/NNNN-title.md`, are numbered monotonically, and follow the
**Nygard format**: Status · Context · Decision · Consequences
(`CONTRIBUTING.md` §2.3, §18).

Status transitions: **Proposed → Accepted → (Deprecated | Superseded by ADR-NNNN)**.

**An ADR is never deleted.** Superseded records remain for the historical account —
the software-engineering mirror of `skill.md` §22, where negative results and
retired knowledge are preserved rather than discarded.

## Index

| ADR | Title | Status |
|---|---|---|
| [0001](0001-architecture-baseline.md) | Architecture baseline | Accepted |
| [0005](0005-contract-mutation-gate.md) | Import-contract mutation gate | **Proposed** — awaiting tri-Authority ratification |

## Open / proposed, not yet authored

These are recorded here so they are not lost between sessions. Authoring them
requires the relevant Authority; they are **not** in scope for the milestone that
surfaced them.

### ADR-0002 — Rust toolchain floor (**blocking conflict, raised at P0 M0.1**)

Two governing documents disagree on the minimum Rust toolchain:

| Document | Statement |
|---|---|
| `ROADMAP.md` P0 M0.1 → *Failure Modes* | "maturin/PyO3 toolchain mismatch (**pin Rust ≥1.64**/manylinux2014)" |
| `TECH_STACK.md` §3.1 (Primary) | "Rust hot paths via PyO3/maturin (**PyO3 0.29+ requires Rust ≥1.83**; supports abi3 and free-threaded abi3t)" |

`TECH_STACK.md` §9 restates the constraint as a load-bearing compatibility chain:
"Python 3.12 ↔ PyO3 0.29+/maturin (abi3) ↔ Rust ≥1.83".

**Interim resolution applied:** `rust/Cargo.toml` pins `rust-version = "1.83"` —
the stricter of the two constraints, and the only value that cannot violate
either document, since a toolchain satisfying ≥1.83 also satisfies ≥1.64.

**Proposed decision:** amend `ROADMAP.md` P0 M0.1 *Failure Modes* to read
"pin Rust ≥1.83/manylinux2014", matching the PyO3 version selected in
`TECH_STACK.md` §3.1. The "≥1.64" figure appears to predate the PyO3 0.29
selection and is not achievable alongside it.

**Why this is not resolved here:** `ROADMAP.md` is a constitution. Amending one
requires sign-off from all three of the Architecture, Research and Engineering
Authorities (`CONTRIBUTING.md` §2.4), which is outside the scope of P0 M0.1.

### Flagged by `TECH_STACK.md` *Recommendations*, Stage 1

| ADR | Subject | Trigger |
|---|---|---|
| 0003 | ArcticDB production licensing | Quote exceeds data-infra budget, or upstream cadence stalls > 2 quarters |
| 0007 | Dagster → Prefect acquisition (announced 13 Jul 2026) | OSS licence change, forced Dagster+ dependency, or > 2 quarters without a maintenance release |
| 0011 | SR 11-7 → SR 26-2 citation update | Issued 17 Apr 2026; supersedes SR 11-7 and SR 21-8 |
| 0014 | Astral (uv/Ruff) vendor risk post-OpenAI | Any licence change or governance signal |
| 0016 | Secrets/IaC posture: OpenBao and OpenTofu as defaults | Vault/Terraform BSL terms become unacceptable |

## Writing a new ADR

Copy the structure of [0001](0001-architecture-baseline.md). An ADR is required
whenever a change alters a module boundary, a dependency contract, or a core
technology (`CONTRIBUTING.md` §2.2; `TECH_STACK.md` §10). Consequences must state
the costs accepted, not only the benefits — an ADR with no negative consequences
has not been thought through.
