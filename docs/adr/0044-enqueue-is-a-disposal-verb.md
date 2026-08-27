# ADR-0044: `enqueue` is on a standing gate's disposal-verb list, and P12.6 requires it

- **Status:** Proposed — awaiting Founder
- **Tier:** 4 (`governance.md` §8.10 and ruling G1 clause 2 — narrowing a
  standing gate's scope is Tier 4, *"unchanged and not negotiable"*)
- **Reversal-Cost:** files=UNMEASURED, lines=UNMEASURED — **the decision is
  unmade, so there is nothing to measure.** No verb has been removed and none
  should be before ratification. What is bounded is the shape: option (a) is
  three strings removed from one `frozenset` in
  `tests/architecture/test_evaluation_proposes_never_disposes.py` plus its
  docstring, and the adapter it unblocks is ~180 lines already written and
  withheld. Option (c) moves a port declaration inside `qrp/core`, which is a
  boundary path and much larger. **Measure at ratification, against the commit
  that implements whichever option is chosen.**
- **Date:** 2026-08-27
- **Milestone:** roadmap.md P12.C U2.2
- **Raised at:** P12.C U2, on writing the adapter ADR-0038 authorises
- **Decision requested:** *Decide whether `enqueue`, `launch` and `schedule` may
  leave the learning plane's disposal-verb list now that `research_queue` is
  ratified — and if not, where the queue adapter lives instead.*

## Context

`tests/architecture/test_evaluation_proposes_never_disposes.py` is a standing
gate. It walks the AST of `qrp/evaluation`, `qrp/learning` and
`qrp/research_memory` and fails if any identifier there contains a **disposal
verb**. Among the twenty-one verbs are `enqueue`, `launch` and `schedule`.

**The gate itself explains why those three are on the list**, and the explanation
is a dated condition rather than a principle:

> M12.B U2 put a decay detector in `qrp/learning`, and §21.2 describes that
> package as the thing which *"launches research automatically"* — so `launch`,
> `enqueue` and `schedule` join the verb list. Enqueuing is P12.6's
> `ResearchSchedulerPort`, it needs the `research_queue` schema, and **that
> schema is an unratified record.**

That record is [ADR-0038](0038-research-queue-schema.md). **It was ratified on
2026-08-27** ([ADR-0042](0042-ratification-sitting-p12-c.md)), and P12.C U1
applied its migration.

## The collision

Three ratified artifacts put the `research_queue` write in `qrp.learning`:

| artifact | what it says |
|---|---|
| `qrp/core/ports/learning.py` | `ResearchSchedulerPort` — *"Implemented by `qrp.learning.scheduler` at roadmap.md P12.6"*, with method `enqueue` |
| `roadmap.md` P12.6 T1 | `ResearchSchedulerPort.enqueue` idempotent on `dedup_key`; *"launches research automatically, deploys never"* |
| `architecture.md` §18.1 | the Research plane **may write** `research_queue` |

The gate forbids exactly that. Measured at P12.C U2:

```
qrp/learning/scheduler/queue.py    line 125: defines enqueue()
qrp/learning/preservation.py       line 245: calls enqueue()
```

Note the reach: the port is named `ResearchSchedulerPort` (**schedule**), its
docstring says the queue *"launches"* experiments (**launch**), its method is
`enqueue`, and the package `qrp/learning/scheduler/` already exists. Only
identifiers are scanned, so the package name itself passes today — but the port
cannot be implemented under its own declared name.

## What this is not

**It is not an argument that enqueuing is harmless.** A queue write is the step
immediately before research runs, and `governance.md` §9.2's *propose but never
dispose* is the reason the whole plane is isolated. The question is narrower:
whether **proposing research** is disposal, when `architecture.md` §18.1 lists
`research_queue` among what the Research plane *may write* and P12.6 T1's own
five words are *"launches research automatically, deploys never"*.

**It is not something an implementer may decide.** `governance.md` §8.10 makes
weakening, skipping or removing a discipline Tier 4, ruling G1 clause 2 restates
it as *"unchanged and not negotiable"*, and `CLAUDE.md` says weakening a standing
gate is **never permitted at any tier**. Removing three verbs is narrowing the
gate's scope, whatever the reason.

## What breaks while this is open

- **P12.C U2.2 does not land.** The adapter is written and withheld.
- **P12.6 T1 is unbuildable**, so the loop cannot close from this side even after
  [ADR-0043](0043-validation-history-name-collision.md) resolves.
- **M12.B's decay detector still stops one step short**, permanently — it
  notices a crossing, and P12.C U2 now *preserves* the finding, but nothing
  proposes research into it.

Nothing is lost meanwhile: findings are recorded, so unlike the pre-ADR-0037
state no knowledge is being discarded. The queue is a missing step, not a leak.

## Options

**(a) Remove `enqueue`, `launch` and `schedule` from `_DISPOSAL_VERBS`,** and
amend the gate's docstring to record that the precondition it named has been
met. The remaining eighteen verbs — `retire`, `promote`, `deploy`, `alias`,
`veto`, `halt` and the rest — still stand, and contract 9 still forbids the plane
importing `mlflow`, `qrp.execution` or `qrp.experiment_tracking`. **Narrowest
change; also the one that sets the precedent that a dated hold may be lifted.**

**(b) Keep the verbs, and require the queue write to name itself differently** —
`propose_research`, say. This satisfies the gate's letter and violates
`qrp/core/ports/learning.py`, which declares the method as `enqueue`. Amending
the port is a boundary change under `BOUNDARY_PREFIXES = ("qrp/core/",)` and
needs its own Tier 3+ record.

**(c) Keep the verbs, and move the queue adapter out of the learning plane.**
Contract 5 places `dashboard | reporting | monitoring | analytics` above
`learning`, so one of those could hold it. This contradicts the port's own
"Implemented by `qrp.learning.scheduler`" and puts a research-plane right in a
presentation package.

**(d) Defer.** P12.6 stays unbuildable and the decay detector stays one step
short. This is the state today, made explicit.

## Three-lens checklist (`governance.md` §4.3)

**Boundaries** — *unsure.* Option (a) touches no boundary file, but it changes
what a standing gate governs, which §8.10 treats as boundary-like regardless.

**Scientific guarantee** — *unsure.* Enqueuing does not promote a model or move
an alias. But it does start work, and the gate exists precisely because the
distance between *starting research* and *acting on it* is where the axiom lives.

**Maintainability** — *yes.* Either direction is a small, reversible edit today;
the cost is that whichever is chosen becomes the precedent for the next dated
hold.

**Two lenses answer *unsure*, and §8.10 already fixes the floor: Tier 4.**

## Consequences

**Accepted (a):** P12.6 T1 becomes buildable and the withheld adapter lands. The
precedent set is that a gate verb added as a *hold pending ratification* may be
removed once ratification occurs — which is reasonable and also exactly the kind
of reasoning that erodes a gate if applied loosely. Recording the precondition in
the gate's docstring, as this gate did, is what made the expiry checkable rather
than arguable; that practice should continue.

**Deferred:** the learning loop cannot close from this side. The platform records
what it learns and proposes nothing.

## References

- `tests/architecture/test_evaluation_proposes_never_disposes.py` — the gate and its stated precondition
- [ADR-0038](0038-research-queue-schema.md) — the schema, ratified 2026-08-27
- [ADR-0042](0042-ratification-sitting-p12-c.md) — the sitting that ratified it
- [ADR-0043](0043-validation-history-name-collision.md) — the other thing blocking P12.6
- `qrp/core/ports/learning.py` — `ResearchSchedulerPort`
- `architecture.md` §18.1 — the plane-rights matrix
- `governance.md` §8.10, §9.2, §4.2.1 ruling G1 clause 2
- `roadmap.md` P12.6 T1
