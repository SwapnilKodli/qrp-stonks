# The signals-to-backtest pipeline — a scoping report

`roadmap.md` M-BASELINE.1 U4. **This is a report. Nothing here is built**, and
its output is the input to its own milestone.

It exists because M-BASELINE.1 hit a wall that is not about baselines: **nothing
in this platform turns a model's predictions into something the event-driven
engine can replay.** Baselines were simply the first thing to reach it.

## What is missing

A model produces, per decision time, a **view**: a predicted value, a direction,
a probability. The event-driven tier consumes a stream of `ReferenceEvent`s, each
carrying an execution's full context:

```
ReferenceEvent : event_ts, available_ts, kind, price, quantity, side,
                 depth, queue_ahead, volatility, market_volume, financed_days
```

The gap is the conversion between them. Concretely, four things have no home:

1. **View → intent.** A prediction is not an order. Something must decide that a
   forecast of +0.4 at a given `asof` becomes a buy, and of what notional — which
   is `SignalPort`/`PortfolioConstructorPort` territory that already exists but
   is not wired to a model's output.
2. **Intent → event.** An intent must acquire the market context the cost and
   fill models need: depth, queue position, volatility, traded volume. None of
   that comes from the model; all of it comes from the data at that timestamp.
3. **Stream assembly.** The engine takes a *sequence*, and its delivery order is
   content-derived rather than submission-ordered (P8.1a). Building that sequence
   from a series of decisions is mechanical but unwritten.
4. **Run → returns.** `net_of_cost(gross, run, capital)` needs a gross return
   series **aligned one-to-one with the run's delivered rows**. Deriving gross
   returns from fills is not currently done anywhere outside the golden fixture.

**The shape, not a design:** a function from *(model views, market data, sizing
policy)* to a `ReferenceRun` — or to whatever the general equivalent of one is
called once it is no longer only a fixture replay.

## Where it lives

Contract 5's order, innermost last:

```
... optimization > backtesting > execution > strategies|portfolio|risk > ml > ...
```

The pipeline must name **model output** (`ml`), **sizing** (`portfolio`), **the
cost and fill models and the engine** (`backtesting`), and produce something
`net_of_cost` (`optimization`) consumes.

`backtesting` is the innermost layer that can see the engine, the cost model, the
fill model and — being above `strategies|portfolio|risk` and `ml` — the model's
output and its sizing. **So it belongs in `qrp/backtesting`, and it needs no new
top-level package.** That matters: a new top-level package would amend contract
5, which is `exhaustive`, and that is a boundary change and a Tier 3 decision.

Whether it belongs in a **new module** under `qrp/backtesting` or inside
`execution.py` is a design question for the milestone, not for this report.

## What it reuses, and what neither existing piece provides

### `run_reference` (`qrp/backtesting/golden.py`)

**Provides:** the whole replay — engine submission, content-ordered delivery,
`simulate_fill` against depth and queue position, and the full nine-component
cost model per row. It already accepts an arbitrary `Sequence[ReferenceEvent]`
and an arbitrary `CostModel` and `FillPolicy`; it is **not** hard-wired to the
golden fixture.

**Does not provide:** any way to obtain those events from anything but a
committed fixture. `ReferenceEvent` is constructed in exactly two places —
`qrp/backtesting/golden.py` and its own test.

It also sits in the **golden-master module**, whose digest is pinned at
`4993ee19…`. Using it as the general runner is defensible but the milestone must
decide deliberately whether the general path shares that function or whether
`run_reference` stays the fixture replay and the general runner is its sibling.
**Sharing is the safer default** — a second replay with the same job and
different bugs is exactly what M-INFRA.1 refused for the two migration runners.

### M-RUNTIME.1's composed decision path

**Provides:** the full `Strategy → Signal → Portfolio → Risk → ExecutionPort`
composition, parameterised by its ports, with the parity property P8.1c proved:
the same objects run in backtest, paper and live.

**Does not provide:** a model. The composition begins at a strategy's signal, and
nothing supplies that signal from a fitted model's predictions. It also ends at
an `ExecutionPort`, not at a return series.

**Neither provides** the middle: market context attachment, stream assembly, and
gross-return derivation from fills.

## What it must not duplicate

| Must reuse | Where | Why |
|---|---|---|
| The cost model | `qrp/backtesting/costs.py` | P8.1b; a second one would let two runs of the same strategy disagree on cost |
| The fill model | `qrp/backtesting/fills.py` | ditto, for queue position and partial fills |
| The event engine | the Rust engine behind `EventEngine` | P8.1a's look-ahead impossibility is a property of *that* engine's delivery order |
| `net_of_cost` | `qrp/optimization/returns.py` | the single constructor of `NetReturnSeries` |
| The provenance seam | `require_event_driven` | **a standing gate enforces the single constructor** — the pipeline must produce a genuine run, not a look-alike |
| The splitters | `qrp/ml/validation` | out-of-sample must mean purged and embargoed |

