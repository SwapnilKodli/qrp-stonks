# Performance budgets

Every benchmark in this repository was **recorded**. None was **budgeted**, and a
recorded number detects nothing. This turns them into ceilings derived from
measured run-to-run spread.

```bash
uv run pytest --benchmark-only --benchmark-json=benchmarks.json
uv run python scripts/check_performance_budgets.py          # enforce
uv run python scripts/check_performance_budgets.py --study 7  # re-measure
```

!!! warning "This gate is opt-in and single-machine. It is not continuously enforced."
    Saying so plainly is the point, not a caveat. `governance.md` §8.0 exists
    because a discipline *believed* mechanical but only conventional is the same
    failure class as an import contract reporting `KEPT` while enforcing nothing.

    There is no CI and no second machine here. A budget presented as
    continuously enforced would be that mistake in its purest form.

## Why an environment mismatch refuses rather than compares

M-GATE.3 made coverage floors record the invocation that produced them, and left
one gap open in its own report:

> parity compares commands, not environments — two sites running the same command
> under different tool versions would still diverge and nothing checks that

For coverage that gap is theoretical: a percentage is a percentage. **For a
benchmark it is the whole problem.** A median measured on this CPU, this Python,
this build of scipy is not a measurement of anything on a different one.

So the gate carries an environment fingerprint and **exits 2 on a mismatch**. It
does not warn, and it does not skip in a way that reads as green:

```
check_performance_budgets: ENVIRONMENT MISMATCH - REFUSING TO COMPARE.

  budgets were measured on: Linux6.8-3.12.4-0000000000000000
  this machine is:          Windows10-3.13.7-db313553fa2bc3fa
  differing fields:         system/python (Linux6.8-3.12.4 vs Windows10-3.13.7)

  A median measured on another machine is not a measurement of this one.
  Comparing across them would produce a pass or a fail that means nothing,
  so the check refuses rather than misleads (governance.md 8.3).
```

**On a CI runner this job will report exactly that and exit 2.** It is wired so
the measurement exists and the refusal is visible — not because it enforces
anything there today.

### What the fingerprint does not capture

OS, CPU model, core count, Python version, and the resolved versions of numpy,
polars, scipy and scikit-learn. It does **not** capture background load, thermal
state, CPU frequency scaling, or whether a browser was open — and those move a
median more than a Python patch release does.

That limit is why the derivation rule is built on measured spread rather than a
chosen multiplier: the noise the fingerprint cannot see is exactly what the
variance study measures.

## The derivation rule

One rule, stated once, applied uniformly:

```
ceiling = cold run median × (1 + max(3 × CV_within_job, 0.1767))
```

The **cold run** is repeat 1 of the variance study — the only repeat taken in the
state the enforcing job actually runs in. The headroom is the **larger** of the
within-job term and the between-run margin: one rule with two terms, not two
rules, because a ceiling has to sit outside whichever source of variation is
bigger for that path.

**Its cost, in the same breath: a ceiling this wide catches only a regression
larger than ~17.7% on a quiet path, and the gate no longer detects anything
smaller.** On the noisiest budgeted path the headroom reaches 2.02×, so nothing
under a doubling trips it there. A 10× slowdown breaches every ceiling in the
file — that is the honest floor of what this gate still protects. The trade is
deliberate: a ceiling that fires on measurement artifacts gets ignored, and an
ignored gate is `contributing.md` §17's permanently-quarantined test wearing
different clothes.

### Where 0.1767 comes from — derived, not chosen

`governance.md` §8.8 forbids an estimate wearing a gate's clothes, so the margin
is measured. The evidence is two CI runs against an **unchanged budget file**:

| run | breaches |
|---|---|
| `33375697387` | 5 paths |
| `33380134520` | 7 paths, only partly the same ones |

A breach set that reshuffles between identical runs is measuring the runner, not
the code. Expressing each of the eleven observed breaches as an excursion from
its own cold anchor, and asking how many **within-job** sigmas that is:

| statistic | value |
|---|---|
| excursions `measured / cold − 1` | 1.45% … 13.38% |
| mean | 5.27% |
| sample standard deviation | 4.13% |
| in within-job sigmas | **3.2σ … 16.7σ** |

Sixteen sigmas is not a tail of the within-job distribution; it is the wrong
distribution. So the margin is taken at the same three-sigma convention already
in force, applied to the **between-run** spread: `0.0527 + 3 × 0.0413 = 0.1767`.

**Implied false-positive rate.** Three sigma one-sided is ~0.13% per path per
run; over 24 budgeted paths that is ~3.1% chance of at least one spurious breach
per run. Down from the previous rule, under which the observed rate was **2 runs
out of 2**.

**Two qualifications, because the number is only as good as its sample.** The
sample holds only paths that *breached* — the enforcing job prints nothing about
the ones that passed — so it is truncated from below and biased upward. That makes
the margin conservative rather than optimistic, which is the safe direction, but
it is not a clean estimate of the population. And normality is assumed, not
established, so the 0.13% is a convention rather than a measurement.

**Why the cold run, not the p95 of all seven.** M-PERF.1 anchored on
`p95(run medians)`. The enforcing job does not sample a distribution and take a
percentile — it draws **exactly one observation, cold**. A ceiling set at the
sample p95 is therefore breached by roughly one run in twenty *by construction*,
independent of any regression. The paths where that bites hardest are the
I/O-bound ones, which are the ones most worth budgeting.

**Why not a flat multiplier.** `governance.md` §8.8 forbids an estimate wearing a
gate's clothes, and "2× looks safe" is exactly that. Headroom here is a function
of each path's *own* measured spread — a quiet path gets a tight ceiling and a
noisy one gets a wide one, automatically.

**The repeats are not wasted.** All seven are still measured and the study table
reports `cold`, `warm` and `w/c` per path. `w/c` is warm-mean ÷ cold: near 1.0
means the path does not warm up, so the seven repeats are near-independent cold
samples and the CV is a fair estimate of what a single cold run may draw. A `w/c`
far below 1.0 means the opposite, and the CV that follows will usually exceed
0.35 and leave the path unbudgeted — which is the honest outcome, not a gap.

**Why 3 CV of headroom.** Under an approximately normal spread, three standard
deviations above the mean is exceeded roughly 0.13% of the time, one-sided.
Applied on top of the cold run rather than the mean, the rate depends on where
that single cold observation happened to fall — above the mean the margins
compound, below it they do not. This is the concrete cost named above: the p95
anchor made the false-positive rate calculable, and one observation does not.

The honest statement: **the 3 was chosen to make a spurious failure rare, not
derived from a required rate**, and run medians are not guaranteed normal. What
makes the rule defensible is that it scales with observed noise; what makes it a
judgement is the 3.

Against the two failure modes:

| | Consequence | What prevents it |
|---|---|---|
| **Too tight** | Flakes, gets quarantined; `contributing.md` §17 says a permanently-ignored test is worse than none | The 3-CV term, which is *measured* per path rather than chosen |
| **Too loose** | Never fires; `governance.md` §8.1 calls it a comment | A flat 2× on `Money` construction (CV 0.034) would be ~60× its noise. This rule gives it 1.13× |

A path whose CV exceeds **0.35** is left unbudgeted with the number recorded. An
honest gap beats a fabricated gate.

## The variance study

Seven **whole-suite** repeats — not seven rounds within one run. `pytest-benchmark`'s
own stddev describes variation *inside* a process; a budget has to survive
variation *between* them: a cold import, a different allocator state, whatever
else the machine was doing.

- **Environment:** `Windows10-3.13.7-db313553fa2bc3fa`
  (Windows 10, Intel i7-8665U class, 8 cores, Python 3.13.7, numpy 2.5.1,
  polars 1.43.2, scipy 1.18.0, scikit-learn 1.9.0)
- **Invocation:** `uv run pytest --benchmark-only`
- **Repeats:** 7

All values in microseconds.

