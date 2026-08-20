# The go/no-go gates: t > 3.0, Deflated Sharpe, PBO

`roadmap.md` M8.3: *"no strategy/model advances without t > 3.0 **and**
acceptable DSR **and** acceptable PBO, all net-of-cost, always reporting the
distribution and trial count."* `architecture.md` §8.4 names the same three.

The package is **`qrp/optimization/`**, where `architecture.md` §4.14 puts the
trial counting: *"orchestrate walk-forward and parameter studies while counting
every trial (needed for DSR/PBO)"*. No contract amendment was needed;
`lint-imports` reports **9 kept, 0 broken**.

## The trial count is the whole thing

`architecture.md` §4.15 names the failure mode in two words: **silent multiple
testing.** `contributing.md` §9 item 6 names its arithmetic: omitting the trial
count **inflates** the Deflated Sharpe, because DSR deflates by the number of
configurations searched.

So the count is **not a parameter**, and there is no integer to pass:

- `TrialUniverse` has **no `count` field**. `count` is derived from the trials it
  holds.
- A trial enters only through `TrialLedger.evaluate`, which **computes** the
  Sharpe from a `NetReturnSeries` rather than accepting one.
- `NetReturnSeries` has one constructor, `net_of_cost`, which refuses anything
  that did not come from the event-driven engine. **Recording a trial requires
  having run one.**
- `seal()` takes no arguments. There is no `seal(first=…)`, no `seal(matching=…)`,
  and no `amend`, `delete` or `truncate` anywhere on the ledger.

`skill.md` §18 names the subtle version this is aimed at: *"counting only the
trials in the final experiment while ignoring the hundreds the adaptive loop
silently ran."* A caller who can pass the number can pass a flattering one, and
the flattering one is not a lie anyone has to tell out loud — it is the number
that felt like the real experiment.

!!! warning "What the hash chain detects, and what it does not"
    Each record's digest covers its content and its predecessor's, so **amending
    a trial, deleting one from the middle, reordering, or splicing two studies**
    all break the chain and are refused at construction.

    **Truncating the tail is not detected.** A chain of the first five of five
    hundred trials is internally consistent, and no hash can tell that five
    hundred were run. That limit is stated rather than papered over, and
    `tests/optimization/test_trials.py` asserts it — so a future change that
    appeared to fix it would break there and force this claim to be re-read.

    What defends against under-counting is not the chain: it is that recording
    happens on the **evaluation** path, so under-counting requires not
    evaluating.

### A repeated configuration is a repeated trial

An optimiser that evaluates the same point twice has searched twice. Treating the
second look as free is exactly the accounting §4.15 calls *silent*.

## t > 3.0 — cited, not chosen

Harvey, Liu & Zhu (2016), *"…and the Cross-Section of Expected Returns"*, *Review
of Financial Studies* 29(1): 5–68: *"a newly discovered factor needs to clear a
much higher hurdle, with a t-ratio greater than 3.0… we argue that most claimed
research findings in financial economics are likely false."*

`T_STATISTIC_HURDLE` is `Decimal("3.0")` and **there is no configuration path to
it** — no environment variable, no config key, no field on
`AcceptanceThresholds`. A number taken from a paper is not a knob; making it one
would mean the first uncomfortable candidate could lower it, and `skill.md` §14
forbids renegotiating a criterion after seeing the result it fails. The
comparison is strict, because the citation says *greater than*.

### What the extra unit of hurdle costs

`t = SR·√T`. Over 250 observations, the conventional t > 2.0 admits any
per-observation Sharpe above **0.126**; t > 3.0 requires **0.190** — half again
as much edge, from the same sample.

| sample | t > 2.0 admits SR above | t > 3.0 requires SR above |
|---|---|---|
| 60 | 0.258 | 0.387 |
| 250 | 0.126 | 0.190 |
| 1000 | 0.063 | 0.095 |
| 2500 | 0.040 | 0.060 |

Hou, Xue & Zhang put the consequence in counts: of 447 anomalies, 286 (64%) are
insignificant at the conventional 5% level, and *"imposing the cutoff t-value of
three raises the number of insignificance to 380 (85%)"*. The hurdle is not a
tightening at the margin. It rejects most of the published cross-section.

