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

`tests/paper/test_live_endpoint_is_unreachable.py` walks the AST of every module
in the package and checks four properties:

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
*Not yet run.*
<!-- U4-TRACE-END -->

## Where the live proof runs, and where it does not

`tests/paper/test_real_order_run.py` is marked `@pytest.mark.live`. It runs
**only on a machine whose environment carries the three Alpaca variables**.

**CI does not have Alpaca credentials and will not get them.** The live test
therefore *skips* in every CI job, and a skipped proof is not a proof. Nothing
in this repository should be read as CI having verified that an order reaches a
venue. What CI verifies is the fixture-backed suite, the conformance suite, the
AST walk over the live-endpoint properties, and the standing gates. The venue
round trip is verified on the operator's machine and recorded above.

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
  and the NYSE Market Data Display Services Agreement, both **UNREAD**. No
  `HistoricalDataPort` adapter for Alpaca exists and none may be written until
  they are read. Only account endpoints — this platform's own orders, positions
  and balances — are reached.
- **Live capital.** Needs a qualified reading of ADR-0047's non-commercial
  clause, ADR-0030, a funded account, and P11.1's four-eyes gate, which is
  unbuilt.
