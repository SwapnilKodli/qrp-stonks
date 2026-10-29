# Paper trading — the Alpaca adapter, and what it is evidence of

M-PAPER.1. The platform's orders reach a system it does not own. This page
records what was built, what was measured, and what paper still cannot tell you.

`architecture.md` §5.2/§5.3 · `roadmap.md` M-PAPER.1 ·
[ADR-0047](adr/0047-alpaca-paper-trading.md)

## Paper is the operating mode, not a stage

The Founder ruled on 2026-08-31 that QRP runs **paper-only across many runs**
until there is confidence in it, and that live capital is not a near-term step.
That ruling is recorded in ADR-0047's status block and it changed the design
target: the adapter is built for something exercised repeatedly, not once for
proof. Two consequences show up in the code.

- **The live endpoint is unreachable structurally**, not by configuration. An
  adapter that runs for months is one whose configuration nobody re-reads, so
  the guarantee cannot live in a configuration file. See below.
- **Idempotency is the venue's, not a dictionary's.** Under repeated operation
  the failure that compounds is a duplicate submission after a restart, and only
  the venue can answer that.

## The live endpoint is not an expression this package can produce

`qrp/paper/endpoint.py` holds one host constant, interpolates it directly, and
exposes `paper_url(path)` — a function with **no host parameter**. Nothing in
`qrp.paper` accepts a host, a base URL or an endpoint.

`tests/architecture/test_paper_cannot_name_a_live_host.py` walks the AST of every
module in the package and checks four properties. It is standing gate **4ax**,
invoked by its own CI step rather than left inside the suite where one `-k` would
stop it running:

| # | property |
|---|---|
| 1 | `PAPER_HOST` is assigned once, to a literal, and begins with `paper-` |
| 2 | no string literal carries a scheme followed by a host |
| 3 | every URL f-string interpolates `PAPER_HOST` immediately after its `://` |
| 4 | `paper_url` takes `path` alone, and every `urlopen`/`Request` is addressed from it |

Property 1 is the load-bearing one: Alpaca's paper host is
`paper-api.alpaca.markets` and its live host is `api.alpaca.markets`, so a
constant constrained to the `paper-` prefix **cannot name the live venue**.

**The check is observed failing in both directions.** Four planted cases copy
the shipped module and mutate one line each — the live host substituted, a host
parameter added to the builder, an absolute URL hardcoded, a `Request` addressed
from a parameter — and each is caught. What is proved to fail is this
repository's own code with one edit, not a straw fixture.

`ALPACA_PAPER_BASE_URL` is the remaining hole, and it is not a code path but a
person: the Founder could paste the live URL into `.env`. It is **checked and
refused by name**, never used to address a request. Refused rather than ignored,
because an operator who believes they configured one venue and reached another
has lost the ability to say where their orders went.

## `VETOED` is ours, `REJECTED` is theirs

[ADR-0010](adr/0010-order-fsm-missing-edges.md) made the two distinct terminals
so veto rate is answerable from state alone. The temptation to conflate them is
real — an Alpaca 4xx and a risk refusal both end with no fill — so they are kept
apart structurally: `VENUE_STATE` maps what the venue says, and `VETOED` is not
in its range. Asserted, not reviewed.

| Alpaca status | `OrderState` |
|---|---|
| `new`, `accepted`, `pending_new`, `accepted_for_bidding` | `ACKED` |
| `partially_filled` | `PARTIALLY_FILLED` |
| `filled` | `FILLED` |
| `canceled`, `expired` | `CANCELLED` |
| `rejected` | `REJECTED` |
| **anything else** | **refused, never defaulted** |

`done_for_day`, `pending_cancel`, `pending_replace`, `replaced`, `held`,
`stopped`, `suspended` and `calculated` are **deliberately unmapped**. Each has
a plausible mapping and none has an obvious one, and an order placed in a state
the venue did not report is a silent misstatement of where capital is.

A venue rejection is **returned, not raised**: `OrderAck` has two members and
adding a third would fork the port for every implementation, so the rejection is
recorded on `AlpacaPaperBroker.rejections` and the caller drives
`SUBMITTED → REJECTED` through `OrderManager.reject`. Raising would abort before
`SUBMITTED` and leave no order for reconciliation to find, while the venue might
well be holding one.

## Reconciliation, against the first counterparty this repository did not write

P9.1 built `reconcile` and proved it against fault-injecting doubles in the test
tree. Alpaca is the first real counterparty it compares against, and **nothing
about the comparison changes**: neither side is authoritative, every divergence
carries both beliefs and an operator action, and no state is altered. The policy
was decided before there was a counterparty to be tempted by, which is the only
time such a policy is decidable.

`AlpacaPaperAccount` is a **separate object** from the broker, because M2.3's
conformance suite requires an `ExecutionPort`'s public callable surface to be
exactly `submit` and `cancel`. A working order in a symbol this platform has no
instrument for **raises rather than being skipped**: that is `UNKNOWN_AT_VENUE`
in its most dangerous form, and dropping the row would report a clean book over
capital nothing is sizing against.

