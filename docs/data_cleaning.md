# Data cleaning, validation, and the leakage guard

`ROADMAP.md` P2.2. The stage between ingestion and storage in the canonical
pipeline (`ARCHITECTURE.md` §5): **Market Data → Cleaning → Validation → Storage**.

Three packages, one law each:

| Package | Law |
|---|---|
| `qrp/data/cleaning` | Annotates. Never mutates. |
| `qrp/data/validation` | Reports. Never decides. |
| `qrp/data/validation/leakage` | Filters or fails. Never guesses. |

---

## 1. Cleaning annotates; it never mutates

The obvious implementation of "clean the data" is read, fix, write back. It is
wrong in three separate ways, and each failure is silent.

- **Unauditable.** Once a value is overwritten you cannot reconstruct what the
  feed actually said, so "was that a real move or a bad tick?" becomes
  permanently unanswerable.
- **Irreproducible.** A rerun under a newer rule rewrites history. A backtest
  validated last quarter no longer reproduces, and `skill.md` §11 makes an
  unreproducible result unpromotable.
- **A leakage vector.** A rule derived from later data and applied retroactively
  is look-ahead wearing a maintenance costume.

So cleaning obeys the same law as corporate actions in P2.1: the raw series is
never touched, and every decision is a **versioned, timestamped annotation
applied at read time**. `skill.md` §15 requires immutable raw data;
`ARCHITECTURE.md` §6.3 requires that corrections are new rows, never updates.

```python
pipeline = CleaningPipeline(rules=(...), clock=clock, logger=logger, lineage=lineage)

annotations = pipeline.annotation_frame(knowable_bars)   # observations
store.write_annotations(instrument, annotations)         # a separate library
flagged = store.read_annotated(instrument, asof, adjusted=False)
```

`store.read(...)` returns the raw series, byte-identical before and after any
cleaning run. `store.read_annotated(...)` returns the same values with a
`cleaning_flags` column computed on the way out. The price library is never
written by a cleaning pass — asserted at the storage boundary in
`tests/data/cleaning/test_cleaning.py`.

### Annotations are bitemporal facts

Each annotation carries the full triple, so knowability applies to *conclusions*
as well as to data:

| Field | Meaning |
|---|---|
| `event_ts` | The annotated row's instant |
| `available_ts` | When the rule could first have fired — the target row's own knowability |
| `tx_ts` | When the annotation was recorded, from the injected `Clock` |

An annotation created after a decision instant is invisible to a read as-of that
instant. A rule revision shipped today therefore changes what the platform
concludes from today onward **without rewriting what it concluded before**, which
is what keeps a months-old validated backtest reproducible.

### Rules flag; they never delete

Every rule emits `Severity.REVIEW`. None emits `ERROR`, and none removes a row.

`skill.md` §3 is explicit that financial returns are fat-tailed: a ten-sigma move
is a genuine event far more often than it is a fault. A pipeline that deletes its
tails has removed precisely the observations that determine risk of ruin, and it
will report a flattering, wrong distribution ever after.

### The causality argument, per rule

A rule must be a pure function of data knowable at the point of application. The
argument is stated in each rule's docstring because it is the part a reviewer
must check and the part that is invisible in the code.

**`DuplicateEventRule`** — compares rows *within the frame it is given*, and that
frame has already been narrowed to what was knowable at the decision instant. It
uses no value from outside that set and no parameter fitted elsewhere, so it
gives the same answer applied at any point in history.

Duplicates are flagged, never dropped: two rows for one instant may be a feed
fault *or* a genuine restatement, and the bitemporal store can hold both.

**`TrailingDeviationRule`** — the comparison band is a rolling median over the
`window` bars **strictly preceding** each row, within that row's own symbol:

```python
pl.col(price).shift(1).rolling_median(window_size=window).over(symbol)
```

The `shift(1)` is the causality guarantee: the band excludes the row it judges,
so no bar helps decide whether it is itself an outlier. A bar is assessed using
only prices that had already printed when it arrived.

The fitted parameter — the trailing median — is not global. It is recomputed per
row from prior rows, so it carries the same knowability as the newest bar that
fed it. That is why the emitted annotation's `available_ts` is the annotated
row's own `available_ts`: the rule could have fired the moment that row became
knowable, and not before.

Two consequences are asserted by test: appending later bars does not change an
earlier verdict, and rows before the window fills are never flagged.

---

## 2. The reusable leakage guard

`qrp/data/validation/leakage.py`. Milestone 2.1 enforced `available_ts <= asof`
inside the historical store. Necessary, but not sufficient: **every** producer of
timestamped data must pass the same guard — intelligence artifacts at P3,
features at P4, and everything after. Seven slightly-different implementations of
a knowability check is seven chances to get it subtly wrong, and the failure mode
is silent — the backtest still runs, it just trades on information nobody had.

The guard is therefore written once here, and `qrp/data/historical` imports it
rather than carrying a copy.

### Two boundaries

| Function | Boundary | Behaviour |
|---|---|---|
| `require_knowable_at_write` | Write | Rejects rows whose knowability cannot be established at all |
| `filter_to_knowable` | Read | Returns the subset knowable at `asof` |
| `assert_knowable_at` | Read | Raises `LeakageError` if any row is knowable only later |

Write time and read time are both needed. A row admitted without a usable
`available_ts` can never be filtered correctly afterwards, because by read time
it is already stored and there is nothing to reconstruct knowability from.

Storage **filters**; a gate between pipeline stages **asserts**. The distinction
is deliberate: a store filtering silently is its contract, whereas a frame
arriving at a gate carrying unknowable rows means something upstream is broken,
and quietly trimming it would hide the defect while leaving the output wrong.

