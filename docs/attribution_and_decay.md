# Prediction attribution and decay detection

`architecture.md` §21.1 and §21.2, `skill.md` §19.5. M12.B U2. Nothing here is
persisted, and nothing here launches.

## Two questions, one discipline

| | asks | built at |
|---|---|---|
| [the evaluation plane](evaluation_plane.md) | did this **strategy** do what it promised? | M12.A U2 |
| **this** | did this **signal's** edge survive? | M12.B U2 |

`skill.md` §14 fixes retirement criteria before deployment because a drawdown is
when a human wants to move them. §21.2 is the same discipline one level down: the
threshold that says *this edge is decaying* is committed in advance, and the
system's job is to notice and say so.

The propose-never-dispose guarantee is identical, and so are the types that carry
it — `Comparison`, `Direction`, `Proposal` and `ProposedAction` are M12.A's,
imported rather than restated. **A parallel set would be two vocabularies for one
act**, which is how a reader comes to believe they mean different things.

## Attribution: a vertical close is not a wrong prediction

M12.A U1's [triple-barrier labelling](labelling.md) exists because *"up or down
after N bars"* is the wrong question. A label closed by the **vertical** barrier
means the event did not happen inside the horizon — it is an **absence**.

So `DirectionVerdict` has four members, not two:

| verdict | when | counts toward the hit rate |
|---|---|---|
| `CORRECT` | leaned the way the label went | yes |
| `INCORRECT` | leaned the other way | yes |
| `NO_EVENT` | the vertical barrier closed it | **no** |
| `NO_VIEW` | the forecast was exactly 0.5 | **no** |

Scoring a vertical close as an error grades a forecaster on noise — the same
mistake as labelling one by its sign. An abstention is not a weak long, and
grading it credits or blames a view nobody took. Both are excluded from the
numerator *and* the denominator, and the counts travel with the rate.

!!! warning "A hit rate is meaningless without a payoff ratio"
    `skill.md` §13 says so outright: expected value is what matters.
    `OutcomeSummary.hit_rate` is never returned alone — `mean_realised_return`,
    `decided` and `absent_events` are all on the same object.

    A test measures the case: right three times for a penny and wrong once for a
    pound gives a hit rate of 0.75 over a losing book.

### The label arrives structurally, because it cannot arrive by name

Contract 9 forbids `qrp.evaluation` → `qrp.ml`, and contract 5's layering shuts
the reverse edge. `TripleBarrierLabel` is **unreachable from the evaluation
plane**, so `BarrierOutcomeLike` is a `Protocol` M12.A's type already satisfies —
proven from `tests/evaluation/`, where both layers are visible. The seam M12.A
U2 used for `RetirementCriteria`, applied again rather than re-invented.

**The absence is keyed off `label == 0`, not off the barrier's spelling.** The
number is the meaning; the name is carried for the report and decides nothing. A
test asserts from outside both planes that `VERTICAL` is the only barrier mapping
to zero — which is what keeps the two readings of one fact together.

### Two facts about one prediction have to agree

A record carries a binary `realised` outcome (what calibration scores) and the
label carries a signed one. On a **decided** event they are one fact written
twice, so `attribute` refuses a disagreement:

```
InvariantViolationError: prediction 'a' records a binary outcome of False against
a label of 1 (PROFIT_TAKING). They are one fact written twice, and a calibration
figure computed from the first would disagree with an attribution computed from
the second with nothing saying so.
```

The check deliberately does **not** fire on an absent event — the binary outcome
carries no information when nothing happened, and refusing every vertical close
would be the over-strict twin of not checking at all.

## The decay threshold is committed, and cannot be loosened

`DecayThreshold` is frozen. The only operation returning a modified copy is
`tighten()`, which refuses every loosening move. There is no `relax`, no `widen`,
no `with_` and no setter — the M5.1 idiom, for M5.1's reason:

```
InvariantViolationError: a hit-rate floor of 0.40 is not stricter than the
committed 0.55; tightening RAISES it. There is no operation on this class that
lowers one, because the moment somebody wants to is the moment it is about to
trigger (skill.md 14).
```

