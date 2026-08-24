# The order runtime: FSM, idempotency, reconciliation, recovery

`architecture.md` §10.1–10.2. The package is **`qrp/execution/`**, which
`.importlinter` contract 2 places above `strategies | portfolio | risk` and below
`backtesting`. `lint-imports` reports **9 kept, 0 broken**.

!!! danger "No broker adapter exists, and none is coming soon"
    `roadmap.md` M9.2's IBKR, Alpaca and CCXT adapters need funded accounts and
    paid market data, and
    [ADR-0030](adr/0030-zero-expenditure-until-profitability.md) sets that budget
    to zero. They are **deferred indefinitely**.

    There is no stub either, and that is deliberate. A stub would let a paper
    runtime be wired against something shaped like a venue that is not one, which
    is worse than the absence: the absence is visible, and the stub is not.
    P8.1c's `SimulatedBroker` is the only `ExecutionPort` implementation on the
    platform and is sufficient for everything scheduled.

## The FSM, compared by parsing

```mermaid
stateDiagram-v2
  [*] --> CREATED
  CREATED --> VALIDATED
  VALIDATED --> RISK_APPROVED
  RISK_APPROVED --> SUBMITTED
  SUBMITTED --> ACKED
  ACKED --> PARTIALLY_FILLED
  PARTIALLY_FILLED --> FILLED
  ACKED --> FILLED
  SUBMITTED --> REJECTED
  ACKED --> CANCELLED
  PARTIALLY_FILLED --> CANCELLED
  VALIDATED --> VETOED
  RISK_APPROVED --> VETOED
  FILLED --> [*]
  REJECTED --> [*]
  CANCELLED --> [*]
  VETOED --> [*]
```

The relation itself lives in `qrp/core/order.py` and has since M1.1.
**P9.1 did not re-implement it, and `qrp/execution/lifecycle.py` holds no second
copy** — a test asserts the module binds no dict, set or frozenset at all,
because a second table is a second thing that can drift from the diagram.

`tests/architecture/test_order_fsm_matches_the_diagram.py` **parses the Mermaid
block out of `architecture.md`** rather than transcribing it. ADR-0010 exists
because this exact diagram was transcribed with two edges missing, and a second
transcription can drift the same way the first did — after which the comparison
proves only that two copies agree.

Both directions are compared. **The extra edge is the more dangerous one**: an
edge the code implements that the diagram does not draw is a path nobody
authorised, and the states between `VALIDATED` and `SUBMITTED` are exactly where
the Risk Engine's veto sits.

## `VETOED` is ours; `REJECTED` is theirs

ADR-0010 refused to conflate them, and said why: doing so *"would permanently
destroy the ability to measure veto rate as a query over order state rather than
a join against `risk_events`"*.

`OrderManager.veto_rate()` is that query. It reads `Order.state` and nothing
else — no risk-events table, no correlation, no second source:

```python
vetoed = sum(1 for managed in self._orders.values()
             if managed.state is OrderState.VETOED)
return Decimal(vetoed) / Decimal(len(self._orders))
```

`rejection_rate()` is the other half, and keeping them separate is the point: a
rising veto rate and a rising rejection rate call for entirely different
responses, and a system that conflated them would show one number moving.

`VETOED` is reachable only from `VALIDATED` and `RISK_APPROVED`; `REJECTED` only
from `SUBMITTED`. Both are asserted by name.

## Accumulated quantity is data, not state

**ADR-0010 Gap 2, ratified as Option 2B on 2026-08-04.** No
`PARTIALLY_FILLED → PARTIALLY_FILLED` self-loop was added, because

> A self-loop is a transition that changes no state. What actually changes across
> successive partial fills is the accumulated filled quantity — data, not state —
> and encoding it as a transition invites the FSM to be treated as an event log,
> which it is not. The event log is the event log.

`ManagedOrder.apply_fill` implements that literally. The **first** incomplete
fill transitions `ACKED → PARTIALLY_FILLED`; every later one adds to the total
and transitions nothing; the completing fill reaches `FILLED`.

