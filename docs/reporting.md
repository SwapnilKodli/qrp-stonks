# Reporting and attribution

Two packages, and the wall between them is the interesting part.

- **`qrp/reporting/`** renders `skill.md` §13's panel as Markdown. It computes
  nothing, and an AST gate enforces that.
- **`qrp/analytics/`** computes §19.3's performance attribution — Brinson
  allocation/selection, and factor decomposition.

`.importlinter` contract 5 makes `dashboard | reporting | monitoring |
analytics` **independent siblings**, so `qrp.reporting` cannot import
`qrp.analytics`. A report renders an attribution result **handed to it**, and
there is nothing in the renderer that could recompute or second-guess one.

## Rendering is not computing

A statistic computed in the reporting package would be a second implementation
of one that already exists upstream, and the two would disagree the first time
either changed. The copy a **reader** sees would be the wrong one, so the
disagreement would reach a person as a number in a report rather than reaching
CI as a failing test.

So the rule is structural.
`tests/architecture/test_reporting_computes_nothing.py` walks the package's AST
and refuses:

| forbidden | why |
|---|---|
| `+ - * / // % ** @`, `+=`, unary `+`/`-` | arithmetic on a figure is computing it |
| `sum` `min` `max` `abs` `round` `pow` `divmod` | aggregation is computing |
| `<` `<=` `>` `>=` | comparing a figure to a level is a **decision**, and `evaluate_gates` owns those |
| importing `decimal` `fractions` `math` `statistics` `numpy` `polars` `scipy` | the same shape, arriving through the import list |

Equality, identity and membership stay permitted: `if not rows` is control flow.
**Markdown is what makes the arithmetic rule affordable** — a Markdown table
needs no column widths, so the renderer needs no `max(len(...))` and no padding.
It also needs no dependency.

!!! note "Every rule is run against a planted violation"
    Ten of them, one per rule, in the same file. `governance.md` §8.1 — a gate
    believed to fire is not one. A companion test asserts that f-strings,
    `str.join`, equality, conditional expressions and `len` are **not**
    findings, because a rule strict enough to flag those would be satisfied
    only by a package that produced no output.

## Every figure carries its trial count and its blind spot

Structurally, not by discipline.

- `PanelMetric` (P8.3b) cannot be constructed without a non-blank `blind_spot`.
- Every render function takes a `TrialUniverse` as a **required argument with no
  default**. There is no signature through which a number reaches a reader
  without the size of the search that produced it, and a test asserts that
  against the signatures rather than against a convention.

`skill.md` §13's standards line — *"always report the metric alongside the
number of trials that produced it"* — is therefore a property of the type
system here, not of the author's memory.

### A rendered report

```markdown
# Momentum candidate

## Go / no-go

**DOES NOT ADVANCE.** Refused by: deflated-sharpe. Measured over **3** trials.

| Gate | Verdict | Observed | Threshold | Basis |
| --- | --- | --- | --- | --- |
| t-statistic | PASS | 3.4 | 3.0 | Harvey, Liu & Zhu (2016). Not ours to choose. |
| deflated-sharpe | REFUSED | 0.81 | 0.95 | test fixture only; the real level is the Founder's |
| backtest-overfitting | PASS | 0.12 | 0.20 | test fixture only; the real level is the Founder's |

---

## Performance panel

Resting on **500** simulated paths and **3** trials.

| Metric | Value | Trials | Blind spot |
| --- | --- | --- | --- |
| max-drawdown (worst path) | 0.184 | 3 | depth only, and driven by a single worst event \| read it beside the Ulcer Index. |
| risk-of-ruin | 0.002 | 3 | resolution is 1/500; a reported zero means 'below that', never 'impossible'. |
```

The pipe inside that blind spot is escaped, and the newlines in a prose caveat
are flattened. A pipe ends a Markdown cell and a newline ends a row; either
one silently shifts a value into the wrong column for a reader.

## Brinson: whose decision was it?

`skill.md` §19.3 asks for *"Brinson-style allocation/selection decomposition
adapted to systematic books"*.

```
allocation_i  = (w_p,i - w_b,i) * (R_b,i - R_b)
selection_i   =  w_b,i          * (R_p,i - R_b,i)
interaction_i = (w_p,i - w_b,i) * (R_p,i - R_b,i)
```

The three sums add to the active return `R_p - R_b` **exactly**, in Decimal,
with no tolerance. `BrinsonAttribution` refuses to exist otherwise: three
components that do not add up to the whole are not an explanation of it.

