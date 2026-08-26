# Calibration

`skill.md` §19.4, `ARCHITECTURE.md` §21.1. M12.B U1. Nothing here is persisted.

## Why this is first, and why it is not a reporting nicety

`skill.md` §9's entire case for **fractional Kelly** is one sentence:

> Full Kelly assumes *known* probabilities; with estimation error it over-bets
> catastrophically (overestimating edge by ~10% can nearly double the
> recommended bet).

Half-Kelly is the platform's standing hedge against an estimation error **nobody
had ever measured on it**. §19.4 says the same thing from the other side:
position sizing consumes *probabilities*, not classifications, so a model that is
70% accurate and systematically overconfident will over-bet and court ruin.

**This is that measurement.**

!!! warning "It changes no sizing rule, and could not"
    `qrp.risk` cannot import this plane — contract 9 forbids it, and contract 8
    forbids the reverse. The fractional-Kelly ceiling and `skill.md` §9's
    position cap are structural in `qrp.core.sizing` and stay there.

    What this module produces is **evidence about the inputs to that rule**. An
    operator learns how wrong the probabilities have been. The rule does not
    move, and nothing here can move it.

## Reliability: does 0.85 happen 85% of the time?

Over a deliberately miscalibrated forecaster, binned into deciles:

```
bin             count  predicted   realised      gap
[0,0.1)            0          0          0        0   (empty)
[0.1,0.2)         40       0.15        0.3    -0.15
[0.2,0.3)          0          0          0        0   (empty)
[0.3,0.4)         60       0.35       0.45    -0.10
[0.4,0.5)          0          0          0        0   (empty)
[0.5,0.6)          0          0          0        0   (empty)
[0.6,0.7)         80       0.65        0.5     0.15
[0.7,0.8)          0          0          0        0   (empty)
[0.8,0.9)        120       0.85        0.6     0.25
[0.9,1)            7       0.95      0.429    0.521   <- SPARSE
n=307   window=2026-01-01T00:00:00+00:00/2026-11-03T00:00:00+00:00   bins=10
```

Every populated bin sits **above** the diagonal in the upper half and **below**
it in the lower half. That is the signature of overconfidence, and overconfidence
is what over-bets: Kelly consumes the forecast, so a forecaster saying 0.85 where
0.60 happens sizes as though it were 0.85.

!!! danger "The largest gap is in the bin holding seven observations"
    `largest_gap` points at `[0.9, 1)` with a gap of 0.52 — and that bin has
    **seven** observations. Its realised frequency comes from the set
    `{0, 1/7, …, 1}`, and none of those is an estimate of anything.

    `sparse_bins` names it rather than dropping it. Filtering would hide a region
    the forecaster actually visited; reporting it without the count would put the
    biggest number in the table on the least evidence. **Read the count column
    first.**

**Empty bins are reported too.** An empty bin's gap is zero, and that means
*nothing was measured here* — not *perfectly calibrated*. The count is what
distinguishes them, which is why `populated_bins` exists as a separate view.

## The binning is a decision, and it is configured

`BinEdges` has **no defaults** and **refuses a blank basis**:

```
InvariantViolationError: bin edges need a written basis. The binning is an
analytical decision that moves every figure on the reliability curve and every
term of the Murphy decomposition; edges that arrived without anyone choosing
them are that decision, unstated.
```

Two more refusals, both about the curve meaning what it says:

```
InvariantViolationError: a reliability curve needs at least 2 bins, so at least
3 edges; got 2. With one bin every forecast lands in it, the resolution is
identically zero, and the diagram has no diagonal to depart from.
```

```
InvariantViolationError: bin edges must span the whole probability axis [0, 1];
got 0.1 to 0.9. A forecast outside the binned range would be silently dropped,
and a curve computed over a subset of its own sample is not a curve over that
sample.
```

A test measures that the binning genuinely **does** move the decomposition —
otherwise requiring it to be configured would be ceremony rather than a decision.

## The Brier decomposition: one number, two opposite meanings