!!! note "The ADR's escape hatch was checked, and not taken"
    ADR-0010 recorded that *"if the execution runtime naturally reaches for
    `transition(order, PARTIALLY_FILLED)` on each fill event, Option 2A is a
    one-line change and should be taken then rather than contorting the runtime
    around a purity argument."*

    **It does not.** The accumulation is one addition against a running total and
    the state question is answered once, by comparing that total to the order
    quantity. Nothing was contorted, so the ratified default stands.

### Reported: the field is not on `Order`

ADR-0010 anticipated `qrp/core/order.py` gaining a `filled_quantity` field at
this milestone. **It has not**, and the reason is mechanical rather than a change
of mind: `qrp/core/` is a `BOUNDARY_PREFIXES` entry in
`scripts/check_tier_gating.py`, so editing it demands a ratified Tier 3+ record
that does not exist, and M9.1's own brief says a boundary edit tripping the tier
gate is to be reported rather than made.

The field lives in `ManagedOrder` instead — which is where ADR-0010's own
reasoning puts it. The ADR records that M1.1 *"deliberately omitted it as P9
execution state"*, and `qrp.execution` **is** P9. The gap is between the ADR's
wording and its rationale, and it is reported here rather than resolved by an
unauthorised edit.

## Idempotency: the id, not the lock

`architecture.md` §10.2: *"deterministic `client_order_id`; duplicate submits are
no-ops."* The derivation is `derive_client_order_id`, a pure function of order
content — strategy, instrument, side, quantity, type, limit price, decision
instant, sequence — through SHA-256 over a canonical preimage. Same intent, same
id, in any process on any machine.

A second `place()` of an order already placed **returns the original
acknowledgement and calls the port zero times**. Measured under eight threads
racing through a barrier: one submission, seven duplicates.

A lock is present and it is *not* what provides the guarantee. It closes the
window in which two threads both observe the id as absent; the guarantee is that
a submission which does slip through is recognised by the venue as a duplicate,
which is what `OrderAck.is_duplicate` exists for.

!!! warning "A duplicate is not journalled, and that is a trade-off"
    A no-op that appends to the log is not a no-op, and a replay that saw
    duplicate submissions would have to decide whether each one meant anything.
    So the count lives on `OrderManager.duplicate_submissions` for operational
    reporting and **does not survive the process**. If duplicate-rate history
    turns out to matter operationally, that is a reason to journal them and
    teach recovery to skip them — not something to discover after the fact.

## Journal first, then act

Every step is written to the journal **before** it is attempted. The asymmetry is
the design:

| crash between | leaves | recoverable? |
|---|---|---|
| the write and the act | an entry describing something that may not have happened | **yes** — reconciliation asks the venue |
| the act and the write | an order at a venue that nothing in the log mentions | **no** — an orphan nothing can even name |

Writing first makes the first case the only case.

The journal is append-only and hash-chained, the same construction
`TransitionLog` (P7.1b) and `TrialLedger` (P8.3a) use. `verify` re-derives every
digest, so an entry edited, reordered or deleted from the middle breaks the chain
at that position and every position after it. There is no `amend`, no `delete`
and no `truncate`.

Two implementations, differing in durability alone: `InMemoryJournal` for a
process that does not need to survive itself, and `FileJournal` for one that
does. The file is JSONL at a path the **caller** chooses, versioned as
`JOURNAL_VERSION`, and a file written under a version this build does not know is
refused rather than guessed at.

!!! question "Reported: is a runtime's own log a stored-data schema?"
    `governance.md` §4.2's standing rule makes *"any schema or stored-data
    migration"* Tier 3 regardless of size. Whether an append-only file a runtime
    writes for its own recovery falls under that rule is the Founder's reading to
    make, not this milestone's.

    **Nothing here writes to a database and `migrations/` is untouched.** There is
    no fixed path, no fixed filename, and no migration; the format is
    self-describing and versioned. It is reported rather than assumed either way,
    and no record has been opened.

## Crash recovery

`recover()` is a **pure fold** over the journal. It reads no clock, mints no
identifier, calls no port and re-submits nothing, so replaying a journal twice
yields the identical book. That is what makes it safe to run on **every** start
rather than only after a crash — a recovery routine that could act is one nobody
dares run.