**The seam is the sharpest constraint.** The pipeline's whole purpose is to make
model results eligible for the ledger and the gates, and that eligibility is
exactly what `require_event_driven` certifies. A pipeline that shortcut it would
produce results the gates accept and the discipline does not.

## What it unblocks

- **Baseline counting** — P12.4 U1.3, dropped from M-BASELINE.1 and recorded in
  [Parsimonious baselines](baselines.md). Every hyperparameter fit becomes
  countable in P8.3a's ledger.
- **Any model's path to a verdict.** Today no model of any kind can reach a
  `GoNoGo`, because `evaluate_gates` consumes metrics built from
  `NetReturnSeries`. That is not a baseline limitation; it applies to the
  gradient-boosted candidate as much as to Ridge.
- **P12.4 T5's champion half** — indirectly. `architecture.md` §18.2's promotion
  path begins with *"Validation plane writes an immutable `validation_history`
  row (pass, with DSR/PBO/t-stat/trial_count)"*, and nothing can write that row
  for a model until a model can produce those statistics.
- **P10.** The phase has been waiting on precisely this: a model result that can
  be validated end to end.
- **ADR-0032** (`validation_history`) becomes implementable rather than
  theoretical, since it would finally have rows to hold.

## What could go wrong

### Determinism, and whether P8.1a survives

P8.1a proved look-ahead is impossible **because the engine is event-driven**, and
its delivery order is content-derived rather than submission-ordered. That
property belongs to the engine and should survive any caller — but the *stream
assembly* step is new code that decides what `available_ts` each event carries,
and a bug there is a bug in the input to a proof, not in the proof.

**The concrete risk:** the golden master reproduces bit-for-bit under three hash
seeds today. If the general runner shares `run_reference`, any change to it
threatens that digest. The milestone must run `check_golden_master.py` at every
step and treat a moved digest as a stop, not a rebaseline.

### Knowability, and the timestamp a prediction carries

**This is the sharper danger.** A model predicts *at* a bar. If the resulting
event is stamped at that bar's **open**, the decision uses information from a bar
that had not closed — look-ahead by construction, and the kind that survives
review because the code looks right.

`qrp/knowability` exists for exactly this and the platform already applies it at
ingestion. The conversion must carry the same discipline: the `available_ts` of a
model-derived event is **the first instant the platform could have acted on that
prediction**, which is strictly after the last bar the features were computed
from. Getting this wrong would produce a backtest that passes every gate the
platform has and is worthless.

Two supporting hazards:

- **Feature `asof` versus label horizon.** The triple-barrier label ends at its
  touch; the features end at the event bar. A conversion that used the label's
  end timestamp as the decision time would leak the entire horizon.
- **Market context lookup.** Depth, volatility and traded volume attached to an
  event must be as-of the decision, not as-of the fill. The cost model consumes
  them; if they are read forward, every cost is computed against a market the
  decision could not have seen.

### The one that would be quietest

`net_of_cost` requires the gross series to align **one-to-one with the run's
delivered rows**. Derived gross returns that silently drop a non-filled decision,
or double-count a partial fill, would produce a series of the right length and
the wrong content — and the alignment check would pass.

## Size estimate

**Comparable to M-INFRA.1 (≈4 units, one session) at the low end, and to P8.1c
(fills, ports and the parity gate) at the high end.** The basis:

- **Reuse is high.** The engine, cost model, fill model and `net_of_cost` all
  exist and must not be rewritten. The work is a converter and a runner, not a
  simulator.
- **Four pieces of new code**, each small: context attachment, stream assembly,
  gross-return derivation, and the runner that ties them together.
- **The gates are the expensive part, not the code.** Knowability on the
  conversion, the golden master under a shared runner, alignment between gross
  returns and delivered rows, and a firing proof for each. On this repository's
  history, gates and their proofs have run roughly 2–3× the module they guard.
- **One structural decision to make first** — shared runner versus sibling — and
  it should be made before any code, because it determines whether the golden
  master is in the blast radius.

**It is not a prerequisite to be squeezed into another milestone.** It is the
thing standing between this platform and any validated model result at all, and
M-BASELINE.1's experience is the evidence: an attempt to smuggle the counting in
would have produced either a second counting path or a `NetReturnSeries` built
outside the seam, and a standing gate would have refused the second.

