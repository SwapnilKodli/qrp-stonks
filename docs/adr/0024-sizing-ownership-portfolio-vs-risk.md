# ADR-0024: Who owns position sizing — `portfolio` or `risk`?

- **Status:** Accepted — **Option C** — ratified 2026-08-12 by Founder (S. Kodli)
- **Tier:** 4 (`GOVERNANCE.md` §4.2 clause 4)
- **Reversal-Cost:** files=UNMEASURED, lines=UNMEASURED — **the decision is
  unmade, so there is no change to measure.** Nothing has been built either way:
  M6.1a stopped at relative weights precisely so that no code would have to be
  unwound whichever answer the Founder gives. The same posture 0010 and 0012
  took while open. What *can* be said now is that the cost rises sharply once
  P6.1b or P7.1 lands, because the loser of this decision becomes a module that
  computed sizes it was not entitled to — and every number downstream of it
  stays plausible while being wrong. **Measure at ratification, against the
  commit that implements it.**
- **Date:** 2026-08-07
- **Raised at:** `ROADMAP.md` P6.1 (M6.1a), on reading `ARCHITECTURE.md` §4.9
  against §9.2
- **Decision requested:** *Name the single module that owns fractional Kelly,
  hard position caps, ATR-based sizing and volatility targeting — and amend the
  losing document section accordingly.*

## Ratification — 2026-08-12

**Accepted — Option C** by Founder (S. Kodli) at the M-GOV.1 sitting.

**The cap invariant becomes a frozen value object in `qrp/core`**, reachable by
both `portfolio` and `risk` because both already depend inward on `core`. One
implementation of the constraint, so the two copies that could disagree do not
exist.

**The applier is `risk`.** `portfolio` may express conviction; it does not size.
That resolves the §4.9 / §9.2 collision in favour of §9.2's pre-trade row and
keeps sizing inside the module holding the veto — `governance.md` §9's
non-delegable red line.

**`SizedIntent` therefore originates in `risk`.** What it contains is an
implementation question for M6.1b and P7.1, not part of this ratification.

Recorded as assent to what was filed, with the option selected. **Nothing below
has been rewritten** — including the record's own framing of the three options.

## Implementation note (2) — 2026-08-13, P6.1b COMPLETE

The application half landed. `qrp/risk/sizing.py` applies the invariants:
`KellyFraction.apply` is **called, not restated**; the cap binds after Kelly and
after volatility scaling and **records that it bound** on the output; volatility
targeting is bounded by a required `max_leverage`; `available_ts` is the maximum
over inputs as a constructor invariant. Operating values are configured in
`config/risk/baseline.yaml` with **no defaults**.

`RelativeAllocation` joined `qrp/core/sizing.py` for the same reason
`VolatilityForecast` did: contract 2 makes `strategies | portfolio | risk`
independent siblings, so the payload crossing that boundary must be
kernel-resident. **No second estimator was written.**

### A conflict this record's own analysis did not anticipate

**`SignalPort.resolve()` was NOT implemented.** `qrp/core/ports/research.py`
declares `SignalPort.resolve(...) -> tuple[SizedIntent, ...]` feeding
`PortfolioConstructorPort.target_weights(intents: Sequence[SizedIntent], …)`, so
the **declared port ordering sizes BEFORE portfolio construction**. Option C
makes `risk` the applier, which is **after** it. The two orderings are opposite,
and `PortfolioConstructorPort`'s docstring still assigns *"volatility targeting,
and fractional Kelly capped at one half"* to `portfolio` — the §4.9 assignment
this record overrode.

`governance.md` §8.6: **reported, not resolved.** Reconciling it means amending
the port signatures or `architecture.md` §4.9, both boundary changes above
Tier 2. This record's per-option analysis said what `SizedIntent` would *carry*;
it did not ask **when in the chain** sizing happens, and that is the open
question.

## Implementation note — 2026-08-13, ROADMAP.md P6.1b (PARTIAL)

**The `core` half of Option C is built. The `risk` half is not.** Recorded here
rather than in a new record: this is a ratified decision being carried out, the
M3.0 and M2.5 precedent, and this note is also what carries the `qrp/core/`
boundary edit through `check_tier_gating.py`.

### Built

`qrp/core/sizing.py`, stdlib only, core purity holding at **133/133**:

