# Validation: purging, embargo and CPCV

`contributing.md` §9 permits **CPCV or purged/embargoed walk-forward only**.
`architecture.md` §7: the validation pipeline is *structurally enforced —
standard k-fold is not available in the API*.

The package is **`qrp/ml/validation/`**, where `architecture.md` §3.1 puts it:
*"ml/ — training, validation (CPCV), inference, registry client, drift"*. That is
an existing declared package with a layer in `.importlinter` contracts 2 and 5,
so no amendment was needed; `lint-imports` reports **9 kept, 0 broken**.

## Why purging is not a preference

`skill.md` §11: standard k-fold fails in finance because labels are **not IID and
overlap in time**. A training observation whose label horizon extends into the
test window has already seen the test period's outcome.

!!! danger "The leak is silent"
    The model trains, scores well, and every downstream number stays plausible.
    Nothing raises. That is what makes it worth structural enforcement rather
    than a review checklist.

### Two mechanisms, aimed at different leaks

| | removes | leak it addresses |
|---|---|---|
| **Purge** | training rows whose **labels** overlap the test set | the training row's answer is *inside* the test window |
| **Embargo** | a buffer **after** each test set | **serial correlation** — a row whose label ends just before the test set still shares its regime |

**Purging alone leaves the second open; embargoing alone leaves the first.** So
they are demonstrated separately, on data constructed so the other mechanism does
nothing. A demonstration that both together work does not show that either is
doing anything.

Worked, on 100 observations, a 5-bar horizon and a 5% embargo, test block
`[40, 60)`:

```
unpurged    leaking training rows : (35, 36, 37, 38, 39)   <- 5, one per horizon bar
purged      leaking training rows : ()
purge-only  rows inside the embargo window : (60, 61, 62, 63, 64)
purged+emb  rows inside the embargo window : ()
```

The first five have label windows reaching into the block. The second five do
not — purging leaves them — and only the embargo removes them.

### Nothing is defaulted

**The purge length *is* the label horizon**, and the horizon is required. **The
embargo fraction is configured**, and is required. A splitter constructed without
either fails at construction:

```
TypeError: PurgedKFold.__init__() missing 2 required positional arguments:
'horizon' and 'embargo'
```

A zero embargo is expressible and must be **written**: it says *this data has no
serial correlation worth embargoing*, which is a claim, not a default.

**The split carries what it purged against.** A splitter cut for a five-bar
horizon and reused on twenty-bar labels is the same leak relabelled, and
`Split.horizon` is what lets a caller notice.

## CPCV returns a distribution

`skill.md` §11: CPCV generates many train/test paths, producing a **distribution**
of out-of-sample performance. That distribution is what makes PBO computable at
P8.3.

### The combinatorics, and the number people get wrong

With `N` groups taken `k` at a time:

| quantity | formula | N=6, k=2 |
|---|---|---|
| splits | `C(N, k)` | **15** |
| times each group is held out | `C(N-1, k-1)` | 5 |
| complete backtest **paths** | `C(N, k) · k / N` | **5** |

!!! warning "The split count is not the path count"
    A caller who reads one for the other over-states their evidence by a factor
    of `N/k` — threefold in the example above. `distribution()` refuses a score
    list of the wrong length and names the factor in the message.

### A single path has no representation

`PathDistribution` **refuses fewer than two paths**:

```
InvariantViolationError: a CPCV path distribution needs at least 2 paths; got 1.
One out-of-sample number is a POINT ESTIMATE, which is the thing CPCV exists to
replace: skill.md 11 wants the distribution because PBO is computed from its
shape, and a single value has no shape.
```

And there is **no collapsing method** — no `.value`, no `.score`, no
`__float__`. The full surface is `{scores, horizon, embargo, path_count, median,
worst, quantile}`. `median`, `worst` and `quantile` are *order statistics* of a
distribution that remains available whole; none of them is "the" out-of-sample
result, because there is no such thing.

`worst` is there because `skill.md` §10 makes survival the master constraint, and
the median path is not the one that ruins you.

## Why plain k-fold is absent, and how that is proved

scikit-learn is in the lockfile as of ADR-0023, carrying `KFold`,
`StratifiedKFold`, `TimeSeriesSplit`, `GroupKFold` and `cross_val_score`.

**The likely leak was never that someone writes `KFold` in a diff.** It is:

- a **re-export** — `from sklearn.model_selection import KFold` in an `__init__`,
  after which the name is reachable from the validation package and looks like it
  belongs there; or
- a **parameter typed to accept an arbitrary splitter** — worse, because it never
  names what it admits and reads as flexibility. A `cv: Any` accepts `KFold()`
  exactly as readily as a `cv: BaseCrossValidator` does.

So the boundary is proved **two independent ways**, because one check can be
defeated by a shape nobody anticipated and two of different kinds have to be
defeated at once:

1. **AST walk** — no forbidden import or re-export anywhere in the package, and
   no public callable accepting an externally-typed splitter.
2. **Import-surface enumeration** — the package's *actual runtime bindings*,
   walked as the PyO3 boundary was at P8.1a, so a re-export is caught by the
   thing it creates rather than by the line that creates it.

Both are run against planted cases: a planted re-export is caught by name, and a
planted `cv: Any` parameter by shape. A third check asserts **scikit-learn is
installed**, so the boundary is being proved against a hazard that is actually
present rather than against its absence.

`shuffle`, `random_state`, `seed`, `rng` and `iid_bootstrap` are asserted absent
from the whole package — as parameters, as functions and as attributes.

## Walk-forward, hold-out, block bootstrap

