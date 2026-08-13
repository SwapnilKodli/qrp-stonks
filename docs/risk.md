# The Risk Engine

`skill.md` §10: *"Risk management is not a module; it is a veto power that
overrides every other module."* `architecture.md` §9.1 makes it independent, and
`governance.md` §9 makes the veto **non-delegable** — no number on this page was
chosen by the code.

!!! danger "The kill switch does not exist yet"
    `architecture.md` §9.3's NORMAL → DEGRADED → HALT_NEW → FLATTEN → SHUTDOWN
    machine, its circuit breakers and its documented manual reset are **P7.1b**.
    A veto refuses *this* proposal; nothing here changes the platform's state,
    and nothing here halts trading.

## Why CVaR and not VaR

`skill.md` §10 states that VaR is **not coherent**. This repository does not take
that on authority — `tests/risk/test_measures.py` constructs the counterexample.

Two bonds, each defaulting with probability 4%, in **disjoint** scenarios out of
10,000. At 95% confidence each bond's individual VaR is zero, because its 4% of
default mass sits inside the 5% that VaR does not look at. Held together, 8% of
scenarios contain a default, so the portfolio's VaR is the full face amount:

| measure | bond A | bond B | A + B | sum of parts | sub-additive? |
|---|---|---|---|---|---|
| **VaR@0.95** | 0 | 0 | **100** | 0 | **no** |
| **CVaR@0.95** | 80 | 80 | 100 | 160 | yes |

`VaR(A + B) = 100 > 0 = VaR(A) + VaR(B)`. **Diversification made the measure
worse.** That is the incoherence, and it is why a diversified book can be
reported as riskier than a concentrated one. CVaR averages the worst 5% instead
of reading its boundary, so each bond's 400 defaults are visible in its own
measure and the portfolio's cannot exceed their sum. Hypothesis checks
sub-additivity over arbitrary samples, not just this one.

Rockafellar & Uryasev: VaR *"has a bias toward optimism instead of the
conservatism that ought to prevail in risk management."* CVaR is coherent
(Artzner, Delbaen, Eber & Heath 1999; Acerbi & Tasche 2002) and minimises by
convex programming, yielding VaR as a by-product (Rockafellar & Uryasev 2000).

### A VaR-bound limit is unrepresentable

Not rejected — **unspellable**, the same shape as M6.1a's MVO guarantee.

- `CoherentRiskMeasure` is the only type with an `evaluate` method, and the only
  type any limit accepts. Subclassing it is an assertion of coherence.
- `ValueAtRisk` does not subclass it and **has no `evaluate` at all**. It answers
  `report()`, returning a `Diagnostic`: a labelled reading with no arithmetic, no
  ordering, and no limit that takes one.
- `tests/architecture/test_var_cannot_bind_a_limit.py` walks the AST of every
  module in `qrp/risk` and asserts no signature accepts a VaR-shaped type while
  returning or being a limit; that exactly one limit holds a measure at all and
  its annotation is `CoherentRiskMeasure`; and that every class holding a VaR is
  a reporting surface rather than a limit. The rule is then run against a
  synthesised offender, so the gate is observed firing.

VaR **is** published. §9.2 requires it reported, and every `Approval` and `Veto`
carries the reading with the rationale for why it does not bind.

## The control table

`architecture.md` §9.2, with applicability **declared on the type**. A limit that
is "a pre-trade check" only because of where somebody called it has no
enforceable applicability at all — so `Limit.stages` is a class attribute,
`check()` raises on a stage it does not cover rather than returning "no breach",
and the engine selects by it.

| Control | Pre | In | Post | Status |
|---|---|---|---|---|
| Position limit | ✓ | ✓ | ✓ | built |
| Gross exposure limit | ✓ | ✓ | ✓ | built |
| Net exposure limit | ✓ | ✓ | ✓ | built |
| Sector limit | ✓ | | ✓ | built |
| Correlation limit | ✓ | | ✓ | built |
| Volatility limit | ✓ | ✓ | ✓ | built |
| Drawdown control | | ✓ | ✓ | built |
| CVaR/ES budget | ✓ | ✓ | ✓ | built |
| Fractional Kelly + hard caps | ✓ | | | **M6.1b — imported, not rebuilt** |
| ATR-based sizing | ✓ | | | built, composing M6.1b's cap |
| Circuit breakers | | ✓ | | **P7.1b — absent** |