| benchmark | min | median | mean | p95 | max | stdev | CV | ceiling |
|---|---|---|---|---|---|---|---|---|
| `annotated_asof_read_baseline` | 9868.85 | 10184.20 | 10179.71 | 10358.88 | 10367.70 | 179.13 | 0.018 | 10905.7 |
| `bar_construction_baseline` | 5.70 | 6.20 | 6.19 | 6.72 | 6.90 | 0.37 | 0.060 | 7.9 |
| `black_litterman_blend` | 304.00 | 317.10 | 333.48 | 410.23 | 448.00 | 50.82 | 0.152 | 597.8 |
| `cleaning_pass_baseline` | 3390.00 | 3701.55 | 3741.40 | 4023.11 | 4069.45 | 212.05 | 0.057 | 4707.2 |
| `definition_fingerprinting` | 6.50 | 7.00 | 7.10 | 7.74 | 7.80 | 0.45 | 0.063 | 9.2 |
| `dissemination_derivation_baseline` | 23783.50 | 24046.80 | 24134.86 | 24700.32 | 24752.00 | 380.63 | 0.016 | 25869.0 |
| `dollar_bar_construction` | 7149.55 | 8047.60 | 8002.45 | 8440.34 | 8477.15 | 427.40 | 0.053 | 9792.7 |
| `end_to_end_ingestion_baseline` | 14936.40 | 15759.30 | 15626.38 | 16008.73 | 16011.35 | 397.41 | 0.025 | 17230.1 |
| `fractional_differentiation` | 162024.40 | 168721.45 | 176174.45 | 207616.84 | 220939.10 | 20243.21 | 0.115 | 279185.1 |
| `frame_materialisation_baseline` | 275.60 | 298.00 | 296.50 | 307.97 | 311.00 | 10.61 | 0.036 | 341.0 |
| `gap_detection_baseline` | 8196.65 | 8930.60 | 9508.50 | 12315.28 | 13657.60 | 1854.40 | 0.195 | 19520.7 |
| `hrp_allocation` | 2830.00 | 2995.85 | 2958.73 | 3013.19 | 3014.65 | 69.07 | 0.023 | 3224.2 |
| `ingestion_throughput_baseline` | 32082.75 | 35307.05 | 37846.05 | 50335.98 | 56305.25 | 8253.09 | 0.218 | 83266.3 |
| `ledoit_wolf_estimation` | 2347.65 | 2470.90 | 2490.19 | 2634.06 | 2659.85 | 105.76 | 0.042 | 2969.7 |
| `money_addition_baseline` | 1.80 | 1.90 | 2.04 | 2.69 | 2.90 | 0.40 | 0.198 | 4.3 |
| `money_construction_baseline` | 1.40 | 1.40 | 1.43 | 1.50 | 1.50 | 0.05 | 0.034 | 1.7 |
| `offline_batch_compute` | 4293.40 | 4851.00 | 4973.49 | 5844.57 | 6215.40 | 590.23 | 0.119 | 7925.4 |
| `online_single_feature_lookup_on_a_cache_hit` | 17.00 | 17.60 | 19.41 | 27.00 | 30.60 | 4.96 | 0.256 | 47.7 |
| `online_single_feature_lookup_on_a_cache_miss` | 2020.65 | 2262.60 | 2253.85 | 2362.76 | 2391.50 | 112.91 | 0.050 | 2717.9 |
| `signal_knowability_over_a_representative_universe` | 75.90 | 79.70 | 79.66 | 82.55 | 82.70 | 2.33 | 0.029 | 89.8 |
| `single_symbol_asof_read_baseline` | 3127.95 | 3467.15 | 3411.23 | 3537.88 | 3539.80 | 149.48 | 0.044 | 4003.0 |
| `strategy_registration` | 337.00 | 361.20 | 359.20 | 368.01 | 369.10 | 10.36 | 0.029 | 399.8 |
| `stream_recording_baseline` | 11270.50 | 12351.90 | 13312.60 | 17065.67 | 17901.65 | 2368.75 | 0.178 | 26175.3 |
| `submissions_parse_baseline` | 238.00 | 254.05 | 254.49 | 269.21 | 272.90 | 10.62 | 0.042 | 302.9 |
| `universe_reconstruction_baseline` | 8177.80 | 8925.90 | 8986.11 | 9753.32 | 10044.70 | 557.58 | 0.062 | 11568.9 |

## Nothing was left unbudgeted, and that is worth stating precisely

!!! warning "Superseded at M-PERF.2 U2 — one path is now unbudgeted"
    This section records M-PERF.1's study under the **p95** rule and is left as
    written. Under the cold rule, `ledoit_wolf_estimation` reaches CV 0.376 on the
    developer host and is unbudgeted on **both** environments; the budgeted set is
    **24, not 25**. See *M-PERF.2 U2* below.

The rule leaves a path unbudgeted when its CV exceeds 0.35. **No path reached
that.** The noisiest is the online cache-hit lookup at CV 0.256; the quietest is
dissemination derivation at 0.016. All 25 carry budgets.

Two caveats on the noisier end, recorded rather than smoothed over:

- **`money_addition_baseline` (CV 0.198) and `money_construction_baseline`** run
  at 1.4–1.9 µs. At that scale timer resolution and interpreter scheduling
  dominate, so the CV describes measurement noise more than the operation. Their
  budgets are correspondingly loose in ratio (2.3× and 1.13× the median) while
  still catching any real regression.
- **`ingestion_throughput_baseline` (CV 0.218)** and **`gap_detection_baseline`
  (CV 0.195)** have the widest absolute spread. Both touch bounded queues, where
  scheduling variation is inherent rather than incidental.

## `Bar` construction is the one to think hardest about

`test_bar_construction_baseline` is budgeted at **7.9 µs** against a 6.20 µs
median. `Bar` pays the timestamp guard, the currency check and the OHLC ordering
check **on the hottest replay path**.

It is the price of the leakage guarantee, and this budget is a budget on how much
that guarantee may cost. It is ~4.4× `Money` construction, and that ratio is the
number to watch: if it grows, the guarantee got more expensive and somebody
should know why.

## Direction is one-way

Tightening a budget to a newly measured value is routine. **Loosening one needs
the same justification lowering a coverage floor does** — the standing rule from
M-GATE.3: a number measured under a demonstrably wrong invocation or environment
is a wrong number being corrected, not a pin being lowered, and correcting it
requires both contexts printed and the discrepancy explained.

**There is no auto-update mode.** A gate that rewrites its thresholds from the
latest run agrees with whatever it measures, which is not a gate.

## What remains open

- **No CI run has ever executed.** The `9. performance budgets` job is wired and
  unproven, and will report an environment mismatch when it first runs.
- **Rust `criterion` budgets are unbuilt.** The Rust chain is benchmarked by
  `cargo test` only; `criterion` budgets remain open.
- **Cross-machine variance is unmeasured** — and is now *structurally refused*
  rather than silently assumed, which is the honest version of not knowing.
- The budgets describe **one machine on one day**. Re-run `--study 7` after any
  change to the environment fields, because the gate will refuse until you do.

## What the first CI run revealed — recorded, not decided

M-CI.1 pushed to `main` and GitHub Actions run **33057577883** executed the gate
chain on real CI hardware for the first time. Job 9 failed, **by design**:

```
check_performance_budgets: ENVIRONMENT MISMATCH - REFUSING TO COMPARE.
  budgets were measured on: Windows10-3.13.7-db313553fa2bc3fa
  this machine is:          Linux6.17.0-1022-azure-3.12.3-50282b7015a949bf
  differing fields:         system/python
```

**M-GATE.12 U3 closed this.** What follows is the record of why it was left
red first, and what it took to close it honestly.

**Job 9 was left red and nothing about it was changed at the time.** The budgets were not
re-derived on the runner, no second environment entry was pinned, and the
structure was not altered under time pressure. A gate refusing to compare across
machines is doing exactly what M-PERF.1 built it to do, and a green tick bought
by re-deriving in a hurry would have been worth less than the refusal.

### A second divergence, surfaced by the fingerprint and decided by nobody

The mismatch names **two** differing fields, and the second one is not about
performance at all:

| | local | CI runner |
|---|---|---|
| system | `Windows10` | `Linux6.17.0-1022-azure` |
| **python** | **3.13.7** | **3.12.3** |

Nothing else in the chain reports this. `pyproject.toml` sets
`requires-python = ">=3.12"` — a **floor, not a pin** — `mypy.ini` targets
`python_version = 3.12`, and there is no `.python-version` file. So local
development type-checks and runs on 3.13.7 while CI does both on 3.12.3, and
every gate in between has been green on two different interpreters.