## The Deflated Sharpe Ratio

Bailey & López de Prado (2014), *Journal of Portfolio Management* 40(5): 94–107.
Two steps.

**One — what the best of `N` trials looks like when none of them has an edge:**

```
SR* = sqrt(V[SR_n]) * ( (1 - g) * Z^-1(1 - 1/N) + g * Z^-1(1 - 1/(N*e)) )
```

`g` is Euler–Mascheroni and `V[SR_n]` is the **variance across the trial
Sharpes** — which is why the deflation is not merely a function of `N`. Five
hundred nearly identical configurations searched less of the space than five very
different ones, and the correction says so.

**Two — the probability the observed Sharpe beats that**, corrected for skewness,
kurtosis and sample length:

```
DSR = Z( (SR - SR*) * sqrt(T - 1) / sqrt(1 - g3*SR + (g4 - 1)/4 * SR^2) )
```

`g4` is kurtosis **not in excess form** — a Gaussian sample gives 3, not 0.
Negative skew and fat tails both raise the denominator, which is the right
direction: `skill.md` §3 says financial returns have both, and a Gaussian Sharpe
overstates them.

At `N = 1` the expected maximum is exactly **zero** and the variance is never
consulted. With no selection there is no selection bias, and DSR reduces to the
Probabilistic Sharpe Ratio against a zero benchmark. That is what the expression
means, not a special case bolted on — evaluating the closed form at `N = 1` would
ask for `Z^-1(0)`.

### Assumptions, and where it stops being valid — `skill.md` Axiom 5

- **The trials are treated as independent draws.** They are not. A grid search
  over a smooth parameter surface produces highly correlated Sharpes, so the
  effective number of independent trials is smaller than `N` and DSR is
  **conservative** — it rejects too often, not too rarely. The safe direction,
  and still a misstatement.
- **The returns are IID within a trial.** They are not: volatility clustering and
  serial correlation inflate the raw Sharpe before deflation ever runs, and
  nothing here removes it.
- **The moments are estimated.** Kurtosis is a fourth moment and is extremely
  noisy at short `T`, so the correction it drives is noisy too. Below a few
  hundred observations the deflation carries real estimation error of its own.
- **Non-normality is corrected only to fourth order.** A sample with a handful of
  extreme observations is not in the regime where a skew/kurtosis correction
  recovers the right answer.
- **The null is a zero-Sharpe world.** It answers *"could this have come from
  nothing, given the search?"* — not *"will it persist?"* Register entry 2
  (McLean & Pontiff) is the separate question DSR is silent about.
- **It refuses rather than extrapolating.** Strong positive skew with low
  kurtosis drives the variance term negative, and the estimator raises instead of
  returning a probability from outside its own validity region.
- **It stops working entirely when the trial count is wrong.** Everything above
  is second-order next to that.

## PBO via CSCV

Bailey, Borwein, López de Prado & Zhu (2017), *Journal of Computational Finance*
20(4): 39–69. `skill.md` §11 in one line: **the probability that the in-sample
best is below-median out-of-sample.**

Given `N` configurations each scored on the same `S` CPCV paths: enumerate every
split of the paths into halves — `C(S, S/2)` of them — take the in-sample best,
find its out-of-sample rank, and count how often it lands at or below the median.

!!! note "The partition unit differs from the paper, and it matters"
    Bailey et al. partition the **observation** axis. This implementation
    partitions the **CPCV paths** from `qrp.ml.validation`, which are already
    purged and embargoed combinations of that axis. The paths overlap in the
    underlying data, so they are less independent than `S` disjoint calendar
    blocks, and PBO computed this way is correspondingly **less able to
    distinguish** a good selection procedure from a lucky one. It errs toward the
    middle rather than toward optimism. The alternative — re-partitioning raw
    observations here — would rebuild the purging machinery M8.2 already owns, in
    a package that must not own it.

**An undersized distribution is refused, not answered.** Fewer than four paths, or
an odd count, raises:

