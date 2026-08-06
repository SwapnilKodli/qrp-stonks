# The strategy framework

`qrp/strategies/` implements `StrategyPort` (`ROADMAP.md` P5.1). It is a plugin
framework in which the economic rationale and the retirement criteria are
**registration-time constraints**, not documentation.

---

## 1. No edge, no registration

`skill.md` Axiom 2 requires a strategy to state **why an inefficiency exists
before any backtest is trusted**, and `skill.md` §1 puts the null hypothesis at
"no edge" with the burden of proof on the strategy. `ARCHITECTURE.md` §6 already
makes `edge_rationale` a mandatory field.

Making it mandatory *at registration* is what turns it from a field somebody may
leave empty into a constraint. `StrategyDefinition` validates it at construction,
so a strategy without a rationale **cannot be built**, let alone registered.

Refused: empty, whitespace-only, twenty-plus placeholder forms (`TODO`, `TBD`,
`n/a`, `it works`, `makes money`, `backtest is good`, …), and anything under 60
characters — a label is not a reason.

Accepted, deliberately: a rationale that *mentions* a placeholder word while
making a real claim. The check matches the whole stripped value, not a substring,
because over-rejection teaches contributors to write *around* a check rather
than to it.

**The failure this prevents** is a strategy that backtests beautifully, ships,
and decays on schedule because nobody ever asked which inefficiency it was
harvesting. That failure is silent at the moment it happens.

### What the check cannot do, stated rather than implied

**It cannot verify a rationale is true.** No mechanism can. It verifies a claim
was *made*: present, not a placeholder, long enough to be a sentence.

That is the same limit `GOVERNANCE.md` §8.8 states for measured reversal cost —
enforcing form is not enforcing truth — and it is written into the validator's
docstring rather than left for a reader to discover. A test asserts the docstring
says so, because a validator that implied it had verified the rationale would be
the exact overclaim the §8.0 discipline audit found elsewhere.

---

## 2. Retirement criteria are fixed, and there is no path to relax them

`skill.md` §14 fixes retirement criteria **before** deployment and forbids
relaxing them while a strategy is losing. `GOVERNANCE.md` §9 makes limit-widening
non-delegable.

**The structural consequence:** `RetirementCriteria` is a frozen dataclass whose
only mutator is `tighten()`, which refuses every value that would make retirement
less likely. There is no `relax`, no `widen`, no `with_`, no setter. A caller
holding a criteria object cannot loosen it, **because the method that would do so
does not exist.**

| Criterion | Tightening means | Refused |
|---|---|---|
| `max_drawdown` | **lower** — less loss tolerated | any value ≥ current |
| `min_sharpe` | **higher** — a harder bar | any value ≤ current |
| `max_days_underwater` | **lower** — retires sooner | any value ≥ current |

Equal values are refused too: equal is not tighter, and accepting it would blur
the direction check.

**Why structural rather than a policy.** The moment somebody wants to move a
retirement threshold is precisely the moment it is about to trigger. A rule that
depends on nobody editing a number during a drawdown is not a rule. §14's
phrasing — *cannot be relaxed while a strategy is losing* — describes a
temptation, and the answer to a temptation is to remove the affordance.

If a criterion is genuinely wrong, that is a **new strategy version with its own
rationale**, not an edit to this one. The content hash covers the criteria, so
changing them under the same key is refused.

A test verifies **reflectively** that no public name in the module contains
`relax`, `widen`, `loosen`, `soften`, `extend`, `override` or `reset` — because
the failure this prevents arrives with a helper added later by someone who
thought an escape hatch was reasonable during an incident.

---

## 3. The lifecycle

```
PROPOSED ──> PAPER ──> LIVE
    │          │         │
    └──────────┴─────────┴──> RETIRED   (terminal)
```

One explicit transition mapping, following the `qrp.core.order` precedent. All
sixteen ordered pairs are tested.

**Every non-terminal state can reach `RETIRED`.** Stopping is always available,
without ceremony. The asymmetry between how easy it is to retire and how
deliberate promotion is, is the point: §14 fixes the criteria, and acting on them
must never be the harder path.

