# The execution contract

`roadmap.md` P2.3 T3, `architecture.md` §5.2/§5.3/§16, `skill.md` §16.

`skill.md` §16 names **research-to-production skew** as the most costly
engineering failure in a quant platform, because it invalidates every validated
result without announcing itself. The architecture's answer is one claim:

> The live and backtest sequences are identical apart from the adapter and the
> event source. `Strategy`, `Portfolio`, `Risk` and `ExecutionPort` are
> byte-identical across backtest, paper and live.

Until P2.3 that claim was a docstring. Nothing would have caught a backtest-only
convenience method, a simulator returning a richer acknowledgement than a broker
can produce, or an adapter raising a vendor exception the domain has never heard
of. **`tests/execution_contract/` makes the claim mechanical: divergence becomes a
test failure rather than a production surprise.**

---

## 1. What the suite guarantees

For any implementation, six things:

### 1. The public surface is *exactly* the port

No missing method, and — the assertion that earns its keep — **no extra public
method**.

This is the one the type system cannot make. Protocols are structural, so an
implementation with extra methods still type-checks. Nobody adds
`fill_immediately` to a simulated broker maliciously; it appears because a
backtest can trivially provide it and a test is easier to write with it. Then a
strategy uses it, and the strategy no longer runs in live — and every result
validated through that path is unreproducible.

### 2. The signatures name only `core` types

`submit(order: Order) -> OrderAck`, `cancel(client_order_id: str) -> OrderAck`,
checked against resolved annotations. An adapter type on the port surface is a
dependency the domain cannot express and a swap it cannot survive.

### 3. Acknowledgements satisfy `OrderAck`

Asserted with `isinstance`, so the domain can read an ack through the declared
Protocol alone and never needs an adapter's concrete class.

### 4. Idempotency on `client_order_id` holds identically

Re-submitting an accepted order is reported as a duplicate and does not
double-book. Without this, a simulator that double-books and a broker that
deduplicates would both pass — and a strategy validated against the simulator
would trade twice as much in production as it did in the backtest. A reconnect is
exactly when a re-submission happens (`architecture.md` §10.2).

### 5. Submission order is observable and preserved

### 6. Errors are `qrp.core` exceptions

Submitting an order that is not `RISK_APPROVED` raises a `QRPError`, never an
adapter-native exception. An adapter that raised `ibapi.ClientError` would force
the domain to import a broker library to handle it — which contract 4 forbids, and
which would differ per runtime anyway, so the handling code could not be shared.

### What it deliberately does not test

Fills, prices, slippage, latency, partial execution, retries, reconciliation.
Those are P8/P9 **behaviour**, not contract. Asserting them here would make the
suite unpassable by a live adapter, which would defeat its purpose entirely.

---

## 2. How P8, P10 and P11 consume it

Subclass, supply the implementation, inherit every assertion:

```python
import pytest

from qrp.core.ports.trading import ExecutionPort
from tests.execution_contract import ExecutionPortConformance


class TestSimulatedBroker(ExecutionPortConformance):
    @pytest.fixture
    def execution_port(self) -> ExecutionPort:
        return SimulatedBroker(...)
```

That is the whole integration. `approved_order` and every assertion come from the
base class. `tests/execution_contract/test_reference_conforms.py` is the worked
example, and it is four lines long.

**Do not copy the suite into a phase package.** A forked conformance suite
converges on whatever its owner already does, which is the failure it exists to
prevent. If an implementation cannot satisfy an assertion, that is a finding about
the implementation — or an argument for changing the contract *here*, in one
place, with an ADR.

| Milestone | Implementation | Consumes the suite |
|---|---|---|
| P8.1 | Simulated broker in `qrp.backtesting` | Yes |
| P9.2 | Broker adapters in `qrp.execution` | Yes |
| P10.1 | Paper runtime | Yes |
| P11.1 | Live runtime | Yes |

The suite lives under `tests/` rather than in `qrp/` deliberately: it is a testing
artifact, and putting a pytest dependency inside a shipped package to serve three
future milestones would be an abstraction built for later.

---

## 3. The suite is itself tested

A conformance suite that nothing can fail guarantees nothing — it would pass
identically if every assertion were `assert True`.

`test_suite_rejects_non_conforming.py` therefore runs five stubs, each breaking
exactly one clause in the way a real implementation plausibly would, and asserts
each is caught by **the specific assertion that guards it** — not merely that
"some test fails". This is the discipline of the import-contract mutation gate
(`roadmap.md` M0.2) applied to the execution contract.

| Stub | Defect | Caught by |
|---|---|---|
| `BacktestOnlyHelperBroker` | Extra public method | `test_declares_no_method_the_port_does_not` |
| `DoubleBookingBroker` | Re-submission books twice | `test_resubmission_is_reported_as_a_duplicate` |
| `VendorErrorBroker` | Adapter-native exception | `test_submitting_an_unapproved_order_raises_a_core_exception` |
| `ConcreteAckBroker` | Concrete ack type on the port surface | `test_submit_signature_names_only_core_types` |
| `MissingCancelBroker` | Missing port method | `test_declares_every_port_method` |

A sixth test asserts the same five assertions **accept** the conforming
reference — because a suite that rejects everything is as useless as one that
accepts everything.

The stubs are cast to `ExecutionPort` deliberately: Protocols are structural, so
an extra public method or a vendor exception is not a type error. The type system
cannot see these defects, which is exactly why the suite must.

---

## 4. The port change this required

`OrderAck` was declared at M1.1 as an empty marker Protocol. P2.3 added two
members — an **additive** refinement, reported against M1.1's Definition of Done,
following the `adjusted` precedent from P2.1:

```python
@runtime_checkable
class OrderAck(Protocol):
    @property
    def client_order_id(self) -> str: ...
    @property
    def is_duplicate(self) -> bool: ...
```

Both are the minimum required to make `ExecutionPort`'s *own* stated guarantees
observable, and an unobservable guarantee cannot be conformance-tested:

- Without `client_order_id`, a caller cannot correlate an acknowledgement to the
  order it acknowledges — the ack carries no usable information.
- Without `is_duplicate`, the idempotency contract already written in
  `ExecutionPort`'s docstring has no observable consequence.

Nothing venue-specific was added: no venue order id, no timestamp, no status enum.
Those belong to the concrete acknowledgement at P9.1, which may carry whatever a
venue returns provided it still satisfies this Protocol.

`ExecutionPort` itself — `submit` and `cancel` — is **unchanged**. P2.3 confirms
the M1.1 declaration is sufficient for all three runtimes.

---

## 5. The reference implementation

`InMemoryExecutionRecorder` records submissions and cancellations. It **routes
nothing, fills nothing, and prices nothing** — no matching, no slippage, no
partial fills, no venue model. All of that is P8.1 and P9.

It exists for one reason: a conformance suite that has never been shown to pass
anything is as untrustworthy as one that has never been shown to fail anything.

---

## Related

- [`docs/domain.md`](domain.md) — `Order`, the lifecycle FSM, `ClientOrderId`
- [`docs/realtime_ingestion.md`](realtime_ingestion.md) — the other half of P2.3
- [ADR-0008](adr/0008-port-protocol-adapter-split.md) — ports in `core`,
  implementations in adapters
- [ADR-0010](adr/0010-order-fsm-missing-edges.md) — two open edges in the order
  FSM, unaffected by this milestone