```
InvariantViolationError: CSCV needs an even number of paths, at least 4; got 2.
The partition is into two halves of equal size, and at two paths the only splits
are mirror images -- so PBO could take only the values 0, 1/2 and 1, which is
three outcomes wearing the shape of a probability.
```

The split count is reported alongside the value, because **the resolution is
`1 / C(S, S/2)`** — one sixth at four paths. A PBO read at more precision than it
has is over-read.

A configuration with a path distribution but no recorded trial is also refused:
otherwise the PBO and the trial count printed beside it would describe different
searches.

## Raw Sharpe cannot reach a verdict

`skill.md` §11: *"Report DSR, not raw Sharpe, for any strategy selected from many
trials."* A preference stated in a document is a preference. A preference with no
way to express the alternative is a guarantee.

`SharpeDiagnostic` has **no ordering, no `__bool__`, no `__float__`, no
`passes`, no `evaluate`**. `evaluate_gates` takes the three *metrics*, not the
diagnostic, so there is no signature through which an undeflated number reaches a
decision. The number is still reported — `DeflatedSharpe.observed_sharpe` carries
it, which is where `skill.md` §13's panel gets it. What is removed is the path.

`tests/architecture/test_raw_sharpe_cannot_decide.py` proves it by AST walk over
the package and by planted violation: a planted `def decide(sharpe:
SharpeDiagnostic) -> GoNoGo` is caught by name, a planted `GoNoGo.raw:
SharpeDiagnostic` field by shape.

## Provenance: what is enforced, and what is not

P8.2 reported a seam it could not close. Contract 2 puts `ml` *below*
`backtesting`, so `qrp.ml.validation` cannot import `ReferenceRun` and cannot say,
at the type level, that a score came from the event-driven engine rather than the
vectorized screen.

**`qrp.optimization` sits above both**, so it can. Stated precisely, because a
provenance claim that overreaches is worse than none:

| | |
|---|---|
| **Enforced** | `qrp.backtesting.screen` is imported nowhere in `qrp/optimization`, so the screen's result type has **no name here** to be passed under. `net_of_cost` — the only constructor of the series every metric reads — calls `require_event_driven`, which refuses it by `isinstance`. No screen type is reachable on the package's runtime surface. The realistic failure, someone running the fast screen because it is quick and handing the result to a gate, is closed. |
| **Not enforced** | A caller who hand-constructs a `NetReturnSeries` from invented numbers. Python has no way to prevent that. |

The difference from a provenance *flag* is the point: there is no boolean to set
and no `trusted=True`, so forging provenance means forging the data — at which
point the golden master and the trial chain are the defences, not the type
system. A flag the consumer sets is not provenance.

## The verdict: all three, or no advance

`GoNoGo` has four fields — three outcomes and the trial universe. `advances` is a
**property** computing `all(...)`. There is no `force`, no `waive`, no `override`,
no partial-pass state, and no setter. The type cannot represent a partial pass, so
no caller can construct one.

`skill.md` §14: *"The system's rules are law. Discretionary overrides are
forbidden except via the pre-defined kill switch."* An override on a promotion
gate is not a kill switch; it is the opposite one.

Each outcome carries what was observed, what it was compared to, and **where the
level came from** — a gate that reports only pass or fail gets argued with.

The package produces a verdict and **stops**. It writes nothing, promotes nothing,
and moves no registry alias; `governance.md` §9 makes promotion to live capital
non-delegable, and P11/P12 own what happens next, in front of a human.

## The two thresholds awaiting the Founder

`governance.md` §9 makes promotion non-delegable, and an invented acceptance level
is a promotion decision wearing a constant's clothing. So:

| what | status |
|---|---|
| the t-statistic hurdle | **decided** — 3.0, Harvey, Liu & Zhu (2016). Not configurable. |
| `deflated_sharpe_minimum` | **awaiting the Founder** — a probability in `(0, 1)`. Not a Sharpe ratio. |
| `backtest_overfitting_maximum` | **awaiting the Founder** — a PBO ceiling in `[0, 1)`. |

