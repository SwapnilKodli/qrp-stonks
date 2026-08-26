# The evaluation plane — propose, never dispose

`ARCHITECTURE.md` §21.1, `skill.md` §14, `GOVERNANCE.md` §9.2. M12.A U2 puts the
**first code** into the learning plane, and it is deliberately the smallest
honest thing.

## The gap it closes

M5.1 built `RetirementCriteria`: frozen, tighten-only, with no `relax`, no
`widen` and no setter — because *the moment a human wants to move a retirement
threshold is precisely the moment it is about to trigger*.

**Nothing had ever evaluated against them.** The criteria existed, the discipline
was documented in `skill.md` §14, and no code compared a strategy's realised
behaviour to what it promised. `qrp/evaluation/retirement.py` does that, and does
only that.

## Placement, and the alternative that was considered

`ARCHITECTURE.md` §3.1 gives `evaluation/` three subpackages — `attribution/`,
`calibration/`, `records/` — all of them §21.1's per-prediction machinery, all
of them P12.2's and all needing `prediction_history`. A retirement assessment is
none of the three, so it sits at the package root.

!!! note "The §21.2 reading, reported not resolved"
    §21.2's Learning & Research Engine is described as detecting alpha decay and
    *"when a pre-committed threshold is crossed, launch research automatically…
    It never deploys."* That is arguably a closer fit than §21.1, and would put
    this in `qrp/learning/decay/`.

    It sits in `qrp/evaluation` because §21.1's own purpose line includes
    *"should this become new research"* and because the milestone named the
    evaluation plane. **Both packages are inside contract 9's isolation and both
    are covered by the same gates**, so nothing about the guarantee changes if
    the Founder prefers the other reading. Reported rather than resolved by
    assumption.

## Propose, never dispose

`ARCHITECTURE.md` §18.1's plane-rights matrix gives the Learning plane the right
to write learning records and the explicit prohibition on *writing to any model
or registry alias, placing orders, or reading live broker credentials*.

**No path in this package retires, disables, resizes, promotes or deploys
anything.** The output is an `Assessment` carrying its evidence and, at most, a
`Proposal` requesting that a person look. There are exactly two things it can
say:

```
CONTINUE_OBSERVING · REQUEST_HUMAN_REVIEW
```

There is deliberately no `RETIRE`, no `DISABLE` and no `RESIZE`. A member with
such a name would be one `if` away from a caller treating it as an instruction.

### The check, and what it catches that a verb list does not

`tests/architecture/test_evaluation_proposes_never_disposes.py` walks the
package's AST. Contract 9 orders packages; it says nothing about what a package
does inside its own layer, and nothing at all about a direct `mlflow` call that
bypasses the platform's adapter.

| forbidden | why |
|---|---|
| a `def` named for a disposal verb | naming it is the first half of doing it |
| a **call** to such a name | and calling it is the second |
| a **public callable returning `None`** | a disposing function acts and returns nothing |
| importing `mlflow` or a production package | contract 9 covers the `qrp` ones; this covers the direct-client gap |

The third rule is the one that catches a shape the others miss. A function
called `update_book` trips no verb list, but its `-> None` says it exists for its
effect — and an observer has no effects. An **unannotated** function counts as
returning `None` rather than being waved through, so the rule cannot be satisfied
by deleting an annotation.

Nine planted violations, one per shape, all firing. Planting one in the real
module:

```
AssertionError: retirement.py can change a strategy's disposition:
['line 580: defines retire()', 'line 582: calls set_registered_model_alias()'].
ARCHITECTURE.md 18.1 gives the Learning plane no such right, and GOVERNANCE.md 9
makes the decision non-delegable. The output of this plane is a proposal a
person acts on.
```

A companion test asserts that an assessment, a digest and a private helper are
**not** findings — a rule strict enough to flag those would be satisfied only by
a package that did nothing.

## The criteria arrive structurally, because they cannot arrive by name

`.importlinter` contract 9 forbids `qrp.evaluation` → `qrp.strategies`, and
contract 8 forbids the reverse. **`RetirementCriteria` is unreachable by name
from this plane, in both directions.**

So `RetirementCriteriaLike` is a `Protocol` — a structural view that M5.1's type
already satisfies. **No threshold is declared in `qrp/evaluation`**, and a test
walks the package for module-level numeric constants to keep it that way. The
conformance proof is made from `tests/evaluation/`, which can see both planes:
`mypy --strict` checks it statically, and a runtime `isinstance` catches a field
renamed without the annotation following.

That is the `as_risk_port` idiom M-RUNTIME.1 U1 used at the other boundary.

## The learning plane's first use of the knowability guard

ADR-0013 Option B moved the guard out of `qrp.data.validation` into
`qrp/knowability` **so that this plane could reach it** — contract 9 cuts
`qrp.evaluation` off from `qrp.data` entirely. `observed_at` is the first code
that does.