### Two shapes of orphan

| journal ends at | meaning | risk |
|---|---|---|
| `ORDER_SUBMITTED`, nothing after | handed to the venue, outcome unknown | **it may be working right now** |
| `ORDER_CREATED` / `ORDER_VALIDATED`, nothing after | abandoned before submission | none — nothing reached a venue |

`Orphan.reached_the_venue` is the field an operator reads first, and
`RecoveredBook.is_safe_to_resume` is `False` whenever any orphan reached one.
`architecture.md` §10.2 requires *"safe re-sync before resuming"*, and the only
safe case is the one where nothing was left in flight.

**Neither is resolved here.** Resolving the first means asking the venue what it
holds, which needs a broker. Assuming an un-acked order died is the assumption
that loses money quietly.

### Proved by an actual kill

`tests/execution/test_recovery.py` starts a child process that places three
orders, works two of them, leaves the third `SUBMITTED`, and then hangs. The
parent **kills it**, reads the file the child wrote, and rebuilds. A test that
simulated the crash by not calling the next method would prove the fold works and
nothing about whether the entries reached the disk before the process stopped
existing.

## Reconciliation: neither side wins

**The policy, stated once and implemented literally.** The two tempting designs
are wrong in the same direction:

- *Trust the broker*, and a dropped execution report silently deletes an order
  this platform believes it placed.
- *Trust ourselves*, and a fill that happened is discarded, leaving a position the
  book does not carry and the risk engine cannot size against.

Either converts a **detected** inconsistency into an **undetected** one, which is
strictly worse than the inconsistency itself: a divergence you know about is a
phone call; a divergence you resolved wrongly is a loss discovered later.

So `reconcile()` returns a report and changes nothing. There is no `resolve`, no
`repair`, no `adopt`, no `trust_broker` — a test asserts the module offers none of
them. Every `Divergence` requires a non-blank `why_neither_wins` and
`operator_action`; a divergence constructed without them is refused, because an
alert with no stated reason and no stated action is an alert that gets silenced.

| kind | what it means |
|---|---|
| `UNKNOWN_AT_VENUE` | the broker works an order we have no record of. **The most dangerous**: capital is committed and nothing here is sizing against it. |
| `MISSING_AT_VENUE` | we believe an order is working; the broker does not list it. |
| `QUANTITY_MISMATCH` | same id, different quantity — which cannot happen if the id derivation holds. |
| `STATE_MISMATCH` | possibly a race, possibly not, and the log cannot say which. |

`ReconciliationReport.is_clean` being `False` is a **halt condition**, not an
advisory. A runtime that resumes over an unexplained divergence has not re-synced;
it has decided the divergence did not matter.

## Retries are for transport, never for correctness

`contributing.md` §23 names retry-to-mask-flakiness an anti-pattern, and the
distinction is the word *idempotent*. Retrying because the socket dropped is
correct; retrying because the answer was wrong is a way of not noticing that the
answer was wrong.

`RetryableOperation` enumerates the operations that are idempotent **by
construction** — `SUBMIT`, `CANCEL`, `READ_POSITIONS`, `READ_OPEN_ORDERS` — and
there is no member for anything else. A caller who wants to retry a
non-idempotent action has nothing to name it with. `SUBMIT` qualifies *because*
the client order id is content-derived; without that property the entry would not
belong there.

`BackoffPolicy` has **no defaults on any field**: a retry budget is a decision
about how long a disconnected runtime keeps trying before it tells somebody.

### The jitter has no random number generator

Attempt *n* of operation *o* on correlation *c* takes its jitter from a SHA-256 of
those three. No RNG, no seed, no clock — the P8.1c rule.

**What it buys, and what it does not.** It spreads retries across *orders*, which
is what stops a reconnect storm synchronising. It does not spread them across
*processes retrying the same order*, because both would compute the same delay.
The platform is single-writer per order by design; if that stops being true, this
is one of the places that has to change.

## Execution algorithms, benchmarked against arrival price