That is **permitted by the specification as written**. Whether it should be is a
question this page does not answer: pinning an interpreter is a `tech_stack.md`
decision, and `tech_stack.md` is a boundary file. Recorded here because the
environment fingerprint is the only mechanism in the repository that noticed, and
a finding nobody writes down is one the next session re-discovers.

## Two environments, each answering only for itself

M-GATE.12 U3 derived a second budget set **on the runner**, by dispatched run
`33074338341`, from the same seven-repeat study and the same invocation.

```
Windows10-3.13.7-db313553fa2bc3fa                  25 budgets
Linux6.17.0-1022-azure-3.12.3-50282b7015a949bf     25 budgets
```

`check()` now **selects** the set whose fingerprint matches the machine it runs
on, rather than refusing the moment any budget carries a foreign one. That is a
selection, not a relaxation, and the difference is the whole point:

- a budget is still compared **only** against a report from the environment it
  was measured on;
- an environment with **no** budgets still refuses, because silence is not a
  pass;
- the two sets must cover **exactly the same benchmarks**, so one machine cannot
  quietly enforce less than the other.

That last rule is stronger than what it replaced. The old assertion was *one
machine* — true while one existed, and useless once CI ran. A set that silently
covered less on one machine would be the cross-machine dishonesty this gate
exists to prevent, wearing different clothes.

!!! warning "The Windows entry was not touched"
    Not loosened, not deleted, not re-derived. The two sets sit side by side and
    the developer host still answers to the numbers measured on it.

### The runner is a different machine in more than one way

```
                Windows host        CI runner
system          Windows10           Linux6.17.0-1022-azure
python          3.13.7              3.12.3
processor       Intel64 Family 6    x86_64
```

The Python divergence is recorded above and remains **decided by nobody**.
Deriving a second budget set does not resolve it — it makes it visible in two
places instead of one.

### A transcription hazard, avoided rather than survived

The study's table truncates benchmark names to 46 characters. That already bit
once: M-PERF.1 pinned three budgets from truncated names, and the gate refused
rather than silently enforcing 22 of 25 —
`test_a_budgeted_benchmark_missing_from_the_report_is_not_a_pass` records it.

The CI budgets were therefore **not transcribed**. Each truncated row was matched
by unique prefix against the benchmark names already in `BUDGETS`, and the match
was asserted to be one-to-one before anything was written: 25 rows, 25 unique
matches, none `UNBUDGETED`, none missing.

### What is still unbudgeted

The study measured **55 benchmarks**. Only **25** carry budgets, on either
machine. *"All 25 carry budgets"* above was true when M-PERF.1 wrote it and now
reads as more than it says: thirty benchmarks added since — by P8.3b, P9.1 and
P12.4 — have no ceiling on any machine.

Recorded, not fixed. Choosing what to enforce is a decision about which paths
matter, not a mechanical gap to close, and it is the Founder's.

## M-PERF.2 — cold-only derivation, and two corrections

### Landed is not worked

M-GATE.12 U3 was **reported as complete on the strength of the commit landing**.
The run for `9da88c7` shows job 9 still failing and job 5 failing, so job 7 never
ran. The commit was verified; the thing it was supposed to do was not.

This is the single most repeated lesson in this repository's defect record —
`KEPT` contracts enforcing nothing, gates skipped-but-collected for eight
milestones, eight instances of green-while-measuring-nothing — and it recurred
*while reporting on a gate*. Stated once here, and not again: **a commit that
landed is not a gate that works, and only a run distinguishes them.**

### The warm/cold diagnosis was wrong, and the study's own numbers say so

M-PERF.2 was opened on a diagnosis of mine: that the study's seven repeats run in
one job, so six are warm while the enforcing job's single run is cold, biasing
ceilings low for I/O-bound paths.

**The data refutes it.** Dispatched run `33074338341`, the row that breached:

| benchmark | min | max | stdev | CV |
|---|---|---|---|---|
| `test_end_to_end_ingestion_baseline` | 7110.31 | 8967.00 | 676.61 | 0.089 |

All seven repeats fell between 7.1 ms and 9.0 ms. There is **no cold outlier** —
repeat 1 was not slow. The enforcing run measured **196572.5 µs**, which is 22×
the *maximum* of all seven. A warm-up effect cannot produce that, because the
warm-up effect is not present in the sample at all.

Each study repeat is already a fresh `pytest` subprocess, so process-level cold
start is not the variable either. What the seven repeats cannot see is
**between-runner variance**: they share one VM, one disk and one set of
neighbours, while every enforcing run draws a different one. That is the bias,
and it is larger than the one originally reported.

### Why the rule changed anyway

Cold-only derivation stands on its own reasoning, independent of which bias is
dominant: **the enforcing job draws one observation, so the ceiling should be
anchored on one observation taken the same way.** Anchoring on a sample p95 makes
a breach roughly a one-in-twenty event by construction.

Two things follow that were not expected when the ruling was made, and both are
reported rather than smoothed over:

1. **Cold anchoring can make a ceiling tighter, not looser.** On the CI sample the
   cold run was the *fastest* of the seven, so the cold anchor sits below the p95
   it replaced. Looser ceilings were the accepted cost; they are not the
   guaranteed outcome, because which run is coldest is not which run is slowest.
2. **It does not address between-runner variance**, so it should not be expected
   on its own to stop `test_end_to_end_ingestion_baseline` breaching. If that path
   breaches again under a cold-derived ceiling, the ceiling is not the problem and
   widening it would be the fabrication `governance.md` §8.10 forbids.

## The same gap, in the other gate: coverage floors carried no environment

Performance budgets learned at M-PERF.1 that **a pinned number carries its
context**, and gained an environment fingerprint that makes a cross-machine
comparison refuse rather than mislead. Coverage floors carried only
`COVERAGE_INVOCATION` — the command — and nothing about the environment. Four of
them depend on one.

The failure was not a crash. It was a clean, confident, wrong number:

| floor | pinned | measured without the service | why |
|---|---|---|---|
| `qrp/experiment_tracking/client.py` | 40.00% | 31.48% | MLflow absent, live tests skip |
| `qrp/ml/registry/client.py` | 71.00% | 64.29% | MLflow absent, live tests skip |
| `qrp/learning/` | 100.00% | 87.50% | Postgres absent, `preservation.py` untested |
| `scripts/migrate_clickhouse.py` | 97.00% | 80.98% | ClickHouse absent, live tests skip |

Every one was reported as a **coverage regression**, which sends the reader to
profile code that is fine. It is the same class of error as comparing benchmark
medians from two machines and believing the verdict, and it now gets the same
answer: **refuse**.

```
check_critical_coverage: A FLOOR'S DEPENDENCY IS ABSENT - REFUSING TO MEASURE.

  qrp/learning/ (floor 100.00%) needs PostgreSQL [$QRP_POSTGRES_DSN]
      docker compose up -d --wait postgres && uv run python scripts/migrate.py
  scripts/migrate_clickhouse.py (floor 97.00%) needs ClickHouse [$QRP_CLICKHOUSE_URL]
      docker compose up -d --wait clickhouse && uv run python scripts/migrate_clickhouse.py
  qrp/experiment_tracking/client.py (floor 40.00%) needs MLflow [$QRP_MLFLOW_URL]
      docker compose up -d --wait postgres mlflow
  qrp/ml/registry/client.py (floor 71.00%) needs MLflow [$QRP_MLFLOW_URL]
      docker compose up -d --wait postgres mlflow
```

A floor declares its dependency in the budget file's idiom — a named
`ServiceDependency` carrying the service, the variable the dependent tests gate
on, and the command that supplies it. **No floor was lowered**; `governance.md`
§8.10 makes that a Tier 4 act, and lowering one to match a misconfigured runner
would record nothing at all.

`requires` defaults to an empty tuple where `measured_under` cannot default. That
asymmetry is deliberate: an empty tuple *states* "this number needs nothing",
which is a claim the check can act on, whereas a blank invocation states nothing.

Both directions are observed in `tests/architecture/test_failure_paths.py`: the
same report, below every floor, is **refused** with the variables unset and
**reported as failures** with them set. Without the second half a refusal that
fired unconditionally would be indistinguishable from one that fires correctly.

### The 40% was never verified

