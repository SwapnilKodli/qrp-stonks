# ADR-0004: Repository layout (decision D2)

- **Status:** Accepted
- **Tier:** 2 (`governance.md` §4.2)
- **Date:** 2026-08-02
- **Raised at:** `roadmap.md` P0 M0.1; deferred through 0.2, 1.1, 1.2
- **Decision requested:** *Ratify the as-built flat layout — `qrp/` is the Python package, with `config/`, `tests/`, `scripts/`, `docs/`, `assets/`, `examples/` and `rust/` as its siblings at the repository root — and amend `architecture.md` §3.1's indentation to match; or direct a move to `src/qrp/` now, before P2 populates `data/`.*


> **Retro-accepted under [ADR-0018](0018-governance-model.md).** This record is Tier 2 by the `governance.md` §4.2 gating test, and Tier 1-2 records self-accept at authorship. Its decision is unchanged; only its status is. The original authorship date above stands.
## Context

`architecture.md` §3.1 draws a single tree rooted at `qrp/` that contains both the
Python packages (`core/`, `data/`, … `research_memory/`) **and** non-package
directories (`config/`, `tests/`, `scripts/`, `docs/`, `assets/`, `examples/`,
`rust/`).

That tree cannot be read literally: **no Python package contains `rust/` and
`docs/`**. A Cargo workspace and a documentation directory are not importable
submodules. The only coherent reading is that `qrp/` in the §3.1 diagram denotes
*the repository*, and the Python package is the `core/`…`research_memory/`
subtree. The indentation makes the two look like one thing.

Milestone 0.1 built the flat layout — `qrp/` as the package, everything else as a
sibling at root — because `roadmap.md` M0.1's own task list (T2) enumerates
`config/`, `tests/`, `scripts/`, `docs/`, `assets/`, `examples/`, `rust/` without
the `qrp/` prefix, and its *Files to Create* names `rust/Cargo.toml` and
`ADR/0001…md` at root. The ambiguity was reported at 0.1 and has been carried
unresolved since.

**The decision is now load-bearing in code.** It is hard-coded in:

- every import path in `qrp/` and `tests/`;
- `tests/architecture/_mutation.py` — `PACKAGE_DIR_NAME = "qrp"`, and the tree
  copied for every mutation case;
- `qrp/config/composition.py` — `DEFAULT_CONFIG_DIR` resolved via
  `Path(__file__).resolve().parents[2] / "config"`;
- `mypy.ini` (`files = qrp,tests`), `.importlinter` (`root_packages = qrp`),
  `pyproject.toml` (`[tool.maturin] python-source = "."`).

## Decision

Ratify the as-built flat layout, and amend `architecture.md` §3.1 so the tree
distinguishes the repository root from the `qrp/` package — a one-line indentation
change, not a restructuring.

## Consequences

### Positive

- Zero code change. Everything built through Milestone 1.2 already assumes it.
- `architecture.md` §3.1 stops being self-contradictory.
- `rust/` sits beside `qrp/`, which is where `roadmap.md` M0.1 and the Cargo
  workspace both expect it.

### Negative — and this is the substance of the dissent

**A `src/qrp/` layout is the stronger convention for this project specifically,
and this is the last cheap moment to adopt it.**

The argument is not stylistic. With a flat layout, `import qrp` from the
repository root resolves to the *working directory source tree*, not to the
installed distribution. For a pure-Python project that is merely untidy. For a
**mixed Python/Rust project built with maturin it is a correctness hazard**: the
compiled extension `qrp/_event_engine.pyd` is placed into the source tree by
`maturin develop`, so the working tree and the installed package are the same
files — and a stale or absent `.pyd` produces an `ImportError` that a `src/`
layout would have surfaced as an obvious "package not installed" instead.

A `src/` layout forces the test suite to exercise the *installed* artifact, which
is what CI ships and what production imports. That is the same
research-to-production-skew argument the platform applies everywhere else
(`architecture.md` §1.2): test what you deploy.

**Cost of deferring.** Today the move is a directory rename plus five
configuration lines (`mypy.ini`, `.importlinter`, `pyproject.toml`,
`_mutation.py`, `composition.py`). After P2 populates `data/` with the ArcticDB
adapters, and P3 the intelligence layer, the move touches every import in the
codebase and every mutation-matrix path. The window closes with each milestone.

**Counter-argument for staying flat.** `PYTHONPATH=.` and
`[tool.pytest.ini_options] pythonpath = ["."]` already make imports deterministic;
the CI Python jobs run `uv sync --no-install-project`, so they test the source
tree deliberately; and the `wheels` job builds the real artifact separately. The
hazard is therefore mitigated, if not eliminated.

### Neutral

- ADR-0006 (config code/data split) is contingent on this decision: if `src/` is
  adopted, root `config/` stays at root but `qrp/config/` becomes
  `src/qrp/config/`.
- Whichever way this goes, `tests/architecture/_mutation.py` and `.importlinter`
  must be updated **in the same commit**, or the mutation gate silently copies the
  wrong tree and degrades to checking nothing — the failure mode ADR-0005 exists
  to prevent.

## References

- `architecture.md` §3.1, §1.2
- `roadmap.md` P0 M0.1 T2 and *Files to Create*
- [ADR-0005](0005-contract-mutation-gate.md) — records the same coupling
- `contributing.md` §2.4