---

## Built at M-CONV.1 — the gap is closed

This report is superseded by `qrp/backtesting/conversion.py`. Kept as written so
the scoping remains readable; what follows records what was actually built.

**The converter translates. It does not simulate.** `run_reference` already
accepted an arbitrary event stream, an arbitrary cost model and an arbitrary fill
policy, and `net_of_cost` already netted a gross series against measured costs.
The only missing piece was the translation, so the module contains no fill logic,
no cost logic and no engine. It lands in `qrp/backtesting`, needs no new
top-level package, and the dependency contracts stay 9/9 — `architecture.md`
§3.2 contract 5 places `backtesting` outside `ml`, so reading a model's output is
the permitted direction.

### Knowability is a chain, not a link

The hazard this was designed against, in the scoping report's own words: *a
prediction stamped at bar open is look-ahead by construction, and that's the kind
that survives review.* A model predicts **from** a bar and can act only **after**
it. Stamped at the open, the backtest trades on a decision nobody could have
made, and every number downstream stays plausible.

So a prediction declares the bar it came from, when its features became knowable,
and when it itself became knowable. Each link is refused if it precedes the one
before it, and the event's `available_ts` is the **maximum over the whole chain**,
with `event_ts` equal to it. A converted run therefore cannot decide before it
could have known:

| stage | `available_ts` |
|---|---|
| bar closes | 100 |
| bar knowable | 180 |
| features knowable | 250 |
| prediction knowable | 400 |
| **event (max)** | **400** |
| fill | 250400 |

A maximum is the only correct combinator. A minimum or a mean lets an early link
vouch for a late one, which is precisely how a prediction acquires an
availability earlier than the data it was computed from.

### Determinism survives the conversion

P8.1a proved the engine deterministic under arbitrary arrival permutations with a
content-derived tie-break. The converter must not hand that back, so it contains
**no insertion index, no call counter, no wall-clock read and no unseeded draw**;
emission order is a digest of each event's own content. Repeated and permuted
inputs give one provenance `7f98cb8e…aaf5` and one run digest `ba8c134e…3879`.

The shuffle probe uses a **literal permutation** `(5, 0, 7, 2, 6, 1, 4, 3)` rather
than a seeded RNG, so the record says which order was tried rather than that some
order was.

### Two defects found while building it

`golden._payload` joins instrument, side, quantity, price and event time, and
`run_reference` builds a **dict** keyed on it — so two converted events agreeing
on all five **collapse**, and the run silently delivers fewer rows than it was
given. The symptom would have surfaced much later as a misaligned gross series.
`convert` refuses duplicates on `(instrument, event_ts)`, which implies payload
uniqueness and is also the only pair a `ReferenceRow` exposes, making alignment
exact rather than best-effort.

An `available_ts < bar.close_ts` check was **unreachable**: `BarWindow` already
forces `available_ts >= close_ts`, and the two chain checks follow from it. It
looked like a third guarantee and was dead code — the eighth instance of an
unreachable branch here, and the module now carries a comment saying why one must
not be written back.

## Trial counting, which this unblocked

`qrp/ml/baselines.py` shipped every selection with an `UncountedSearch` mark, and
the mark was honest: `TrialLedger.evaluate` takes a `NetReturnSeries`, only
`net_of_cost` constructs one, and that demands an event-driven `ReferenceRun`.
Nothing produced one from a model. That chain now closes through
`qrp/optimization/counting.py`.

**The count is fits, not selections.** A grid of 3 candidates over 3 folds
performs 9 fold-fits and one refit; the ledger holds **10** records. Counting one
entry for the chosen model would understate the multiple-testing exposure by a
factor of candidates × folds, in the direction that makes a result look better —
`skill.md` §18's anti-pattern precisely.

There is **one counting path**: `TrialLedger.evaluate`. Each fit reaches it by
conversion → `run_reference` → `net_of_cost`, the same route a strategy's returns
take. No signature was relaxed and no `NetReturnSeries` was built elsewhere.

### `UncountedSearch` is retained, and its meaning corrected

It was **not** removed to make a milestone look finished. It is still true of
every selection at the moment `select()` returns one, because `select()` cannot
count its own fits: contract 5 places `optimization` **outside** `ml`, so that
module may not import the ledger.

What changed is that the mark used to mean *uncountable*, and its recorded reason
said so — *"Nothing turns a model's predictions into one."* That sentence is now
false, so it was corrected rather than left to mislead. The mark now means **not
yet counted** and names the route that can count. `CountedSearch` is a separate
type rather than a flag on the same one, because a boolean would be
consumer-settable.