The two empty columns §9.2 leaves are structural, not oversights. Sector
membership does not change tick by tick, so an in-trade re-check would re-measure
a static fact. Drawdown is a property of realised equity, so nothing about a
*proposed* allocation changes it.

### Limits cannot widen

`skill.md` §14 fixes de-sizing thresholds before deployment, when the operator is
calm, so they cannot be softened while a strategy is losing. `roadmap.md` P7.1
names *"limit-widening intraday"* as the failure mode.

`tighten()` is the only mutator on any limit and **there is no relax method to
guard** — the `RetirementCriteria` and `PositionCap` precedent. A property test
over the whole input space asserts `tighten` either strictly lowers the bound or
raises:

```
InvariantViolationError: PositionLimit.tighten() refuses 0.20: the current
bound is 0.10, and tighten only tightens. ROADMAP.md P7.1 names intraday
limit-widening as a failure mode …
```

The boundary this does **not** cover is reconstruction: nothing stops a caller
building a fresh limit with a looser maximum, because that is what loading
configuration *is*. `dataclasses.replace` was measured rather than assumed — it
re-runs `__init__`, leaves the original object untouched, and is therefore
construction, not the in-place widening §14 forbids.

## Nothing here estimates anything

Contract 2 makes `strategies | portfolio | risk` independent siblings, so
`qrp.risk` cannot reach `qrp.portfolio`. Weights, the volatility forecast and the
correlation summary all arrive as inputs — the volatility forecast through the
kernel-resident `VolatilityForecast` M6.1b established. Recomputing any of them
inside the veto would be the ADR-0013 failure shape: two implementations
disagreeing about a boundary case, nothing raising, and the veto simply wrong.

Kelly, the position cap and volatility targeting are **imported from M6.1b**, not
reimplemented. ADR-0024 exists to keep them singular.

## EVT tails

`skill.md` §10 is explicit: do not rely on the estimated covariance in the tail.
The empirical estimator is exact where observations exist and mute where they do
not — with 1000 scenarios there is nothing beyond the 99.9th percentile — so EVT
is what extends the tail past the last observation. It is the **only** parametric
assumption in the package.

**Estimator:** Generalised Pareto, fitted by **probability-weighted moments**
(Hosking & Wallis 1987). Closed-form: no optimiser, no starting value, no
convergence failure to handle at a risk boundary, and comparable or superior to
maximum likelihood at the small excess counts a tail actually supplies. That
small-sample property is the reason, not convenience.

**Threshold selection:** a **fixed upper-tail fraction of the order statistics**,
basis **DuMouchel (1983)**, who recommends the upper 10%. The fraction is a
parameter of the method, so it is configured with no default. The alternative — a
mean-residual-life plot — needs a human to read a graph and pick where it goes
linear: not mechanisable, not reproducible across operators, not pinnable in
configuration. It is rejected for being not a *rule*, not for being worse
statistics.

The fit recovers a known shape: a Pareto(3) sample fits a GPD shape within 0.05
of the theoretical ⅓.

### When it stops working

`skill.md` Core Axiom 5 requires this, so:

- **The excesses must be approximately independent.** Volatility clustering
  (`skill.md` §3) violates it directly — extremes arrive in bursts, so the
  effective sample is smaller than the excess count suggests and the fitted tail
  is **too thin during exactly the episode it is needed for**. The honest
  mitigation is declustering before the sample reaches the module.
- **The threshold trades bias against variance.** Too low and the
  Pickands–Balkema–de Haan limit has not bitten; too high and there are too few
  excesses. 10% is a defensible midpoint, not an optimum.
- **A shape at or above one means an infinite mean**, and expected shortfall does
  not exist. It raises rather than returning a number, because a finite figure
  there is an artefact of the closed form wearing the name of a risk estimate.
- **It assumes stationarity.** A structural break makes the sample a mixture of
  two populations, and nothing in the fit can detect that.

The estimator's precondition — excesses sorted **ascending** — is load-bearing
and enforced. Chebyshev's sum inequality is what makes the denominator positive
for ascending input; hand the same numbers descending and the closed form returns
a **negative scale**: a well-typed, plausible-looking, wrong fit. It is refused.

