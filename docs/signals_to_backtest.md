# The signals-to-backtest pipeline — a scoping report

`ROADMAP.md` M-BASELINE.1 U4. **This is a report. Nothing here is built**, and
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
- **P12.4 T5's champion half** — indirectly. `ARCHITECTURE.md` §18.2's promotion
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
