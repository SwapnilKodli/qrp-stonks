# ADR-0031: `architecture.md` §9.3 draws no `NORMAL → HALT_NEW` edge

- **Status:** Proposed — awaiting Founder
- **Tier:** 3
- **Reversal-Cost:** files=5, lines=24 — MEASURED against the working tree at
  P7.1b. Adopting option (a) touches `architecture.md` §9.3 (1 line, the new
  arrow), `qrp/risk/kill_switch.py` (1 line in `TRANSITIONS`, 2 lines in the
  `NORMAL` branch of `observe`, and 4 passages that currently state the absence),
  `tests/risk/test_kill_switch.py` (2 passages, including the two-step assertion
  and one parametrised non-edge case), `docs/kill_switch.md` (3 passages) and
  this record. Reverting *back* costs the same, because the edge-comparison test
  reads `architecture.md` directly: removing the arrow from the diagram makes the
  comparison fail until `TRANSITIONS` follows. The cost is low and stays low; it
  is the **operational** cost of choosing wrong that is not measurable here.
- **Date:** 2026-08-14
- **Milestone:** ROADMAP.md P7.1b
- **Deciders:** Founder (Architecture Authority)

## Context

P7.1b transcribed the kill-switch state machine from `architecture.md` §9.3 and
compared it against the implementation edge by edge, in both directions. The
comparison is symmetric — six documented edges, six implemented, no asymmetry:

```
  from       to         trigger                    in 9.3  implemented
  DEGRADED   HALT_NEW   hard limit / drawdown      yes     yes
  DEGRADED   NORMAL     recovered                  yes     yes
  FLATTEN    SHUTDOWN   emergency                  yes     yes
  HALT_NEW   FLATTEN    circuit breaker            yes     yes
  HALT_NEW   NORMAL     manual documented reset    yes     yes
  NORMAL     DEGRADED   soft limit breach          yes     yes
```

**The implementation is faithful. This record is about the diagram.**

Twenty-four of the thirty `(state, trigger)` pairs are refused, and most of
those absences are deliberate and correct — there is no way back from `FLATTEN`,
no automatic exit from `HALT_NEW`, no outgoing edge from `SHUTDOWN`. One absence
behaves differently from the others.

**There is no `NORMAL → HALT_NEW`.** The only edge out of `NORMAL` is
`soft limit breach → DEGRADED`, and the only edge into `HALT_NEW` from below is
`DEGRADED → HALT_NEW` on a hard limit or drawdown. So a **hard** breach arriving
while the system is in `NORMAL` cannot halt new risk in one step. It takes two:

```
observation 1:  NORMAL   --soft limit breach-->  DEGRADED
observation 2:  DEGRADED --hard limit/drawdown--> HALT_NEW
```

The system continues to accept new risk for one observation after a hard limit
or a drawdown band has already been breached.

This is not hypothetical. `skill.md` §10 makes Risk of Ruin the master
constraint and observes that full-Kelly books routinely exceed 50% drawdowns;
`skill.md` §4 notes correlations rise toward one in a crisis, which is precisely
when several hard controls breach at once from a previously clean book. The
first hard breach a book ever sees is very likely to arrive from `NORMAL`.

## Decision

**None taken.** `governance.md` §8.6 requires a conflict between a document and
what the code needs to be *reported*, not resolved by assumption, and §9 makes
production safety and the risk veto non-delegable. Adding an edge the diagram
does not draw would be ADR-0010's defect facing the other way: that record
exists because the **order** FSM was transcribed with two edges missing, and the
correction there was to amend the diagram, not to let the implementation diverge
from it silently.

`architecture.md` is a `BOUNDARY_FILES` entry, so amending §9.3 requires a
ratified Tier 3+ record. That is this one.

The implementation therefore does exactly what §9.3 draws, and the two-step
escalation is documented as the diagram's shape in `docs/kill_switch.md` and in
`qrp/risk/kill_switch.py`'s module docstring, with a test asserting it —
`test_a_hard_breach_from_normal_escalates_in_two_steps` — so the behaviour
cannot change without the test and this record both being addressed.

## Options for the Founder

**(a) Add `NORMAL → HALT_NEW: hard limit / drawdown` to §9.3.** One edge, one
line in `TRANSITIONS`, one test. Removes the latency entirely. The cost is that
`DEGRADED` stops being a state every halt passes through, so any future logic
that assumes "we were degraded before we halted" would be wrong.

**(b) Leave §9.3 as drawn and accept the two-step escalation.** Defensible if
the intended reading is that `DEGRADED` is a mandatory de-grossing step — the
system halves size first and halts only if that did not help. On this reading
the latency is the design, not a gap, and §9.3 should say so explicitly so the
next reader does not file this record again.

**(c) Add the edge and make it configurable** — which hard controls escalate in
one step and which pass through `DEGRADED`. Most flexible, most surface, and it
puts a safety-critical branch behind a YAML key.

**No recommendation is offered.** `governance.md` §9 makes this the Founder's,
and the whole point of the two-step behaviour being visible is that the choice
is made deliberately rather than inherited from a diagram nobody re-read.

## Consequences

Until this is ratified, a hard limit or drawdown breach arriving in `NORMAL`
halts new risk on the **second** observation rather than the first. Operators
should read `docs/kill_switch.md` before relying on the halt latency, and P10
(paper trading) is the first milestone where that latency is measurable against
real timing rather than reasoned about.

## References

- `architecture.md` §9.3 — the diagram under discussion
- `skill.md` §4, §10, §14
- [ADR-0010](0010-order-fsm-missing-edges.md) — the same defect class in the
  order FSM, and why the diagram was amended rather than the code
- `governance.md` §8.6, §9
- `qrp/risk/kill_switch.py`, `tests/risk/test_kill_switch.py`
