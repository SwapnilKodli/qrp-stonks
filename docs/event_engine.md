# The event engine

`skill.md` §11: the defence against look-ahead is **an event-driven architecture
in which data arrives as a time-stamped stream, making look-ahead structurally
impossible** — not a test. `architecture.md` §8.3: the engine physically delivers
data in time order, and **there is no API to peek forward**.

This is the milestone that turns the platform's central scientific claim from
something tested into something structural. Everything P8.2 and P8.3 measure is
measured on top of it.

## Where it lives

The crate is `rust/event_engine`, built by maturin and landing at
**`qrp._event_engine`** — a private compiled submodule of `qrp`, **not a new
top-level package**. That mattered enough to check rather than assume: contract 5
is `exhaustive = True` over the children of `qrp`, so a new top-level package
would have been a `.importlinter` amendment and a Tier 3 boundary change.
Verified empirically — `lint-imports` reports **9 kept, 0 broken** with the built
extension present in the tree.

`qrp/_event_engine.pyi` carries the types, because `mypy --strict` cannot see
inside a compiled extension. The stub is compared against the **runtime** surface
by `tests/architecture/test_event_engine_surface.py`, so a drift fails there
rather than type-checking a shape that does not exist.

## The queue model

One `BinaryHeap`, monotonic in event time. Submit events in any order; they are
delivered earliest-first.

```python
engine = EventEngine()
engine.submit(event_ts, available_ts, kind, payload)
for event in engine:          # the engine IS the iterator
    ...                       # engine.now() == event.event_ts
```

The payload is an **opaque string the engine never interprets**. The engine
transports events; it does not contain strategy, portfolio or risk logic.

## Why there is no forward peek

Not guarded — **absent**. The complete exposed surface, enumerated from the
running extension:

| type | surface |
|---|---|
| `EventEngine` | `submit` · `now` · `delivered` · `started` · `__iter__` · `__next__` |
| `DeliveredEvent` | `event_ts` · `available_ts` · `kind` · `payload` · `delivery_sequence` · `canonical` |

No `peek`, no `remaining`, no `pending`, no `__len__`, no `is_empty`, no
`__getitem__`, no `__contains__`.

!!! danger "A count of what is still queued is information about the future"
    Even without its contents. A strategy that knows three more events are coming
    today knows something about today it could not have known at the time. So
    exhaustion is signalled the only way that leaks nothing: **`__next__` raises
    `StopIteration`**, which a caller learns by having already consumed
    everything.

`delivered` is the mirror image and is safe: it counts what has **already**
happened.

The enumeration is asserted in full rather than filtered, so adding a method
fails the gate and has to be argued for. A second assertion checks that the
*expected surface itself* contains no forward-peek name — without it, widening
the expectation to admit a `remaining` would make the enumeration pass while the
guarantee was gone.

## The tie-break, which is where determinism dies

Events sharing a timestamp need a **total order** or the engine is
non-deterministic. The order is lexicographic over:

```
(event_ts, available_ts, kind, payload)
```

**Entirely content-derived, with no reference to arrival order.** `QueuedEvent`
has exactly those four fields, so there is nowhere for an insertion index to
live — asserted by reading the struct, not by trusting the comparator.

That choice is forced, not stylistic. Ordering ties by insertion sequence is what
a queue does by default and is simpler, but it makes the delivered stream a
function of the order events happened to be submitted in. **M6.1a's HRP was
exactly that defect**: correct in isolation, wrong in aggregate, 0.61 absolute
weight divergence, and it passed every test that ran it alone. A content-derived
order means a shuffled submission of the same events replays identically.

Two events identical in all four fields are interchangeable by construction, so
any order among them produces the same stream.

`delivery_sequence` is assigned **on delivery, never on submission** — an output
of the ordering rather than an input to it. Assigning it at submission time would
smuggle arrival order back in through the payload.

## One clock

The engine owns event time. `now()` moves only in `__next__`, and **nothing in
the crate reads a wall clock** — no `std::time`, no `SystemTime`, no `Instant`,
no `chrono`. A scan asserts it across the FFI boundary, where a Python-side check
cannot reach.

`now()` **raises before the first delivery** rather than answering zero. A
default would be an instant the engine never occupied, and a caller comparing
against it would be comparing against a fiction.