**Walk-forward is chronological and shuffling is unrepresentable** — there is no
`shuffle` parameter to set to `False`. Rolling and anchored modes; every training
index precedes its test set, under any input shape.

**The hold-out is awkward to read early, by construction.** The indices are not a
field and not a property: `release()` is the only way to obtain them, it demands
a written rationale, and it returns the rationale alongside the indices so the
reason travels with whatever happens next.

```
InvariantViolationError: releasing a hold-out requires a written rationale.
skill.md 11: the hold-out is the one sample that has not been optimised against,
and it stops being that the moment it is read.
```

That is not a security boundary — nothing in Python is — it is a speed bump
exactly where the discipline needs one. The hold-out is also purged and
embargoed away from the development set, so a development run cannot see across
the boundary even before anyone reads it.

### The block length is derived, not defaulted

`skill.md` §10 asks for **block bootstrap to preserve autocorrelation**, and
§3 says why: returns are volatility-clustered, so an IID resample destroys the
structure that determines drawdown and risk of ruin — producing confidence
intervals that are too narrow, in the direction that flatters. **There is no IID
resampler in the API.**

`block_length_from_autocorrelation` takes the first lag at which the **measured**
sample autocorrelation falls below a configured threshold, and the returned
`BlockLength` carries both the threshold and the autocorrelation it was derived
at. A block length divorced from the series it was measured on is a magic number.

On the test fixture — a decaying series, threshold 0.2 — a decay of 0.99 yields a
**longer** block than a decay of 0.5: the derivation responds to the data rather
than to the caller. A series that never decorrelates is **reported**, not
truncated to whatever lag the sample happened to reach.

### Deterministic by enumeration, not by seeding

`skill.md` §17 requires all randomness seeded and a run twice bit-identical.
Rather than seed a generator, the bootstrap **enumerates**: resample `r` takes its
block starts from a fixed affine recurrence in `r`. No RNG, no seed to lose, no
call-order dependence — asking for fifty resamples gives the same first twenty as
asking for twenty, which a seeded generator would not.

**The cost, stated:** this is a *deterministic sample* of the resample space, not
a uniform random draw from it. For confidence intervals over a few hundred
resamples the difference is not material; for a claim about the tail of the
resample distribution itself it would be, and this is the wrong tool for that.

!!! danger "Corrected at P8.3b — the enumeration was capped at the series length"
    As shipped here, the block starts came from `start = (r·A + p·B) mod n`.
    That is affine in the resample index, so resample `r` was a **cyclic shift**
    of resample zero whenever `A mod n == 1` — true for `n = 20` and `n = 40`
    among many others. **500 resamples over 40 observations produced 40 distinct
    ones**, each repeated twelve or thirteen times, so every figure computed from
    the bootstrap claimed a resolution it did not have.

    The placement now runs through a SplitMix64 finalizer: still a pure function
    of `(r, p)`, still no RNG and no seed, and resample `r` is still the same
    sequence whenever it is asked for. Two regression tests in
    `tests/ml/test_resampling.py` assert the distinct count equals the requested
    count and that the resamples are not rotations of one layout. Every other
    property in this module held throughout, which is how the defect survived a
    milestone —
    [the full account is on the P8.3b page](reality_checks_and_stress.md#a-defect-found-and-corrected-in-m82s-block-bootstrap).

## The replication debate is live

`skill.md` Register entry 1: Hou, Xue & Zhang find most published factors fail to
replicate; Jensen, Kelly & Pedersen, under a hierarchical Bayesian treatment,
find most do. **The question is not settled**, and this page does not present it
as though it were.

What this package does is take the conservative side **by construction** — purge,
embargo, and a distribution rather than a point estimate — which is the right
posture whichever way the debate resolves: if most factors do replicate, nothing
here has cost more than some discarded candidates; if most do not, this is the
machinery that catches them.

## What is not here

**Sample weighting by uniqueness is P12's, not this milestone's.** `roadmap.md`
M8.2's task list (T1–T7) does not contain it; **P12.4 T2** does — *"training
(triple-barrier labels, uniqueness weights, sequential bootstrap)"* — and
`architecture.md` §7 places it in the **Training Pipeline**. Determined rather
than assumed, and not built.

**This package splits; it does not fit.** No model, no training, no
hyperparameter search.

**The scores are supplied, not computed.** Contract 2 makes `ml` a *lower* layer
than `backtesting`, so this package cannot import `ReferenceRun` and therefore
cannot express, at the type level, that a path's score came from the event-driven
engine rather than the vectorized screen. That is correct layering, not a gap:
P8.1d's `require_event_driven` is the seam, it lives on the backtesting side
where both types are visible, and **P8.3's gates are what must pass through it**.
Recorded so the next reader does not mistake the silence for an oversight.

## Benchmarks

Measured on Windows 10 / Python 3.13.7, this machine. **No budget is pinned.**

| what | mean |
|---|---|
| one purged 5-fold split over 5,000 observations | **9.4 ms** |
| CPCV C(10,2) = 45 splits over 5,000 observations | **223 ms** |
| 200 block-bootstrap resamples of 1,000 observations | **59 ms** |

## What is next

**P8.3 built** DSR, PBO and the t > 3.0 hurdle on the CPCV distribution above,
in `qrp/optimization/` — the layer that can see both the event-driven tier and
this package, which is where the provenance seam recorded above finally closes.
See [the gates page](statistical_gates.md) and
[the reality-check page](reality_checks_and_stress.md). The golden master now
covers DSR and PBO, as `architecture.md` §12.2 requires.
