# The model registry

`roadmap.md` P12.4 U2. Registering a model version as a **challenger**, with the
evidence that permitted it — and the reason `@champion` cannot be written here at
all.

`architecture.md` §3.1 places the *registry client* in `ml/` and MLflow
*tracking* in `experiment_tracking/`. This is the registry half. It reuses the
tracking package's endpoint type rather than declaring a second one, which
`.importlinter` contract 5 permits: `ml` sits directly above
`experiment_tracking`.

## The two aliases are not two settings of one switch

| alias | what it names | what moving it does |
|---|---|---|
| `@challenger` | a **candidate** | nothing routes to it, no capital is at risk — a bookkeeping act |
| `@champion` | the version **serving production traffic** | deployment to live capital |

`governance.md` §9 makes deployment to live capital one of two non-delegable red
lines, and §9.2 states it without qualification: **there must be no path by which
an AI alone promotes a model.**

## So there is no such path here — absent, not gated

P12.4 §0.3 asked for a champion write that structurally requires an
authorisation artifact this codebase cannot produce. **That was attempted and it
is not honestly achievable today.** Two independent blockers, both measured:

**1 · No verification primitive is ratified.** An artifact this code can *verify*
it can also *forge*, unless the signing key lives outside the process — which
needs asymmetric signature verification. `tech_stack.md` names **no**
cryptographic signing library anywhere (`grep -i "cryptograph\|signature\|signing\|gpg"`
returns nothing), so adding one is a §10.1 technology decision, and P12.4 §0.4 is
explicit that MLflow is ratified and nothing else is.

**2 · The artifact §18.2 actually requires does not exist.** The only legal
Research → Production path is:

> immutable `validation_history` row → Governance Gate with an **independent
> reviewer, organizationally separate from the proposer** and **four-eyes** →
> `@challenger` → shadow → canary → `@champion`, with armed rollback

`validation_history` has **a ratified record and no schema**.
[ADR-0032](adr/0032-validation-history-trial-count-persistence.md) was ratified
2026-08-27 at the P12.C sitting ([ADR-0042](adr/0042-ratification-sitting-p12-c.md)),
so the sentence that stood here — *"no schema and no ratified record… still
`Proposed`"* — was wrong on both halves from that date. Corrected at M-LEDGER.1
U0.

What is unbuilt is `architecture.md` §6.4's thirteen-column table, and it stays
unbuilt: [ADR-0043](adr/0043-validation-history-name-collision.md) found that the
name covered two different tables, and the Founder split them
([ADR-0046](adr/0046-trial-ledger-schema.md)). The per-trial chain is
`trial_ledger`; §6.4's governance-gate row keeps the name `validation_history`
and is still nobody's implementation. The Governance Gate is P11.1 and is
unbuilt.

Anything this package could have called an authorisation would therefore have
been **a boolean in disguise** — *"not a flag, not a config value, not a boolean
anyone can set"* is precisely what it would have been. P12.4 §0.3 names the right
answer for that case:

> a registry client that *could* promote autonomously, with a comment saying it
> shouldn't, is worse than one that cannot promote at all.

!!! warning "Rollback is absent for the same reason"
    §18.2's one-click armed rollback moves the champion alias *back*. That is the
    same non-delegable act in the other direction. A system that cannot promote
    but **can** demote still changes what production serves, and the asymmetry
    would be a one-way door.

    Clearing a **challenger** alias is permitted and is symmetric with writing
    one: both are inert, neither touches capital.

## What cannot be registered

### A model whose verdict did not advance

```
'momentum-v3' cannot be registered: its validation verdict did not advance.
Refused by: t-statistic observed 1.2 against 3.0. roadmap.md P8.3a's GoNoGo has
no partial-pass state, no force and no waive, and the registry must not become
the place one is introduced -- registering a two-of-three candidate is the
multiple-testing inflation the three gates exist to stop, one layer up.
```

This refusal fires **before any network call**, so it holds with no server
running. That is deliberate: the guarantee that matters most should not depend on
a container being up.

### A model whose lineage describes a different study

