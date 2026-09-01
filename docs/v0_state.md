# The v0 state — checked, not asserted

`roadmap.md` M13.1 U2. **v0 is defined as: a complete research and learning
system, running on real prices, with green CI. Not live capital.**

This page tests that definition clause by clause. It is not a summary. A v0
declared on an unverified claim would be *landed-versus-worked* at the largest
scale this project can make the mistake at, so every clause below carries what
proves it — or names what fails.

!!! success "v0 holds. All four clauses check out, and each is evidenced below."
    **Re-checked at M-LEDGER.1 U4, 2026-08-31, against the database rather than
    the prose** — which is the discipline that found the failure in the first
    place.

    The clause that failed at M13.1 was the learning system: trials did not
    survive a process. `trial_ledger` (ADR-0046) now exists, `TrialLedger` holds
    a store and no list of its own, and a study written by two separate
    interpreters was read back complete by a third.

    Nothing in *What the platform cannot claim* has been softened, and one item
    has been **added** rather than removed.

## Clause 1 — a complete research system. **HOLDS.**

Hypothesis to verdict, on data the platform did not generate. The evidence is
the M-DATA.1 U5 run, reproducible with
`pytest tests/data/market/test_real_price_run.py -s`:

| stage | what happened |
|---|---|
| real fixings | EUR/USD 1.1643, EUR/GBP 0.8572, EUR/JPY 185.92, EUR/CHF 0.9364 — ECB, 2026-08-28 |
| universe | 6 currencies reconstructed **from history**, survivorship mark `None` |
| signals | 4, conviction from the realised move, `available_ts` an hour before `asof` |
| sizing | fraction 0.0156250, cap not bound |
| **risk veto** | `RiskDecision(verdict=APPROVED, reasons=())` |
| knowability | `available_ts` ≥ `asof` — decided no earlier than it could have known |
| converter → engine | 23 events delivered |
| `net_of_cost` | cost drag 0.001334110133987671 |
| trial ledger | 4 trials, one per configuration |
| **verdict** | **NO-GO on all three gates** — t 0.356 vs 3.0; DSR 7.84e-7 vs 0.95; PBO 0.257 vs 0.20 |

**The NO-GO is the evidence, not a disappointment.** A momentum rule on four FX
majors over 23 daily fixings should fail. A run that passed would have been
evidence of a defect in the gates, not of an edge.

## Clause 2 — a complete learning system. **HOLDS.**

The loop is: findings persist → trials survive → the next cycle reads them. All
three now hold; at M13.1 the middle one did not.

**Findings persist. Verified.** `PostgresResearchMemory` against a real
PostgreSQL: 17 tests green, including recall at an `asof` and a finding being
*invisible before the platform recorded it*.

**Trials survive a process. Verified with real processes.**

`trial_ledger` is in the live database — queried, not assumed:

```
ag_catalog.ag_graph            public.event_impact_database   public.research_queue
ag_catalog.ag_label            public.knowledge_graph_nodes   public.schema_version
edgelog.kg_edge_events         public.research_memory         public.trial_ledger
```

`TrialLedger.__slots__` is now `("_store",)` — the backing list is **gone**, not
shadowed. `records`, `head_digest`, `__len__` and `evaluate`'s sequence all read
from the store on every call, so there is no cache that could disagree with the
table.

The proof is `tests/optimization/test_process_boundary.py`, and it uses
**genuinely separate interpreters** rather than a fixture simulating a restart —
a fixture sharing this process would show the object was rebuilt, not that the
rows outlived anything:

| | |
|---|---|
| writer A | `pid=16316 wrote=3 total=3` |
| writer B | `pid=19756 wrote=3 total=6` |
| reader | `pid=21948`, both writers exited |
| read back | 6 rows, sequences 0–5, `first-0…2` then `second-0…2` |
| chain | verifies across the boundary |

**A study spanning two processes counts every configuration, not the survivor's
three.** That is `skill.md` §18's under-count arriving through a crash instead
of through a choice, and six is what the ledger reports.

The negative control is asserted too: a fresh in-memory ledger in a new process
prints `0`. A test that only shows the new path working cannot tell you the old
one was broken.

**`architecture.md` §6.4's `validation_history` is still absent, and that is
correct.** It is a different table with no column in common —
[ADR-0043](adr/0043-validation-history-name-collision.md), resolved option (b) —
and it belongs to the governance gate, which is P11.1 and unbuilt. Its absence
is not this clause's business.

## Clause 3 — running on real prices. **HOLDS.**

[ADR-0045](adr/0045-zero-cost-historical-price-sources.md), **Accepted
2026-08-31**, adopts the ECB euro FX reference rates with every clause quoted
from the publisher's own page.

Reachability is proved rather than assumed: `QRP_ECB_LIVE=1 pytest
tests/data/market/test_ecb.py` fetches the real endpoint and passes. The default
suite makes **no** network call — `refuse_network` is untouched and that test is
the one thing that would trip it.

## Clause 4 — green CI. **HOLDS.**

Run **`33392492968`**, `31c7e4fd6ae24129a2d34de1a0d227ba036d4df4` — **15 of 15
jobs green**, the second consecutive fully green run. Job 7 (maturin) had never
executed before M-PERF.2; job 9 (performance budgets) had never been green
before M-DATA.1 U1.

Cold total **626s against `roadmap.md` M0.1's 600s — over by 26s**, an open
finding by ruling.

---

## What v0 does not include

