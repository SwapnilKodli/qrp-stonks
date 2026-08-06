# ADR-0023: scikit-learn and SciPy for portfolio allocation

- **Status:** Accepted
- **Tier:** 2 (`GOVERNANCE.md` §4.2)

> Tier 2 records self-accept at authorship (`GOVERNANCE.md` §7.1). This is not a
> technology *selection* — `TECH_STACK.md` §3.9 already names scikit-learn
> **Primary** and §8 lists it **Production Approved**. Under the §10.1 decision
> tree this is the "approved tech already covers it" branch, which terminates at
> "use it, no new dependency". The record exists because the packages were not
> yet in `uv.lock`, not because a choice was made.

**Date:** 2026-08-07 · **Milestone:** `ROADMAP.md` P6.1 (M6.1a) · **Supersedes:** none

## Context

M6.1a implements Ledoit-Wolf shrinkage covariance, factor-model covariance, and
Hierarchical Risk Parity. `skill.md` §9 names all three by name as the defenses
against estimation error that replace mean-variance optimization, and §17
directs the platform to "guard against ill-conditioned covariance inversion
(prefer HRP/shrinkage)".

Two capabilities are needed and neither is in the lockfile:

| Capability | Used by | Supplied by |
|---|---|---|
| Ledoit-Wolf shrinkage; PCA for the factor model | `qrp/portfolio/covariance.py` | `sklearn.covariance.LedoitWolf`, `sklearn.decomposition.PCA` |
| Hierarchical clustering on a correlation distance | `qrp/portfolio/hrp.py` | `scipy.cluster.hierarchy.linkage`, `scipy.spatial.distance.squareform` |

`numpy` is already present transitively (2.5.1) and is the array substrate of
both; it is not part of this decision.

### Why this is not a technology selection

`TECH_STACK.md` §3.9 lists **scikit-learn** as Primary and §8 as Production
Approved. The §10.1 tree asks first whether approved technology already covers
the capability. It does. The remaining branches — alternatives, licence review,
measured comparison against an incumbent — are for the "no" path and are not
reached.

**SciPy is scikit-learn's irreducible substrate.** It arrives transitively with
scikit-learn whatever this record says. It is declared explicitly because
`qrp/portfolio/hrp.py` imports it *directly*, and a direct import that rests on
another package's transitive closure breaks silently when that package changes
its own dependencies.

### What was considered and rejected

- **Implementing HRP's clustering by hand** to avoid the SciPy declaration —
  rejected. Single-linkage clustering and the condensed-distance conversion are
  well-specified numerical routines that SciPy already implements correctly;
  reimplementing them would put novel numerical code on a path that decides
  allocation, for no gain. `CLAUDE.md` forbids building abstractions for later,
  and this would be building one for no reason at all.
