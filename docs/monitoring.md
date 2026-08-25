# Monitoring — the SLO table, and what actually produces it

`ARCHITECTURE.md` §11.1 has carried an SLO table since P0 and nothing
implemented it. M-RUNTIME.1 U2 does. `skill.md` §14 makes post-deployment
monitoring an **operator discipline** rather than a dashboard, and §11.3 already
routes a risk breach to a kill-switch transition — P7.1b built that machine and
nothing fed it.

## Every monitor is a pure function

A monitor here is a **threshold rule over an observation the caller supplies**.
No clock is read, no socket is opened, no process is inspected.

That is not a limitation dressed up as a principle. It is what makes the honest
answer to *"which SLOs are measurable here?"* precise: **every rule in §11.1 is
implemented**. What differs per row is whether anything in this repository
**produces** the observation, and that is recorded per row rather than left for
a reader to infer from what is missing.

## The table, and its producers

| §11.1 signal | Warn | Page | Producer |
|---|---|---|---|
| Market-data freshness | >5s | >15s | **BLOCKED** — no live feed exists |
| Order ack latency | >500ms | >2s | **BLOCKED** — the journal carries no clock |
| Broker connectivity | 1 drop | repeated drops | **BLOCKED** — no broker adapter |
| System CPU | >85% | >95% | **BLOCKED** — needs a new dependency |
| RAM | >85% | >95% | **BLOCKED** — needs a new dependency |
| Data-quality gap rate | any gap | sustained gaps | `qrp.data.realtime.gaps.GapDetector` |
| Model drift (PSI) | 0.1–0.25 | >0.25 | `qrp.monitoring.drift` |
| Intraday drawdown | 50% of limit | at limit | `qrp.risk.limits.BookState` + `DrawdownLimit` |

!!! danger "This table is a rendering, and the comparison is the gate"
    `tests/monitoring/test_slo.py::test_the_slo_table_matches_the_document`
    **parses §11.1 out of `ARCHITECTURE.md`** and compares it against
    `SERVICE_LEVELS` cell for cell, in both directions. Transcribing the table
    into the test would have made the test agree with the module by construction
    and with the document by luck.

    Proven by planting both mutations. Editing one Warn cell in the module:

    ```
    AssertionError: these ARCHITECTURE.md 11.1 rows are not in SERVICE_LEVELS,
    or differ from it cell for cell
    Extra items in the left set:
    ('Market-data freshness', '<2s', '>5s', '>15s')
    ```

    Adding a ninth row to the document:

    ```
    Extra items in the left set:
    ('Clock skew', '<50ms', '>200ms', '>1s')
    ```

### The five blocked rows, and why

Two of these absences are **findings** rather than gaps.

**Order ack latency has no producer, and P9.1 is the reason.**
`qrp.execution.journal.JournalEntry` deliberately carries **no timestamp** —
its digest must be reproducible and a clock is not. So the journal records
*that* an order was submitted and acknowledged and cannot say *when*. Measuring
ack latency needs a separate timing channel; putting a clock inside the journal
would break the property that makes crash recovery verifiable.

**System CPU and RAM need a dependency this milestone may not add.** Reading
host utilisation portably means `psutil`. The rules are implemented; the
collection is a one-line adapter behind a `TECH_STACK.md` decision.

The remaining three — market-data freshness and broker connectivity — are
[ADR-0030](adr/0030-zero-expenditure-until-profitability.md)'s zero-budget
consequence. No feed, no adapter, no observation. The rules are ready for both.

### The thresholds are §11.1's, and §11.1 calls them illustrative

Every `Threshold` **refuses a blank basis**, and each of the eight records where
its numbers came from. Six are transcribed straight from §11.1. Three rows state
their Warn or Page as prose rather than a number, and the translation is this
module's rather than the document's — each says so in its own basis:

| row | §11.1's words | read as | whose reading |
|---|---|---|---|
| Broker connectivity | "1 drop" / "repeated drops" | 0.999 / 0.99 connected | this module's |
| Data-quality gap rate | "any gap" / "sustained gaps" | 1 / 3 per window | "sustained" is this module's |
| Intraday drawdown | "50% of limit" / "at limit" | 0.5 / 1.0 of the limit consumed | §11.1's, as a fraction |

**A deployment against real capital must replace all eight** with numbers
measured from its own feed, broker and book. `Threshold` cannot be constructed
without saying why, so a replacement cannot arrive unexplained.

```
InvariantViolationError: a monitoring threshold needs a written basis.
ARCHITECTURE.md 11.1 marks its own numbers 'illustrative', so a level copied
from it with no stated reason is a placeholder that looks like a decision --
and this one decides when somebody is woken up.
```

## Breaches are records, not log lines

