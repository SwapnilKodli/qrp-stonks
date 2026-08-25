# The composed decision path

**signal → target weights → sizing → Risk → order.** Every piece has existed
since P6.1b. None of them had ever run together, and this is the first time they
do.

`skill.md` §16 makes one execution abstraction shared by backtest, paper and live
the single most effective defence against research-to-production skew. P8.1c
proved the four domain objects are shared. **Composing them is the platform's
highest-value integration test**, because it is the only thing that exercises
every seam at once.

The package is **`qrp/execution/`** — `architecture.md` §3.1 declares no
composition package, so it goes in the lowest existing layer that can see
everything the path needs. `lint-imports` reports **9 kept, 0 broken**.

## Parameterised by its port, structurally

`.importlinter` contract 2 puts `execution` **below** `backtesting`. So
`qrp/execution/composition.py` cannot import `SimulatedBroker`,
`MarketSnapshot`, `ReferenceRun` or any other backtest type — **the names are not
in its reach**. A composition written for the backtest fails `lint-imports`
before it fails a test.

P10 and P11 supply a different `ExecutionPort` and change nothing else.

!!! note "The contract cannot fire on a rename, so a second check exists"
    If `SimulatedBroker` moved into `qrp.core` tomorrow, contract 2 would be
    satisfied and the composition would still be backtest-specific.
    `tests/architecture/test_composition_is_port_parameterised.py` walks the
    module's AST for the shapes a layer contract does not see — a type named in a
    string annotation (which is what every annotation becomes under `from
    __future__ import annotations`), and a duck-typed attribute access. Both are
    run against planted violations.

## Knowability is a chain, and this is where it closes

```
feature → signal → target weight → size → price → order
```

Every link takes the **maximum** over its inputs, each enforced by the type that
owns it:

| link | owner | rule |
|---|---|---|
| feature → signal | `signal_available_ts` | max over the feature frame |
| signal → target weight | `TargetWeights.from_signals` | max over the signals |
| weight → size | `size()` | max of the allocation and the volatility forecast |
| size → **price** | `DecisionOutcome` | max of the sizing and every reference price |

**The price link is new here**, and it is the one nothing upstream could have
caught: no earlier link sees a price, so a quantity computed from one that was
not yet knowable is a look-ahead with no other guard in front of it.
`ReferencePrice` therefore carries an `available_ts` like any other input.

`DecisionOutcome.__post_init__` closes the chain: `available_ts` may never exceed
`asof`. Tested **as a chain** — a late signal's knowability has to surface in the
allocation, the allocation's in the sizing, and the sizing's in the outcome —
rather than as four isolated properties that each hold and never meet.

## The one conversion this layer performs

`RelativeAllocation`'s own docstring names the gap: `TargetWeights` lives in
`qrp.portfolio`, contract 2 makes `strategies | portfolio | risk` independent
siblings, and neither imports the other — so the payload crossing that boundary
is kernel-resident and **somebody above both has to carry it across**.

That somebody is this module, and carrying is all it does. No covariance, no HRP,
no re-weighting.

!!! warning "float → Decimal, stated because it is real"
    `Weights` carries `float` because HRP is computed in NumPy;
    `RelativeAllocation` requires exact decimals. The conversion goes through
    `Decimal(str(value))` — the idiom P8.1b's cost model and P7.1a's EVT fit both
    use at the same boundary. `Decimal(0.1)` would carry the binary
    representation's full error into a type that looks exact, and a test asserts
    the two differ.

## The risk port is bound per cycle

A real shape mismatch, and worth naming. `RiskPort.evaluate` receives the
**orders** and the **book**; the Risk Engine rules on a `SizedAllocation`, and
`RiskEngineGate` binds that at construction. So a new gate is needed per cycle —
but `OrderManager` takes its risk port once, and holding one manager for the
pipeline's lifetime is what makes idempotency span cycles rather than resetting
with each one.

`CycleRiskPort` resolves it: constructed once, **rebound** inside `run()` before
any order is placed, released in a `finally`.

```
InvariantViolationError: the risk port was asked to rule with no sized
allocation bound. That happens only outside a decision cycle, and there is no
honest answer: approving would approve a book nobody sized, and vetoing would
refuse orders nobody proposed.
```

`skill.md` §10 makes the veto a power over every other module, which means it has
to be answering about something.

## What the composition does not do

**It does not produce fills, and it does not price them.** The `ExecutionPort`
contract ends at an acknowledgement; execution reports arrive from wherever the
port came from and are applied through `apply_execution_report`. Pricing a fill
is P8.1b's cost model, which lives in `qrp.backtesting` and is deliberately out
of reach.

A backtest wires the two together — `tests/execution/test_composition.py` does
exactly that, because a test can see both layers and the composition can see only
one. **That asymmetry is the guarantee**, and paper and live will wire it the same
way with a different port.

**It computes no statistic, no weight and no risk figure.** HRP is
`qrp.portfolio`'s, sizing is `qrp.risk.sizing`'s, the veto is the Risk Engine's,
and the order lifecycle is `qrp.execution.manager`'s.

## Determinism

`canonical()` renders a cycle's trace with every ordering derived from **sorted
content**, never from iteration order — P8.1d's lesson unchanged, because CPython
randomises `str` hashing per process. `digest()` is a SHA-256 over it.

Verified across **three `PYTHONHASHSEED` values in separate subprocesses**, the
set P8.1d pinned: zero disables randomisation, the other two enable it with
different tables.

## Quantities round down

`quantity = floor(capital × fraction ÷ price, lot_size)`.

**Down, never up.** Rounding up would size a position above the fraction the cap
permitted, and `skill.md` §9's cap is a hard constraint rather than a target. A
price in a different currency from the capital base is refused: converting
silently would fold an exchange rate into a position size.

## What is next

P10.1 T1 — *"wire the SAME `Strategy/Portfolio/Risk/ExecutionPort` to a paper
adapter"* — is satisfied except for the adapter, and the adapter is what
[ADR-0030](adr/0030-zero-expenditure-until-profitability.md) blocks. The
sequencing adjustment is recorded in `roadmap.md` at Phase 10.