**Neither value is set anywhere in this repository.** There is no entry in
`config/`, no constant, and no placeholder — unlike `config/risk/baseline.yaml`,
which carries placeholders so the platform can be exercised end to end. Nothing
calls these gates yet; the first caller is P11's promotion path, and recording a
number now would put one in the tree that a later reader could mistake for a
decision. `AcceptanceThresholds` has no defaults, so an unspecified level fails at
construction, and each level requires a written `basis` that is refused when
blank.

## What is not here

**Persistence.** M8.3 T7 requires the trial count to be recorded in an immutable
`validation_history` row. **That table does not exist** — `migrations/` holds one
file — and creating it is a stored-data schema change, which `governance.md` §4.2
makes Tier 3 regardless of line count.

!!! danger "A trial count does not survive its process today"
    `TrialLedger` is in memory and study-scoped. **`roadmap.md` M8.3's acceptance
    criterion is therefore not fully met** until
    [ADR-0032](adr/0032-validation-history-trial-count-persistence.md) is ratified
    and the migration written. The counter was built to the interface a persisted
    store would serve — the count derived from rows, the six-field record, the
    no-subset seal — so adding persistence is a backing change, not a redesign.

**White's Reality Check, Hansen's SPA, Monte Carlo and stress scenarios** were
P8.3b and now live beside these gates — see
[Reality checks, Monte Carlo and stress](reality_checks_and_stress.md). They
consume this package's trial universe as their multiple-testing input, and
refuse a return matrix that describes a different search.

**No LLM appears anywhere in this path** — `skill.md` Axiom 6, `tech_stack.md`
§3.9 Prohibited. Not in the computation, not in the verdict, and not in the
explanation of one.

## The replication debate is live

`skill.md` Register entry 1: Hou, Xue & Zhang find most published factors fail to
replicate; Jensen, Kelly & Pedersen, under a hierarchical Bayesian treatment, find
the majority do, and AQR calls the crisis *"overdone"*. **The question is not
settled.**

This package takes the conservative side **as a stance, not as a finding** —
demand t ≥ 3, deflate by the search, and measure the selection procedure rather
than the strategy. That is the right posture whichever way the debate resolves:
if most factors do replicate, this machinery has cost some discarded candidates;
if most do not, it is what catches them.

## Benchmarks

Measured on **Windows 10 / Python 3.13.7, this machine**. **No budget is pinned** —
`scripts/check_performance_budgets.py` refuses cross-machine comparison and no CI
run has ever executed.

Invocation: `uv run pytest tests/optimization/test_benchmarks.py --benchmark-only`.

| what | mean |
|---|---|
| recording a 500-trial study, 250 observations each | **379 ms** |
| deflating one Sharpe against a 500-trial universe | **0.32 ms** |
| PBO over 8 paths, 5 configurations — `C(8, 4) = 70` splits | **1.25 ms** |
| PBO over 12 paths, 5 configurations — `C(12, 6) = 924` splits | **20.7 ms** |

The study figure is dominated by the 500 Sharpe computations at exact decimal
precision, not by the chaining: it is 0.76 ms per trial, which is the cost of
counting honestly and is paid once per evaluation that was going to happen anyway.

PBO is the one to watch: `C(S, S/2)` grows fast, and sixteen paths is 12,870
splits.

## The golden master covers these gates

`architecture.md` §12.2 requires the locked reference to cover *net EV / DSR /
PBO*. P8.3b added the last two, in `qrp.optimization.reference` rather than in
`qrp/backtesting/golden.py` — contract 2 forbids that module from importing this
layer. See [the sequel page](reality_checks_and_stress.md#the-golden-master-now-covers-dsr-and-pbo)
for the old and new digests and why the change was expected.

## What is next

**P12.1** starts the learning arc. It inherits the trial ledger as its
multiple-testing input: `skill.md` §18's anti-pattern — *"counting only the
trials in the final experiment while ignoring the hundreds the adaptive loop
silently ran"* — is aimed at exactly that loop, and §18 principle 4 says learning
does not exempt a candidate from the t ≥ 3.0 hurdle or the trial-count
accounting.
