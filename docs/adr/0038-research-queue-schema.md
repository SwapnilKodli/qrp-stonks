# ADR-0038: `research_queue` — the pre-committed trial budget, and the queue nothing may bypass

- **Status:** Accepted — ratified 2026-08-27 by Founder (S. Kodli)
- **Tier:** 3
- **Reversal-Cost:** files=4, lines=210 — MEASURED against the working tree at M12.B U3, scaled from [ADR-0032](0032-validation-history-trial-count-persistence.md)'s `files=4, lines=180` for a 12-column PostgreSQL table — the only Founder-visible calibration point for this shape. Counted: `migrations/NNNN_research_queue.sql` (~45 lines at §6.4's 7 columns, by the measured 32-line shape of `migrations/0001_schema_version_and_extensions.sql`), a repository module (~120 lines, scaled from `qrp/evaluation/records/prediction.py`'s measured 255 lines for 6 fields), its package `__init__.py`, and the doc paragraph replacing the "nothing is persisted" statement. Reversing removes the code; **it does not remove rows already written**.
- **Date:** 2026-08-26
- **Milestone:** ROADMAP.md P12.3 T4 and P12.6 T1
- **Deciders:** Founder (Architecture Authority)

## Context

`roadmap.md` P12.3 T4 requires a `research_queue` with a UNIQUE `dedup_key` and
a `trial_count_budget`. P12.6 T1 makes `ResearchSchedulerPort.enqueue` idempotent
on that key, and states the loop's whole discipline in five words: **launches
research automatically, deploys never**.

M12.B U2's decay detector reaches exactly this point and stops. §21.2 says a
crossing *launches research*; the detector produces a proposal instead, and
[docs/attribution_and_decay.md](../attribution_and_decay.md) says why — enqueuing
needs this table, and a function that enqueued without it would be the first half
of the loop `skill.md` Axiom 6 exists to keep open.

Two columns carry guarantees rather than data. `dedup_key` is the anti-forgetting
invariant. `trial_count_budget` is pre-committed and *"guards multiple-testing
inflation"* — the same discipline P8.3a's trial counter enforces in memory, one
layer up.

## The schema `architecture.md` §6.4 already specifies

§6.4 places it in **PostgreSQL** — *"transactional job state with strong
consistency; four-eyes gate needs ACID"* — with **7 columns**: the job id, the
hypothesis id (FK to `research_memory`), a `state` enum spanning
`queued|running|validating|shadow|canary|promoted|rejected`, a severity-weighted
`priority`, the UNIQUE `dedup_key`, the `trial_count_budget`, and timestamps.

§6.4 states the invariant explicitly: *"UNIQUE on `dedup_key` — the
anti-forgetting invariant: a hypothesis already falsified in `research_memory`
cannot re-enter the queue, and every enqueue increments the recorded trial
count."*

## What breaks if this does not exist

- **P12.6's learning loop cannot close.** T1's scheduler port writes here.
- **M12.B U2's decay detector stops one step short, permanently.** It notices a
  crossing and proposes; §21.2's automatic launch has nowhere to launch into.
- **Multiple-testing inflation is unguarded across sessions.** P8.3a's trial
  counter is per-study and in memory; `trial_count_budget` is what makes a
  pre-committed budget survive a restart.
- **The four-eyes gate has no state to sit on.** §18.2 makes the only legal
  Research→Production path run through a `state` machine; without the column
  there is no machine.

## Options

**(a) Adopt §6.4's seven columns as written.**

**(b) Adopt the queue but split the `state` column.** §6.4's enum mixes queue
states (`queued|running|validating`) with **promotion** states
(`shadow|canary|promoted`). §9's red line is deployment to live capital, and a
single column spanning both means one UPDATE moves a row from a research state to
a promotion state. Splitting them makes that transition a different write. **This
is the option that changes this record's tier** — see below.

**(c) Defer until P12.3 T4 is scheduled.**

**(d) Reject the table.** `architecture.md` §6.4 specifies it, so rejecting it is
a boundary amendment needing its own Tier 3+ record. Listed for completeness,
not because it is cheap.

## Three-lens checklist (`governance.md` §4.3)

- [x] **Boundaries.** Preserves the module tree. §18.1 puts the Learning Queue in the Learning plane's WRITE column and `research_queue` in the Research plane's — see the gap reported in the shortlist index.
- [x] **Scientific guarantee.** `trial_count_budget` **serves** the multiple-testing guard rather than threatening it; `dedup_key` serves the anti-forgetting one.
- [?] **Maintainability.** **Unsure.** The `state` enum spans research and promotion states in one column, so a single UPDATE can move a row across §9's red line. That is a maintainability question about who can write what, not about line count.

**The Maintainability lens answers *unsure*, and §4.3 escalates one tier on an
*unsure*** — from §5.1's Tier 3 floor to **Tier 4**.

It is filed at **Tier 3 with the escalation stated**, because the *unsure* is
about option (b) rather than about the table §6.4 specifies. **If the Founder
takes option (b), or reads the promotion states as part of this decision, this
record is Tier 4** — and §9 makes deployment to live capital non-delegable
either way, so the promotion half never becomes delegable regardless.

## Decision

**Deferred to the Founder. This record recommends nothing.** `governance.md`
§5.1 makes any stored-data schema Tier 3, and §4.2 makes it so regardless of
line count, because durable data is the one-way door.

## Consequences

**Accepted if adopted:** the learning loop can close, and a row's `state` becomes
the thing standing between research and production. That is a strong position for
a single column to hold, which is what option (b) is about.

**Accepted if deferred:** P12.6 cannot close the loop, M12.B U2's detector stays
one step short, and no trial budget survives a restart.

## Status of the batch

One of **nine** records filed together at M12.B U3, beside
[ADR-0032](0032-validation-history-trial-count-persistence.md) already open —
together the complete set of stored-data schemas `architecture.md` §6.4
specifies. They are separate records because they are separable decisions:
bundling them would force an all-or-nothing vote on ten independent tables.
The index at the head of the [Tier 3–4 shortlist](TIER-3-4-SHORTLIST.md) names
which milestone each one releases.