## ATR-based sizing

Wilder (1978): true range is `max(high − low, |high − prev_close|,
|low − prev_close|)`, and ATR is its recursive smoothing
`(ATR_prev·(n−1) + TR)/n`, seeded with the simple mean of the first `n` — not the
rolling mean it is often confused with. The two gap terms are what make it a
*true* range: an overnight gap moves the instrument without appearing in the
bar's own high-minus-low.

If a position is exited at `multiple × ATR` against it and at most
`risk_per_trade` of equity may be lost, the position may be at most
`risk_per_trade × price / (multiple × ATR)` of the book.

**This composes M6.1b's `PositionCap`; it is not a second capping mechanism.**
`atr_capped()` returns the same type, tightened when the rule is stricter and
returned unchanged when it is not. It cannot widen anything, because the only
mutator it can reach is `tighten()`. A zero ATR is refused rather than implying
an unbounded position — an instrument that has not moved is not one that cannot
move.

## The verdict

`Approval | Veto`. **Two members, total, no third state, no `None`, no default.**
An unevaluated allocation has no representation as approved: the only way to hold
an `Approval` is to be handed one by `RiskEngine.evaluate`, which constructs it
only after every applicable control has been examined — and an `Approval` that
examined nothing is unconstructible.

A `Veto` carries **its reasons and the limits that bound**:

```
Veto(stage=PRE_TRADE, breaches=(
  LimitBreach(control='Position limit', limit=0.15, observed=0.50, …),
))
```

ADR-0010 made veto rate answerable as a **query over state** rather than as a
join against another table, and M6.1b's `SizedPosition.cap_bound` continued it.
`veto_rate()` computes the rate from the rulings alone; a rate over zero rulings
is refused as undefined rather than reported as zero, which would read as "the
veto never fired".

The engine does not stop at the first breach. A veto naming one bound limit while
three were breached would understate what has to be fixed.

The knowability chain continues: a ruling's `available_ts` is the maximum over
the proposal's and the book's — **feature → signal → weight → size → risk**.

### The correlation shock

`skill.md` §4: correlations rise toward one in crises, so the diversification you
counted on disappears exactly when you need it. Under a shock that drives
correlation to 1.0, comonotone scenario losses, a 30% drawdown and an 85%
volatility forecast, the engine returns a **`Veto` naming the correlation limit,
the drawdown control and the CVaR budget** — a verdict, not an exception. A risk
system that crashes in a crisis has failed in the one regime it exists for.

## Configuration

Every bound is read from `config/risk/baseline.yaml` and **none has a default**;
a missing one fails at `LimitBook` construction, before an engine exists that
could approve anything.

**Only one value has a documented basis.** `position: 0.15` is the lower end of
`skill.md` §9's 15–20% band. Gross and net exposure, the sector and correlation
caps, the volatility and drawdown ceilings, the CVaR budget and its confidence
level are **placeholders** — no document in this repository names them, they are
recorded in the YAML rather than defaulted in code precisely so the gap is
visible in a diff, and `governance.md` §9 makes them the Founder's to set before
any capital is at risk.

Unlike the M6.1b sizing values, these are **not structurally bounded**: there is
no ceiling above them because they *are* the ceilings. What stops a limit
widening is the absence of a widening path on a live one.

## The declared port, and what was built against it

`qrp.core.ports.trading.RiskPort` declares
`evaluate(proposed: tuple[Order, ...], portfolio: PortfolioState) -> RiskDecision`.
Orders are **P9**, and `PortfolioState` is still a placeholder Protocol, so
implementing that signature is not available to this milestone.

What exists to be ruled on is M6.1b's `SizedAllocation`, and that is what
`RiskEngine.evaluate` takes. The verdict type is named `RiskRuling` rather than
`RiskVerdict` because `RiskVerdict` is already the `StrEnum` on the declared
port, and two different things under one name is how a refusal gets read as an
enum member. **No port signature was amended.**

## What is next

**P7.1b** builds the kill-switch FSM with its documented manual reset, the
circuit breakers, and activates the no-order-bypasses-Risk gate — which ADR-0028
has already made structural, so it binds on real code the moment it is switched
on.