## What was measured

This section records what the venue actually said, as distinct from what its
documentation says. It is filled in by the U4 run.

<!-- U4-TRACE-START -->
**Run of 2026-09-01, 17:55:56Z**, against Alpaca's paper venue with the market
open. `tests/paper/test_real_order_run.py`, on the operator's machine.

### The order, and what came back

| | |
|---|---|
| instrument | AAPL (FIGI `BBG000B9XRY4`) |
| direction | LONG — **stated, not researched** |
| reference price | $250.00 — **stated, not quoted** |
| capital base | $15,000 — stated, chosen so the quantity lands on one share |
| sized fraction | `0.016666…`, uncapped `0.016666…`, **`cap_bound` False** |
| quantity | 1 |
| risk verdict | `APPROVED`, no reasons; broker vetoes `{}` |
| `client_order_id` | `7113da50f137052f807206e1f04c9f38c65646a5594af821da8dcef3ab728719` |
| acknowledgement | `is_duplicate=False`, venue status `pending_new` |
| fill | `filled_qty: "1"`, `filled_avg_price: "324.86"`, filled at `17:55:57.793Z` |
| state after the venue reported | `FILLED`, filled quantity 1 |

Round trip, submission to fill: **0.85 seconds**.

### What the measurement corrected

**The stated price was 23% below the market.** The sizing said $250; the venue
filled at $324.86. The notional is therefore wrong by that ratio — which is not
a defect in the adapter, it is what a *stated* price means. A quote would be
market data, and market data is what U3 is blocked on. Nothing here should be
read as the position having been sized against the market.

**Two guessed error codes were swapped.** The U2 commit shipped fixture shapes
guessing `42210000` for a duplicate submission and `40010001` for a rejection.
The venue's actual answers are the other way round. The fixtures are now
recordings and the guess is recorded here because it is the argument for
recording:

| what | the venue's words, verbatim |
|---|---|
| duplicate | `{"code":40010001,"message":"client_order_id must be unique"}` (HTTP 422) |
| rejection | `{"code":42210000,"message":"asset \"ZZZZINVALID\" not found"}` (HTTP 422) |

### Idempotency — reached, not merely stated

The same stated inputs through a **fresh broker and a fresh pipeline**, so no
local memory could answer: the id derivation is pure, the same
`client_order_id` was minted, and the venue answered `is_duplicate = True` with
the 422 above. **No second order was created.** The local short-circuit could
not have fired — that broker had never seen the order — so the answer came from
Alpaca. That is the half that survives a process restart, and it is the failure
that compounds under repeated operation.

### `VETOED` and `REJECTED`, proved against the venue

An order for `ZZZZINVALID`, an instrument the venue does not list, was sent
deliberately. The venue refused it; the order landed on **`REJECTED`** and
`broker.vetoed` stayed **empty**. Proving ADR-0010's distinction against a
fixture would prove only that this repository can write a fixture.

### Reconciliation, against the real account

A market order that fills in half a second leaves neither side holding anything,
and reconciliation over two empty books is a comparison of nothing — which
`ReconciliationReport` refuses to report as clean. So a **deliberately
unfillable limit order** (a dollar bid for a $325 share) was placed to give both
sides something working, and cancelled at the end of the run.

Reconciliation then compared **1 order against 1** and was **not clean**:

```
[STATE_MISMATCH] 8f77a52468a2da01fddfae97c98b57b80c77eed82880f61e3e6b62e40f277fc0
  ours   : SUBMITTED
  theirs : ACKED
  why    : A state we have not caught up to means a report is in flight; a state
           they have not caught up to means our transition ran before their
           acknowledgement. Only one is benign and the log cannot say which
           without their sequence.
  action : Re-read the broker's view once more. A divergence that clears on the
           next pass was a race; one that persists is not.
```

**Nothing was repaired.** That is the correct outcome and a real one: the venue
had acknowledged the order and this runtime had not yet processed the report.
The first thing reconciliation ever compared against a counterparty this
repository did not write, it disagreed with — and said so instead of picking a
side.

The cancel then returned HTTP 204 and the venue's open-order list went to empty.

### Orders that actually reached the venue

Stated plainly, because the account shows more than one fill. **Three market
orders reached the venue across three attempts**: the first two runs each placed
and filled an order before failing on a defect in the *harness* — the `live`
marker was missing on the first, and the resting order was placed through a risk
port that correctly refused to rule outside a decision cycle on the second. Both
defects were in the test module, both were fixed, and neither was in the
adapter. Four AAPL shares are held on the paper account as a result.

Nothing was reverted, because nothing can be: `git revert` removes an adapter
and does not un-place an order that reached a venue. That asymmetry is recorded
in ADR-0047 and this is it happening.
<!-- U4-TRACE-END -->

## Registration — what was minted, and what was not