| Excluded | Blocker |
|---|---|
| Live capital | ADR-0030 (zero expenditure until profitability) **and** a broker account. Non-delegable under `governance.md` §9 |
| Paper trading | a broker account. Unblocked on engineering since M-CONV.1 |
| Equities | a licensed feed is a spending decision under ADR-0030. NSE and Alpha Vantage were read and excluded on their own terms |
| Crypto | Kraken read and prohibits automation outright; Bitstamp and Gemini unreadable, recorded UNREAD. Dropped for v0 by ruling |
| ~~Durable trial counts~~ | **CLOSED at M-LEDGER.1.** `trial_ledger` (ADR-0046) applied, append-only three ways, proved across real processes |
| The four ClickHouse schemas | ADR-0033–0036 still `Proposed`. They gate prediction history, delayed-label outcomes, feature-importance history and drift history — which is why 8 of 9 research SLOs have no producer |
| Monitoring → kill-switch wiring | deciding an SLO breach *is* a risk ruling is a live-capital decision. `governance.md` §9, non-delegable. Shape correct, wire deliberately absent |
| Grafana / Prometheus / Loki dashboards | not deployed, **and** 13 of 17 SLO signals have no producer — a dashboard over them shows empty panels that look healthy |
| Regime detection, knowledge-graph code, learning queue, concept drift | components absent, not unwired. See `docs/monitoring.md` |
| Cold CI within 10 minutes | 626s vs 600s, over by 26s |
| **9 open ADRs** | 0003, 0026, 0027, 0031, 0033, 0034, 0035, 0036, 0044. 0043 is `Resolved`, 0046 `Accepted` |
| `validation_history` (§6.4) | the governance gate's own table, **still unbuilt**. P11.1. A different table from `trial_ledger`, with no column in common |

## What the platform cannot claim

**This section is the one a future reader will most need, and the easiest to
soften. It is not softened.**

- **The prices are not tradable quotes.** An ECB reference rate is a
  *concertation fixing* — a daily benchmark nobody dealt on. Nothing computed
  from it is an execution estimate, a fill estimate, or a statement about what a
  trade would have cost.
- **The cost model is partly measuring its own configuration.** FX reference
  rates publish no depth, no queue position and no market volume, so the U5 run
  supplied all three from configuration. The nine-component cost model is exact
  arithmetic over inputs that were *chosen*, not observed.
- **The crisis scenarios are fixtures.** P8.3b's stress paths are committed
  files, not recorded market history. They test that the machinery responds, not
  that it responds correctly to 2008 or 2020.
- **The trial count is durable but tail truncation is still undetectable.** A
  prefix of a valid chain is a valid chain, and no hash tells you five hundred
  were run. Persistence made the **surviving** rows durable, not the **missing**
  ones visible — asserted by a test, so a future change claiming otherwise has to
  delete it and explain why. What defends against under-counting is that
  recording happens on the *evaluation* path, so under-counting requires not
  evaluating.
- **The ledger's immutability is a database guarantee with a stated bound.**
  `UPDATE`, `DELETE` and `TRUNCATE` all refuse for every role including the
  owner. **A superuser can `ALTER TABLE … DISABLE TRIGGER` first.** Accidental
  mutation is impossible; deliberate mutation is loud. Nothing stronger is
  claimed.
- **Nothing has yet run a real study through the persistent ledger.** The rows
  proving durability were written by tests. The M-DATA.1 U5 run used an
  in-memory ledger, because it predates this table.
- **No result here has been validated.** The one real run returned NO-GO on all
  three gates. Nothing in this repository has ever passed them.
- **Determinism is within a machine.** Two runs on one host reproduce
  byte-for-byte; a different BLAS may differ in the last places. The golden
  master pins `4993ee190d7d0162` under three hash seeds on one machine.
- **Performance budgets catch only large regressions now.** M-DATA.1 U1 widened
  the headroom to the measured between-run spread, so the gate detects a
  regression above roughly 17.7% on a quiet path and nothing smaller. That was
  the accepted cost of a gate that stops crying wolf.
- **Eight of nine research SLOs measure nothing.** The thresholds are real and
  the signals do not exist.
- **The platform has never traded.** Not once, not on paper, not with one unit
  of capital.

## The standing lessons, in one place

Every one of these was learned by shipping the defect.

- **A pinned number carries its context.** A coverage floor records the
  invocation *and* the service it needs; a performance budget records the
  invocation *and* the environment, and refuses to compare across machines. A
  percentage or a duration without its command is not a measurement of what is
  enforced.
- **A test may not measure a branch pointer.** Tests that diffed against `main`
  passed while `main` sat behind and failed the moment it caught up. A test
  whose meaning changes as a pointer moves is not measuring a fixed property.
  The same defect recurred as a test pinned to one *machine*.
- **Landed is not worked.** M-GATE.12 U3 was reported complete because the
  commit landed; the run showed job 9 still failing and job 7 never executing.
  Only a run distinguishes them.
- **A guard that cannot fire is a claim the code does not make.** Two guards sat
  skipped-but-collected for eight milestones. An unreachable branch is the same
  thing smaller — the eighth instance was removed at M-CONV.1.
- **Green while measuring nothing.** Nine instances. A `KEPT` contract enforcing
  nothing; a probe re-implementing its own detector; a two-environment dict that
  silently stopped catching a slow path; `assert "Split" not in constructed`,
  which holds just as well when nothing was constructed.
