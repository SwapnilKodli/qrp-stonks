# Parsimonious baselines, and the condition they make enforceable

`roadmap.md` P12.4 T3 and M-BASELINE.1. Ridge, Lasso and Elastic Net over the
existing feature and label machinery — and the comparison that makes `skill.md`
§6 mechanical rather than conventional.

## Why this is load-bearing

`skill.md` §6 makes complex ML **conditional on beating a parsimonious
baseline**. Before this milestone, `grep` for `Ridge|Lasso|ElasticNet|LinearRegression`
across `qrp/ml` and `qrp/strategies` returned **nothing**. The condition was a
sentence in a constitution with no code behind it — the *conventional versus
mechanical* distinction `governance.md` §8.0 is built on.

§6 also warns that in low signal-to-noise settings a regularized linear model
frequently **is** the best model rather than a strawman. So these are **built to
win**: the same uniqueness weighting, the same purged splitting and the same
determinism discipline any candidate gets. A baseline handicapped to lose proves
nothing about the model that beats it, and the tests assert coefficient recovery
rather than mere execution.

## What is structural

| Guarantee | How |
|---|---|
| No plain split in selection | Splits come from M8.2's splitters. `Split` makes `horizon` and `embargo` mandatory and `LabelHorizon` refuses zero, so a split that purged nothing is unrepresentable |
| No sklearn splitter | A test pins the sklearn import set to exactly `{Ridge, Lasso, ElasticNet}` — `KFold` and `train_test_split` shuffle and do not purge |
| No hand-built split | A test asserts the module constructs no `Split` of its own |
| Deterministic | Ridge pinned to the `svd` solver, coordinate descent to `cyclic` selection, `random_state`, `max_iter` and `tol` all fixed — proved by hashed coefficients, not asserted |
| Weights applied | `weighted` is derived from whether weights were supplied, and the test asserts the weighted fit **differs** rather than that weights were accepted |
| Coefficients readable | Named in feature order; an unnamed coefficient is refused |

### The float boundary, stated rather than hidden

`CLAUDE.md` makes `Decimal` the house arithmetic. A least-squares fit is float64
and no wrapping changes that, so the boundary is explicit: inputs convert once on
the way in, coefficients convert back through `Decimal(repr(value))`. What that
buys is a coefficient equal to itself across a round-trip. What it does **not**
buy is exactness in the fit, and claiming otherwise would be worse than saying so.

Determinism is therefore *within a machine*. Two runs on the same host with the
same data give byte-identical coefficients; a different BLAS could differ in the
last places, the same bound `docs/performance.md` records for budgets.

### The typing boundary, and what widening it cost

`mypy.ini` waives `--strict` for SciPy and scikit-learn because neither ships a
`py.typed` marker. That waiver rested on a containment claim naming exactly one
package — *"confined to `qrp/portfolio`"* — and this module made it false. The
containment gate fired on the import, which is the gate doing its job.

The Founder widened the scope to name both packages. A widened containment claim
is a weaker one, so the invariant the claim was always standing in for is now
stated and checked directly rather than inferred from a package count:

> **No untyped numerical type reaches a public surface.**

That is the property callers actually depend on. An estimator is constructed,
fitted, read and discarded inside a function body; `FittedBaseline` carries
`Decimal`, `str`, `int` and `bool` and nothing else. Nobody outside this module
ever holds an object mypy could not analyse, so `--strict` stays meaningful along
every call path that reaches here — which is what the containment claim was for.

Two gates hold it and neither subsumes the other.
`tests/portfolio/test_boundary_coverage.py` bounds **which** packages may import
the untyped stack. `tests/architecture/test_untyped_numerics_stay_off_surfaces.py`
bounds **what may escape one**, across parameter and return annotations,
postponed string annotations, dataclass fields, aliased module imports, and
public aliases such as `Estimator = Ridge` — the last of which would otherwise
let a package annotate against an untyped type while importing nothing confined
itself. It is observed firing on each, and observed *not* firing on in-body use,
which is the usage the waiver exists to permit.

## The searches are UNCOUNTED. Here is what that costs.

`roadmap.md` P12.4 U1.3 required every fit to increment P8.3a's trial ledger.
**It does not, and cannot today.** The chain is closed at every link:

```
TrialLedger.evaluate(configuration, series: NetReturnSeries)   <- only appending method
NetReturnSeries                                                <- only net_of_cost constructs one
net_of_cost(gross, run, capital) -> require_event_driven(run)  <- demands a ReferenceRun
ReferenceEvent(...)                                            <- constructed ONLY in
                                                                  qrp/backtesting/golden.py
```

And that last link is **enforced, not conventional**:
`tests/architecture/test_raw_sharpe_cannot_decide.py::test_every_series_constructor_passes_through_the_provenance_seam`
is a standing gate — *"The check lives in one place so it cannot be bypassed by
adding a second place."*