**One gate was minted**, because nothing existing covered it: standing gate
**4ax**, `tests/architecture/test_paper_cannot_name_a_live_host.py`, invoked
identically in `.github/workflows/ci.yml`, `scripts/verify_cold_clone.py`,
`CLAUDE.md` and `tests/architecture/test_gate_integrity.py`'s `STANDING_GATES`.
`check_gate_parity` reports **0 undeclared** differences. Standing gates went
**59 → 60**; deferred stayed **0**.

**Nothing else was minted, and here is what already covers it.** The
fixture-backed adapter suite, M2.3's conformance suite and the reconciliation
tests are ordinary pytest modules and run under the existing `uv run pytest`
step. The no-order-bypasses-Risk guard already covers `qrp/paper` — its scope
has been `live | paper | backtesting | execution` since P8.1c, and this
milestone moved `candidate_count()` from **3 to 4** without touching the scope,
the assertion, or an exemption.

## Where the live proof runs, and where it does not

`tests/paper/test_real_order_run.py` carries **two** markers and both are
load-bearing. `@pytest.mark.live` is what lifts `tests/conftest.py`'s
`refuse_network` guard; `@requires_credentials` is what stops the test
pretending to have proved something when there are none. The first attempt at
the U4 run omitted the `live` marker and the guard refused the call by name —
which is the evidence that the guard observes this package at all.

**CI does not have Alpaca credentials and will not get them.** The live test
therefore **skips in every CI job**, and *a skipped proof is not a proof*. This
is the same trap M-LEDGER.1 caught, where job 5 left `QRP_POSTGRES_DSN` unset
and the process-boundary proof would have skipped while looking green. So,
stated without hedging:

| claim | verified where |
|---|---|
| an order reaches a real venue, fills, and reconciles | **the operator's machine only**, run of 2026-09-01, recorded above |
| the live host is not expressible | CI, gate 4ax, every job |
| the adapter satisfies `ExecutionPort` | CI, M2.3's suite over recorded responses |
| parsing of the venue's answers | CI, over bytes the venue actually sent |
| the default suite opens no socket | CI |
| the no-order guard holds with the adapter present | CI |

The skip's own reason names CI explicitly, so a reader of a CI log sees why the
line is a skip rather than inferring that it passed.

**Every `live`-marked module in this repository, and where each runs.** The
marker means two different things depending on the destination, and the
distinction is what decides whether CI can ever execute the test:

| module | gated on | reaches | runs in CI? |
|---|---|---|---|
| `tests/paper/test_real_order_run.py` | the three `ALPACA_PAPER_*` variables | Alpaca, a third party | **No.** No route exists. |
| `tests/data/market/test_ecb.py` | `QRP_ECB_LIVE=1` | the ECB, a third party | **No.** Opt-in only. |
| `tests/intelligence/filings/test_architecture.py` | its own live flag | EDGAR, a third party | **No.** Opt-in only. |
| `tests/experiment_tracking/test_client.py` | `QRP_MLFLOW_URL` | MLflow on **loopback** | **Yes.** CI provides the container. |
| `tests/ml/test_registry_client.py` | `QRP_MLFLOW_URL` | MLflow on **loopback** | **Yes.** CI provides the container. |

The last two carry `live` to lift `refuse_network`, not because they reach a
third party — they reach a container CI starts. The first three reach systems
nobody in this repository controls, and no CI job runs any of them. Of those
three, only the Alpaca one is a *proof about this milestone*, and it executes on
the operator's machine alone.

The default suite makes **no network call**:
`tests/paper/test_transport.py::test_an_unmarked_test_cannot_reach_the_paper_venue`
deliberately reaches for the endpoint *without* the marker and asserts
`refuse_network` stops it — which is the only way to know the guard observes
this package at all.

## What paper cannot tell you

Repeated from ADR-0047 because it is the part most likely to be forgotten once
the plumbing works.

- **Your own market impact is not in it.** A paper fill does not move the book.
- **Adverse selection is not in it.** A fill you got in paper is not evidence
  you would have got it.
- **Queue position is simulated, not earned.**
- **A paper fill is not a fill.** It is an acknowledgement from a simulator that
  shares an API with a venue.

So what paper proves is narrow: that this platform's orders are well-formed
enough for a real venue's system to accept, that the round trip works, and that
reconciliation compares our state against **someone else's**. It proves the
plumbing, and nothing about execution quality.

## What is still blocked

- **U3, market data.** Governed by the NASDAQ OMX Global Subscriber Agreement
  and the NYSE Market Data Display Services Agreement. Both were **read** at
  M-OBSERVE.1 U1 ([ADR-0048](adr/0048-market-data-agreements.md)), and the
  block now rests on a Founder decision rather than an unread document: whether
  ADR-0047's ruling 3 extends to their *"personal, non-business use"* tier. No
  `HistoricalDataPort` adapter for Alpaca exists and none may be written until
  that is decided. Either way, both agreements count derived data as the data,
  so any future fixture must be synthetic. Only account endpoints — this
  platform's own orders, positions and balances — are reached.
- **Live capital.** Needs a qualified reading of ADR-0047's non-commercial
  clause, ADR-0030, a funded account, and P11.1's four-eyes gate, which is
  unbuilt.