| Type | Guarantee |
|---|---|
| `KellyFraction` | **Full Kelly is unconstructible.** No `full()` exists and the initialiser refuses anything above ½. Public surface is exactly `{half, quarter, apply, value}`, asserted by inspection. |
| `PositionCap` | **Tighten-only.** `tighten()` is the sole mutator; there is no relax method to guard. Public surface is exactly `{tighten, binds, fraction}`. Construction above `skill.md` §9's 0.20 ceiling is refused. |
| `VolatilityForecast` | The value object that lets `portfolio` produce and `risk` consume a forecast **without a sibling edge**. |

`binds()` exists so a capped position is **distinguishable** from one that
happened to sit below the cap, which T4 needs when it records the binding.

### The sibling constraint, and why the forecast type exists

Contract 2 makes `strategies | portfolio | risk` independent siblings, so
`qrp.risk` cannot import `qrp.portfolio` — and volatility targeting needs a
forecast `portfolio` computes from its `Covariance`. The resolution is Option C's
own shape applied again: a frozen value object in `core` that both reach without
reaching each other. **No second estimator was written**, and a test asserts
`qrp.core.sizing` imports neither `polars`, `numpy`, `qrp.portfolio` nor
`qrp.risk`, by AST walk rather than by source text.

### NOT built, and deliberately

**`qrp/risk` does not exist yet.** The application half — Kelly applied to
M6.1a's relative weights, the cap binding and being recorded, volatility
targeting with its bound, the configuration wiring with no defaults, and the
sizing documentation page — remains. The session that adds it completes P6.1b.

**`SizedIntent` is now determinate** under this record's own per-option analysis:
Option C with `risk` as applier gives *direction, conviction, weight, plus the
shared `core` cap value object*, and **no applied fraction**, since the applied
fraction is present "only if `portfolio` is named as the applier". `SignalPort.resolve()`
was **not** implemented here because it belongs with the application half.

**Nothing in this note changes the record's argument.** The Context, the three
options and the Consequences are as filed.

## Context

**The same safety control is assigned to two different modules.**

| Document | Section | Assigns to |
|---|---|---|
| `architecture.md` | §4.9 Portfolio Construction — "volatility targeting, fractional Kelly (½ or ¼) with hard caps" | **`portfolio`** |
| `architecture.md` | §9.2 Controls, pre-trade row — "Fractional Kelly + hard caps", "ATR-based sizing", "Volatility limits / vol targeting" | **`risk`** |
| `roadmap.md` | P6.1 T4 — "fractional Kelly (½ or ¼), never full, with hard caps" | **`portfolio`** |
| `roadmap.md` | P7.1 T3 | **`risk`** |
| `skill.md` | §9 — "Position Sizing — Kelly Criterion" under Portfolio Construction | **Portfolio Construction** |

`qrp.core.ports.research.PortfolioConstructorPort` inherits the ambiguity: it
takes `Sequence[SizedIntent]` — so sizing already happened upstream — yet returns
weights "summing within the configured gross and net limits", which is an
exposure control.

### Why this is not a documentation tidy-up

**It is a duplicated safety control**, which is the failure shape ADR-0013
§Context describes. Two implementations of one cap do not raise when they
disagree about a boundary case. They just size wrong, and every downstream
number — P&L, attribution, transaction-cost analysis, the CVaR budget — stays
plausible while resting on a position that neither module believes it authorised.
`CLAUDE.md` forbids duplicate logic for exactly this reason.

It is also **non-delegable**. `GOVERNANCE.md` §4.2 clause 4 makes anything
touching position sizing **Tier 4**, and §9 names production safety — "the risk
veto, promotion, sizing" — one of the two red lines no AI may cross at any tier.
Neither Claude Code nor Claude Chat may resolve this by picking the reading it
prefers.

### What M6.1a did about it

Split the milestone rather than guess. M6.1a delivers covariance estimation, HRP
allocation to **relative risk weights**, and Black-Litterman posteriors. Its
weights sum to one and carry no claim on capital: no notional, no leverage, no
exposure. **M6.1b — fractional Kelly, volatility targeting, exposure and
correlation limits — is blocked on this record.**

That split is why the reversal cost is nil today.

## Options

Presented as options. **No recommendation is made**; §9 places this outside what
may be recommended into a decision, as distinct from the technical readings
below.

### (a) Sizing lives in `portfolio`; `risk` vetoes the result