`qrp/experiment_tracking/client.py`'s floor comment reads *"pinned at what CI job
5 MEASURES — the run with no containers"*. Job 5 had never been green, so that
number was **predicted, not measured**, and the run with no containers actually
reads 31.48%. Landed is not worked, in a floor this time.

## M-PERF.2 U2 — both environments re-derived under the cold rule

Two re-derivations were forced at once, and it matters that they are separable:
the **rule** changed (p95 anchor → cold anchor), and the **CI fingerprint** changed
because M-BASELINE.1 U2 pinned `.python-version` to 3.13.7 and the runner honours
it. Either alone would have required this; both together mean no number below
survives from M-PERF.1.

| | fingerprint | budgets |
|---|---|---|
| developer host | `Windows10-3.13.7-db313553fa2bc3fa` | 24 |
| CI runner | `Linux6.17.0-1022-azure-3.13.7-d08639caba957e44` | 24 |

Derived by dispatched run `33372774695` (CI) and a local seven-repeat study
(host), **under the same rule** — the comparison between them means nothing
otherwise. Names were **prefix-matched, not transcribed**: 25 declared names, 25
one-to-one matches asserted before anything was written.

### A discarded measurement, and why

The first host study ran while CI polling, a docs build and a container stack
were live. It returned CV **0.376–0.617** on eight paths against **0.008–0.089**
on the quiet re-run, and would have left eight of the twenty-five unbudgeted.
Those numbers were **discarded, not pinned**. A measurement taken under known
contention is not a measurement of the path, and pinning it would have been the
same error as comparing across machines — with the added insult of being known
at the time.

### `ledoit_wolf_estimation` is dropped from both, to 24

It is quiet on the runner (CV 0.006, w/c 1.00) and genuinely noisy on the host
(CV **0.376**, w/c **0.52** — the warm runs are half the cold one, so it really
does warm up). Over `MAX_USABLE_CV`, so U1.4 leaves it unbudgeted rather than
stretching a ceiling to cover noise.

It is dropped from **both** environments, not just the host. Budgeting it on one
machine only would break the invariant that the two sets cover exactly the same
benchmarks, and a set that silently covers less on one machine is the
cross-machine dishonesty this gate exists to prevent. The budgeted set is
therefore **24, not 25** — narrowed with the number recorded, never widened.

### Per-path cold measurement, ceiling and warm/cold spread

`w/c` is warm-mean ÷ cold. Near 1.00 means the path does not warm up, so the
seven repeats are near-independent cold samples. The runner is uniformly near
1.00; the host is not, which is the machine and not the code.

| benchmark | win cold | win CV | win w/c | win ceiling | CI cold | CI CV | CI w/c | CI ceiling |
|---|---|---|---|---|---|---|---|---|
| `annotated_asof_read_baseline` | 11652.9 | 0.156 | 0.79 | 17111.2 | 5816.5 | 0.008 | 0.99 | 5960.9 |
| `bar_construction_baseline` | 6.0 | 0.115 | 0.94 | 8.1 | 3.9 | 0.035 | 0.92 | 4.3 |
| `black_litterman_blend` | 454.2 | 0.244 | 0.59 | 786.4 | 172.4 | 0.010 | 1.00 | 177.5 |
| `cleaning_pass_baseline` | 3926.5 | 0.092 | 0.81 | 5004.9 | 2434.9 | 0.003 | 1.00 | 2456.1 |
| `definition_fingerprinting` | 6.9 | 0.070 | 0.87 | 8.3 | 3.6 | 0.010 | 1.01 | 3.7 |
| `dissemination_derivation_baseline` | 26093.8 | 0.102 | 0.79 | 34079.7 | 14960.6 | 0.011 | 0.98 | 15458.9 |
| `dollar_bar_construction` | 7312.6 | 0.086 | 0.88 | 9189.0 | 4760.6 | 0.005 | 1.00 | 4834.5 |
| `end_to_end_ingestion_baseline` | 15129.4 | 0.036 | 0.95 | 16760.3 | 7670.4 | 0.008 | 1.00 | 7860.9 |
| `fractional_differentiation` | 166004.6 | 0.117 | 0.92 | 224370.0 | 138410.8 | 0.007 | 0.99 | 141498.2 |
| `frame_materialisation_baseline` | 293.9 | 0.054 | 0.92 | 341.7 | 221.2 | 0.004 | 1.01 | 223.7 |
| `gap_detection_baseline` | 9221.3 | 0.176 | 0.92 | 14088.2 | 5328.8 | 0.013 | 0.99 | 5531.7 |
| `hrp_allocation` | 4989.5 | 0.341 | 0.50 | 10092.1 | 1591.0 | 0.008 | 1.00 | 1630.9 |
| `ingestion_throughput_baseline` | 36633.9 | 0.179 | 0.88 | 56339.6 | 19439.9 | 0.018 | 0.98 | 20500.9 |
| `money_addition_baseline` | 1.9 | 0.076 | 0.88 | 2.3 | 1.0 | 0.067 | 1.09 | 1.2 |
| `money_construction_baseline` | 1.4 | 0.071 | 0.93 | 1.7 | 0.8 | 0.054 | 0.99 | 0.9 |
| `offline_batch_compute` | 5559.4 | 0.139 | 0.74 | 7874.4 | 3340.9 | 0.005 | 1.00 | 3394.0 |
| `online_single_feature_lookup_on_a_cache_hit` | 17.5 | 0.093 | 0.87 | 22.4 | 8.4 | 0.008 | 0.98 | 8.6 |
| `online_single_feature_lookup_on_a_cache_miss` | 2271.5 | 0.109 | 0.83 | 3014.3 | 1543.4 | 0.007 | 1.00 | 1573.8 |
| `signal_knowability_over_a_representative_universe` | 77.4 | 0.154 | 0.95 | 113.1 | 41.2 | 0.013 | 1.01 | 42.8 |
| `single_symbol_asof_read_baseline` | 4373.2 | 0.233 | 0.67 | 7436.0 | 1943.9 | 0.007 | 0.99 | 1986.3 |
| `strategy_registration` | 350.2 | 0.133 | 0.93 | 489.7 | 185.9 | 0.008 | 0.99 | 190.4 |
| `stream_recording_baseline` | 13372.4 | 0.131 | 0.75 | 18609.9 | 7494.8 | 0.009 | 0.99 | 7706.5 |
| `submissions_parse_baseline` | 246.8 | 0.072 | 0.88 | 299.8 | 124.2 | 0.014 | 0.99 | 129.4 |
| `universe_reconstruction_baseline` | 8599.9 | 0.109 | 0.82 | 11424.0 | 4893.3 | 0.006 | 0.99 | 4975.8 |
| `ledoit_wolf_estimation` **(dropped)** | 4324.5 | **0.376** | 0.52 | UNBUDGETED | 2039.1 | 0.006 | 1.00 | 2074.2 |

### The cold rule did not do what the ruling expected. Reported, not fixed.

M-PERF.2 was accepted on the expectation that *"one cold measurement is noisy, so
ceilings get looser and catch less"*. **Measured, the opposite happened.**
Ceilings got **tighter** on both machines, and job 9 moved from *refusing to
compare* to a **real breach on five of twenty-four paths** — run `33375697387`:

```
check_performance_budgets: PERFORMANCE BUDGET EXCEEDED.

  test_dollar_bar_construction:          4837.7us > 4834.5us ceiling (+0.1%)
  test_end_to_end_ingestion_baseline:    8608.1us > 7860.9us ceiling (+9.5%)
  test_frame_materialisation_baseline:    227.1us >  223.7us ceiling (+1.5%)
  test_money_addition_baseline:              1.2us >    1.2us ceiling (+0.2%)
  test_offline_batch_compute:            3407.8us > 3394.0us ceiling (+0.4%)
```

The arithmetic explains it exactly. Headroom is `1 + 3 × CV`, and the runner's
within-job CV is **0.004–0.008** — so the ceiling sits roughly **1.2–2.4% above
the cold run**. Four of the five breaches are under 1.5%. These are not
regressions; they are a different runner.

Three facts, together, say why this was predictable and why it is not fixed here:

1. **The seven repeats share one VM.** They measure within-job spread and are
   structurally blind to between-runner spread. A CV of 0.005 is a true statement
   about one machine-hour and a false one about the population of runners.
