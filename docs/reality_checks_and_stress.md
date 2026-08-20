# Reality checks, Monte Carlo and stress

`roadmap.md` M8.3's second half: White's Reality Check, Hansen's SPA, Monte Carlo
over the block bootstrap, and stress scenarios. Everything here lives in
`qrp/optimization/` beside the go/no-go gates, for the reason
[the gates page](statistical_gates.md) gives — it is the one layer that can see
both the event-driven tier and the CPCV machinery at once.

!!! danger "Read this before reading a stress number"
    **This repository holds no market data for 1987, 1998, 2008 or 2020**, and
    under [ADR-0030](adr/0030-zero-expenditure-until-profitability.md)'s
    zero-expenditure constraint it is not going to acquire any soon. The four
    crises are present as **scenario definitions** — dates, description, what a
    replay would need — and the mechanism is exercised against **committed
    synthetic fixtures**.

    Every fixture is labelled `provenance: "fixture"`, and
    `require_historical()` refuses to let one be reported as a replay. Nothing
    in this repository has ever measured a real crisis.

## Reality Check and SPA

`skill.md` §11 names both, and states the preference:

| | centring | studentised | `skill.md` §11 |
|---|---|---|---|
| **White (2000)** | every configuration at its own mean | no (see below) | the baseline |
| **Hansen (2005)** | poor configurations at **zero** | yes | *"less sensitive to inclusion of poor models — less conservative, **generally preferred**"* |

**Why SPA is preferred, in one paragraph** — so nobody has to find the paper.
The Reality Check centres every configuration's bootstrap distribution at its own
sample mean, so a configuration that lost money in every period still contributes
a large positive deviation to the bootstrapped maximum. Its null distribution is
inflated by models nobody would ever have selected, the p-value comes out too
large, and the test fails to reject edges that are real. SPA sets the centring to
zero for configurations too far below the benchmark to plausibly be the best, so
irrelevant models stop shifting the null.

### Measured, not asserted

Two real configurations, then the same two plus one that loses money in every
period, then two such, then three. Same data, same bootstrap, same benchmark:

```
                RC p-value    SPA p-value   re-centred
two real          0.730          0.730          0
+1 hopeless       0.825          0.730          1
+2 hopeless       0.870          0.730          2
+3 hopeless       0.905          0.730          3
```

The Reality Check drifts toward one with each irrelevant model added. SPA does
not move at all. That is the whole preference, and
`tests/optimization/test_reality.py` asserts both directions — including that the
p-values are strictly inside `(0, 1)`, because a comparison of two saturated
zeros passes while measuring nothing.

### A stated deviation from White

Both statistics are computed **studentised**, on the same bootstrap resamples, so
the only thing differing between them is the centring vector. White's `V̄` is not
studentised; this implementation's Reality Check is therefore Hansen's `l = 0`
case rather than White's original.

### The correction is over the whole universe

Both tests take a `TrialUniverse` and refuse a return matrix that does not match
it. `aligned_returns()` requires that:

- every configuration the ledger recorded is present, and **no extras**;
- the universe does not repeat a configuration name (a matrix keyed by name
  cannot represent two different series under one);
- **each supplied series re-scores to the Sharpe the ledger recorded** — exact
  decimal equality, no tolerance;
- the series and the benchmark all share one length.

!!! warning "This is the load-bearing check"
    A multiple-testing correction computed over a hand-picked subset is not a
    correction. It is `architecture.md` §4.15's *silent multiple testing*
    arriving through the matrix instead of through the count, and it looks
    exactly like a legitimate result.

## A defect found and corrected in M8.2's block bootstrap

P8.3b's first measurement of Reality Check against SPA returned **identical
p-values on every fixture**. That looked like a design problem — evidence that
studentising the Reality Check had removed the effect the comparison exists to
show. It was not.

`BlockBootstrap` placed block starts with `start = (r·A + p·B) mod n`. Because
that is affine in the resample index `r`, resample `r` was a **cyclic shift** of
resample zero whenever `A mod n == 1` — which holds for `n = 20` and `n = 40`
among many others. Measured:

```
                            before        after
n=40, 200 requested     40 distinct   200 distinct
n=40, 500 requested     40 distinct   500 distinct
n=20, 500 requested     20 distinct   500 distinct
every resample a rotation of one layout:  yes  ->  no
```

**Every figure computed from the bootstrap claimed a resolution it did not
have.** A p-value reported over 500 resamples rested on 40; a ruin probability
said to resolve to 1/500 resolved to 1/40. The module's own comment claimed the
enumeration *"covers the index space rather than a corner of it"*, which
measurement contradicted.

The placement now runs through a SplitMix64 finalizer — still a pure function,
still no RNG, still no seed, and resample `r` is still the same sequence whenever
it is asked for. `tests/ml/test_resampling.py` carries two regression tests: one
asserting the distinct count equals the requested count, one asserting the
resamples are not rotations of a single layout. Every other property in that
module held throughout the defect, which is why it survived a milestone.

