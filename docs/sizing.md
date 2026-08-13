# Position sizing

**Ratified ADR-0024 Option C.** The invariants live once in `qrp/core/sizing.py`;
the application lives in exactly one package, and the Founder named **`risk`**.

!!! danger "Nothing here can refuse a position"
    The Risk Engine's veto is **P7.1a and does not exist yet**. What this
    produces is a **proposal**, not an authorisation. Reading a sized allocation
    as approved would be reading a calculation as a decision.

## Why the split exists

`architecture.md` §4.9 and `skill.md` §9 assigned fractional Kelly with hard caps
to `portfolio`. §9.2's pre-trade table and `roadmap.md` P7.1 T3 assigned the same
controls to `risk`. Five citations across three documents, three one way and two
the other.

**Two implementations of one cap do not raise when they disagree.** They size
wrong, and every downstream number stays plausible while resting on a position
neither module believes it authorised. M6.1 was split rather than guessing, and
ADR-0024 resolved it: the invariant in the kernel, the application in `risk`.

## Never full Kelly, and it is unconstructible

`skill.md` §9: full Kelly assumes the probabilities are **known**. Under
estimation error it over-bets catastrophically — overestimating edge by ~10% can
nearly double the recommended bet, and **betting at twice-Kelly drives the excess
growth rate to zero**. Half-Kelly captures roughly 75% of the growth rate at
about half the volatility and drawdown.

So the ceiling is not checked at a call site, it is **unreachable**:

```
InvariantViolationError: a Kelly fraction of 1.0 exceeds the structural
ceiling of 0.5. skill.md 9: full Kelly assumes KNOWN probabilities …
```

`KellyFraction`'s entire public surface is `{half, quarter, apply, value}`.
There is no full-Kelly constructor, no setter, and a test asserts that surface by
inspection so a future one fails there rather than in review.

## The cap

**Ceiling 0.20**, from `skill.md` §9's 15–20% standard band — 20% is the band's
*upper bound*, so it is a ceiling and never a target. The **operating value is
configured** and has no default.

`PositionCap` is **tighten-only**: `tighten()` is the sole mutator and there is
no relax method to guard, following M5.1's `RetirementCriteria`. `skill.md` §14
is why — de-sizing thresholds are fixed before deployment, when the operator is
calm, precisely so they cannot be softened while a strategy is losing.

### The binding is recorded, not silent

The cap binds **after** Kelly and after volatility scaling, because it is the
hard constraint and a scaling step applied afterwards could push a position back
above it.

A capped position is **distinguishable on the output**:

| instrument | uncapped | applied | `cap_bound` |
|---|---|---|---|
| BIG | 0.400 | 0.10 | **True** |
| SMALL | 0.0250 | 0.0250 | False |

ADR-0010's precedent: veto rate had to be answerable from order state rather than
by a join against another table. **An unrecorded cap event is a sizing decision
nobody can audit afterwards**, and `governance.md` §9 makes sizing non-delegable.

## Volatility targeting, and its feedback caveat

Gross exposure scales as target over forecast, so it decreases monotonically as
forecast volatility rises — and is then **bounded**.

| forecast vol | scale (target 0.15, bound 2.0) |
|---|---|
| 0.0001 | **2.0** (bound) |
| 0.05 | **2.0** (bound) |
| 0.10 | 1.5 |
| 0.15 | 1 |
| 0.30 | 0.5 |
| 0.60 | 0.25 |

!!! warning "Inverse-volatility targeting feeds back"
    `skill.md` §9: a quiet market raises the scale, and the **deleveraging when
    volatility reverts is itself destabilising** — and correlated across everyone
    running the same rule. The bound is what keeps that finite, which is why
    `max_leverage` is **required** rather than defaulted. Without it, a
    vanishingly quiet market implies unbounded leverage.

## The sibling contract, and why the payloads live in `core`

Contract 2 makes `strategies | portfolio | risk` **independent siblings**, so
`qrp.risk` cannot import `qrp.portfolio`. But sizing needs two things `portfolio`
computes: the relative weights, and a volatility forecast.

The resolution is Option C's own shape applied twice more. `VolatilityForecast`
and `RelativeAllocation` are **kernel-resident frozen types**: `portfolio`
produces them, `risk` consumes them, neither imports the other, and the runtime
wires them at the application layer where composition belongs.

**No second estimator exists.** Recomputing weights, covariance or volatility
inside `risk` would be the ADR-0013 failure shape in a new place — two
implementations disagreeing about a boundary case, nothing raising, the position
simply wrong. A test asserts by AST walk that `qrp/risk` defines nothing named
for an estimator and imports no sibling package.

## Knowability

The sized output's `available_ts` is the **maximum** over its inputs', enforced
as a constructor invariant rather than computed on demand, continuing the chain
**feature → signal → target weight → size**. A caller cannot assemble an
allocation claiming to have been actionable before its inputs existed.

`qrp/risk` imports `qrp.knowability` directly — since M2.5 it no longer needs the
parameterise-and-enforce-core-side workaround `strategies` and `portfolio` used.

## Configuration

Operating values come from `config/risk/baseline.yaml` per ADR-0006's split.
**None has a default**; an unconfigured one fails at construction:

```
2 validation errors for SizingSettings
volatility_target
  Field required [type=missing, …]
max_leverage
  Field required [type=missing, …]
```

That group's own note warns that a limit in YAML *"could be widened by editing a
file rather than by passing the Risk Authority's review"*. **The concern is
answered structurally, not by trust:** the ceilings are not in configuration.
A YAML file may choose a cap of 0.05 or 0.20; it cannot choose 0.25, because
`PositionCap` refuses to hold the result. The P7.1 controls the note is really
about — the CVaR/ES budget, drawdown limits, kill-switch thresholds — remain
absent.

## The port-ordering conflict, reported not resolved

**`SignalPort.resolve()` was not implemented, and this is why.**

`qrp/core/ports/research.py` declares a chain in which sizing happens **before**
portfolio construction:

- `SignalPort.resolve(...)` returns sized intents — *"Combine raw signals into
  sized intents"*
- `PortfolioConstructorPort.target_weights(...)` **takes** those sized intents
  and returns weights

Ratified ADR-0024 makes `risk` the applier, which is **after** portfolio
construction — M6.1a's relative weights are what this milestone turns into
capital at risk. The two orderings are opposite. `PortfolioConstructorPort`'s
docstring also still says `portfolio` performs *"volatility targeting, and
fractional Kelly capped at one half"*, which is the §4.9 assignment ADR-0024
overrode.

`governance.md` §8.6: **report the conflict, do not resolve it by assumption.**
Reconciling it means amending either the port signatures or `architecture.md`
§4.9 — both boundary changes above Tier 2. Recorded here and in ADR-0024's
implementation note; **neither reading was implemented.**

## What is next

**P7.1a** builds the Risk Engine's controls and its `Approval | Veto` verdict —
the first thing that can refuse a sized allocation. **P7.1b** builds the kill
switch and activates the no-order-bypasses-Risk gate, which ADR-0028 has made
structural.