`BreachRecord` carries a `control` field with the same meaning
`qrp.risk.limits.LimitBreach` gives it, because
`qrp.risk.kill_switch.BreakerPolicy` classifies **control names** —
`soft_controls`, `hard_controls` and `emergency_controls` are all
`frozenset[str]`. So the join is a set intersection and nothing else.

```
BreachRecord(
    control='intraday-drawdown',
    severity=<Severity.PAGE: 'PAGE'>,
    observed=Decimal('1.0'),
    threshold=Decimal('1'),
    direction=<Direction.ABOVE_IS_WORSE: 'ABOVE_IS_WORSE'>,
    observed_at=datetime(2026, 8, 25, 14, 30, tzinfo=UTC),
    source='qrp.risk.limits.BookState',
    basis="ARCHITECTURE.md 11.1's own Warn ('50% of limit') and Page ('at limit')...",
    detail='intraday-drawdown read 1.0 fraction of the drawdown limit consumed, '
           'at or above the PAGE level 1 fraction of the drawdown limit consumed. '
           'Objective: within budget.',
)
```

!!! warning "The transition is deliberately not wired, and the remaining step is not a detail"
    `KillSwitch.observe` takes a `RiskRuling`, not a breach record. Wiring this
    to a transition means deciding whether a monitoring breach **is** a risk
    ruling — whether a stale market-data feed should degrade the same machine a
    Risk Engine veto degrades. That is a live-capital decision, `GOVERNANCE.md`
    §9 makes it non-delegable, and this package records the breach and stops.

    `qrp/monitoring` does not import `qrp.risk` at all, and a test walks the
    package's AST to keep it that way.

## The vacuous-pass guards

A monitoring package is unusually easy to make green and useless, so three
shapes are refused outright:

- **A pass over zero observations** finds zero breaches, which is exactly what
  a healthy system looks like. `assess_all(())` raises.
- **A reading with no objective** would be silently healthy forever. It raises.
- **A page level hidden behind its own warn level** can never fire. `Threshold`
  raises, in both directions.

## PSI, and where it stops being valid

`qrp.monitoring.drift` computes the Population Stability Index — §11.1's own
drift measure, named there by name.

```
PSI = sum over bins of (current_share - reference_share) * ln(current / reference)
```

It is the Jeffreys divergence — the sum of the two KL divergences — which is
why it is symmetric where KL is not. `skill.md` Core Axiom 5 asks where a
measure stops being valid, and this one stops in four places:

- **The 0.1 / 0.25 bands are conventional, not derived.** They come from
  credit-scoring practice on samples of tens of thousands. `skill.md` §3's low
  signal-to-noise makes them looser than they look: on a few hundred
  observations PSI is dominated by sampling noise and crosses 0.1 on
  distributions that did not move. `StabilityIndex` therefore carries both
  sample sizes and `smallest_sample`.
- **It measures `P(X)`, not `P(y|X)`.** `skill.md` Register entry 7 is explicit
  that under structural label delay an unsupervised input monitor is *only a
  proxy* for the conditional drift that matters. A feature distribution can
  shift harmlessly, and it can stay put while the relationship it feeds inverts.
  **PSI cannot tell those apart and this module does not claim it can.**
- **It is bin-dependent.** The same two samples give a different index under
  different edges, and a fine binning inflates it. The bins are an **input**,
  never derived here from the data being tested — and `StabilityIndex` carries
  the bin count, because a figure quoted without its binning is not comparable
  to another one.
- **An empty reference bin is undefined, not zero.** The conventional fix —
  substituting a small constant — makes the answer a property of the constant.
  This module refuses instead:

```
InvariantViolationError: these reference bins are empty: ['mid']. PSI divides
by the reference share, so an empty bin makes the term infinite. The usual fix
-- substituting a small constant -- makes the index a property of that
constant; refusing says what is actually true, which is that the reference
sample cannot speak about this region.
```

Register entry 7 again: trigger-happy detectors inflate the effective trial
count and discard valid models into transients. **Detectors are early-warning
requests for experiments, never triggers for production change.** Nothing in
this package transitions anything.

## What is not here

**§11.4's continuous-research SLOs** — prediction accuracy, calibration, concept
drift under delayed labels, learning-queue depth, challenger-vs-champion delta —
belong to the learning plane and are P12's. §11.4 gives them a *different*
escalation path from §11.3's: research-plane breaches page the research on-call
and never touch live capital. They need the loop that produces those signals,
and that loop does not exist yet.

**§11.2's dashboards** — Grafana over Prometheus/Loki, Perspective grids — are
infrastructure, not code in this repository.

**No LLM**, anywhere. A monitor decides whether a number crossed a line.
`skill.md` Axiom 6.