!!! warning "The guard was already in use — but never from here"
    The prompt for this milestone described it as the guard's first actual use.
    It is not: `require_knowable_at_write`, `filter_to_knowable` and
    `assert_knowable_at` are called from eight modules across `qrp.data` and
    `qrp.features` today. What has never happened is a **learning-plane** use,
    which is the specific thing ADR-0013 Option B's placement enabled. Corrected
    here so the claim in the code matches what is true.

Both modes are load-bearing:

- `require_knowable_at_write` is **fail-closed**. A row whose knowability cannot
  be established can never be filtered correctly afterwards.
- `filter_to_knowable` drops rows that became known **after** the assessment
  instant.

The second is the one that matters for a retirement decision:

```
frame holds 3 strategies; asof = 2026-06-01T00:00:00+00:00
observed_at() returned 2: ['carry-2', 'momentum-1']
'meanrev-3' dropped: its figures became knowable 14 days AFTER the assessment
instant — and it is the worst-looking strategy in the frame.
```

Assessing a strategy as of 1 June on a drawdown figure that surfaced on the 15th
is hindsight, and it is exactly the shape in which a retirement decision gets
justified after the fact. `RealisedBehaviour` refuses one on the type as well, so
no other producer can bypass it.

A test asserts by **identity** that the functions the package calls are
`qrp.knowability.guard`'s own, so a local reimplementation fails rather than
drifts.

## The number never travels alone

`skill.md` §13. A comparison that reported only `breached` would have to be
re-derived by anyone who wanted to check it, and a reader under pressure
re-derives nothing.

```
criterion                observed  threshold direction          breached
max-drawdown                 0.31       0.20 ABOVE_IS_BREACH    True
min-sharpe                   0.42       0.50 BELOW_IS_BREACH    True
max-days-underwater           118         90 ABOVE_IS_BREACH    True
```

```
momentum-1 breached 3 pre-committed criterion/criteria (max-drawdown,
min-sharpe, max-days-underwater) over 500 observations as of
2026-06-01T00:00:00+00:00. skill.md 14 fixed these before deployment, when the
operator was calm. This is a request that a person look, and nothing else:
GOVERNANCE.md 9 makes the disposition non-delegable.
```

Three things travel with every figure: the **threshold it was compared to**, the
**direction** (declared, never inferred — two criteria breach upward and one
downward), and the **sample** the Sharpe rests on. A Sharpe over eleven days is
not evidence of anything, and the rationale says so by naming the count.

`Proposal.__post_init__` refuses a request its own evidence does not support:
the action and the comparisons are one fact recorded twice, and a request that
outruns its evidence is how a strategy gets retired on a number nobody checked.

## Reproducible, byte for byte

`canonical()` renders an assessment with every ordering derived from the fixed
comparison order — never from iteration over a set or a dict, because CPython
randomises `str` hashing per process. `digest()` is SHA-256 over it, never
`hash()`, which is salted per process and would make a digest a property of the
run.

## What is computed here: nothing

Contract 9 cuts this plane off from `qrp.optimization`, so it **cannot** compute
a Sharpe and does not try. The figures are produced where they are owned and
handed in — which is also what keeps a second implementation of any of them from
appearing on the research side.

## No LLM

`skill.md` Axiom 6 and `TECH_STACK.md` §3.9. The learning plane is where a
language model feels most natural and is most dangerous: **a summariser that
ranks candidate strategies is a promotion decision wearing prose.** There is no
exception for "just the analysis".

`tests/architecture/test_no_llm_in_the_learning_plane.py` walks
`qrp/evaluation`, `qrp/learning`, `qrp/research_memory` and `qrp/ml`, refusing
both an **import** of a client library and a **name** that reads like one
(`llm`, `gpt`, `prompt`, `completion`, …). Six planted violations, all firing.

!!! note "One declared exception, stated rather than silent"
    `ARCHITECTURE.md` §3.1 describes `qrp/learning/hypotheses/` as *"hypothesis
    generation from research memory (LLM-assisted, gated)"*. That is the
    architecture's own decision and a test may not overturn it, so the path is
    excluded **by name with the citation attached** — the `UNPROBED_GATES`
    idiom.

    A second test asserts the package is **still empty**, because §18.2's
    promotion gate is P12.6's and does not exist yet: an LLM-assisted generator
    arriving before its gate is a finding rather than progress.

## What is not here

§21.1's prediction resolution, SHAP/MDA attribution and Brier/Murphy calibration
are **P12.2's**. They need `prediction_history`, which needs persistence
[ADR-0032](adr/0032-validation-history-trial-count-persistence.md) has not
ratified. **Nothing in this package writes anything.**
