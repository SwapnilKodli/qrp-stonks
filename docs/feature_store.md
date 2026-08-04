# The feature store

`qrp/features/` implements `FeaturePort` (`ROADMAP.md` P4.1). It computes
point-in-time features with **structural** offline/online parity, a mandatory
`asof` on every path, and causal transforms.

Three invariants govern it. Each is made structural where that was possible, and
where it was not, this document says so.

---

## 1. Parity is a property of the call graph, not of a test

`ARCHITECTURE.md` §7 requires offline and online features to be computed from the
same transformation code. The defect it exists to prevent is **train/serve
skew** — a model trained on one computation and served another — and its
signature is that *nothing fails*. The backtest is clean. Validation passes. The
discrepancy shows up only as unexplained live underperformance, by which point
capital is behind it.

A test that offline and online agree proves they agree **today, on the inputs
tested**. That is worth having and it is not the guarantee. The guarantee is that
the second path cannot be written:

| Mechanism | Where | What it prevents |
|---|---|---|
| `FeatureDefinition` has exactly **one** `transform` field | `registry.py` | A feature *holding* two implementations |
| `parity.execute` is the **only** call site of `definition.transform` | `parity.py` | A second computation path elsewhere in the package |
| `execute` accepts `ExecutionContext` and **never reads it** | `parity.py` | Branching offline vs online inside the computation |
| Registration rejects `online_transform`, `serving_transform`, … | `registry.py` | A second implementation attached by subclassing |

The third row is the load-bearing one, and it is why the context is passed at
all rather than omitted. An execution path that *takes* the context and provably
ignores it is checkable — `tests/features/test_parity.py` walks the AST of
`execute` and asserts `context` is never loaded. A path that never sees the
context looks identical to one nobody has written yet.

**The cache cannot break parity** because `CacheKey` covers every input to the
computation: feature key, definition fingerprint, instrument and `asof`. A hit
and a miss answer the same question. Parity is asserted under cold cache, warm
cache and post-eviction.

**The one door the code path cannot close** is configuration. A different
`fracdiff_order` in `config/env/live.yaml` than in `paper.yaml` is train/serve
skew arriving by another route, which is why those two files carry identical
`features:` blocks and say so in a comment.

---

## 2. `available_ts` propagation: the maximum, always

A feature is knowable only once its **last** contributing input is knowable. Two
maxima compose, both computed centrally in `parity.propagate_available_ts` rather
than by each transform — one implementation to get right, and no way for a
transform author to forget it.

**Across inputs.** A feature reading a price and a filing is knowable only once
both are, so the row-wise value is the maximum across the declared inputs'
knowability columns.

**Across the window.** A transform with `window=K` at row *t* reads rows
*t−K+1 … t*, so its output is knowable only once the latest of those is — a
**trailing rolling maximum** of length `K`.

The rolling maximum is not defensive padding. `available_ts` is **not
monotonic**: prices arrive in order, news does not (`qrp/intelligence/news/`
stamps receipt time, having no authoritative anchor). Taking the current row's
value alone would understate knowability whenever a late-arriving input sits
earlier in the time axis — and understating knowability *is* look-ahead.

Inputs are **declared**, not inferred, precisely so the maximum covers exactly
them. An undeclared input would be silently excluded, and the feature would
claim to be knowable earlier than it was.

### The guard is reused, not rebuilt

`parity.execute` calls **M2.2's** `assert_knowable_at`; `store` calls M2.2's
`filter_to_knowable`. Neither defines its own, and a test asserts they do not.
ADR-0013's argument is that one implementation of a leakage check is the only
safe number: a second that disagreed about `<` versus `<=` would not raise, it
would silently admit one extra row.

Storage **filters**; the boundary **asserts**. Both run, deliberately — the
filter is the contract of a point-in-time read, and the assertion catches an
input that arrived from somewhere other than that reader.

The guard runs **before** the transform, never after. A windowed transform that
has already seen an unknowable row has contaminated every value in that window;
trimming the output would hide that rather than prevent it.

---

## 3. Causality, transform by transform

> **The rule:** no window extends past the row it transforms.

Every `FeatureDefinition` carries a written `causality` argument as a *required
field*, at least 40 characters. "Causal" is rejected. A transform whose author
cannot say in a sentence why it does not see the future has not established that
it does not.

### Fractional differentiation — `transforms/fracdiff.py`

`skill.md` §3 asks for it because the usual choice is false: integer differencing
makes a price series stationary and **erases its memory**; raw prices keep the
memory and are non-stationary. Fractional differencing with 0 < *d* < 1 sits
between.

