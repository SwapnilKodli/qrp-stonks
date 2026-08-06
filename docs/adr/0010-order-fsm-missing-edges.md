# ADR-0010: Two missing edges in the order lifecycle FSM

- **Status:** Accepted
- **Tier:** 4 (`GOVERNANCE.md` §4.2)
- **Reversal-Cost:** files=3, lines=148 — MEASURED with `git diff --numstat` over
  the commit implementing this decision (148 added, 7 removed across
  `architecture.md` +20/−0, `qrp/core/order.py` +26/−4,
  `tests/core/test_order.py` +102/−3). The cost is dominated by the test matrix,
  not the change: adding one enum member and two edges is 4 lines of relation.
  **`OrderState` has no dependants outside `qrp/core`** — verified by grep, which
  is exactly the condition M1.1 predicted would make this cheap now and expensive
  at P7. Reverting is `git revert` of one commit; no stored data, no schema, no
  external contract, because no order has ever been persisted.
- **Date:** 2026-08-02
- **Ratified:** 2026-08-04 by the **Founder**, in-session, on the recommendation
  in this record (`GOVERNANCE.md` §7.2). Not ratified by its author.
- **Raised at:** `ROADMAP.md` P1 M1.1 (transcription of `ARCHITECTURE.md` §10.1)
- **Decision requested:** *Choose a resolution for each of the two gaps below, and amend `ARCHITECTURE.md` §10.1 accordingly — or confirm that the diagram is correct as drawn and the gaps are handled outside the FSM.*

