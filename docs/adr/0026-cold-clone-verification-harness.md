# ADR-0026: Move `governance.md` §8.0's 8.5 row from Partial to Enforced

- **Status:** Proposed — **held pending a green CI run** (2026-08-12)
- **Tier:** 4 (constitutional — it edits `governance.md` §8)
- **Reversal-Cost:** files=1, lines=2 — **measured** by inspection of the change
  this record requests: one table row in `governance.md` §8.0, being the status
  cell and its mechanism cell. The harness itself is not part of the reversal:
  `scripts/verify_cold_clone.py` is new, additive, imported by nothing in `qrp/`,
  and deleting it changes no production behaviour. Reverting the constitutional
  claim is `git revert` of two lines.
- **Date:** 2026-08-07
- **Milestone:** M-CI.1
- **Decision requested:** *Confirm whether §8.5 may be recorded as Enforced, and
  on what condition — given that the harness now exists but reports one genuine
  failure and two gates that CI does not run.*

## Deferred — 2026-08-12

**Not moved.** Founder (S. Kodli) directed that §8.0's discipline-8.5 row move to *Enforced*
**only if the cold-clone path were proved end-to-end.** It was not.

**What was measured at M-GOV.1.** The push to the git remote **did not complete**
— no credential for the target account exists on this machine in a form a
non-interactive shell can use — so **no CI run has executed, and the count of CI
runs in this project's history remains zero.** The row therefore stays *Partial*.

**What did change.** The row's *text* was corrected under ruling G1. It previously
claimed that every CI job running `actions/checkout` + `uv sync --locked` proved
the fresh-clone property. That described the workflow file, not any execution of
it. The row now names `scripts/verify_cold_clone.py` as the only thing that has
ever observed this repository building from cold, and states plainly that no CI
run has occurred. A correction of fact, demonstrated by the absence itself.

**This record stays open.** It becomes a one-line change the moment CI runs
green.

## Context

`governance.md` §8.0 records discipline **8.5 — Fresh-clone Definition of Done**
as **Partial**, with this reason:

> Every CI job runs `actions/checkout` + `uv sync --locked`, so the suite is
> proved from a clean checkout with a locked environment. That a given
> milestone's *DoD* is demonstrable end-to-end is not itself asserted.

**That reasoning describes the workflow file, not observed behaviour.** There is
no git remote and no CI run has ever executed (`PROJECT_HANDOFF.md` §11), so
until M-CI.1 nothing had ever seen this repository build from cold. §8.5 was
written from the defect that *the Phase-0 DoD had never been demonstrable* — and
the discipline meant to catch that had itself never been exercised.

M-CI.1 built `scripts/verify_cold_clone.py`: it clones committed `HEAD` into a
temporary directory with a scrubbed environment, builds from the lockfile, and
runs every standing gate in the M0.1 order, timing each. It runs cold-cache and
warm-cache and reports both, because only the cold figure answers M0.1's
"CI < 10 min cold" criterion.

## What the harness established, and what it did not

**Established.** The repository does build and pass from a genuine cold clone on
one machine, in roughly five minutes serially. Every gate CI declares has a
local stage, checked in both directions on every run.

**Not established, and these are why this record is not simply "yes".**

1. **One stage genuinely fails.** `check_critical_coverage.py` reports
   `scripts/check_tier_gating.py matched NO measured file`. CI's pytest step runs
   `--cov=qrp`, which does not measure `scripts/`, so the floor added at M-GATE.1
   cannot be satisfied under CI's own invocation. It passed locally only because
   local runs used a bare `--cov`. **This is precisely the defect class §8.5
   exists to catch**, found within an hour of the harness existing — which is an
   argument for the harness and, for now, against the status change.
2. **Two gates run locally and not in CI**: `mkdocs --strict` and the
   container-dependent integration tests. Trunk is not protected by either.
3. **It is not CI.** No remote, no runner, one machine, cross-machine variance
   unmeasured. A local cold run is strong evidence and is not the same claim.

## Decision requested

Three ways to record this honestly.

### (a) Move 8.5 to **Enforced**, naming the harness as the mechanism

- **For:** the discipline now has a mechanism that is run, and that has already
  caught a real defect. §8.0's other Enforced rows are held to the same standard:
  a script exists, runs, and has been observed to fire.
- **Against:** the harness currently reports a failure, so "Enforced" would be
  recorded on a chain that does not pass. And 8.5's wording is about a *clean
  checkout*, which a local clone satisfies, versus *CI*, which has never run.

### (b) Keep **Partial**, with the reason rewritten to the true one

Replace the workflow-file reasoning with: *a local cold-clone harness exists and
passes; no CI run has ever executed, and two gates are absent from CI.*

- **For:** strictly accurate. The current reason is misleading in a way that
  matters — it credits a pipeline that has never run.
- **Against:** leaves the row Partial indefinitely, since the remaining gap
  cannot close without a remote, which is the Founder's decision and involves
  credentials.

### (c) Move to **Enforced** conditional on the two blockers clearing

Enforced once (1) the `--cov=qrp` floor defect is fixed so the chain is green,
and (2) `mkdocs --strict` is either added to CI or recorded as deliberately
local-only.

- **For:** ties the constitutional claim to an observable state rather than to a
  judgement call, and both conditions are small and concrete.
- **Against:** a conditional status is not a status; someone has to notice the
  conditions cleared and come back. That is exactly the follow-through the
  ratification backlog showed this project is bad at.

## Three-lens checklist (`governance.md` §4.3)

- [x] **Boundaries.** No module tree, Plane or dependency contract is touched.
      The harness imports nothing from `qrp/` and nothing imports it.
- [x] **Scientific guarantee.** None affected. No `skill.md` standard, no
      point-in-time semantics, no statistical hurdle is in scope.
- [ ] **Maintainability.** **Unsure**, and it is the reason this is not Tier 3.
      Recording a discipline as Enforced when its mechanism reports a failure
      would weaken what "Enforced" means everywhere else in §8.0 — and that word
      is load-bearing across the whole verification model.

One "unsure" escalates; combined with editing `governance.md` itself, the record
is Tier 4.

## Why M-CI.1 did not simply make the edit

`governance.md` is in `check_tier_gating.py`'s `BOUNDARY_FILES`, so any edit
demands an accompanying ratified Tier 3+ record — which is this one, unratified
by design. This is the same wall ADR-0025 describes for `tech_stack.md`, met a
second time in two milestones. **That recurrence is itself evidence for
ADR-0025's question** and is noted here rather than argued again.

## Consequences of leaving it open

The harness exists and runs regardless; nothing depends on the status cell. The
cost is only that §8.0 continues to state a reason that credits a CI pipeline
which has never executed — which is the kind of quietly-wrong record discipline
§8.7 exists to catch.
