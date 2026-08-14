# The cost model

`skill.md` §11 names cost and impact omission **the most common way retail-grade
backtests lie**. `skill.md` Core Axiom 1 names the frictions individually —
brokerage, taxes, spread, slippage, market impact, latency, financing, sizing —
and that list is the shape of this package.

## Every friction, separately

| component | rate | notes |
|---|---|---|
| spread | `half_spread` | The certain, ever-present cost |
| commission | `commission_rate` | Broker |
| exchange fee | `exchange_fee_rate` | Venue |
| regulatory fee | `regulatory_fee_rate` | Statutory |
| tax | `tax_rate`, `tax_on_sells_only` | Jurisdiction-configurable |
| financing | `financing_rate_annual` | ACT/365 on held notional |
| slippage | `slippage_rate` | Beyond spread and impact |
| temporary impact | `Y`, δ | Square-root law |
| permanent impact | γ | Linear, Almgren–Chriss |

**Nine components, never one number.** An aggregate cannot be sensitivity-tested
per component, and a single scalar is how a friction gets dropped without anyone
noticing — nothing changes shape, the number just gets smaller. `TradeCost.total`
is **derived** from the components rather than stored beside them, so the two
cannot disagree.

Exchange and regulatory fees are split from commission deliberately. They have
different payers, venues change them independently, and `skill.md` §12 notes
maker rebates versus taker fees can **change the sign** of a strategy. A single
`fees` field cannot express that.

### No silent zero

Every rate is required; none has a default. A zero-cost backtest is the archetypal
lie, and a *partially* zero one is worse because it looks like it modelled costs.
Omitting one fails at construction:

```
TypeError: CostSchedule.__init__() missing 1 required positional argument:
'slippage_rate'
```

A **negative** rate is refused too. A rebate modelled as a negative cost
subsidises every trade in the backtest; it belongs in an explicit rebate model,
not in a sign flip.

## Temporary versus permanent — hold this precisely

`architecture.md` §8.2 states both halves in one sentence:

> square-root law `I ≈ Y·σ·√(Q/V)` (temporary impact exponent ≈ 0.5), plus
> **linear permanent impact per Almgren–Chriss**.

!!! danger "'Linear impact is forbidden' means linear *temporary* impact"
    Linear **permanent** impact is correct and required. A reader who conflates
    these will think the model is wrong; a caller who conflates them will price
    large orders as though they were small ones.

They are separate classes sharing **no base**, so neither can be passed where the
other is expected. `LinearPermanentImpact` declares **no exponent field at all** —
a permanent model with a configurable exponent could be made square-root, which is
the same mistake facing the other way. All of this is asserted by AST walk in
`tests/architecture/test_impact_is_not_linear.py`, and the rule is run against a
synthesised merged model so the gate is observed firing.

### The exponent, and why one is unspellable

`TemporaryImpactExponent` admits only **[0.4, 0.7]** — `skill.md` §12's stated
empirical range, with Almgren et al. (2005) ≈ 0.6 and Kyle & Obizhaeva (2016) ≈
0.6. **One is outside that band**, so a linear temporary model has no expression:

```
InvariantViolationError: a temporary-impact exponent of 1 lies outside the
empirically supported band [0.4, 0.7]. … In particular an exponent of 1 is a
LINEAR temporary model, which skill.md 12 names an anti-pattern because it
drastically underestimates the cost of large orders -- architecture.md 8.2
reserves linearity for PERMANENT impact, which LinearPermanentImpact provides.
```

**δ = 1/2 is the default.** Sato & Kanazawa (*Phys. Rev. Lett.* 135, 257401,
2025; arXiv:2411.13965), using all trading accounts for all liquid Tokyo Stock
Exchange stocks over eight years, find δ = 1/2 within statistical errors at both
the individual-stock and individual-trader level, rejecting the
Gabaix–Gopikrishnan–Plerou–Stanley and Farmer–Gerig–Lillo–Waelbroeck
non-universality models. The exponent is configurable **only** so `skill.md`
§11's required sensitivity analysis can be run.

### The law, proved behaviourally

Not by reading the configured exponent back — that would pass on any
implementation that stored the number and used a different one. By observing the
ratio:

| size change | impact-fraction ratio | linear would be |
|---|---|---|
| ×2 | **1.4142…** (= √2) | 2 |
| ×4 | **2** | 4 |

`skill.md` §12's consequence follows directly: **capacity is bounded by the
√-law**, so participation and horizon must be planned rather than assumed away.

## Reproducibility — the float determination

**This package contains no float at all.** Not a policed boundary — an absent
one. Every rate, fraction and cost is `Decimal`, and a test asserts by AST walk
that no `float` literal appears anywhere in `qrp/backtesting`.

That is stronger than the IEEE-754 policy the milestone directed, and for the same
reason it gave:

| operation | correctly rounded? | on the golden-master path? |
|---|---|---|
| `+ − × ÷` on `Decimal` | **yes** (General Decimal Arithmetic spec) | yes |
| `Decimal.sqrt()` | **yes** — *"correctly rounded using ROUND_HALF_EVEN"* | yes |
| `Decimal.__pow__`, non-integer exponent | **no** — the spec permits ~1 ulp | **no** |
| `exp`, `log`, trigonometrics | n/a | none appears; asserted |