`skill.md` §13 — the number never travels alone. Every registration carries the
run identity, the `config_hash`, the trial count and the sealed ledger digest,
and `require_agreement_with` refuses when the lineage and the verdict disagree.

**Both halves matter.** A disagreeing *count* is caught easily. The harder case
is two searches that evaluated the same **number** of configurations and were
entirely different searches — the count agrees and the ledger does not. That is
why the trial count travels with its digest rather than alone.

## What a registered version carries

```
model   : sv23-546a037f
version : 1
aliases : {'challenger': '1'}
tags    :
          qrp.config_hash            = bbbb…
          qrp.run_identity           = aaaa…
          qrp.trial_count            = 42
          qrp.trial_digest           = cccc…
          qrp.verdict.advances       = True
          qrp.verdict.t-statistic.passed    = True
          qrp.verdict.t-statistic.observed  = 3.5
          qrp.verdict.t-statistic.threshold = 3.0
```

A version in a registry with no verdict attached is one nobody can account for —
and, worse, it is **indistinguishable from one that was validated**.

## The Protocol seam, for the fourth time

Contract 5 places `ml` below `optimization`, so this package cannot import
`GoNoGo` by name; the converse is equally forbidden. `qrp/ml/registry/verdict.py`
declares a `Protocol` and `tests/ml/test_registry_verdict.py` proves the real
type satisfies it from the one package that can see both sides — the same
arrangement used for `RiskPort`, `RetirementCriteriaLike` and
`BarrierOutcomeLike`.

**Nothing is re-declared.** No threshold, no gate name, no pass rule; a test
asserts the seam module holds no numeric constant at all.

## Two gates, asking different questions

| gate | question | answer |
|---|---|---|
| `test_anti_deployment.py` | *which packages* may write an alias? | not `evaluation`, `learning` or `research_memory` |
| `test_champion_is_unwritable.py` | *which alias* may be written anywhere? | only `challenger` |

They overlap nowhere. P12.4 wrote the platform's first real alias-writing code,
in `qrp/ml/registry` — which the anti-deployment guard **does not scan**. Without
the second gate a champion write there would be caught by nothing.

### The anti-deployment guard finally meets real code

Until P12.4 that gate had only ever been proved against a **hand-written fixture**
— a module authored to be caught. M12.A said so plainly; it was the honest limit
of the evidence, because nothing in the tree wrote a registry alias.

It no longer needs to invent an offender. The probe copies
`qrp/ml/registry/client.py` — the adapter that ships — into a fixture
`qrp/learning/` tree and asserts the guard finds it:

```
candidate_count(fixture) = 17
offenders(fixture)       = {'qrp/learning/client.py':
                            ['set_registered_model_alias',
                             'delete_registered_model_alias']}

candidate_count(real)    = 259
offenders(real)          = {'evaluation': {}, 'learning': {}, 'research_memory': {}}
```

What is demonstrated is now that the gate catches **the actual code** if it is
ever moved into the learning plane — not that it catches a module written to be
caught. Its negative control means something it could not before, too: the tree
now *does* contain alias-writing code, outside the learning plane, so the guard
is distinguishing a legal write from an illegal one rather than passing over a
tree with no offenders available anywhere.

### The champion gate, observed firing in three directions

```
alias-writing calls inspected across qrp/ : 2
offenders                                : {}

planted PROMOTE          -> {'promote.py':  ["set_registered_model_alias(alias='champion')"]}
planted ROLLBACK         -> {'rollback.py': ["delete_registered_model_alias(alias='champion')"]}
planted UNREADABLE alias -> {'computed.py': ["set_registered_model_alias(alias='which')"]}
```

The third matters: `alias=some_variable` resolves at runtime to anything at all,
so an argument this gate cannot read is **refused rather than waved through**.
Treating it as acceptable would leave the one shape a determined caller would
actually use.

And the negative control — a planted `alias=CHALLENGER_ALIAS` write returns `{}`,
so the gate is not simply flagging every alias write and blocking the legal path
along with the illegal one.