`skill.md` §13's rule that the number never travels alone, applied to the one
metric that would otherwise be quoted bare.

Two forecasters, **identical raw Brier scores**:

| | raw Brier | reliability | resolution | uncertainty |
|---|---|---|---|---|
| **A** — emits the base rate to everything | `0.25` | `0.00` | `0.00` | `0.25` |
| **B** — says 0.9 where 0.7 happens, 0.1 where 0.3 does | `0.25` | `0.04` | `0.04` | `0.25` |

The score says they are equally good. The components say they need **opposite
responses**:

- **A is perfectly calibrated and carries no information.** Its reliability is
  zero because it never departs from the diagonal, and its resolution is zero
  because it says the same thing about everything. It needs a better model.
- **B ranks informatively and is overconfident about it.** It needs its
  probabilities corrected before Kelly consumes them — the model is fine.

This is also why §19.4 calls **ECE not a proper scoring rule**: forecaster A
drives ECE to zero as well. Reliability read beside resolution, or neither means
anything.

```
reliability = (1/N) * sum_k n_k * (f_k - o_k)^2      lower is better
resolution  = (1/N) * sum_k n_k * (o_k - o)^2        higher is better
uncertainty = o * (1 - o)                            irreducible
```

`uncertainty` is a property of the **outcomes alone** — nothing a forecaster does
moves it, so it is a floor rather than a score. A test measures that a confident
and a timid forecaster over identical outcomes report the identical uncertainty.

### The term most implementations drop

```
reliability - resolution + uncertainty  =  the BINNED Brier score
```

**That is not the raw Brier score, and the difference is not rounding.** The
identity holds for the score you get by replacing every forecast with its bin
mean. The raw score differs by the spread of forecasts *inside* each bin — which
the binning threw away.

Most implementations report the decomposition as though it summed to the raw
score. This one computes the raw score, **derives** `within_bin` as the
remainder — it cannot be supplied, the same way `qrp.analytics.factors` derives
its specific return — and carries it. A large remainder says the binning is too
coarse to describe this forecaster.

Both facts are measured, not asserted: `within_bin` is zero when each bin holds
one forecast value, and demonstrably non-zero when a bin hides spread.

## Where it stops being valid

- **Sparse bins are unstable, not merely noisy** — see the seven-observation bin
  above.
- **Calibration says nothing about discrimination.** That is the whole point of
  the decomposition.
- **It is measured over one window, and calibration drifts.** §19.4 requires it
  be re-checked continuously, which is why every result carries its sample size
  and its period. A curve from 40 observations and one from 40,000 are different
  claims.
- **Nothing here fits a calibrator.** Platt scaling and isotonic regression are
  §19.4's *repairs*: they are models, they belong to `qrp.ml`, and §19.4 requires
  they be fitted under purged CV. Measuring is not repairing.

## A prediction and its outcome are two instants

`skill.md` §19.1's **delayed-label problem** is structural in finance: labels
mature over days to weeks. `ResolvedPrediction` carries both instants and refuses
an outcome claiming to have been knowable before the prediction that anticipated
it:

```
InvariantViolationError: this outcome claims to have been knowable at
2025-12-31T00:00:00+00:00, before the prediction that anticipated it was made at
2026-01-01T00:00:00+00:00. A resolution written back against the prediction's own
timestamp reads perfectly and is look-ahead (ARCHITECTURE.md 5.2).
```

`resolved_at` is the read that respects it — the same `qrp/knowability`-backed
shape [the evaluation plane](evaluation_plane.md) already uses, asserted by
identity against the guard's own functions. Measuring calibration as of 1 June on
outcomes that surfaced on the 15th flatters every figure computed from them, and
nothing downstream can tell.

## What is not here

**Nothing is persisted.** §21.1's `prediction_history` and `prediction_outcomes`
are stored-data schemas; the records are supplied and returned as values. The
schemas are filed as `Proposed` records — see
[the persistence batch](adr/TIER-3-4-SHORTLIST.md).

**No LLM.** `skill.md` Axiom 6, asserted structurally.