### Fail-closed

Every input the guard cannot classify is rejected rather than admitted: a missing
column, a naive timestamp, a null. A guard that waves through what it cannot
classify is not a guard.

Naivety is the failure mode, not the label. An aware column tagged `Asia/Tokyo`
denotes a real instant and is normalised to UTC for the comparison — the returned
rows keep their original dtype. Without that normalisation Polars raises a
`SchemaError` on the comparison, and a producer outside this package would meet
an opaque storage-engine error where it expected a leakage verdict.

### `<=`, not `<`

`asof ≡ decision_ts`. A fact knowable at exactly the decision instant *was*
available to that decision. Using `<` would silently discard same-instant
information and make every backtest quietly pessimistic.

### Reusable by construction

The column name is a parameter, and nothing else about a frame is assumed. The
suite exercises the guard against a synthetic P3-shaped artifact — `artifact_id`,
`claim`, `confidence` — sharing no column with a price bar, and against one whose
knowability column is called `known_from`. What is *not* negotiable is that some
column carries knowability. There is no mode in which the guard is skipped.

```python
from qrp.data.validation import assert_knowable_at, filter_to_knowable

knowable = filter_to_knowable(artifacts, asof, column="known_from")
assert_knowable_at(features, asof)   # raises rather than trims
```

---

## 3. Validation reports; it does not decide

`FrameValidator.validate(frame, contract, asof)` returns **every** violation —
structural, freshness and leakage — from one pass. Not a boolean, and not an
exception on the first failure.

- A caller decides what to do. Storage may reject the batch; a cleaning pipeline
  may annotate and continue; an operator may want the full picture before
  touching anything. Raising on the first problem forecloses all of that.
- Fixing a bad feed one error per run is how a day disappears.

`Severity` separates *this frame is unusable* (`ERROR`) from *a human should look
at this* (`REVIEW`). A frame carrying only `REVIEW` violations stays valid.
Marking a fat tail an `ERROR` invites a caller to discard the batch, which is how
genuine tail observations get scrubbed out of a dataset.

### Checks

| Check | Severity | Note |
|---|---|---|
| `schema.missing_columns` | ERROR | One violation naming every absent column |
| `schema.naive_timestamp` | ERROR | Per naive temporal column |
| `range.non_finite_price` | ERROR | Null, NaN or infinity |
| `range.ohlc_ordering` | ERROR | The relation `qrp.core.Bar` enforces, applied column-wise |
| `range.negative_volume` | ERROR | Unlike an extreme price, not a fat tail |
| `time.non_monotonic_event_ts` | ERROR | Scoped per symbol; waivable by contract |
| `time.duplicate_event` | **REVIEW** | Reported, never deduplicated |
| `freshness.stale` | ERROR | Measured against `asof`, never the wall clock |
| `leakage.unknowable_row` | ERROR | `available_ts > asof` |

**OHLC ordering is not re-derived.** `qrp.core.Bar` owns the invariant
`low <= open, close <= high`; the schema module applies that same relation
column-wise. Duplicating a domain rule in a second place is how two definitions
of "valid" drift apart.

**Freshness is measured against `asof`.** Against the wall clock, every
historical frame is stale by years and the check is useless in a backtest.
Against `asof` it asks the question that matters at every decision instant, and
means the same thing in a backtest as in production. An empty frame is stale by
definition: a dead feed returns nothing rather than raising, and silence must not
read as health.

---

## 4. Configuration

Thresholds are configuration, never constants in code — a daily-bar pipeline and
a minute-bar pipeline disagree about what "stale" means, and a threshold
hardcoded for one is silently wrong for the other.

```yaml
data_quality:
  max_staleness_seconds: 86400
  trailing_window_bars: 20
  trailing_deviation_threshold: '0.25'
```

Typed as `DataQualitySettings` in `qrp/config/settings.py`. The deviation
threshold is a `Decimal`, so the value that entered the config hash is the value
the rule applied.

---

## 5. What the tests establish

The milestone's claims are shown by test rather than asserted in prose.

| Claim | Where |
|---|---|
| The guard holds at write **and** read | `tests/data/validation/test_leakage_guard.py` |
| The guard is reusable on a non-market artifact | same file — synthetic P3 artifact, and a custom column name |
| Fail-closed on missing / naive / null | same file |
| The raw store is byte-identical after cleaning | `tests/data/cleaning/test_cleaning.py` |
| A post-`asof` annotation has no effect | same file |
| Validation returns all violations, not the first | `tests/data/validation/test_validation.py` |
| No annotated read ever returns `available_ts > asof` | `tests/data/cleaning/test_properties.py` (Hypothesis) |
| Cleaning is idempotent and order-independent | same file |
| Cleaning is deterministic across processes | same file — fresh interpreter |
| Later annotations do not change an earlier read | `tests/data/cleaning/test_golden_master.py` |

Branch coverage is 100% on `qrp/data/validation` and `qrp/data/cleaning`.

Benchmarks in `tests/data/cleaning/test_benchmarks.py` are **recorded, not
budgeted**: `CONTRIBUTING.md` §19 requires optimisation to follow a profile, and a
budget guessed before a hot path exists is a number pulled from the air.

---

## Related

- [`docs/historical_store.md`](historical_store.md) — the bitemporal model the
  annotations are stored under
- [`docs/domain.md`](domain.md) — `Bar`, whose OHLC invariant validation applies
- [`docs/configuration.md`](configuration.md) — how `data_quality` is layered and
  hashed