2. **The p95 anchor was absorbing that gap by accident.** It sat above the cold
   run by whatever the sample spread happened to be, which on a quiet runner is a
   larger margin than `3 × 0.005`. Removing it removed an unearned but load-bearing
   cushion.
3. **`w/c` is 1.00–1.01 on every breaching path.** They do not warm up. The
   original warm/cold diagnosis is refuted a second time, now by the enforcing
   run rather than only by the study.

**Nothing is widened.** `governance.md` §8.10 makes raising a ceiling need the
same justification as lowering a coverage floor, and "it went red" is not one.
The honest options are a decision about measurement policy, not an edit:

- derive from **several dispatched runs on different runners**, so the spread the
  ceiling absorbs is the spread enforcement actually draws from;
- keep cold anchoring but floor the headroom term, which reintroduces a *chosen*
  multiplier and needs saying so plainly;
- accept that the CI environment is too variable to budget at this precision and
  leave those paths unbudgeted with the number recorded, per the rule already in
  force for CV > 0.35.

That choice is the Founder's. Recorded here so it does not become folklore.

## M-PERF.3 U1 — the between-run distribution, measured at last

`governance.md` §8.8: measure, do not estimate. Job 9 draws **exactly one** cold
median per path on whatever runner GitHub gives it. Every variance study this
repository had run measured something else:

| study | what it varies | what it cannot see |
|---|---|---|
| pytest-benchmark's own stddev | rounds inside one process | anything outside that process |
| CI job 13, `--study 7` | seven repeats **inside one runner** | the runner itself |
| **M-PERF.3 U1** | **six independent runners** | — |

### Method

The same commit (`f20e30f`) was pushed to six refs and CI dispatched on each, so
the six runs could not cancel one another under `ci.yml`'s concurrency group.
Each run's job 9 executes the enforcing invocation **byte-identically**
(`uv run pytest --benchmark-only --benchmark-json=benchmarks.json`) and now
uploads its report with `if: always()`, so a red run keeps its evidence.

| replica | run | job 9 |
|---|---|---|
| 1 | `33602408823` | success |
| 2 | `33602411784` | success |
| 3 | `33602415342` | success |
| 4 | `33602418684` | success |
| 5 | `33602421985` | success |
| 6 | `33602425164` | **failure** |

**The symptom reproduced on identical code: five green, one red, same commit.**
The red one breached a single path, `test_black_litterman_blend`, by **+1.8%**.

### What was measured — every path, not only those that breached

**All 55 benchmarks**, budgeted or not. A sample of breaching paths is how
M-DATA.1's margin came out truncated from below and biased upward; this table is
the population. `max LOO z` is the largest leave-one-out standardised residual:
for each observation, how many sample standard deviations it sits above the mean
of the *other five*. It is the statistic the gate actually performs — a ceiling
built from a sample, tested against one new draw.

| benchmark | budgeted | mean (us) | sd | min | max | **CV across runs** | max LOO z |
|---|:-:|---:|---:|---:|---:|---:|---:|
| `test_signal_knowability_over_a_representative_universe` | yes | 39.7 | 4.7 | 30.2 | 42.1 | **0.1180** | 0.6 |
| `test_frame_materialisation_baseline` | yes | 216.7 | 22.9 | 170.0 | 228.6 | **0.1058** | 0.6 |
| `test_online_single_feature_lookup_on_a_cache_miss` | yes | 1,513.0 | 141.8 | 1,224.0 | 1,582.7 | **0.0937** | 0.5 |
| `test_end_to_end_ingestion_baseline` | yes | 8,073.8 | 756.4 | 6,752.8 | 8,892.6 | **0.0937** | 1.4 |
| `test_offline_batch_compute` | yes | 3,299.7 | 262.6 | 2,765.8 | 3,445.3 | **0.0796** | 0.6 |
| `test_black_litterman_blend` | yes | 179.0 | 13.5 | 172.5 | 206.5 | **0.0756** | 18.0 |
| `test_cleaning_pass_baseline` | yes | 2,390.7 | 179.4 | 2,026.1 | 2,484.4 | **0.0750** | 0.6 |
| `test_fractional_differentiation` | yes | 136,607.8 | 8,222.0 | 119,982.0 | 141,440.7 | **0.0602** | 0.7 |
| `test_money_construction_baseline` | yes | 0.8 | 0.0 | 0.7 | 0.8 | **0.0511** | 1.4 |
| `test_annotated_asof_read_baseline` | yes | 5,891.3 | 289.6 | 5,390.4 | 6,235.3 | **0.0492** | 1.6 |
| `test_hrp_allocation` | yes | 1,550.6 | 75.5 | 1,402.7 | 1,611.0 | **0.0487** | 0.9 |
| `test_ledoit_wolf_estimation` | no | 2,025.5 | 85.9 | 1,855.2 | 2,092.5 | **0.0424** | 0.9 |
| `test_cpcv_path_generation` | no | 84,483.9 | 3,325.2 | 77,806.9 | 86,424.9 | **0.0394** | 0.7 |
| `test_one_placement_through_risk_and_the_journal` | no | 74.4 | 2.7 | 69.1 | 76.5 | **0.0367** | 0.9 |
| `test_stream_recording_baseline` | yes | 7,486.2 | 272.6 | 6,987.9 | 7,740.1 | **0.0364** | 1.1 |
| `test_dollar_bar_construction` | yes | 4,777.9 | 170.8 | 4,478.9 | 4,990.7 | **0.0358** | 1.7 |
| `test_strategy_registration` | yes | 184.8 | 6.6 | 171.5 | 189.2 | **0.0356** | 0.8 |
| `test_submitting_one_event` | no | 0.2 | 0.0 | 0.2 | 0.2 | **0.0348** | 2.1 |
| `test_one_reconciliation_pass_over_five_hundred_orders` | no | 209.7 | 7.3 | 196.0 | 217.9 | **0.0347** | 1.5 |
| `test_one_legal_transition` | no | 3.0 | 0.1 | 2.9 | 3.2 | **0.0346** | 5.4 |
| `test_one_partial_fill_applied` | no | 1.8 | 0.1 | 1.8 | 1.9 | **0.0345** | 4.4 |
| `test_one_purged_split` | no | 3,081.0 | 105.3 | 2,867.4 | 3,141.9 | **0.0342** | 0.6 |
| `test_dissemination_derivation_baseline` | yes | 14,673.2 | 472.2 | 14,046.7 | 15,361.8 | **0.0322** | 2.2 |
| `test_definition_fingerprinting` | yes | 3.5 | 0.1 | 3.3 | 3.7 | **0.0311** | 1.8 |
| `test_money_addition_baseline` | yes | 1.1 | 0.0 | 1.1 | 1.2 | **0.0307** | 1.8 |
| `test_submissions_parse_baseline` | yes | 123.6 | 3.7 | 119.8 | 130.4 | **0.0299** | 4.5 |
| `test_pbo_over_twelve_paths` | no | 13,096.9 | 340.0 | 12,760.2 | 13,669.5 | **0.0260** | 3.2 |
| `test_screening_five_hundred_candidates` | no | 1,544.4 | 40.0 | 1,468.2 | 1,583.4 | **0.0259** | 1.2 |
| `test_fitting_an_evt_tail_on_twenty_thousand_scenarios` | no | 2,056.8 | 50.7 | 2,015.2 | 2,154.7 | **0.0246** | 6.4 |
| `test_sizing_a_five_hundred_name_universe` | no | 579.2 | 13.9 | 566.9 | 600.3 | **0.0240** | 2.4 |
| `test_single_symbol_asof_read_baseline` | yes | 1,957.0 | 45.3 | 1,876.3 | 1,994.3 | **0.0231** | 1.0 |
| `test_bar_construction_baseline` | yes | 3.6 | 0.1 | 3.5 | 3.7 | **0.0230** | 2.1 |
| `test_a_kill_switch_transition` | no | 7.8 | 0.2 | 7.4 | 7.9 | **0.0205** | 0.8 |
| `test_simulating_one_fill` | no | 4.5 | 0.1 | 4.4 | 4.7 | **0.0205** | 2.4 |
| `test_pbo_over_eight_paths` | no | 859.8 | 17.6 | 831.3 | 879.5 | **0.0205** | 1.4 |
| `test_universe_reconstruction_baseline` | yes | 4,970.3 | 99.9 | 4,842.1 | 5,094.9 | **0.0201** | 1.7 |
| `test_online_single_feature_lookup_on_a_cache_hit` | yes | 8.3 | 0.2 | 8.0 | 8.5 | **0.0200** | 1.6 |
| `test_evaluating_one_trades_cost` | no | 15.6 | 0.3 | 15.3 | 16.1 | **0.0200** | 3.1 |
| `test_evaluating_a_five_hundred_name_book` | no | 437.8 | 8.6 | 421.4 | 444.9 | **0.0196** | 1.0 |
| `test_ingestion_throughput_baseline` | yes | 19,127.7 | 371.5 | 18,623.8 | 19,648.8 | **0.0194** | 2.1 |
| `test_the_golden_master_reference_run` | no | 2,007.5 | 36.4 | 1,951.9 | 2,046.5 | **0.0181** | 1.3 |
| `test_deflating_one_sharpe` | no | 221.0 | 3.6 | 215.5 | 226.2 | **0.0163** | 2.2 |
| `test_appending_to_the_transition_log` | no | 5.5 | 0.1 | 5.4 | 5.6 | **0.0154** | 1.5 |
| `test_a_five_hundred_trial_study_is_recorded` | no | 218,022.0 | 3,193.0 | 215,583.8 | 223,700.4 | **0.0146** | 3.9 |
| `test_superior_predictive_ability` | no | 115,954.6 | 1,672.6 | 112,953.8 | 118,020.9 | **0.0144** | 1.7 |
| `test_the_reality_check` | no | 116,653.6 | 1,645.9 | 115,006.7 | 119,045.8 | **0.0141** | 2.2 |
| `test_block_bootstrap_resampling` | no | 27,143.7 | 382.9 | 26,646.5 | 27,572.3 | **0.0141** | 1.4 |
| `test_gap_detection_baseline` | yes | 5,202.7 | 70.8 | 5,112.5 | 5,306.3 | **0.0136** | 2.2 |
| `test_a_replay_of_ten_thousand_events_with_a_cost_evaluation_each` | no | 161,441.2 | 2,188.4 | 159,038.5 | 165,472.6 | **0.0136** | 4.6 |
| `test_submitting_and_draining_ten_thousand_events` | no | 3,829.1 | 49.7 | 3,760.0 | 3,896.8 | **0.0130** | 2.0 |
| `test_a_replay_of_ten_thousand_events_with_a_fill_each` | no | 50,742.4 | 642.2 | 50,017.3 | 51,634.6 | **0.0127** | 2.0 |
| `test_the_drawdown_and_ruin_distributions` | no | 744,454.7 | 9,254.5 | 732,402.9 | 756,642.8 | **0.0124** | 1.9 |
| `test_the_series_consistency_check` | no | 18,359.7 | 185.1 | 18,025.1 | 18,554.1 | **0.0101** | 1.3 |
| `test_one_client_order_id_derivation` | no | 3.4 | 0.0 | 3.4 | 3.5 | **0.0079** | 6.5 |
| `test_the_monte_carlo` | no | 59,750.8 | 283.2 | 59,302.5 | 60,085.1 | **0.0047** | 1.6 |

