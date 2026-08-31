# The v0 state — checked, not asserted

`roadmap.md` M13.1 U2. **v0 is defined as: a complete research and learning
system, running on real prices, with green CI. Not live capital.**

This page tests that definition clause by clause. It is not a summary. A v0
declared on an unverified claim would be *landed-versus-worked* at the largest
scale this project can make the mistake at, so every clause below carries what
proves it — or names what fails.

!!! danger "v0 does not hold. One clause fails."
    **The learning system does not close.** Research findings persist; **trials
    do not survive a process**. `TrialLedger` holds `list[TrialRecord]` in memory
    and nothing writes it anywhere. The table that would make it durable,
    `validation_history`, **does not exist** — verified by querying the live
    database, not by reading a migration.

    Three of the four clauses hold. This one does not, so **v0 is not declared.**
    What would close it is in *The clause that fails* below.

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

## Clause 2 — a complete learning system. **DOES NOT HOLD.**

The loop is: findings persist → trials survive → the next cycle reads them. Two
of those three hold.

**Findings persist. Verified.** `PostgresResearchMemory` against a real
PostgreSQL: 17 tests green, including recall at an `asof` and a finding being
*invisible before the platform recorded it*. Five ratified tables exist in the
live database — `research_memory`, `research_queue`, `event_impact_database`,
`knowledge_graph_nodes`, `edgelog.kg_edge_events`.

**Trials do not survive a process. Verified failing.**

```
TrialLedger.__slots__ = ("_records",)
self._records: list[TrialRecord] = []
```

That is the whole storage. Nothing writes it to disk or to a database. Querying
the live database for every user table returns eight, and `validation_history`
is not among them:

```
ag_catalog.ag_graph        edgelog.kg_edge_events     public.research_memory
ag_catalog.ag_label        public.event_impact_database   public.research_queue
public.knowledge_graph_nodes                           public.schema_version
```

So a study's trial count — the number every Deflated Sharpe and PBO deflates
by — **exists only for the lifetime of one Python process.** Restart, and the
search that produced a result is unrecoverable. `qrp/optimization/__init__.py`
has said so in prose since P8.3a; this page is the first time it has been
checked against the database rather than believed.

**Consequence, stated plainly.** The gates are correct and the deflation is
real *within a run*. Across runs, nothing stops the same search being counted
from zero again, which is the multiple-testing under-count `skill.md` §18 names.
The platform cannot currently answer *"how many hypotheses has this project
tested?"* — only *"how many did this process test?"*

### The clause that fails, and what would close it

ADR-0032 (`validation_history` trial-count persistence) is **already Accepted**
— it needs no new ratification. What is missing is the build: the table, a
migration, and a `TrialLedger` that reads and writes it instead of a list.

Until then the third step — *the next cycle reads them* — is true for findings
and false for trials.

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
| Durable trial counts | `validation_history` unbuilt — **the failing clause** |
| The four ClickHouse schemas | ADR-0033–0036 still `Proposed`. They gate prediction history, delayed-label outcomes, feature-importance history and drift history — which is why 8 of 9 research SLOs have no producer |
| Monitoring → kill-switch wiring | deciding an SLO breach *is* a risk ruling is a live-capital decision. `governance.md` §9, non-delegable. Shape correct, wire deliberately absent |
| Grafana / Prometheus / Loki dashboards | not deployed, **and** 13 of 17 SLO signals have no producer — a dashboard over them shows empty panels that look healthy |
| Regime detection, knowledge-graph code, learning queue, concept drift | components absent, not unwired. See `docs/monitoring.md` |
| Cold CI within 10 minutes | 626s vs 600s, over by 26s |
| **10 open ADRs** | 0003, 0026, 0027, 0031, 0033, 0034, 0035, 0036, 0043, 0044 |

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
- **The trial count is per-process, so cross-run deflation is not enforced.**
  See clause 2.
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
