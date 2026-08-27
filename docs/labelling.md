# Labelling and sample weighting

`roadmap.md` **P12.4 T2** — *"training (triple-barrier labels, uniqueness
weights, sequential bootstrap)"*. Pure computation; nothing here is persisted.

!!! note "A citation corrected"
    P8.2 recorded this task as **P12.1 T2** in `qrp/ml/validation/__init__.py`
    and `docs/validation.md`. P12.1 T2 is *"write a prediction record for every
    signal"*; the quoted text is **P12.4 T2**'s. Corrected at M12.A under
    `governance.md` §4.2.1 ruling G1 — a correction of fact, Tier 2, and neither
    file is a boundary file.

## Two halves of one correction

**Overlapping triple-barrier labels are not IID.** A label spanning bars 10–20
and one spanning bars 15–25 are driven by the same five bars, so a training set
containing both counts that stretch of the series twice.

| correction | removes | built at |
|---|---|---|
| purged, embargoed CV | the leak **across** the train/test boundary | P8.2 |
| uniqueness weighting | the double-counting **within** the training set | M12.A |

They are different corrections for the same underlying fact. A pipeline with one
and not the other is half-corrected — which is worse than obviously
uncorrected, because the half that is done makes the pipeline look careful. That
is why `qrp/ml/validation/uniqueness.py` sits beside the splitters rather than in
a package of its own.

## Triple barriers, and which one was touched

Profit-taking above, stop-loss below, and a **vertical** (time) barrier at a
fixed horizon. Whichever is touched first ends the label.

**The label carries `BarrierTouched`, not only a sign.** A fixed-horizon label
says *"up or down after N bars"*, and the triple-barrier method exists because
that is the wrong question: a position that reached its target on bar 3 and one
that drifted up a basis point over 40 bars are not the same outcome, and a
position that stopped out is not the same event as one that ran out of time.
Collapsing the vertical barrier into a signed return discards exactly the
distinction the method produces — the vertical barrier means *nothing happened
in time*, and a model trained on its sign is being taught to predict noise.

A labelled sample, with barriers `+5% / -5% / 5 bars`:

```
event   entry   upper   lower touch touched        label    return  touch_ts     available_ts
    0   100.0  105.00   95.00     3 PROFIT_TAKING      1    0.0600  2026-01-04   2026-01-05  <- late price
    4   104.0  109.20   98.80     7 STOP_LOSS         -1   -0.0673  2026-01-08   2026-01-08
    9    96.0  100.80   91.20    13 VERTICAL           0    0.0417  2026-01-14   2026-01-14
```

Read the last row: the return is **+4.17%** and the label is **0**. The horizon
expired without either level being reached, and a labelling module that reported
`+1` there would be reporting drift as an event.

## Knowability: a label knows its outcome when the barrier is touched

`architecture.md` §5.2 makes `asof ≡ decision_ts`. **A label timestamped at the
event bar is look-ahead by construction** — at the event bar nobody knows which
barrier will be touched.

`available_ts` is therefore the **latest** of

1. the timestamp of the bar that touched a barrier,
2. that bar's own `available_ts` — the price itself may have arrived late, and
3. the `available_ts` of the event that opened the label.

Row 1 above shows (2) binding: the touch was on 2026-01-04 and the price arrived
a day later, so the label is knowable on the 5th.

`TripleBarrierLabel.__post_init__` refuses anything earlier:

```
InvariantViolationError: this label claims to have been knowable at
2026-01-01T00:00:00+00:00, before the barrier was touched at
2026-01-04T00:00:00+00:00. A label timestamped at or before its event is
look-ahead by construction: at the event bar nobody knows which barrier will be
touched (architecture.md 5.2, asof is the decision instant).
```

### The guard is `qrp/knowability`'s, in both directions

ADR-0013 Option B moved the knowability guard to its own package so every layer
could reach it. This module uses it on the way **in** and on the way **out**:

- `_require_price_path` hands the bar frame to `require_knowable_at_write` — the
  fail-closed write-time mode. A bar whose knowability cannot be established can
  never be filtered correctly afterwards.
- `label_frame` hands the **labels** to the same function.

One guard, one implementation, both directions. A naive `available_ts` column
fails with `qrp.knowability`'s own message, not a local restatement — which is
how a test proves it really is the shared guard.