CV min 0.0047 - median 0.0259 - max 0.1180 - 55 paths


### The finding, in one comparison

**Between-run CV is an order of magnitude larger than the within-job CV the
budgets were built on.** The clearest case is the path that started this:

| | `test_end_to_end_ingestion_baseline` |
|---|---|
| within-job CV, recorded in its own budget rationale | **0.008** |
| between-run CV, measured here across six runners | **0.0937** |
| ratio | **11.7x** |

The old ceiling for that path sits at 9,025.8us against a between-run mean of
8,073.8us — headroom of 11.8%, against a path whose own between-run sd is 9.4%.
That is a ceiling drawn at 1.26 sd. It is not surprising that it fires; it is
surprising that it ever passed.

Two further facts the table carries, neither of which the earlier studies could
have shown:

- **There is a run-level effect.** Ranking all 55 paths within each run, the
  rank-sums are 128, 144, 157, 196, 135, 65 — one runner was broadly slow and
  one broadly fast. Paths within a run are therefore **not independent**, so a
  per-run false-positive rate cannot be computed as if they were. It is bounded
  below by the independent case, which is what U2 uses, and the dependence makes
  the real rate *lower* than the stated one.
- **The tail is heavier than Gaussian.** `test_black_litterman_blend` reads
  172.7, 172.6, 173.2, 176.8, 172.5 and then **206.5** — five runs inside 2.5%
  of each other and one 19% away, a leave-one-out z of **18.05**. And it happened
  on the runner that was *fastest overall*, so it is not a slow machine. No
  multiplier that a Gaussian would justify covers that, which is what U2 does
  about it.

## M-PERF.3 U2 — the rule, amended in place

**One rule, one place, two things changed, both of them measured.**

```
ceiling = mean(run medians) x (1 + k x CV)

k = t(1 - alpha, n - 1) x sqrt(1 + 1/n),  alpha = 1 - (1 - 0.05) ** (1 / paths)
```

### What changed, and why each change is a measurement rather than a preference

**The anchor: the cold run becomes the mean of the runs.** M-PERF.2 anchored on
the study's first repeat because the enforcing job draws one cold observation.
That was right about the job and wrong about the anchor — a single cold draw is
itself *one sample from the between-run distribution*, so it inherits that
draw's luck. Warm/cold is refuted three times over at 0.99–1.00, which means
every repeat **is** a cold draw, so their mean estimates the same quantity with
less noise. Nothing about cold-only derivation is given up by averaging.

**The headroom: one flat margin becomes k × that path's own between-run CV.**
The replaced `BETWEEN_RUN_MARGIN = 0.1767` applied a single number to paths
whose measured between-run CVs span 0.0047 to 0.1180 — twentyfold. That is what
put the noisiest paths permanently in breach while leaving the quietest ones
guarded by nothing: 17.67% of headroom on a path whose own noise is 0.5% cannot
detect a regression three times its own scale. **Per-path is taken because the
data warrants it and the spread is the evidence.**

**The multiplier is solved, not chosen.** The enforcing job draws one *new*
observation and asks whether it exceeds a ceiling built from a sample: that is a
one-sided **prediction** bound, not a confidence bound on the mean, and σ is
estimated from a handful of runs rather than known. The old rule's three-sigma
convention treated σ as known, which is most of why its ceiling landed inside
the runner's own spread — the measured ceiling for `end_to_end_ingestion` sat at
**1.26 between-run sigmas**.

### The one thing that is chosen, stated as chosen

`TARGET_FALSE_POSITIVE_RATE = 0.05`: how often the **whole budgeted set** may
raise a breach on unchanged code, per run. One false alarm in twenty runs is
where a gate is still worth reading. Everything else — the anchor, the headroom,
which paths are budgetable — is solved from the sample.

### The false-positive rate this implies

For the CI environment, n = 6 runs and 23 budgeted paths:

| quantity | value |
|---|---|
| per-path α (Šidák, so any one breach fails the job) | **0.002228** |
| t(1 − α, 5) | 4.9463 |
| k = t × √(1 + 1/6) | **5.2979** |
| implied per-run false-alarm rate | **5.0%**, by construction |

**The Šidák step is conservative here, and U1 measured why.** Ranking all 55
paths within each run gave rank sums of 128, 144, 157, 196, 135 and 65 — one
runner broadly slow, one broadly fast. Paths within a run are positively
correlated, so the true per-run rate is *below* the independent bound.

### The cost, in the same breath as the rule

A regression is caught when the new median exceeds the ceiling, so **the
headroom column is exactly the smallest regression that still trips the gate**.
Nine of the twenty-three ceilings get **tighter** under the amended rule and
fourteen get looser — a rule that only ever widened would be a rule that was
chosen to clear breaches.