- **`statsmodels`** — not requested, not added. The ADF-test gap in
  `select_order` (M4.1's second carried-forward item) is P4 rework, is a
  genuinely new dependency requiring the full §10.2 template, and is out of
  scope here. It stays open.
- **`scipy-stubs`** — rejected on the `pandas-stubs` precedent recorded in
  `mypy.ini`: a dependency taken on solely to type a library that never reaches
  a port surface. Neither SciPy 1.18 nor scikit-learn 1.9 ships a `py.typed`
  marker (verified, not assumed), so both are handled by scoped
  `ignore_missing_imports` with the rationale recorded in `mypy.ini`, matching
  the existing `arcticdb` and `pandas` entries. Containment is asserted by
  `tests/portfolio/test_boundary_coverage.py`, so the justification cannot
  quietly stop being true.

## Decision

**Add `scikit-learn>=1.5` and `scipy>=1.14` as first-order dependencies**, used
only by `qrp/portfolio`.

Resolved versions: scikit-learn 1.9.0, scipy 1.18.0, plus joblib 1.5.3 and
threadpoolctl 3.6.0 transitively.

## New Dependency Justification (`TECH_STACK.md` §10.2)

- **Dependency & version:** `scikit-learn>=1.5` (resolved 1.9.0); `scipy>=1.14`
  (resolved 1.18.0)
- **Category:** §3.9 Machine Learning Framework & Baselines
- **Engineering problem solved:** `skill.md` §9 requires Ledoit-Wolf shrinkage,
  factor-model covariance and HRP as the defenses against estimation error, and
  bans mean-variance optimization. `ROADMAP.md` P6.1 T1–T2 implements them.
- **Why existing approved tech is insufficient:** Polars and pyarrow are
  columnar data structures, not numerical estimators. Nothing in the lockfile
  implements shrinkage estimation or hierarchical clustering.
- **License:** both BSD-3-Clause, OSI-permissive, no copyleft, no BSL/SSPL. Both
  are NumFOCUS-affiliated with broad institutional maintenance; no acquisition
  or abandonment signal.
- **Alternatives considered:** hand-rolled clustering (rejected — novel
  numerical code on an allocation path); `statsmodels` (out of scope, different
  capability); `scipy-stubs` (rejected on the `pandas-stubs` precedent).
- **Benchmarks/evidence:** measured on this machine over a 50-asset,
  504-observation universe — Ledoit-Wolf estimation **2,213 µs mean**, full HRP
  allocation **2,420 µs mean**, Black-Litterman blend **262 µs mean**. Recorded
  as a baseline for P6.1b/P8, not as a budget. Single machine, no CI has ever
  run, so cross-machine variance is **unmeasured**.
- **Maturity tier requested:** Production Approved, matching §8's existing
  entry for scikit-learn.
- **Migration/rollback plan:** both are confined to `qrp/portfolio` behind
  `Covariance` and `allocate`, and confinement is asserted by test. Rollback is
  reverting this milestone's commit. **Tripwire to revisit:** SciPy usage
  spreading beyond the two functions HRP calls, which would change the
  `scipy-stubs` trade-off above.
- **Security review:** both are among the most widely deployed scientific
  Python packages; no CVE search was performed against the resolved versions and
  that is **UNVERIFIED** here rather than claimed. SBOM impact is four added
  packages (two direct, two transitive).
- **ADR link:** this record.
- **Four-eyes reviewer:** not applicable — `GOVERNANCE.md` §3 discards the
  four-eyes ceremony for a one-human team, replacing it with the §4.3 three-lens
  checklist below.

## Three-lens checklist (`GOVERNANCE.md` §4.3)

- [x] **Boundaries.** Preserved. `qrp/portfolio` imports only `qrp.core` and
      third-party numerics; `lint-imports` reports 9/9 and contract 6 keeps
      `strategies`, `portfolio` and `risk` mutually independent. Neither package
      appears on a port surface.
- [x] **Scientific guarantee.** Strengthened rather than threatened. These are
      the estimators `skill.md` §9 prescribes; the milestone makes an unshrunk
      sample covariance unobtainable and MVO unrepresentable.
- [x] **Maintainability.** Two BSD-3 packages, one already Primary, confined to
      one package by an asserted test, at 100% measured coverage.

## Consequences

### Accepted

- Two packages join the lockfile, and their untyped surface is handled by scoped
  `ignore_missing_imports` rather than by stubs. That is a real, recorded gap:
  `mypy --strict` does not check the scikit-learn or SciPy call sites
  themselves. Every value crossing back out is re-asserted through
  `np.asarray(..., dtype=np.float64)`.
- `uv sync` gets slower; scikit-learn is a 7.8 MiB wheel.

### Gained

- The three estimators `skill.md` §9 names, without novel numerical code on an
  allocation path.

## Note on `TECH_STACK.md` §3.9

The M6.1a prompt directed a one-line clarification to §3.9 naming SciPy as
scikit-learn's substrate. **That edit was not made, and the reason is a gate.**

`scripts/check_tier_gating.py` lists `tech_stack.md` in `BOUNDARY_FILES`, so
*any* edit to it — clarification or not — requires an accompanying ADR declaring
tier 3 or 4 *and* `Status: Accepted`, which under `GOVERNANCE.md` §7.2 means
Founder ratification before the code may land. This record is tier 2. Making the
edit would therefore have required either escalating a dependency addition that
is genuinely tier 2, or working around a standing gate — forbidden at any tier.

The clarification is left for the Founder to make, or to direct. Nothing in this
milestone depends on it: §3.9 already names scikit-learn Primary, which is the
sentence the decision rests on.