`RealityCheckResult` now reports `distinct_resamples` alongside `resamples`, so
the same masking cannot happen silently again.

## Monte Carlo: drawdown and ruin as distributions

`skill.md` §10: *"simulate return paths (block bootstrap to preserve
autocorrelation) to build drawdown and risk-of-ruin distributions rather than
trusting a single historical path"*, and **Risk of Ruin is the master
constraint**.

A single-path estimate is **unconstructible**. `SimulatedPaths`,
`DrawdownDistribution` and `RuinDistribution` each refuse fewer than two paths,
none has a `__float__` or a `.value`, and what they expose are order statistics
of a distribution that stays available whole.

```
InvariantViolationError: a risk-of-ruin estimate needs at least 2 paths; got 1.
skill.md 10 makes ruin the MASTER constraint, and a one-path estimate of it is a
coin flip reported to three decimal places: it can only ever say zero or one.
```

**Ruin is declared on ever touching the threshold**, not on ending below it. A
book that hit the level in month three and recovered by month twelve was closed
in month three. Equity is floored at zero, because a book trading on capital it
does not have is the arithmetic that makes a ruin probability look survivable.

**There is no seed.** What identifies a run is `source_digest` — a SHA-256 over
the input series — together with the block length and the path count. Those three
reproduce it exactly, on any machine, under any hash seed.

### The panel, and every metric's blind spot

`PanelMetric` requires a `blind_spot` and refuses a blank one: a metric cannot
enter a report without the caveat that belongs to it.

| metric | blind spot |
|---|---|
| max drawdown (worst path) | depth only, and a single worst event |
| max drawdown (median path) | the typical experience, not the one that closes a fund |
| Ulcer Index (median path) | backward-looking |
| MAR | single worst event, window-sensitive |
| risk of ruin | resolution is `1/paths`; a zero means *below that* |
| longest underwater (bars) | duration only |
| unsurprising-underwater floor | **not a threshold** — see below |

!!! note "Calmar is deliberately absent"
    `skill.md` §13 defines it over a ≈3-year window, and a bootstrapped path has
    no calendar to take three years from. **MAR is reported instead** — §13's own
    description is *"similar to Calmar, longer window"* — annualised by a required
    `PeriodsPerYear`, because a daily series and a five-minute series annualise by
    factors more than twenty apart and defaulting to 252 would assume one of them.

### The underwater heuristic is a floor, never a threshold

`unsurprising_underwater_bars()` implements `1/S²`. `skill.md`'s own appendix
flags it: *"a Brownian-approximation rule of thumb, not a theorem for real
(fat-tailed, autocorrelated) return streams"* — the Magdon-Ismail et al. (2004)
closed form assumes Brownian motion, and Challet (2015) finds that in leptokurtic
markets drawdown-duration estimators imply a **lower** effective Sharpe.

Real underwater runs therefore go **longer** than this says, not shorter. Read it
as: a drawdown shorter than this is not evidence of anything. **Nothing in this
package compares a measured duration to it**, and the panel entry says
`NOT A THRESHOLD` in those words.

## Stress testing

### The four crises, as definitions

`skill.md` §10 names 1987, 1998, 2008 and 2020. `HISTORICAL_CRISES` carries each
one's window and what makes it a stress case — Black Monday's gap risk, LTCM for
`skill.md` §4's correlations-toward-one, 2008 for financing and borrow, 2020 for
an intraday-liquidity assumption failing outright.

**No returns are attached, and none can be.** See the warning at the top of this
page.

### The fixture boundary

`ScenarioReturns` carries a required `Provenance` — `HISTORICAL` or `FIXTURE` —
and a required non-blank `source`. `load_scenarios()` refuses a file whose
provenance string is not one of the two; there is no default and no inference, so
an unrecognised marker cannot resolve to *probably real*.

```
InvariantViolationError: the scenario 'black-monday-1987' is marked 'fixture' and
cannot be reported as a historical replay. skill.md 10 asks for 1987, 1998, 2008
and 2020 to be REPLAYED; this repository holds no market data for any of them,
and a synthesised series labelled with a crisis date produces a number that looks
like evidence and is not.
```

`require_historical()` is deliberately shaped like
`require_event_driven()` from P8.1d. The two guard the same class of error: a
cheaper stand-in acquiring the authority of the expensive thing it stands in for.

`StressVerdict.fixture_backed` lists every scenario whose figures came from a
fixture. **Today that is all of them.**

### The correlation shock

`skill.md` §4: *"correlations rise toward 1 in crises — the diversification you
counted on disappears exactly when you need it."* `correlation_shock()` blends
each series toward the cross-sectional mean:

```
r'[k,t] = (1 - λ)·r[k,t] + λ·mean over k of r[·,t]
```