| benchmark | between-run CV | old ceiling | new ceiling | change | **headroom = cost** |
|---|---:|---:|---:|---:|---:|
| `test_signal_knowability_over_a_representative_universe` | 0.1180 | 48.5 | 64.5 | +33.1% | **+62.5%** |
| `test_frame_materialisation_baseline` | 0.1058 | 260.3 | 338.2 | +29.9% | **+56.1%** |
| `test_online_single_feature_lookup_on_a_cache_miss` | 0.0937 | 1,816.1 | 2,264.4 | +24.7% | **+49.7%** |
| `test_end_to_end_ingestion_baseline` | 0.0937 | 9,025.8 | 12,081.0 | +33.8% | **+49.6%** |
| `test_offline_batch_compute` | 0.0796 | 3,931.2 | 4,691.1 | +19.3% | **+42.2%** |
| `test_cleaning_pass_baseline` | 0.0750 | 2,865.1 | 3,341.2 | +16.6% | **+39.8%** |
| `test_fractional_differentiation` | 0.0602 | 162,868.0 | 180,167.4 | +10.6% | **+31.9%** |
| `test_money_construction_baseline` | 0.0511 | 0.9 | 1.0 | +11.1% | **+27.1%** |
| `test_annotated_asof_read_baseline` | 0.0492 | 6,844.3 | 7,425.5 | +8.5% | **+26.0%** |
| `test_hrp_allocation` | 0.0487 | 1,872.1 | 1,950.9 | +4.2% | **+25.8%** |
| `test_stream_recording_baseline` | 0.0364 | 8,819.1 | 8,930.3 | +1.3% | **+19.3%** |
| `test_dollar_bar_construction` | 0.0358 | 5,601.8 | 5,682.9 | +1.4% | **+18.9%** |
| `test_strategy_registration` | 0.0356 | 218.7 | 219.6 | +0.4% | **+18.8%** |
| `test_dissemination_derivation_baseline` | 0.0322 | 17,604.1 | 17,175.0 | -2.4% | **+17.1%** |
| `test_definition_fingerprinting` | 0.0311 | 4.2 | 4.1 | -2.3% | **+16.5%** |
| `test_money_addition_baseline` | 0.0307 | 1.2 | 1.3 | +7.4% | **+16.3%** |
| `test_submissions_parse_baseline` | 0.0299 | 146.1 | 143.1 | -2.0% | **+15.8%** |
| `test_single_symbol_asof_read_baseline` | 0.0231 | 2,287.4 | 2,196.8 | -4.0% | **+12.3%** |
| `test_bar_construction_baseline` | 0.0230 | 4.6 | 4.1 | -11.7% | **+12.2%** |
| `test_universe_reconstruction_baseline` | 0.0201 | 5,757.9 | 5,499.7 | -4.5% | **+10.7%** |
| `test_online_single_feature_lookup_on_a_cache_hit` | 0.0200 | 9.9 | 9.2 | -7.5% | **+10.6%** |
| `test_ingestion_throughput_baseline` | 0.0194 | 22,874.9 | 21,096.1 | -7.8% | **+10.3%** |
| `test_gap_detection_baseline` | 0.0136 | 6,270.4 | 5,578.0 | -11.0% | **+7.2%** |

### The path left unbudgeted, with its number and its reason

`test_black_litterman_blend` — **`[172.7, 172.6, 173.2, 176.8, 172.5, 206.5]`**.
Five runs inside 2.5% of one another and one **19% away**, a leave-one-out z of
**18.0** against a k of 5.30. It occurred on the runner that was **fastest
overall**, so it is not a slow machine.

This is the U2.4 case and the M-PERF.1 U1.4 precedent. A ceiling covering 206.5
would sit 19% above a path whose underlying spread is about 1%, and would then
be blind to every regression smaller than 19% — **stretching a ceiling to cover
noise buys a green light and sells the gate**. So the rule refuses, and refuses
*by its own criterion*: a path is unbudgetable when its own sample breaks the
rule under leave-one-out. **A ceiling the calibration data itself exceeds is not
a ceiling.**

It is also the exact path that failed replica 6. The one red run in six is
explained by the one path the data says cannot be budgeted.

No path was dropped by the `MAX_USABLE_CV = 0.35` clause; the highest measured
between-run CV is 0.1180.

## M-PERF.3 U3 — re-pinned, and the half that could not be

### Prefix-matched, never transcribed

All 24 declared CI benchmark names were matched against the measured set by
**prefix**, one-to-one, and the one-to-one property was asserted **before**
anything was written. The study table truncates displayed names at 46 characters
and that already cost a milestone at M-PERF.1, where three budgets were pinned
under truncated names.

### Every ceiling, both environments

| benchmark | CI old | CI new | change | host old | host new |
|---|---:|---:|---:|---:|---:|
| `test_annotated_asof_read_baseline` | 6,844.3 | 7,425.5 | +8.5% | 17,106.5 | 17,106.5 |
| `test_bar_construction_baseline` | 4.6 | 4.1 | -10.9% | 8.1 | 8.1 |
| `test_black_litterman_blend` | 202.9 | **dropped** | - | 786.7 | **dropped** |
| `test_cleaning_pass_baseline` | 2,865.1 | 3,341.2 | +16.6% | 5,010.2 | 5,010.2 |
| `test_definition_fingerprinting` | 4.2 | 4.1 | -2.4% | 8.3 | 8.3 |
| `test_dissemination_derivation_baseline` | 17,604.1 | 17,175.0 | -2.4% | 34,078.5 | 34,078.5 |
| `test_dollar_bar_construction` | 5,601.8 | 5,682.9 | +1.4% | 9,199.3 | 9,199.3 |
| `test_end_to_end_ingestion_baseline` | 9,025.8 | 12,081.0 | +33.8% | 17,802.8 | 17,802.8 |
| `test_fractional_differentiation` | 162,868.0 | 180,167.4 | +10.6% | 224,272.2 | 224,272.2 |
| `test_frame_materialisation_baseline` | 260.3 | 338.2 | +29.9% | 345.8 | 345.8 |
| `test_gap_detection_baseline` | 6,270.4 | 5,578.0 | -11.0% | 14,090.1 | 14,090.1 |
| `test_hrp_allocation` | 1,872.1 | 1,950.9 | +4.2% | 10,093.8 | 10,093.8 |
| `test_ingestion_throughput_baseline` | 22,874.9 | 21,096.1 | -7.8% | 56,306.3 | 56,306.3 |
| `test_money_addition_baseline` | 1.2 | 1.3 | +8.3% | 2.3 | 2.3 |
| `test_money_construction_baseline` | 0.9 | 1.0 | +11.1% | 1.7 | 1.7 |
| `test_offline_batch_compute` | 3,931.2 | 4,691.1 | +19.3% | 7,877.7 | 7,877.7 |
| `test_online_single_feature_lookup_on_a_cache_hit` | 9.9 | 9.2 | -7.1% | 22.4 | 22.4 |
| `test_online_single_feature_lookup_on_a_cache_miss` | 1,816.1 | 2,264.4 | +24.7% | 3,014.3 | 3,014.3 |
| `test_signal_knowability_over_a_representative_universe` | 48.5 | 64.5 | +33.0% | 113.2 | 113.2 |
| `test_single_symbol_asof_read_baseline` | 2,287.4 | 2,196.8 | -4.0% | 7,430.1 | 7,430.1 |
| `test_strategy_registration` | 218.7 | 219.6 | +0.4% | 489.9 | 489.9 |
| `test_stream_recording_baseline` | 8,819.1 | 8,930.3 | +1.3% | 18,627.8 | 18,627.8 |
| `test_submissions_parse_baseline` | 146.1 | 143.1 | -2.1% | 300.1 | 300.1 |
| `test_universe_reconstruction_baseline` | 5,757.9 | 5,499.7 | -4.5% | 11,412.1 | 11,412.1 |

CI: 23 budgeted (9 tighter, 14 looser). Host: 23 budgeted, ceilings UNCHANGED.


**No individual ceiling was widened to clear a breach.** The rule changed;
ceilings followed. Nine of the twenty-three CI ceilings came out **tighter** —
a rule that only ever widened would be a rule chosen to clear breaches.

**Retrospective check.** All six U1 reports were replayed against the new
ceilings, *including the one that failed*: **0 breaches in all six.** The rule
was derived from that sample, so this is a consistency check rather than
independent evidence — U4 is the independent evidence.

### The fire-probes, observed firing

Both are scoped to `_applicable()` — this machine's budgets — and both assert
the set is non-empty first. That scoping is what M-PERF.2 got wrong, where the
two-environment dict let a "report inflated above every ceiling" be built from
the *other* machine's numbers and land comfortably under this one's.

