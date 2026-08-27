# Research memory

`roadmap.md` P12.C U2. The anti-forgetting store, and the wiring that finally
fills it.

## What was being thrown away

Since **M12.A** the evaluation plane has computed a retirement
`Proposal` — with its rationale and its breached criteria — every session, and
**dropped it**. Since **M12.B** the decay detector has produced a
`DecayAssessment` and dropped that too.

Both were correct at the time. There was nowhere to put them: ADR-0037 was
`Proposed`. It was ratified on 2026-08-27, so now there is.

`skill.md` §22 and `architecture.md` §22 name the failure this prevents:
**catastrophic forgetting**. A negative result that is not recorded is one that
can be paid for twice.

## Every read takes an `asof`, and it resolves against *transaction* time

`CLAUDE.md`'s standing invariant is that no "latest" read exists. `recall` takes
`asof` **without a default**, and it is the only read the store has.

The subtle half is *which* time it resolves against:

| interval | answers |
|---|---|
| `valid_from` / `valid_to` | *Was this true in March?* |
| `tx_from` / `tx_to` | *Did we believe it in March?* |

**Only the second can audit a decision.** `recall` uses `tx_from`/`tx_to`, so a
March decision cannot see a belief the platform first held in June. Reading
valid-time would return it, the backtest would look fine, and the strategy would
be overfit to information it could not have had (`skill.md` §17).

`tests/research_memory/test_store.py::test_a_finding_is_invisible_before_the_platform_recorded_it`
is that assertion.

### The gate behind it

`tests/architecture/test_no_latest_read.py` (gate **4ai**) walks every module in
`qrp/research_memory` and `qrp/learning` and refuses a historical read that can
resolve without an `asof`.

**A defaulted `asof` is the specific hazard.** A missing parameter fails loudly
at the call site; a defaulted one silently answers a different question from the
one asked, and it is invisible in a diff that merely adds a default. So the gate
does not check that an `asof` parameter *exists* — it checks that it **cannot be
omitted**.

Reads are detected by the SQL a function contains, not by its name: a read called
`get`, `fetch` or `load` would slip a name-based rule.

## Negative results are first-class

`retired_reason` is mandatory for `negative_result` and `retired_strategy` —
refused in the type *and* by a CHECK constraint in the database. A retirement
with no recorded reason is **the one row that makes this store actively harmful**
rather than merely empty: it forecloses a line of research while saying nothing
about why, so the next reader cannot tell a dead end from an untried one.

An assessment that is *within* criteria is recorded too, as a `pattern`. "We
looked and it was fine" is evidence, and its absence is what makes a later reader
re-run the check.

## Dedup keys are content-derived

A decay detector firing on every bar for a week must produce **one** key, not
five hundred. `qrp/core/ports/learning.py` states why: repeated research jobs
multiply the trial count, which deflates the Deflated Sharpe of every candidate
downstream.

So `dedup_key_for` digests *what the finding says* — kind, subject, statement —
and never a clock, a counter or a row id.

The trial budget is a **constant**, not a function of the finding. ADR-0038 makes
it *pre-committed*, and a budget derived from the observation that motivated a
search would let that observation set the size of the search — the
multiple-testing inflation `skill.md` §11 describes, arriving through the back
door.

## The queue is not here, and that is a stop

!!! warning "P12.C U2.2 is blocked on a Tier 4 decision"
    Three ratified artifacts put the `research_queue` write in `qrp.learning`:
    `qrp/core/ports/learning.py`'s `ResearchSchedulerPort` (*"Implemented by
    `qrp.learning.scheduler`"*), `roadmap.md` P12.6 T1, and ADR-0038 itself.

    One standing gate forbids it.
    `tests/architecture/test_evaluation_proposes_never_disposes.py` treats
    `enqueue`, `launch` and `schedule` as disposal verbs anywhere in the learning
    plane, and the adapter trips it:

    ```
    qrp/learning/scheduler/queue.py   line 125: defines enqueue()
    qrp/learning/preservation.py      line 245: calls enqueue()
    ```

    **The gate's own docstring gives the reason it added them:**

    > Enqueuing is P12.6's `ResearchSchedulerPort`, it needs the
    > `research_queue` schema, and *that schema is an unratified record*.

    That precondition changed on 2026-08-27. The verbs were a hold pending
    ratification and the hold has expired — but **narrowing a standing gate is
    Tier 4** under `governance.md` §8.10 and ruling G1 clause 2, which calls it
    *"not negotiable"*, and `CLAUDE.md` forbids weakening one at any tier.

    The adapter is written and withheld rather than landed. It implements
    `enqueue` idempotently on the UNIQUE `dedup_key` — via `ON CONFLICT DO
    NOTHING` rather than a read-then-write, because a check followed by an insert
    has a race between them and that race is where a duplicate gets in — and it
    exposes **no method that advances a job's state**, which matters because
    ADR-0038 was ratified as filed and option (b)'s column split was not taken.

## What the plane still cannot do

`Preservation` exposes exactly three methods: `preserve`,
`preserve_evaluation_proposal`, `preserve_decay`. None promotes, retires, sizes,
vetoes or deploys — and the absence is structural, not guarded: its one
collaborator exposes `record` and `recall` and nothing else, so there is no
method to call even by mistake.

`skill.md` Core Axiom 6, `governance.md` §9.2, and the anti-deployment guard
active since M12.A — green here with `candidate_count()` at **329**, up from 259
before this unit.

## Two things removed rather than kept

**A trial-budget function that ignored its argument.** It took a finding and
returned a constant, with a docstring explaining that the parameter existed "so a
future decision has somewhere to land". That is building for later, which
`CLAUDE.md` forbids. It is a constant now.

**An unreachable rationale check.** `finding_from_proposal` validated that a
proposal's rationale was non-blank — but `Proposal` already refuses a blank one
at construction, so the guard could never fire. An unfailable guard is worse than
none: it reads as protection while proving nothing, which is the class
`tests/architecture/test_unfailable_probes.py` exists to catch.

## Running it

```bash
docker compose up -d postgres && export QRP_POSTGRES_DSN="postgresql://$POSTGRES_USER:$POSTGRES_PASSWORD@localhost:5432/$POSTGRES_DB"
```

The DSN is **injected**, not read from configuration. Contract 9 forbids
`qrp.research_memory` from importing `qrp.config` — which is not an obstacle
worked around, but the reason the adapter takes a connection string, as a
hexagonal adapter should. The store knows how to talk to a database; it does not
know how the platform is configured, and it cannot find out.