The scan strips comments before matching. Its first draft did not, and fired on
the crate's own documentation — which *names* `SystemTime` while reading no
clock. That is defect #7's shape, a check keyed on a token's appearance rather
than on the thing the token names, and the same trap ADR-0028 removed from the
no-order guard. The stripper has its own negative control.

## Determinism, and its bounds

**Guaranteed:**

- The same input stream replayed twice produces a byte-identical delivered
  stream.
- The same events submitted in **any** arrival order produce an identical
  stream. All 120 permutations of the baseline fixture are checked, plus
  Hypothesis over arbitrary content and arbitrary rotations.

**Not guaranteed, and out of scope here:**

- Determinism of anything the engine *drives*. A strategy that reads a wall clock
  or an unseeded RNG is non-deterministic whatever the engine does; `skill.md`
  §17 puts that obligation on the caller.
- Cross-platform bit-identity of floating-point results. Nothing here produces a
  float — timestamps are `i64` and payloads are strings — but P8.1b's cost model
  will, and that is where the question becomes live.
- The golden-master proof itself, which is **P8.1c**.

Hashing happens on the Python side, over the `canonical()` form the engine emits.
Adding a hash dependency to the crate would be a technology selection this
milestone has no mandate for.

## Rejection at the boundary

Two conditions are **refused at ingestion**, never filtered:

| condition | why |
|---|---|
| `available_ts > event_ts` | The platform could not have known the event when it occurred, so acting on it at `event_ts` is look-ahead. `architecture.md` §8.3 rejects a feature whose `available_ts` exceeds its `decision_ts`; an event's own timestamp is the decision time it would be acted on at. |
| `event_ts < now()` | The clock has already passed it. Delivering it would run time backwards; queueing it silently would drop it from the run. |

!!! warning "A silent filter is indistinguishable from correct data"
    It leaves nothing to audit. Both conditions raise
    **`qrp.core.exceptions.LeakageError`** — the platform's own type, imported
    across the FFI boundary rather than redefined in Rust, so a leak detected in
    Rust is the *same* exception a leak detected in Python raises. Two types for
    one condition is how a caller ends up catching one and missing the other.

`available_ts == event_ts` is legitimate and delivered. So is a submission at
exactly the current instant: equality is not the past.

## The FFI error contract

`contributing.md` §7.3: **a panic across the FFI boundary is a process risk**,
not a test failure. The workspace denies `unwrap`, `expect` and `panic` as clippy
errors, the crate carries `#![deny(unsafe_code)]`, and a file-level scan asserts
no panicking shortcut and **no `#[allow(...)]`** in non-test Rust — so a future
suppression cannot quietly re-admit them.

| condition | Python exception |
|---|---|
| leaking or backwards event | `qrp.core.exceptions.LeakageError` |
| `now()` before first delivery | `LookupError` |
| queue drained | `StopIteration` |

If `qrp.core.exceptions` cannot be imported, the import error itself propagates.
There is no fallback to a generic exception, because a fallback would be a silent
degradation of exactly the signal that matters.

## Benchmarks

Measured on Windows 10 / Python 3.13.7 / rustc 1.97.1, this machine.
**No budget is pinned** — no CI run has corroborated any figure.

| what | mean |
|---|---|
| submit + drain 10,000 events (FFI) | **29.1 ms** |
| one `submit` call (FFI) | **1.89 µs** |

!!! note "The criterion half of T7 was not implemented"
    It would need two things this milestone should not take: **`criterion` as a
    new Rust dev-dependency**, which is a `TECH_STACK.md` record and that file is
    a boundary file no ADR may be authored for here; and **`crate-type = ["rlib"]`
    plus bench-only accessors** on the engine, because a `cdylib` cannot be linked
    from a bench target. The second is the worse cost: it widens the engine's Rust
    surface for measurement only. The FFI benchmark above measures the same hot
    path with neither.

Rust-side coverage is **not counted by any floor**. `check_critical_coverage.py`
reads `coverage.json`, which `pytest-cov` produces for Python only; `cargo test`
carries the crate's unit tests and `cargo clippy -D warnings` gates it, but no
line-coverage number exists for Rust in this repository and none is claimed.

## What is next

**P8.1b** adds the cost model — square-root impact, spread, fees, taxes,
slippage — on top of this engine. **P8.1c** adds fills, queue position, latency,
the parity proof and the golden master, and is where the dormant
no-order-bypasses-Risk gate activates. Both depend on this engine being
deterministic, which it is.