The transform is a weighted sum over the current and preceding values, with
weights from the binomial expansion of (1 − B)^*d* via the recursion
*w*₀ = 1, *w*ₖ = −*w*ₖ₋₁(*d* − *k* + 1)/*k*.

**The causality argument.** The window at row *t* is [*t*−K, *t*]. It **ends at
*t***. Appending rows after *t* cannot change the value — asserted directly.

Note what is *not* claimed: the window is **not** shifted off the current row.
That is the difference from M2.2's `TrailingDeviationRule`, and the distinction
is what the window is *for*. A band **judges** a row, so including that row lets
it justify itself. Fractional differentiation **transforms** a row; *w*₀*X*ₜ is
the point of the operation, and excluding it would compute a different function,
not a safer one. **Both are causal; only one is shifted.**

**The weights are not fitted.** They come from *d* and the threshold alone, by
closed-form recursion from no data at all, so they carry no information from any
observation and cannot leak.

**The threshold default was measured, not inherited.** 1e-5 is conventional:

| *d* | τ | window | memory retained |
|---|---|---|---|
| 0.2 | 1e-5 | 3382 | 0.4538 |
| 0.2 | 1e-4 | 497 | 0.4292 |
| 0.4 | 1e-5 | 1458 | 0.4907 |
| 0.4 | 1e-4 | 282 | 0.4818 |
| 0.8 | 1e-5 | 228 | 0.4993 |
| 0.8 | 1e-4 | 64 | 0.4980 |

At *d*=0.4 the tighter threshold buys **1.8% more retained memory for a
five-fold longer window** — and the window is dead history, during which the
feature is null. The default is **1e-4**, configurable in `features:`.

**A stated gap.** `select_order` does *not* run an augmented Dickey-Fuller test.
ADF is the standard criterion and needs `statsmodels`, which this milestone does
not approve; implementing it by hand would be a statistical routine written under
milestone pressure and validated by nothing. It selects on a criterion it can
compute honestly — the smallest candidate whose output is fully defined with
non-zero variance — and **this limitation is reported, not solved**. Closing it
means an ADR for a statistics dependency, or an in-house ADF with its own
validation. A *selected* `d` sees data, so it returns its own knowability.

### Information-driven bars — `transforms/bars.py`

`skill.md` §5 prefers tick/volume/dollar bars to fixed-time ones because
information does not arrive at a constant rate: a 1-minute bar at 03:00 and one
at the open sample wildly different amounts of trading, so a fixed-time series is
heteroscedastic by construction.

**The causality argument.** A bar closes at the tick that crosses its threshold
and is never revised by later ticks. **A bar still accumulating at the end of the
input is not emitted at all** — an open bar's close, high, low and volume all
still depend on ticks that have not arrived, and publishing it would publish a
value later data revises.

Each bar's `available_ts` is the **maximum over its constituent ticks**, not the
closing tick's: `available_ts` is not monotonic, so a mid-bar tick can be
knowable later than the one that closed the bar.

Bars **are not features**. They change the row count, so they are not
`Transform`-shaped; they produce the *input* frames features are computed over.
The distinction is kept sharp because `available_ts` propagation assumes a
row-preserving transform.

### Rolling statistics — `transforms/rolling.py`

Two shapes, and choosing wrongly is a correctness bug rather than a leak:

| Shape | Window | Use when |
|---|---|---|
| **Inclusive** (`rolling_mean`, `rolling_std`) | [*t*−K+1, *t*] | The statistic **is** the feature |
| **Exclusive** (`trailing_*_excluding_current`, `rolling_zscore`) | [*t*−K, *t*−1] | The statistic **judges** the row |

A z-score whose window included the row would let an outlier inflate the
deviation it is measured against, shrinking its own score.

**Nulls until the window is full**, never a partial-window value: a partial
window computes a *different* statistic, and mixing two statistics into one
column is the silent discrepancy this store exists to prevent. A flat window
yields null rather than dividing by zero — manufacturing a signal from a window
with no deviation information would be worse than admitting there is none.

---

## 4. Redundancy reporting — report, never prune

`skill.md` §7: indicators are **measurements, not strategies**, and most are
deterministic transforms of the same price series carrying little independent
information. A store that makes adding features cheap accumulates twenty
variations on one idea unless the overlap is put in front of somebody.

`redundancy.correlation_report` computes pairwise correlation and sorts by
descending absolute value. **It drops nothing, ever.** Which of two correlated
features to keep depends on economic rationale, on which survives validation, on
cost — none of which is knowable here. A store that pruned silently would be
making a research decision by omission, and the researcher would never learn it
had been made.

Two guards against false positives: pairs with fewer than `redundancy_min_overlap`
jointly-observed rows are not reported at all (two points always correlate
perfectly), and a **NaN** correlation from a constant column is skipped rather
than reported as 0.0 — which would assert independence that was never measured.

---

## 5. The online cache

A narrow four-method seam (`cache.py`) with two adapters: a bounded LRU
`InProcessFeatureCache` and a `NullFeatureCache` that makes "no caching" an
explicit configuration rather than a `None` threaded through the store.

**No Valkey adapter ships in this milestone.** `TECH_STACK.md` selects Valkey as
the online store and **no Valkey client is in the lockfile**; adding one is a
`TECH_STACK.md` §10 dependency decision, which this milestone's rules do not
approve and which should not be taken under milestone pressure. So this follows
the **ADR-0015 precedent**: ship the seam and a genuine adapter, defer the
client. `InProcessFeatureCache` satisfies the whole contract rather than standing
in for something that does.

This is recorded as **an open item, not a completed one**. See the milestone
summary.

---

## 6. What this milestone deliberately does not contain

- **No labels.** Triple-barrier, sample weighting and meta-labeling are *label*
  concerns, not features — P12.
- **No models, training or validation** — P12, P8.
- **No graph-derived features.** M3.3 is deferred; nothing here substitutes for
  the knowledge graph.
- **No strategy or signal** — P5.

If a computation here ever produces a label or a prediction, it has drifted out
of P4.