**`LIVE` cannot return to `PAPER`.** Demoting a live strategy *is* retirement —
the capital came off the table either way — and a `PAPER` state reachable from
`LIVE` would be somewhere to park a failing strategy while its criteria were
reconsidered, which is the exact manoeuvre §14 forbids.

**`RETIRED` is terminal.** A retired strategy is never revived; a new attempt is
a new strategy with its own rationale, because the evidence that retired the old
one is part of the record (`skill.md` §22).

---

## 4. Signals: intent, never size

A `Signal` carries a direction, a conviction in `[0, 1]`, an `asof` and an
`available_ts`. It carries **no size, no order, no venue**.

- `direction` is an enum, not a signed number. A signed float invites a caller to
  read magnitude as size.
- `conviction` is named conviction rather than weight for the same reason. It is
  an *input* to sizing, which happens at P6, behind the risk veto.
- Values outside `[0, 1]` are refused, because a value outside the unit interval
  suggests conviction is being used as a size.
- Floats are refused: conviction feeds a threshold comparison, and binary
  floating point can straddle a boundary.

`qrp.strategies` imports neither `qrp.risk` nor `qrp.execution` — import-linter
contract 3, with mutation cases, plus an AST check in this suite. A strategy
structurally cannot reach around the veto or place an order. **Sizing is P6, the
veto is P7, routing is P9.**

### `asof` and knowability

`asof` is mandatory everywhere and has no default, asserted reflectively over the
module's public surface. A signal's `available_ts` is the **maximum** over its
input features' — the M4.1 propagation rule one layer up. A signal is actionable
only once the last feature it depends on was knowable.

The `available_ts <= asof` invariant is enforced **on the value object**, in
`Signal.__post_init__`, the same place `qrp.core.event.Event` enforces its
single-row version. It cannot be bypassed by constructing a `Signal`.

### An ADR-0013 finding, reported not resolved

`qrp.strategies` **cannot import the leakage guard.** Contract 4 forbids a domain
package from importing `qrp.data`, which is correct and deliberate — and it is
**ADR-0013's tension surfacing one layer up**: the guard lives in `qrp/data`, and
a second consumer outside `qrp.data` has now appeared, exactly as 0013 predicted.

No second guard was written; that is forbidden and would be the worst option
available. Instead:

1. **The guard has already run.** `qrp.features.parity.execute` asserts
   knowability at the feature boundary before any transform sees a row.
2. **The knowability column name is a parameter, not a redeclared constant.**
   `AVAILABLE_TS_COLUMN` keeps exactly one owner; callers that already import it
   pass it in. There is deliberately no default — a default would be a second
   copy of that name, free to drift.
3. **The invariant lives on the value object**, which is core-owned and needs no
   adapter.

This is an input to ADR-0013, not a resolution of it.

---

## 5. Plugin discovery does not execute plugin code

`discover()` returns `StrategyDeclaration` objects — name, import target **as a
string**, and distribution. It never calls `EntryPoint.load()`.

`load()` imports the target module, which runs its top-level code. A discovery
that loaded would execute arbitrary third-party code merely to answer "what is
available?", one plugin raising on import would break discovery for **every
other** plugin, and a malicious plugin would not need to be selected in order to
run.

Loading is a separate, deliberate act by the caller on a declaration it has
chosen. A test asserts `.load()` appears nowhere in the package.

---

## 6. What this milestone deliberately does not contain

- **No position sizing or portfolio construction** — P6.
- **No risk limits or veto** — P7.
- **No backtesting, CPCV, DSR or PBO** — P8.
- **No order routing** — P9.
- **No ML models or meta-labelling** — P12.
- **No graph-derived signals** — M3.3 deferred; nothing here substitutes for it.

### `SignalPort` is not implemented, and why

`qrp.core.ports.research.SignalPort.resolve` returns `SizedIntent`, and
`_payloads.py` declares `SizedIntent` a **P5.1** concrete type. But producing one
requires meta-labelling — an ML model, which is P12 — and yields a **size**,
which this milestone forbids.

**That is a genuine conflict between M1.1's port declaration and M5.1's scope**,
and it is reported rather than resolved by assumption. `StrategyPort` and the
`Signal` concrete type are implemented; `SignalPort` and `SizedIntent` are left
for the milestone that owns the meta-model.