!!! note "The sample floor is not tightenable in *either* direction"
    That is a decision, not an omission. `skill.md` §19.5 names the trade:

    > Answering too early kills good strategies (and burns trials); answering
    > too late bleeds capital.

    Lowering `minimum_observations` fires sooner on less evidence; raising it
    delays a verdict the criteria were written to produce. **Neither direction
    is unambiguously stricter, so neither is offered.** The floor is part of what
    was committed, and changing it changes what the test means.

    A test asserts `tighten()`'s parameter set to keep it that way.

## Undecided is not healthy

Below the committed floor the verdict is `UNDECIDED` and **no comparison is made
at all**. A detector that reported "within criteria" on four events would be
trusted for a claim it never made, and `DecayAssessment.__post_init__` refuses an
`UNDECIDED` assessment that carries comparisons.

Absent events do not count toward the floor either: eight predictions of which
four never happened is four decided events, and four is below six.

## A crossing, and what it produces

```
committed BEFORE deployment:  minimum_hit_rate=0.55  maximum_consecutive_misses=3
                              minimum_observations=6

observed: 12 attributed, 12 decided, 0 absent, 0 abstentions
          hit rate 0.5   longest miss run 6   mean return 0.005

criterion                      observed  committed direction          crossed
minimum-hit-rate                    0.5       0.55 BELOW_IS_BREACH    True
maximum-consecutive-misses            6          3 ABOVE_IS_BREACH    True

verdict = CRITERION_CROSSED
action  = REQUEST_HUMAN_REVIEW
```

> momentum-1 crossed 2 pre-committed decay criterion/criteria (minimum-hit-rate,
> maximum-consecutive-misses) over 12 decided event(s) of 12 attributed, with 0
> closing on the vertical barrier. architecture.md 21.2 launches research on a
> crossing and never deploys; this is a request that a person look, and nothing
> else. **A crossing is not proof the edge has gone** — skill.md 19.5 is the open
> question it does not answer.

**Nothing was launched, retired or resized.** §21.2's automatic research launch
is P12.6's `ResearchSchedulerPort`; it needs the `research_queue` schema, and
that schema is an unratified record. A function here that enqueued would be the
first half of the loop `skill.md` Axiom 6 exists to keep open.

### The gate that enforces it

`tests/architecture/test_evaluation_proposes_never_disposes.py` — M12.A's AST
walk, **widened at M12.B U2** to all three learning-plane packages and to §21.2's
own verbs: `launch`, `enqueue` and `schedule` join the list. Eleven planted
violations, all firing. Planting one in the real module:

```
AssertionError: detector.py can change a strategy's disposition:
['line 411: defines launch_research()', 'line 413: calls enqueue()'].
architecture.md 18.1 gives the Learning plane no such right, and governance.md 9
makes the decision non-delegable. The output of this plane is a proposal a
person acts on.
```

## Knowability, end to end

Thirteen records, one of whose outcomes surfaces a fortnight after the assessment
instant:

```
key        available_ts                 knowable at asof
p-000      2026-05-31T00:00:00+00:00    True
z-late     2026-06-15T00:00:00+00:00    False

resolved_at() returned 12 of 13
```

A test carries this further and measures what the exclusion is worth: over the
same records read *as though everything had surfaced*, the longest miss run is 4
and the threshold **crosses**; read honestly it is 0 and the signal is within
criteria. The `asof` is the difference between a verdict and hindsight.

## Where it stops being valid

- **A crossing is not proof.** `skill.md` §19.5 is the whole difficulty — *is
  this drawdown evidence that the edge is gone, or a run of bad luck a healthy
  strategy should expect?* This detector answers neither. It reports that a level
  somebody committed to in advance was crossed.
- **Consecutive misses are counted in prediction-key order.** That is not a time
  series unless the caller's keys are ordered like one, and this module cannot
  check that.
- **Timing is measured in bars, not time.** On an information-driven bar series
  two bars are not equal stretches of the clock.
- **Two criteria, not a model.** ADWIN, DDM/EDDM, Page-Hinkley, KSWIN and BOCPD
  are §21.2's detector suite and P12.5's. Every one of them carries streaming
  state between calls, and state that survives a call is the persistence this
  milestone may not add.
- **SHAP, MDA and ablation are not here.** They are §19.3's *model* attribution:
  they need a model, and §19.3 requires MDA be computed under purged CV. Brinson
  and factor attribution are [`qrp.analytics`](reporting.md)'s.

**No LLM**, asserted structurally over all three learning-plane packages and
`qrp/ml`.