| probe | scoped set | result |
|---|---|---|
| `test_a_slow_path_is_caught` | 23 host budgets, non-empty | passes — the inflated report is caught |
| `test_a_path_within_budget_passes` | 23 host budgets, non-empty | passes — the negative control |
| `test_a_budgeted_benchmark_missing_from_the_report_is_not_a_pass` | — | passes |
| `test_an_environment_mismatch_refuses_to_compare` | — | passes, exit 2 |

`environment_fingerprint()` on this machine resolves to
`Windows10-3.13.7-db313553fa2bc3fa` and selects **23 of 46** budgets, so the
probes are probing something.

### The developer host was NOT re-derived, and that is a reported gap

U3.1 asks for both environments under the same rule. **Only CI is.** The reason
is a measurement, not a preference.

The seven-repeat host study ran and returned between-run CVs of **0.06 to 0.37**
against the **0.008 to 0.089** M-PERF.2 measured on the *same machine* under the
same invocation, with warm/cold ratios swinging 0.82–1.56 in *both* directions —
which is contention, not warm-up. A direct measurement of the host taken
immediately afterwards found:

| quantity | measured |
|---|---|
| sustained CPU utilisation | **52–55%** over a six-sample window |
| CPU consumed in 10s by processes this session does not own | **~55 CPU-seconds**, ≈ 5.5 cores |
| largest single consumer | a Python process at 1.6 GB resident, 16.2 CPU-s per 10s |

Those numbers were **discarded rather than pinned**, for exactly the reason
M-PERF.2 discarded its own contaminated attempt. Pinning them would have
inflated every host ceiling three- to sixfold and blinded this environment to
any regression smaller than that — *stretching a ceiling to cover noise*, which
this milestone forbids by name.

**So the two environments are currently derived by different rules and are not
comparable to each other.** That is stated in the budget file itself so it
cannot become folklore. It does not affect job 9, which runs on CI and selects
by fingerprint; the host set is enforced only by the opt-in local command that
is deliberately not in the default gate chain.

**What unblocks it:** one seven-repeat study on a machine that is actually idle.
`governance.md` §8.6 — report the gap rather than resolve it by assumption.

`test_black_litterman_blend` is dropped from **both** environments, so the two
sets still cover exactly the same benchmarks — the property
`test_the_two_environments_cover_exactly_the_same_benchmarks` asserts, and which a one-sided
drop would have broken.

## M-PERF.3 U4 — confirmed on four consecutive runs, not one

One green run cannot settle a gate whose defining symptom is that it reshuffles
between runs. **Four** were dispatched on the same commit `27ab223`, each on its
own ref so `ci.yml`'s concurrency group could not cancel them.

| run | job 9 | whole run | worst path, as a fraction of its own ceiling |
|---|---|---|---|
| `33607211883` | **success** | success, 15/15 | `test_single_symbol_asof_read_baseline` at **92.2%** |
| `33607215760` | **success** | success, 15/15 | `test_end_to_end_ingestion_baseline` at **92.5%** |
| `33607220517` | **success** | success, 15/15 | `test_gap_detection_baseline` at **95.6%** |
| `33607224349` | **success** | success, 15/15 | `test_gap_detection_baseline` at **94.8%** |

**Zero breaches across four runs and 92 path-observations.** These four runners
took no part in the derivation, so unlike U3's replay this is independent
evidence.

The last column is the part worth reading. The closest any path came to its
ceiling was **95.6%**, and the worst path is not the same one twice — it moves
between runs, which is the reshuffling that started this milestone, now
happening *inside* the headroom instead of across it. That is what a ceiling
drawn outside the runner's own variation looks like: the noise still moves, and
the gate stops reporting it as a regression.

### Before and after, on the same gate

| | before M-PERF.3 | after |
|---|---|---|
| six runs, same commit | **5 green, 1 red** | — |
| four runs, same commit | — | **4 green, 0 red** |
| what the headroom was derived from | eleven excursions, sampled only from paths that had breached | 55 paths x 6 independent runners, the full population |
| headroom | one flat 17.67% for every path | per path, 7.2%–62.5%, solved for a stated 5% per-run false-alarm rate |
| paths honestly unbudgetable | none identified | one, with its numbers recorded |

### Job 9 was an OPEN FINDING. CLOSED at M-PERF.3; the diagnosis is kept below.

**Superseded by the Founder's ruling of 2026-09-02 — *fix job 9 before merging
M-PAPER.1* — and closed by M-PERF.3, four sections above.** The cause was not any
of the candidates weighed here: the ceiling was drawn tighter than the runner's
own between-run variation, which no study had measured because every study
measured repeats inside one runner.

Everything below is left **exactly as it was written**, because it is the record
of a diagnosis that was honest and wrong, and because two of its conclusions
survived intact and are load-bearing: warm/cold is refuted, and the measurement
conditions move these numbers far more than the code does. What it could not do
was name the mechanism, and it said so.

**What is measured.** Run `33375697387`, five of twenty-four paths breach:
`dollar_bar_construction` +0.1%, `end_to_end_ingestion_baseline` +9.5%,
`frame_materialisation_baseline` +1.5%, `money_addition_baseline` +0.2%,
`offline_batch_compute` +0.4%. Runner within-job CV is 0.004–0.008, so headroom
is 1.2–2.4% and four of five breaches fall inside that band.

**What is refuted.** The warm/cold diagnosis that opened M-PERF.2 is wrong, and
now twice over. `w/c` is **1.00–1.01 on every breaching path**, including
`end_to_end_ingestion_baseline` — the path whose 1682% breach started this. That
path does not warm up at all, so warm-up cannot be what happened to it.

**Leading candidate, offered as a candidate and not a conclusion.** Measurement
conditions move these numbers far more than the code does. The discarded host
study is the direct evidence: identical tree, identical rule, CV **0.376–0.617**
on eight paths while CI polling, a docs build and a container stack were live,
against **0.008–0.089** on a quiet machine minutes later. If contention can move
a CV by two orders of magnitude on a laptop, a contended shared runner is a
plausible source of a 22× median — but nobody has measured a GitHub runner under
load, so this is a hypothesis with supporting analogy, not a finding.

**Not yet ruled out:** between-runner hardware variance, disk-class differences
between VM pools, and a genuine regression on that one path. Distinguishing them
needs the same benchmark dispatched across several runners, which no run has done.

**One further data point, recorded and not investigated** (M-PAPER.1 U5, written
while the ruling above still stood). Three consecutive CI runs, same tree apart
from milestone work that touches none of these paths:

| run | branch | job 9 |
|---|---|---|
| `33485235982` | `main` | success |
| `33508898931` | `feat/m-ledger.1-durable-trials` | success |
| `33515880216` | `main` | **failure** — `test_end_to_end_ingestion_baseline` 10876.3us > 9025.8us (+20.5%) |

Two greens then a red on **one path**, with no change to it in between. `main`
was red on job 9 alone at that point, and had been before M-PAPER.1 began.

**Corrected at M-PERF.3 U5:** that is no longer true. M-PERF.3 measured the
distribution this data point was a glimpse of, re-derived the ceilings from it,
and `main` is green — run `33608416693`, 15/15. This paragraph is left in place
because the three-run sequence is the observation that motivated the
measurement; only its concluding claim about the state of `main` has expired.

## The first complete cold CI figure

Run `33376589466` is the first in this project's history where **every job
reached a verdict**. Job 7 (maturin) had never executed: it `needs: [test, rust]`
and job 5 had failed on all four previous runs, so it was skipped every time.

Critical path, `1-2 → 3 → 4 → 4b → 5 → 7`:

| job | duration |
|---|---|
| 1-2. sync + ruff | 48s |
| 3. mypy --strict | 61s |
| 4. lint-imports | 33s |
| 4b. contract mutation gate | 54s |
| 5. pytest | 342s |
| 7. maturin build | 84s |
| **cold total** | **639s = 10m39s** |

`roadmap.md` P0 M0.1 requires cold CI **under 10 minutes**. The figure is
**639s — over by 39s**, and it is now a *complete* figure rather than a partial
one: previous totals excluded a job that never ran. Job 5 is 54% of the critical
path and is the only place worth looking.