!!! warning "Where this stops being valid — one price per bar understates touches"
    A bar whose intrabar range crossed a level but whose recorded price did not
    is labelled as if the level was never reached, so a genuine profit-take or
    stop-out becomes a `VERTICAL`. That is a real bias **in both directions**,
    not a conservative choice: it misses stop-outs as readily as profit-takes,
    and it gets worse as the bars get coarser.

    Labelling against a high/low path would remove it and introduce the
    intrabar-ordering ambiguity this design does not have. Neither is free; this
    module takes the one whose cost is stateable.

    A consequence worth naming: because the two levels straddle the event price,
    **one bar can cross at most one of them**, so the branch order in the scan
    carries no meaning. It is written that way and said so, because an ordering
    that *looked* load-bearing would invite somebody to defend it.

## Uniqueness weighting

```
concurrency[t] = how many labels span bar t
uniqueness[i]  = mean over bar t in span i of  1 / concurrency[t]
weight[i]      = uniqueness[i] / sum(uniqueness)
```

Three labels planted on bars 0–3 and two sitting alone:

```
concurrency per bar: (3, 3, 3, 3, 1, 1, 1, 1, 0, 1, 1, 1, 1, 1)
overlapped bars: 4 of 14

label      span   uniqueness       weight
    0    (0, 3)     0.333333     0.111111
    1    (4, 7)     1.000000     0.333333
    2   (9, 13)     1.000000     0.333333
    3    (0, 3)     0.333333     0.111111
    4    (0, 3)     0.333333     0.111111
```

The unoverlapped label carries **3.0000×** the weight of one of the crowd — the
double-counting removed exactly.

`SampleWeights` carries the concurrency it came from, for the reason
`BlockLength` carries its autocorrelation: a weight vector divorced from its
evidence cannot be checked, only believed. It also exposes `overlapped_bars`, so
a reader can see whether the correction changed anything before trusting it.

### Where it stops being valid

- **It counts overlap, not information.** Two labels sharing no bars can still be
  driven by one event — an earnings release moves a name and its sector peers on
  different bars. Concurrency sees none of that.
- **Concurrency is over bar *index*, not calendar time.** On an irregular or
  information-driven bar series two bars are not equal stretches of time, so
  equal weight per bar is a modelling choice rather than a neutral one.
- **It corrects the count, never the dependence.** A standard error computed from
  these weights is still too small.
- **The weights are relative.** Adding a label changes every weight.
- **They are exact only when the concurrency counts allow it.** `1/3` has no
  terminating decimal expansion, so the weights sum to one only to within
  `NORMALISATION_TOLERANCE` — a bound *derived* from the decimal context, not
  chosen. Nothing is renormalised to force the sum, because giving one weight
  the residual would distort that label to flatter the total. A residual larger
  than the bound is refused as arithmetic that went wrong.

## The sequential bootstrap, and why it is not the block bootstrap

`SequentialBootstrap` draws **one observation at a time**, and after each draw
every remaining candidate's probability is recomputed against what has already
been drawn — so a label overlapping the drawn set becomes less likely to follow
it. The distribution changes at every step.

`BlockBootstrap` draws **contiguous blocks with uniform placement**, and its
distribution never changes. Neither can be expressed as the other, so this is a
second algorithm rather than a fork.

**The deterministic draw primitive is reused, not reimplemented.** Both use
`resampling._mix` — P8.3b's SplitMix64 finalizer — and a test asserts the two
module attributes are *the same object*, so a fork would fail rather than drift.
Still no RNG, no seed, no call-order dependence.

### Distinct draws, measured

P8.3b found the block bootstrap's affine placement capping distinct resamples at
the series length: **500 requested produced 40**, and every figure computed from
it claimed a resolution it did not have. A sequential draw is *more* susceptible,
not less, because its per-step distribution collapses toward the same few
candidates.

So it is measured, at two sizes:

```
requested 100 draws of size 12 -> distinct 100   equal: True
requested 500 draws of size 12 -> distinct 500   equal: True
```

A separate test measures that the draw is **not** uniform — the lonely label is
over-represented relative to the crowd — because a bootstrap ignoring uniqueness
entirely would pass every other test in the file.

## What is not here

**No meta-labelling and no side prediction.** López de Prado's meta-labelling
layer answers *"given a side, how much"*; sizing is `qrp.risk.sizing`'s and
`skill.md` §9's fractional Kelly. A second answer to that question living in a
labelling module is how two sizing rules come to disagree — asserted against the
module's runtime surface.

**Nothing fits a model.** Training, the registry client and drift wiring are
P12.4's, and the registry half sits behind the Governance Gate
(`architecture.md` §18.2) rather than behind an import.

**Nothing is persisted.** ADR-0032 is unratified, so no trial count is stored and
`validation_history` is untouched.

**No LLM.** `skill.md` Axiom 6.