`skill.md` §12: *"**Prefer arrival-price/IS benchmarking** because VWAP/TWAP
benchmarks can be influenced by the trade itself."*

That is not a preference here — it is the only thing implementable. There is
**exactly one benchmarking function**, `slippage_against_arrival`, and no
`slippage_against_vwap`, no `vwap_benchmark`, and no parameter selecting one. A
test AST-walks the module and asserts the set of benchmarking functions is
exactly that one. A large order *moves* the volume-weighted average price it
would be graded against, so a VWAP benchmark grades a trade partly on its own
impact and reports the worst executions as adequate.

!!! note "Scheduling against volume is not benchmarking against it"
    `vwap_schedule` is still here. Deciding **when** to trade by where the
    liquidity is, is sound. Deciding **how well** you traded against the average
    price you helped set is what §12 rules out. This module does the first and
    refuses the second.

| schedule | `skill.md` §12's note |
|---|---|
| `twap_schedule` | even over time; simple, predictable, **ignores volume** |
| `vwap_schedule` | tracks a supplied volume profile |
| `participation_schedule` | a fixed fraction of forecast volume; **refuses a horizon that cannot absorb the order**, which is a capacity finding rather than an error to route around |
| `implementation_shortfall_schedule` | Almgren-Chriss `X(t) = X₀·sinh(κ(T−t))/sinh(κT)`, `κ = √(λσ²/η)` |

Every schedule's slices are exact decimals that **sum exactly to the parent
quantity**, with the residue on the final slice so a reader can see where it went.

### Where Almgren-Chriss stops being valid

- **Linear temporary impact** — which P8.1b's cost model deliberately makes
  unrepresentable, because the empirical law is a square root. The trajectory is
  therefore the wrong shape at large size, front-loading *less* than a
  square-root cost would justify. It is offered as the published schedule, not as
  this platform's cost opinion.
- **Constant volatility over the horizon**, which `skill.md` §3's volatility
  clustering contradicts directly.
- **A risk aversion the caller states.** No default: `λ` sets the whole
  trajectory, from risk-neutral and back-loaded to risk-averse and front-loaded.

## Values awaiting the Founder

`governance.md` §9 makes production safety non-delegable. Every value below is
**required with no default anywhere in the tree**, and none is set outside the
test suite, which labels its own as fixtures.

| what | status |
|---|---|
| `BackoffPolicy` — base delay, multiplier, ceiling, attempts, jitter | awaiting the Founder |
| `ParticipationRate` | awaiting the Founder |
| `ImplementationShortfallParameters.risk_aversion` | awaiting the Founder |
| the FSM's edges | **decided** — `architecture.md` §10.1, ratified via ADR-0010 |

## Benchmarks

Measured on **Windows 10 / Python 3.13.7, this machine. No budget is pinned** —
`scripts/check_performance_budgets.py` refuses cross-machine comparison and no CI
run has ever executed. Invocation:
`uv run pytest tests/execution/test_benchmarks.py --benchmark-only`.

| what | mean |
|---|---|
| one partial fill applied | **5.9 µs** |
| one legal FSM transition | **10.6 µs** |
| one `client_order_id` derivation | **16.7 µs** |
| one placement through Risk and the journal | **317 µs** |
| one reconciliation pass over 500 working orders | **781 µs** |

The placement figure is the interesting one: four journal entries, one veto
evaluation through the real `RiskEngineGate`, and one submission. The Risk
Engine's control table dominates it, which is the right thing to dominate a
placement — `skill.md` §10 makes the veto a power over every other module, and
paying 300 µs for it is paying for the thing the platform is arranged around.

Reconciliation is 1.6 µs per working order and runs continuously, so it is the
cost that compounds. At a thousand working orders a pass is under two
milliseconds.

## What is next

**M9.2's broker adapters are deferred indefinitely** under ADR-0030.
`SimulatedBroker` is the only `ExecutionPort` implementation and is sufficient for
everything scheduled.

**P12.1** is the next milestone once
[ADR-0032](adr/0032-validation-history-trial-count-persistence.md) is ratified —
the learning loop cannot record trials that survive a process until
`validation_history` exists.