At `λ = 1` every name carries the identical series and the book is one position
wearing many tickers. `λ` is required, with no default, because the severity of a
stress test is the whole content of the test.

This is a shock **applied to a book**, not an estimate of a correlation matrix.
`skill.md` §10 says not to rely on estimated covariance in the tail, and deriving
one here in order to shock it would do exactly that.

### The tail is EVT, reused

`scenario_tail()` delegates to `qrp.risk.evt.fit_generalised_pareto` — the
Generalised Pareto fit by probability-weighted moments that P7.1a built. **There
is no second estimator**, and its refusals on a sample too short or too
degenerate to fit are the honest outcome rather than something to route around.

### The verdict is a verdict

A book destroyed by a scenario produces `withstood=False` with the figures that
say why. **Nothing raises on a bad outcome**: a stress test that throws under
stress has told the operator nothing they can act on.

`StressVerdict` is all-or-nothing over its scenarios, with no `force`, no
`waive`, no partial-pass state and no setter on `withstands` — the same shape as
`GoNoGo`.

## Thresholds awaiting the Founder

`governance.md` §9 makes production safety non-delegable. Every level below is
**required with no default**, and each carries a written `basis` refused when
blank. **No value is set anywhere in this repository** outside the test suite,
which labels its own as fixtures.

| what | status |
|---|---|
| `StressTolerance.max_conditional_loss` | awaiting the Founder |
| `StressTolerance.max_ruin_probability` | awaiting the Founder |
| `RuinThreshold.fraction` — what counts as unrecoverable | awaiting the Founder |
| `Leverage` used in a stress run | awaiting the Founder |
| `ShockIntensity` for a constructed shock | awaiting the Founder |
| the DSR and PBO acceptance levels | awaiting the Founder (see [the gates page](statistical_gates.md)) |
| the t-hurdle | **decided** — 3.0, Harvey, Liu & Zhu (2016), not configurable |

## The golden master now covers DSR and PBO

`architecture.md` §12.2 requires *"a locked reference backtest whose net EV / DSR
/ PBO must reproduce bit-for-bit"*. P8.1d pinned the first; P8.3b adds the other
two.

They **cannot** live in `qrp/backtesting/golden.py`: contract 2 places
`optimization` above `backtesting`, so that module may not import the layer that
owns the deflation. `qrp.optimization.reference.extended_canonical()` composes the
two halves instead — P8.1d's canonical form unchanged, followed by a versioned
statistics block whose first line is the base run's own digest. A cost-model drift
moves both; a deflation drift moves only the statistics lines, and the readable
diff says which.

| | digest |
|---|---|
| P8.1d (net EV only) | `d452388b7ead9ad9c8b0130438de0918c8ee74eb5ea2172537f27f5d26289575` |
| P8.3b (net EV + DSR + PBO) | `4993ee190d7d0162cf99c55a4725429a9b3ef70cc40192bea75d4677f0934324` |

Verified across three `PYTHONHASHSEED` values in separate subprocesses. The old
digest changing is expected and correct: the reference now covers more.

## Benchmarks

Measured on **Windows 10 / Python 3.13.7, this machine. No budget is pinned** —
`scripts/check_performance_budgets.py` refuses cross-machine comparison and no CI
run has ever executed. Invocation:
`uv run pytest tests/optimization/test_benchmarks.py --benchmark-only`.

| what | mean |
|---|---|
| the series-consistency check, 20 configurations × 250 periods | **29.3 ms** |
| Reality Check, 20 configurations × 250 periods × 500 resamples | **210 ms** |
| SPA, same inputs | **204 ms** |
| Monte Carlo, 1000 paths over 250 observations | **95.6 ms** |
| drawdown + ruin over those 1000 paths | **821 ms** |

The drawdown and ruin pass dominates: it compounds 250,000 exact-decimal returns
and walks each curve twice. That is the cost of doing survival arithmetic without
floats, and it is paid once per stress run rather than per trial.

## What P12 inherits

**`TrialUniverse` is the multiple-testing input.** `skill.md` §18's warning —
*"counting only the trials in the final experiment while ignoring the hundreds
the adaptive loop silently ran"* — is aimed squarely at the learning loop. The
ledger already refuses a caller-supplied count and already refuses a return matrix
that describes a different search; P12's loop must record into it rather than
beside it.

**`skill.md` §18 principle 4**: *"Learning does not exempt a candidate from the
t ≥ 3.0 hurdle or the trial-count accounting."* The gates are built, structural,
and take no `force`.

**The block bootstrap is now sound**, which matters more for P12 than for P8: a
learning loop that resamples its own history was, until this milestone, doing so
over `n` rotations of one layout.

**`validation_history` still does not exist.** A trial count does not survive its
process, and
[ADR-0032](adr/0032-validation-history-trial-count-persistence.md) is `Proposed`.
P12's loop is the first thing that would genuinely need it, because a loop's
trials are exactly the ones that get forgotten between runs.