CPython's `decimal` is libmpdec, a **software** implementation of the spec, so a
`sqrt` result is a function of the inputs and the context precision alone — no
libm, no platform variation.

**Operation inventory for the δ = 1/2 path**, read off the source rather than
asserted: `Decimal.__truediv__` (participation), `Decimal.sqrt`,
`Decimal.__mul__`, `Decimal.__add__`, `Decimal.__sub__`. All correctly rounded.
**The §0.2 stop condition was not reached** — the default path needs no `pow`.

### The marking is structural

`is_golden_master_safe` is a property of the **exponent value**, and it
propagates: exponent → impact model → `CostModel` → every `TradeCost` computed
from it → every `SensitivityPoint` in a sweep. A golden master hashing a
`TradeCost` sees the flag on the record.

The branch itself is asserted: the `sqrt` call is inside the
`is_golden_master_safe` arm and the `**` is inside the other, and the exact arm
contains no `Pow` node.

```
δ = 0.4 -> golden_master_safe False
δ = 0.5 -> golden_master_safe True
δ = 0.6 -> golden_master_safe False
δ = 0.7 -> golden_master_safe False
```

!!! warning "For P8.1c"
    A golden master may hash only δ = 1/2 results. A sensitivity sweep over the
    exponent is **outside the bit-identity guarantee** and its output must not be
    committed as a reference.

## `Y` is configured, and is a placeholder

`Y` is *of order unity* per `skill.md` §12, and its real value is calibrated
against execution data this repository does not have. **Nothing here invents
one.** `SquareRootImpact` has no default coefficient, and a zero is refused —
free trading at any size is the archetypal lie.

The value used in tests is chosen for arithmetic legibility, not as a
recommendation. Like the P7.1 limits in `config/risk/`, the operating `Y` and γ
are **placeholders awaiting the Founder** until real execution data exists to
calibrate against.

## Money, never float

Costs are `Money`, which refuses a float at construction:

```
FloatPrecisionError: ...
```

`_cost_of` is the **one** place a fraction becomes money, and it is a
multiplication of exact decimals rather than a cast. `Money.quantize()` is the
caller's step, taken once where a settleable figure is required rather than
silently at every intermediate one.

## The sensitivity harness

`skill.md` §11's third defence — *sensitivity to cost assumptions* — is the one
usually left as an intention. Here it is a mechanism:

```python
points = sweep(model, scenario, "slippage_rate",
               [Decimal("0.0001"), Decimal("0.005"), Decimal("0.05")])
breakeven(points)   # the first value at which net EV stops being positive
```

Nine parameters are sweepable: the seven schedule rates plus `impact_coefficient`
and `impact_exponent`. An unknown name is **refused**, because silently ignoring
one produces a flat sweep that reads as "this assumption does not matter". An
empty sweep is refused for the same reason: zero values is an absent measurement,
not a finding of no sensitivity.

The output is **net expected value**, not cost. Core Axiom 1: if EV ≤ 0 after
realistic costs there is no trade, regardless of win rate — so what matters is
the cost *relative to the edge it eats*.

!!! note "One parameter at a time, deliberately"
    The question being asked is *which* assumption the result rests on. A joint
    sweep answers a larger question — how much of the parameter space survives —
    and `roadmap.md` puts that at **P8.3** with the statistical gates, where the
    multiple-testing correction to go with it also lives. Reporting a
    one-at-a-time sweep as though it were joint would be the overconfidence
    `skill.md` §11 is about.

## Placement and benchmarks

The package is **`qrp/backtesting`**, where `architecture.md` §8.1–8.2 puts the
event-driven engine's cost layer. It is an existing layer in `.importlinter`
contracts 2 and 5, so no amendment was needed; `lint-imports` reports **9 kept, 0
broken**. There is no `ExecutionPort` reference — that is P8.1c.

Measured on Windows 10 / Python 3.13.7, this machine. **No budget is pinned.**

| what | mean |
|---|---|
| one nine-component cost evaluation | **22.7 µs** |
| replay 10,000 events, no costs | **28.3 ms** |
| replay 10,000 events, one cost evaluation each | **256.9 ms** |

!!! danger "Cost evaluation dominates the replay path"
    **~89% of that replay is the cost model** — 228.6 ms of 256.9 ms. That is a
    measurement, reported per §0.6, and **nothing was optimised in response to
    it**. `skill.md` §17 optimises the *measured* bottleneck; the measurement now
    exists, and acting on it is a decision for a milestone that has that in
    scope. Porting to Rust was explicitly out of scope here, and `CLAUDE.md`
    forbids building for later.

    Before acting on it, note what the figure does and does not say: it prices a
    trade on **every** event, which is the worst case. A real replay prices a
    trade only on the events a strategy acts on.

## What is next

**P8.1c** adds fills, queue position, latency, the parity proof and the golden
master, and is where the dormant no-order-bypasses-Risk gate activates. Its
golden master hashes whatever this milestone computes, so the δ = 1/2 / `pow`
line above is a direct input to it.
