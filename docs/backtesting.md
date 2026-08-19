# Backtest execution: fills, the shared port, and the veto

`skill.md` §16 calls one execution abstraction shared by backtest, paper and live
**the single most effective defence against research-to-production skew**. This
page is what that means concretely at P8.1c.

!!! danger "The no-order-bypasses-Risk gate is now ACTIVE"
    Authored in P0 M0.1 against empty packages, skipped-but-collected for eight
    milestones, and switched on here. It is no longer a dormant guard — see
    [the activation](#the-gate-activation) below for the evidence it was earned
    rather than assumed.

## Fills

`skill.md` §12: *assume you will **not** get full size at the top of book; model
fill probability and queue position*, and it names *assuming mid-price fills* an
anti-pattern.

A fill is the **minimum** of three things:

| bound | source |
|---|---|
| what the order asked for | `order.quantity` |
| what the policy permits | `available × participation_cap` |
| what is reachable | `available − queue_ahead` |

So a full fill is something the depth **grants**, never something the model hands
out. Every `SimulatedFill` carries its **residual**: a record reporting only what
filled would let a caller infer completion from silence.

`BookDepth` takes the price at the **touch being crossed**, not the mid. A limit
order that does not cross is **refused** rather than filled — filling it at the
touch would be a fill at a price it never offered.

### Queue position, and where the model breaks

Price-time priority: an order joins behind everything already resting at its
price and advances only as that volume trades or cancels. `QueuePosition.advance`
is **monotone** — the queue only shrinks, because nothing joins ahead of a
resting order.

`skill.md` Core Axiom 5 requires the conditions under which a model stops
working, so:

- **Trades ahead consume the queue in order.** True on a price-time venue.
  **False on pro-rata and size-priority venues** — many futures and options
  markets — where a large resting order gets an allocation regardless of arrival
  time. This model **understates** fills there.
- **Cancellations ahead are indistinguishable from trades ahead.** Both arrive as
  `consumed`. In reality a cancel advances the queue *without* the
  adverse-selection signal a trade carries; they have opposite information
  content and this model cannot tell them apart. A caller reading fill rate as a
  signal will be misled.
- **Queue position is not observable live.** Venues publish aggregate depth, not
  your place in it, so a live comparison can only be statistical. A backtest that
  reproduces its own queue model exactly has proved nothing about the venue.
- **Icebergs and hidden liquidity are invisible.** Displayed size understates the
  true queue, so the model is **optimistic** wherever hidden orders rest ahead.

### Latency

Configured, **no default** — `skill.md` §12's *budget and measure every hop*, and
a default would be a budget nobody set. `Latency.shift` moves a fill **forward
only**; a negative delay is refused as look-ahead expressed as a parameter. Zero
is a legitimate configured choice for a daily-frequency study and is not the same
as unset.

### Dark fills are **not** modelled

Stated explicitly rather than left ambiguous. `skill.md` §2 makes a dark fill
**informationally negative** — it executes just before an adverse move, so the
fill itself is a signal — and modelling that faithfully needs an adverse-selection
term this milestone has no basis to calibrate. A dark-fill model that omitted the
negative information content would make dark liquidity look strictly better than
lit, which is worse than not modelling it.

Everything here is **lit-book**: displayed depth, price-time priority, no hidden
size. A strategy that depends on dark liquidity is not measurable on this engine.

## Determinism

P8.1a proved the event engine deterministic under arbitrary arrival permutations.
Fill probability invites a random draw, and a draw is exactly how that dies.

**Every stochastic element derives its seed from the content of the order and the
instant it concerns** — never a global RNG, never a call counter, never a clock.
`content_draw` is a SHA-256 digest over a canonical preimage, read as an integer
over an exact power-of-two denominator: no `float`, no `random`, and not the
built-in `hash`, whose string seed is randomised per process.

The reasoning is the event engine's tie-break restated: a seed drawn from call
order makes the result depend on the order calls happened to arrive in, which is
M6.1a's HRP defect wearing different clothes.

Proved in both forms — repeated replay, and every rotation of the arrival order —
with hashes.

**The δ = 1/2 constraint carries forward.** P8.1b established that only the exact
branch is golden-master-safe; nothing here makes a reproducibility claim over an
inexact-exponent cost.

## The backtest `ExecutionPort`

`SimulatedBroker` is an *implementation* of the shared protocol. Its public
callable surface is **exactly `submit` and `cancel`** — fills and vetoes are
readable through non-callable properties, so a backtest can inspect what happened
without the port growing a method live does not have. A `fill_immediately` here
would be a path the domain can take in one runtime and not another.

M2.3's `ExecutionPortConformance` is **reused unmodified**: subclassed and handed
an implementation, exactly as its docstring prescribes for P8, P10 and P11.
Nothing but the fixture is overridden — a conformance suite a runtime edits to
suit itself is not a conformance suite.

Submission is **idempotent** on `client_order_id` (`architecture.md` §10.2). A
backtest that silently double-booked would pass every test a live adapter passes,
which is precisely the skew the shared abstraction prevents.

### Risk is not optional on this path

`architecture.md` §9.1: the Risk Engine is **invoked by the runtime around every
order**. So `SimulatedBroker` holds a `RiskPort` and cannot submit without
consulting it: no constructor omits it, no flag skips it, no branch proceeds on a
`Veto`.

```
InvariantViolationError: the Risk Engine VETOED order aaaa…: ['Position limit:
observed 0.50 against a bound of 0.15 at PRE_TRADE']. No fill is produced.
skill.md 10: the veto overrides every other module, so this is a refusal rather
than a warning the caller may proceed past.
```

A vetoed order produces **zero fills**, and the refusal is readable from
`broker.vetoed` — ADR-0010's requirement that veto rate be answerable from state
rather than by a join.

### `RiskEngineGate` — the canonical `RiskPort`

`RiskPort.evaluate` speaks in orders; `RiskEngine` speaks in M6.1b's
`SizedAllocation` and P7.1a's `BookState`. Both are right for their own layer,
and the mismatch is the P6.1b-reported port-ordering divergence surfacing exactly
where it was always going to: at the first real order path.

`RiskEngineGate` **composes** the two rather than resolving the divergence —
that is with the Founder (`governance.md` §8.6). It lives in **`qrp.risk`**, not
in the backtest: a `BacktestRiskGate` would mean the backtest is refused by a
different veto than live is, which is the divergence §9.3's guard exists to make
impossible.

The refusal is **total across a batch**. Splitting a book-level control like gross
exposure or the CVaR budget across individual orders would let a batch pass that
the book fails.

## Parity: what is proved, and what is not

`roadmap.md` M8.1 T5 asks for the *same* `ExecutionPort`/`Strategy`/`Portfolio`/
`Risk` objects as live, byte-identical.

!!! warning "There is no live path yet — P11 builds it"
    So a comparison against live is unavailable, and running one would be
    theatre: it would compare the backtest against nothing and report agreement.

What **is** proved today, and stays true when live arrives, is the property that
makes byte-identity possible at all:

| object | canonical definition | definitions found |
|---|---|---|
| `ExecutionPort` | `qrp/core/ports/trading.py` | 1 |
| `RiskPort` | `qrp/core/ports/trading.py` | 1 |
| `StrategyPort` | `qrp/core/ports/research.py` | 1 |
| `PortfolioConstructorPort` | `qrp/core/ports/research.py` | 1 |

`ExecutionPort` and `RiskPort` reached from `qrp.backtesting.execution` are the
**same objects** as those in `qrp.core.ports.trading` — not equal, identical.

And a **variant check fails if a fork is introduced**: any class pairing a runtime
prefix (`backtest`, `simulated`, `paper`, `live`, `mock`, …) with a shared concept
(`executionport`, `riskport`, `riskengine`, …) is an offender. The rule is run
against five planted variants and five innocent names, so it is not a probe that
has only ever seen clean code.

A backtest with its own `BacktestStrategy` cannot be byte-identical to a live path
however carefully the two are kept in step — and the divergence would be found at
P11 rather than here.

## The gate activation

The sequence, in this order and no other:

**1 — `candidate_count()` moved 0 → 1.**

```
backtesting: ExecutionPort=['qrp/backtesting/execution.py'] RiskPort=['qrp/backtesting/execution.py']
candidate_count = 1
```

**2 — the guard was observed FAILING on a bypassing fixture.**

```
AssertionError: these modules reach ExecutionPort without reaching RiskPort:
['qrp/backtesting/promoter.py']. The Risk Engine holds a non-bypassable veto and
is invoked by the runtime around every order (ARCHITECTURE.md 9.1). Route the
order through Risk; do not widen the limit and do not add an exemption.
```

**3 — and only then observed passing on real code.**

```
real-tree candidate_count() = 1
require_non_vacuous() -> PASSED (scope is populated)
modules reaching ExecutionPort without RiskPort: NONE
```

**4 — un-skipped.** Skips **9 → 8**; the departed skip is
`test_no_order_bypasses_risk.py::test_every_order_submitting_module_also_invokes_risk`.
The deferred-guard counter falls **2 → 1**; only the anti-deployment guard remains
dormant, until P12.6.

`tests/architecture/test_dormant_guard_probes.py` now asserts the no-order guard
**stays** un-skipped, so it cannot quietly regress into dormancy while someone
fixes a build.

!!! note "`governance.md` §9.3 still names P7.1"
    It is a `BOUNDARY_FILES` entry, so correcting it needs a ratified Tier 3+
    ADR. Reported, not edited — as at P7.1b.

## Benchmarks

Measured on Windows 10 / Python 3.13.7, this machine. **No budget is pinned.**

| what | mean |
|---|---|
| one fill decision | **8.1 µs** |
| one cost evaluation | 45.2 µs |
| replay 10,000 events, engine only | 53.8 ms |
| replay 10,000 events + a fill each | **149.3 ms** |
| replay 10,000 events + a cost each | 360.9 ms |

Fill simulation is roughly **64%** of a fill-per-event replay, against the cost
model's ~85% of a cost-per-event replay. Both are worst cases: a real replay
fills and prices only the events a strategy acts on. **Measured, not optimised** —
`skill.md` §17 optimises the measured bottleneck, and no Rust port was made.

## What is next

**P8.1d** takes the golden master — which may hash **only** δ = 1/2 results — and
the vectorized fast screen, whose output must be structurally unable to reach a
validation gate. Both depend on the parity evidence above. **P8.2** then builds
CPCV on top.
