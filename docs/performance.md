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

### Job 9 is an OPEN FINDING. v0 ships with it red, by ruling.

Left red deliberately. Do not investigate it, widen a ceiling, or re-derive
without a decision — the numbers and the state of the diagnosis are here so the
next session starts from evidence rather than from scratch.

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

**One further data point, recorded and not investigated** (M-PAPER.1 U5, and the
ruling above still stands). Three consecutive CI runs, same tree apart from
milestone work that touches none of these paths:

| run | branch | job 9 |
|---|---|---|
| `33485235982` | `main` | success |
| `33508898931` | `feat/m-ledger.1-durable-trials` | success |
| `33515880216` | `main` | **failure** — `test_end_to_end_ingestion_baseline` 10876.3us > 9025.8us (+20.5%) |

Two greens then a red on **one path**, with no change to it in between. That is
consistent with the leading candidate above and adds nothing that would settle
it. **`main` is therefore currently red on job 9 alone**, and was before
M-PAPER.1 began.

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