> **The decision is in [§Decision](#decision) below.** The gap analysis and
> options are preserved unchanged above it, including the options not taken.

## Context

Milestone 1.1 encoded the §10.1 state diagram as an explicit transition relation
and asserted it exhaustively: all 81 ordered state pairs are tested, legal ones
accepted and illegal ones rejected. Transcribing it exactly surfaced two paths the
diagram does not provide, both of which downstream milestones will need.

This matters now rather than at P7 because M1.1's Definition of Done states that
"ports are stable enough that no later phase edits `core` signatures". Both gaps
re-open `qrp/core/order.py`. Amending deliberately here is cheaper than patching
under pressure while building the Risk Engine.

---

## Gap 1 — a risk veto has nowhere to go

§10.1 reaches `REJECTED` **only** from `SUBMITTED`:

```
SUBMITTED --> REJECTED
```

But §9 gives the Risk Engine veto authority *before* submission, and §10.1 itself
places `RISK_APPROVED` between `VALIDATED` and `SUBMITTED`. So an order exists, is
validated, and is presented to Risk — and if Risk says **no**, the diagram
provides no legal transition. The order is stranded in `VALIDATED`, neither
working nor closed.

M1.1 verified that `SUBMITTED` is reachable only from `RISK_APPROVED`, which is
the structural half of "no order bypasses Risk". The veto path is the other half,
and it is missing.

### Option 1A — route vetoes to the existing `REJECTED`

Add `VALIDATED → REJECTED` and `RISK_APPROVED → REJECTED`.

- **For:** smallest possible change; one terminal for "did not trade"; no new
  state for consumers to handle.
- **Against:** conflates *our* refusal with the *venue's* refusal. "How often did
  Risk veto?" stops being a query over order state and becomes a join against
  `risk_events`. Transaction-cost and capacity analysis both care about the
  difference: a broker rejection is a market-access problem, a veto is a
  deliberate risk decision.

### Option 1B — add a distinct `VETOED` terminal

Add `VETOED` to `OrderState` and `TERMINAL_STATES`, reachable from `VALIDATED` and
`RISK_APPROVED`.

- **For:** a veto is a first-class governed event in `skill.md` §10 and §14 and in
  `ARCHITECTURE.md` §9, with its own immutable `risk_events` row. Keeping it
  analytically separable makes veto rate directly measurable, which is a risk
  KPI, and keeps the audit trail unambiguous about who refused.
- **Against:** a larger §10.1 amendment; every consumer of `OrderState` must
  handle a ninth state; `TERMINAL_STATES` grows. The exhaustive transition test
  expands from 81 pairs to 100.

### Option 1C — a vetoed order never becomes an `Order`

Treat Risk as evaluating *proposed* orders, so a veto means no `Order` entity is
ever created.

- **For:** no FSM change at all.
- **Against:** contradicts §10.1, which already contains a `RISK_APPROVED` state —
  a state that only makes sense if the order exists while awaiting approval. It
  would also lose the record that a specific order was considered and refused,
  which is exactly what the audit trail wants.

### Recommendation (a recommendation, not a decision)

**Option 1B.** The extra state costs one enum member and a wider test matrix; the
alternative permanently blurs the distinction between a risk decision and a market
event, in a platform whose central claim is that the risk veto is independent and
auditable. `ARCHITECTURE.md` §9.3 already logs every kill-switch transition
immutably; a veto deserves the same legibility at the order level.

---

## Gap 2 — no self-loop for successive partial fills

§10.1 gives `PARTIALLY_FILLED → {FILLED, CANCELLED}`. A large order typically
receives *many* partial fills. On the second one there is no legal transition.

### Option 2A — add `PARTIALLY_FILLED → PARTIALLY_FILLED`

- **For:** one line in the diagram and one in the transition map; matches how a
  runtime would naively call `transition` on every fill event.
- **Against:** a self-loop is a transition that changes no state. What actually
  changes is the accumulated filled quantity — data, not state. Encoding it as a
  transition invites the FSM to be treated as an event log, which it is not; the
  event log is the event log.

### Option 2B — successive fills update quantity without a transition

Leave the FSM alone. At P9.1, add filled-quantity tracking to the order aggregate;
a fill that does not complete the order updates the quantity and leaves the state
at `PARTIALLY_FILLED`.

- **For:** keeps FSM semantics honest — transitions change state. Keeps `Order`'s
  invariants about *lifecycle* separate from its arithmetic about *quantity*.
- **Against:** `Order` currently has no `filled_quantity` field. M1.1 deliberately
  omitted it as P9 execution state, so the accumulation has nowhere to live until
  P9.1 adds it. Until then, neither option is exercised by real code.

### Recommendation (a recommendation, not a decision)

**Option 2B**, with a note for P9.1: if the execution runtime naturally reaches
for `transition(order, PARTIALLY_FILLED)` on each fill, Option 2A is a one-line
change and should be taken then rather than contorting the runtime around a purity
argument. This gap is materially less urgent than Gap 1 — it cannot strand an
order, only complicate accounting.

---

## Decision

**Ratified by the Founder on 2026-08-04.** The two gaps were decided
differently, and the asymmetry is the point.

### Gap 1 — accepted: Option 1B, a distinct `VETOED` terminal

`VETOED` is added to `OrderState` and `TERMINAL_STATES`, reachable from
`VALIDATED` and `RISK_APPROVED`, with no outgoing transitions.

**Why not Option 1A** (route vetoes to the existing `REJECTED`), which was
smaller and added no state: because conflating our refusal with the venue's
**permanently destroys the ability to measure veto rate as a query over order
state** rather than a join against `risk_events` — on a platform whose central
claim (`ARCHITECTURE.md` §9, `skill.md` §10) is that the risk veto is
independent and auditable.

A `REJECTED` order tells you the venue said no. A `VETOED` order tells you *we*
did. Those are different facts with different owners, and transaction-cost and
capacity analysis both depend on telling them apart: a broker rejection is a
market-access problem, a veto is a deliberate risk decision. Merging them is
cheap today and unrecoverable later, because the distinction cannot be
reconstructed from history that never recorded it.

**Why not Option 1C** (a vetoed order never becomes an `Order`): it contradicts
§10.1, which already contains a `RISK_APPROVED` state — a state that only makes
sense if the order exists while awaiting approval — and it would lose the record
that a specific order was considered and refused, which is precisely what the
audit trail is for.

**The costs accepted**, as the option's own analysis stated them: every consumer
of `OrderState` must handle a tenth state; `TERMINAL_STATES` grows; the
exhaustive transition matrix expands from 81 pairs to 100. All three are real and
all three were paid.

Reachability is deliberately narrow. `VETOED` is **not** reachable from
`SUBMITTED`: once an order is at the venue our refusal is no longer the operative
fact, and that path is a cancel. A test asserts this explicitly, because it is
the edge someone would add next without thinking about it.

### Gap 2 — accepted: Option 2B, leave the FSM unchanged

**No `PARTIALLY_FILLED` self-loop is added.**

A self-loop is a transition that changes no state. What actually changes across
successive partial fills is the accumulated filled quantity — **data, not
state** — and encoding it as a transition invites the FSM to be treated as an
event log, which it is not. The event log is the event log.

Filled-quantity tracking lands at **P9.1**, where `Order` gains the field M1.1
deliberately omitted as execution state.

**A note for P9.1, recorded now so it is not lost:** if the execution runtime
naturally reaches for `transition(order, PARTIALLY_FILLED)` on each fill event,
**Option 2A is a one-line change and should be taken then** rather than
contorting the runtime around a purity argument. This decision is a default, not
a prohibition. A test asserts the self-loop is currently illegal *and says why*,
so a future session changing it does so deliberately rather than by accident.

### Why the two gaps were decided differently

Gap 1 can **strand an order** — it blocks P7.1 and has no workaround short of
the Risk Engine inventing a local transition, which would defeat the single
source of truth the FSM exists to be. Gap 2 can only complicate accounting, and
is not exercised by any code that exists today. Urgency differed, so the
decisions differed.

## Consequences

### If either gap is resolved

- `ARCHITECTURE.md` §10.1 is amended — a constitution change requiring
  tri-Authority sign-off (`CONTRIBUTING.md` §2.4).
- `qrp/core/order.py` is re-opened, against M1.1's Definition of Done. That
  expectation is better broken deliberately now, with the kernel at 100% branch
  coverage and no dependants, than at P7 or P9 with adapters built on top.
- `tests/core/test_order.py`'s exhaustive matrix and the `SUBMITTED`-predecessor
  assertion both need updating.

### If neither is resolved

- **P7.1 is blocked on Gap 1.** The Risk Engine cannot express a veto against an
  existing order without a legal transition. It would be forced either to invent
  one locally — defeating the single source of truth the FSM is meant to be — or
  to leave orders stranded.
- P9.1 will hit Gap 2 as soon as it handles a realistic partial-fill sequence.

### Affected milestones

| Milestone | Dependency |
|---|---|
| `ROADMAP.md` P7.1 — independent risk veto, kill-switch FSM | **Blocked by Gap 1** |
| `ROADMAP.md` P9.1 — order lifecycle FSM, reconciliation, crash recovery | Gap 2, and consumes whichever terminal set Gap 1 produces |

## References

- `ARCHITECTURE.md` §9, §9.3, §10.1
- `skill.md` §10, §14, §16
- `qrp/core/order.py` — `LEGAL_TRANSITIONS`, transcribed from §10.1
- `tests/core/test_order.py` — the exhaustive 81-pair matrix