So counting a Ridge fit at one alpha requires first replaying that candidate
through the event-driven tier, and **nothing turns a model's predictions into an
event stream**. See [The signals-to-backtest pipeline](signals_to_backtest.md).

### What it costs, plainly

`architecture.md` §4.15 calls an uncounted hyperparameter search **silent
multiple testing**. A selection over 3 strengths × 3 folds performs 10 fits; the
Deflated Sharpe of anything derived from it should deflate by a trial count that
includes them, and cannot, because they were never recorded.

**It is tolerable here for exactly one reason:** nothing downstream can consume a
baseline's result as a validated finding. The module produces no
`NetReturnSeries`, writes no ledger entry, and reaches no `GoNoGo`. The fold
score is weighted mean squared error — a *predictive* metric with no threshold,
which nothing in `qrp.optimization.gates` accepts.

**The moment a path to any of those exists, this stops being sufficient** and the
search must actually be counted.

### Why the mark is a type, not a note

`UncountedSearch` is a mandatory field on every `Selection`. There is
deliberately **no counted variant**, so it cannot be set to say the search *was*
counted — a boolean there would be the consumer-set flag M-BASELINE.1 forbids.

```python
Selection(
    chosen=...,
    scores=(...),
    splitter="PurgedKFold",
    folds=3,
    search=UncountedSearch(fits=10, candidates=3, reason="..."),  # no default
)
```

`tests/architecture/test_baseline_search_is_marked_uncounted.py` makes it
undroppable: any type holding a bare `FittedBaseline` must carry the mark
alongside it. Holding a whole `Selection` is sufficient, because a `Selection`
brings the mark with it.

!!! note "The gate found its own first draft wrong"
    Scoped to `Selection`, it flagged `BaselineComparison` — which holds a
    `Selection` and is therefore correct. Demanding a second copy of the mark
    would put one fact in two places that can disagree. What actually loses the
    mark is a type that keeps the **model** and discards the **search**, and a
    bare `FittedBaseline` field is exactly that shape.

## The comparison

`qrp/optimization/baseline_comparison.py`. It lives there because contract 5
forces it: the baseline is `ml`, the cost model and event tier are
`backtesting`, `NetReturnSeries` is `optimization` — and `optimization` is the
innermost layer that can name all three in one signature.

| Requirement | Enforced by |
|---|---|
| **Net-of-cost** | both sides are `NetReturnSeries`; a gross one of that type cannot exist |
| **Out-of-sample** | the `Split` it was measured on is mandatory, and must match the series length |
| **Comparable** | two series of different lengths are refused — *"a plausible number from an incorrect pairing"* |
| **The margin is the Founder's** | `BeatMargin` has no default and refuses a blank basis |
| **No override** | `beats` is a property over the evidence, like `GoNoGo.advances` — no field, no `force`, no `waive` |

### The margin awaits a signature

`governance.md` §9 makes promotion non-delegable, so **how much better** a model
must be is the Founder's decision. `BeatMargin` therefore has **no default**;
every construction supplies a value and a non-blank basis, exactly as
`AcceptanceThresholds` does for the DSR and PBO levels at P7.1a. The value in use
today is a caller-supplied placeholder, and its basis says so.

### The residual, stated precisely

M-BASELINE.1 U2.1 asked where the guarantee holds at the type level and for the
residual if it does not hold everywhere.

**It holds** for every type that *stores* a model result: `ComparedResult`
requires its comparison with no default, and
`tests/architecture/test_baseline_comparison_is_required.py` refuses any class
carrying a `NetReturnSeries` without a `BaselineComparison`.

**It does not hold** for a result computed and printed in a single expression as
a bare `Decimal`. No type system reaches that, and no layer order prevents it.
The gate sees declared fields on classes; arithmetic performed and discarded is
outside both halves. That bound is named here rather than papered over, because
a guarantee overclaimed is the defect this repository keeps finding.

## Running one

```python
from qrp.ml.baselines import BaselineFamily, RegularisationGrid, select
from qrp.ml.validation.splitters import PurgedKFold, LabelHorizon, Embargo

grid = RegularisationGrid(strengths=(D("0.01"), D("0.1"), D(1)), l1_ratios=(D("0.5"),))
cv = PurgedKFold(folds=3, horizon=LabelHorizon(5), embargo=Embargo(D("0.01")))
chosen = select(BaselineFamily.LASSO, features, labels, names, grid, cv)
```

```
ridge coefficients: [('momentum', '0.39958084386409876'),
                     ('value',    '-0.19957025676055207'),
                     ('flag',     '-0.000020614236191837535')]
selected strength: 0.01   splitter: PurgedKFold   folds: 3
uncounted mark: 10 fits over 3 candidates
```

The true coefficients were `0.4` and `-0.2`, with the third feature irrelevant —
recovered, which is what *built to win* means in practice.