!!! danger "The adaptation is a refusal, and this is the finding"
    The identity is **conditional**. The derivation needs
    `sum(w_p) = sum(w_b)`, and one is where the return identity lands. Run
    Brinson over a book whose weights sum to anything else and you get three
    components that quietly fail to reconstruct the active return, with nothing
    anywhere saying so.

    `SegmentedBook` therefore refuses such a book. Negative weights are **not**
    the problem — a 130/30 book nets to one and decomposes correctly, and a test
    measures that so the refusal is a guard rather than a restriction. A
    **market-neutral** book nets to about zero and is refused:

    ```
    InvariantViolationError: the portfolio weights sum to 0.00, not 1. Brinson's
    identity -- allocation + selection + interaction = active return -- holds
    only when both vectors sum to one. Negative weights are fine and a 130/30
    book nets to one; a market-neutral book nets to about zero and a levered one
    to more, and running the decomposition over either yields three components
    that quietly fail to reconstruct the active return. Re-expressing such a
    book against this benchmark is a modelling decision with a stated basis, not
    a preprocessing step, so it is the caller's.
    ```

Three further limits, each stated on the metric it belongs to:

- **The benchmark is a choice, and it is the whole answer.** Change it and every
  number moves while the book does not. `SegmentedBook.basis` is required and
  non-blank, and the allocation metric's blind spot quotes it back.
- **Interaction is reported separately.** Folding it into selection is the
  common silent choice, and it flatters selection whenever over-weighting and
  out-performing coincide — which is when a systematic book is working, so the
  flattery is not random. There is no field and no method that returns the
  folded form; a caller who wants it adds the two together in the open.
- **It is one period.** Multi-period chain-linking has several incompatible
  conventions and this module makes none of them.

## Factors: was it beta, or was it skill?

```
realised = sum over factors of (exposure_k * factor_return_k) + specific
```

`specific` is **derived**, never supplied — there is no argument through which a
caller can state it, so it cannot be asserted independently of the factors that
leave it over. That matters because the residual is the number people want to be
alpha.

**It is not called alpha, and there is no field or method here that is.** A test
checks that against the type's own members rather than against the module's
source text: a test whose assertion string contains the token it asserts absent
cannot pass, and this repository has shipped that defect before.

!!! danger "An exposure must be knowable before the return it explains"
    An exposure fitted over the same window it explains is in-sample, and the
    residual then absorbs the fitting error and reads as skill. That is
    look-ahead wearing an attribution's clothes, so it is **refused** rather
    than warned about — every `FactorExposure` carries an `estimated_asof`, and
    `factor_attribution` refuses one estimated after the period began.

    This is the platform's `asof ≡ decision_ts` rule applied to a diagnostic,
    and it is the one place a diagnostic leaks into a decision: a drawdown
    diagnosed as *factor* rather than *alpha decay* is a reason to keep a book
    running.

    The refusal names **every** late factor, not the first one — an operator
    fixing one and rerunning would otherwise find another.

Where it stops being valid (`skill.md` Axiom 5):

- **The factor set is a choice and the residual is its complement.** A book with
  a large specific term under three factors may have none under five. The
  residual measures the model, not the manager — so `factors_note` is required,
  and it is quoted into every factor row's blind spot.
- **Correlated factors split their contribution arbitrarily.** §19.3 makes this
  point about SHAP and it is the same defect here: `skill.md` §7's ten momentum
  indicators are roughly one factor.
- **Exposures are inputs, not fitted here.** Fitting them inside the attribution
  would make the residual an artefact of this module's estimator, and would be a
  second implementation of something `qrp.ml` owns.

## Attributed over a book the platform actually decided

`tests/analytics/test_attribution_over_a_composed_run.py` does not attribute a
hand-written weight vector. The portfolio weights come out of U1's
`DecisionPipeline` — [signal → target weights → sizing → Risk →
order](decision_path.md) — so the decomposition is measured against a book the
platform decided on.

Cash is the second segment: the composition sizes one instrument, and the book
is *AAA plus the cash it did not deploy*, which is what the sizing decision
produced. `skill.md` §9's position cap held AAA below the benchmark's 50%, and
**allocation is the component that says so** — it comes out negative, which is
the reading the decomposition exists to produce.

## What is not here

**Model attribution.** SHAP, permutation/MDA importance and ablation are
§19.3's *other* three methods. They attribute a model's output to its features
rather than a book's return to its decisions, and `architecture.md` §18 puts
them in the Learning plane's `qrp.evaluation` — P12's, behind contract 8.

**Transaction-cost analysis.** `qrp/analytics/`'s own docstring names it, and
the cost model is P8.1b's in `qrp.backtesting`. A second implementation here is
exactly what this milestone forbids; TCA over live fills needs the fills, and
those need a venue.

**No LLM**, anywhere. A renderer that interpreted its figures would be the thing
§13 exists to prevent, with a language model doing the interpreting.