`portfolio` applies the Kelly fraction, the volatility target and the hard caps,
and emits intended positions. `risk` inspects and refuses.

- **For:** matches `architecture.md` §4.9, `roadmap.md` P6.1 and `skill.md` §9 —
  three of the five citations. Keeps allocation and sizing in one place, so the
  covariance that drives the weights also drives the vol target.
- **Against:** `risk` must then re-derive the caps to check them, which is the
  duplication again in a new place. And a veto that can only say no to a
  fully-formed size is a weaker instrument than one that sets the bound.

### (b) Sizing lives in `risk`; `portfolio` emits relative weights only

`portfolio` stops where M6.1a already stops. `risk` owns every conversion from
weight to capital.

- **For:** matches §9.2's pre-trade row and `roadmap.md` P7.1. Puts every
  capital-at-risk decision behind the veto, which is the platform's central
  claim (`architecture.md` §9, `skill.md` §10). One owner, one implementation.
- **Against:** contradicts three citations including `skill.md` §9, so those
  need amending. `risk` acquires the covariance dependency it currently does not
  have, and `risk` growing responsibilities is in tension with keeping the veto
  small and auditable.

### (c) The cap invariant lives once in `qrp/core`; its application lives in exactly one module

A `KellyFraction` / `PositionCap` value object in `qrp.core` enforces "never full
Kelly" and the hard ceiling as a constructor invariant — reachable by both
packages, since both import `core`. **Which module applies it is still named by
the Founder**; this option only removes the possibility of two *definitions*.

- **For:** the cap becomes unrepresentable-if-violated rather than checked twice,
  which is the pattern M4.1, M5.1 and M6.1a all used. Whichever module applies
  it, the other can read the same type. Follows `CLAUDE.md`'s single-source rule
  without pre-empting the ownership question.
- **Against:** does not by itself answer the question — it narrows it. Adds a
  `core` type before either consumer exists, which is close to building an
  abstraction for later. And `core` changes are themselves boundary changes.

## Three-lens checklist (`GOVERNANCE.md` §4.3)

- [ ] **Boundaries.** **Unsure — this is the question.** Option (b) leaves the
      module tree as built; (a) and (c) move a responsibility, and (c) adds a
      `core` type. Escalates.
- [ ] **Scientific guarantee.** **Unsure.** `skill.md` §9's fractional-Kelly and
      hard-cap guarantees are named in §4.2 clause 3 as a statistical guarantee
      whose blast radius escalates. A control owned by nobody is a control that
      is not applied; owned by two, it is a control that can disagree with
      itself. Escalates.
- [ ] **Maintainability.** **Unsure** until the owner is named. Reversibility is
      cheap now and becomes expensive the moment either module ships sizing.

Three "unsure" answers, each escalating. Combined with §4.2 clause 4 and §9, the
record is Tier 4 and non-delegable.

## Consequences of leaving it open

- **M6.1b is blocked.** Fractional Kelly, volatility targeting and exposure
  limits cannot be built without knowing where they live.
- **P7.1 is partially blocked.** The Risk Engine can build its veto, the CVaR
  budget and the kill-switch FSM, but not its pre-trade sizing row.
- **`SignalPort.resolve()` stays unimplementable.** It returns `SizedIntent`, and
  what `SizedIntent` must contain differs by option — see below. M5.1 deferred it
  for this reason; M6.1a leaves it deferred.

### What `SizedIntent` would have to carry, per option

An input to the P7 prompt, recorded here so it is not re-derived.

- **Under (a):** a fully sized position — quantity or notional, the Kelly
  fraction applied, the cap that bound it, and the volatility target used. `risk`
  reads all of it to check the arithmetic it did not perform.
- **Under (b):** a *relative* intent — direction, conviction, target weight,
  and the covariance reference — with no capital figure at all. `SizedIntent`
  would be misnamed and should become `AllocationIntent`.
- **Under (c):** direction, conviction, weight, plus the shared `core` cap value
  object, with the applied fraction present only if `portfolio` is named as the
  applier.

## Decision requested

Name the owner of fractional Kelly, hard position caps, ATR-based sizing and
volatility targeting — option (a), (b) or (c) with an applier — and direct which
document section is amended to match: `architecture.md` §4.9, or §9.2's
pre-trade row.

Until then M6.1a's weights remain what they say they are: a relative risk
allocation that makes no claim on capital.
