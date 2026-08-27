# ADR-0018: Tier-based governance replaces category-based approval

- **Status:** Accepted
- **Tier:** 4 (constitutional — `governance.md §4.1`)
- **Reversal-Cost:** files=23, lines=2105 — MEASURED with `git diff --numstat 88db373 452e015` across the two commits carrying this change (2105 added, 86 removed). All text and tests; no stored data, no schema, no external contract. Reverts by `git revert` of two commits.
- **Date:** 2026-08-04
- **Deciders:** Founder
- **Milestone:** Governance restructure (out-of-band; not a `roadmap.md` phase)

> **On this record's own status.** Every ADR authored in this repository before
> today was filed `Proposed`, because ratification is the Founder's act and no
> agent may perform it. This one is filed `Accepted` because the Founder directed
> its adoption in-session, and because a governance model filed `Proposed` would
> be the first case of the exact defect it exists to remove — a record stranded
> in a queue that has never once been drained. The signatory is the Founder. The
> authorship is Claude Code's.

## Context

The platform has run fifteen milestones under the governance model in
`contributing.md §2`: three named Authorities, tri-Authority sign-off for
constitutional amendments, `CODEOWNERS` mapped to the module tree, four-eyes on
risk and promotion, a four-rung escalation path, and ADRs filed `Proposed`
pending ratification.

Three facts about that run are not in dispute.

**The approval layer completed nothing.** Twelve ADRs were filed. Exactly one —
the baseline — is `Accepted`. Ten sat `Proposed` across roughly ten milestones.
Three of those ten eventually blocked scheduled work: ADR-0012 gates M3.3,
ADR-0010 gates P7.1, ADR-0013 gates P12. A dedicated meta-task
(`RATIFICATION_BRIEF.md`) and two further investigations (`0012-DECISION-BRIEF`,
ADR-0017) had to be commissioned purely to discharge governance debt. The `§0
PRE-FLIGHT` section restating the unratified backlog grew in every milestone
prompt; that growth is the compounding interest.

This is not an execution failure by the Founder. It is a design failure. A
checkpoint that is never exercised is not a safeguard; it is latency with a
ceremony attached.

**The three Authorities are one person.** With a Founder and two AI roles, the
separation `contributing.md §2.1` encodes is fictional. A control that appears to
provide separation of duties but does not is worse than an honest acknowledgement
that one human holds final authority, because it invites reliance on a safeguard
that is not there.

**Every real defect was caught by a verification rule imposed on the agent, not
by an approval gate.** This is the decisive fact and it dictates the redesign:

| Defect | Caught by |
|---|---|
| Two import-linter contracts reporting `KEPT` while enforcing nothing (the `:` / `\|` delimiter inversion, P0 M0.1) | deliberate-violation probe |
| A token-bucket limiter shipping 20 requests in 0.5 s against a legally binding 10 req/s SEC ceiling | verbatim self-verification |
| ArcticDB `as_of` being transaction time, not valid time — a silent look-ahead that passed every existing test | report-conflicts-don't-resolve |
| ADR-0004's reversal cost overstated ~37× (claimed 298 import sites; measured 8 lines in 5 files) | measure-don't-estimate |
| Apache AGE ~40× slower than a plain recursive CTE at 1/100th the scale | deliberate investigation task |

Not one of these was, or could have been, caught by a signature.

The external evidence agrees. DORA's *Accelerate State of DevOps 2019* found
external change-approval bodies negatively affect delivery performance —
respondents 2.6× more likely to be low performers — with no evidence of lower
change-fail rates. Anthropic's telemetry reports users approved roughly 93% of
Claude Code permission prompts, with attention degrading as prompts accumulate.
SR 26-2 (17 Apr 2026, superseding SR 11-7) reorients model-risk management toward
proportional, materiality-based oversight while preserving *effective challenge*.

The full argument, its sources, and its caveats are in
[`docs/governance-review.md`](../governance-review.md).

## Decision

**Adopt the tier-based governance model set out in `governance.md`.** Concretely:

1. **Create `governance.md`** as the single constitutional-authority document:
   roles, decision tiers, ownership map, adversarial review, ADR lifecycle, the
   standing verification disciplines, production-safety red lines, tripwires, and
   its own amendment procedure. It is itself Tier 4.

2. **Reduce `contributing.md` to a mechanical engineering handbook.** Its §2 is
   replaced by a pointer. The three Authorities, the tri-Authority sign-off, the
   four-rung escalation path and the one-business-day review SLA are deleted. The
   ≤ 400 LOC ceiling is kept and re-founded on DORA's small-batch finding rather
   than review-queue fairness. `CODEOWNERS` survives only as a review router.

3. **Gate on measured reversal cost and irreversibility, not decision category.**
   Four tiers (`governance.md §4`), with two overrides that no measurement can
   defeat: a boundary change is never below Tier 3, and any schema or
   stored-data migration is Tier 3 regardless of line count.

4. **ADRs default to `Accepted` at authorship.** Only Tier 3 and Tier 4 records
   are filed `Proposed` pending Founder ratification. An ADR is a record of a
   decision, not an approval gate; conflating the two is what stranded ten.

5. **Codify the nine standing verification disciplines** as `governance.md §8`,
   each stated with the defect it actually caught. They were previously scattered
   across milestone prompts, where a hurried session could silently drop one.

6. **Add two mechanical tripwires:**
   `tests/architecture/test_gate_integrity.py` (each standing gate still exists,
   still blocks, still has a probe) and `scripts/check_tier_gating.py` (a
   boundary change must carry a ratified Tier 3+ ADR). Both are wired into CI as
   blocking steps.

7. **Preserve the two non-delegable red lines without exception.** Production
   safety and deployment to live capital remain Founder-only. The `skill.md`
   axioms are restated **verbatim** in `governance.md §9.1` and are unchanged.

### The three-lens checklist

- [x] **Boundaries.** Does this preserve the module tree, the Five Planes, and
      the dependency contracts? — **Yes.** No `qrp/` code is touched, no
      `.importlinter` contract is altered, no module moves. The change is
      documentation plus two new gates.
- [x] **Scientific guarantee.** Does this threaten any `skill.md` statistical
      standard or the point-in-time law? — **No.** `skill.md` is unmodified. Its
      axioms are restated verbatim and made *harder* to erode by the addition of
      §9.3 and the gate-integrity test.
- [x] **Maintainability.** Maintainable, tested, reversible at acceptable
      measured cost? — **Yes.** Both new gates are tested; the gate-integrity
      test was itself proved to fire on six distinct known-bad inputs. Reversal
      cost is measured below.

### Measured reversal cost

Measured, not estimated — governance.md §8.8 exists because an estimate in this
repository was once wrong by ~37×.

Measured with `git diff --cached --numstat` over the two commits that carry this
change.

| Reversal | Measured cost |
|---|---|
| Delete `governance.md` | 567 lines, 1 file |
| Restore `contributing.md` §2, the review SLA and the four-eyes text | 63 added / 43 removed, 1 file |
| Delete this ADR, the shortlist and the review | 639 lines, 3 files |
| Restore the four retro-accepted statuses and unstamp 11 tiers | ≤ 7 lines each, 11 files |
| Restore `docs/adr/README.md` | 65 added / 34 removed, 1 file |
| Delete both new gates and unwire them | 651 lines in 2 new files; 38 lines in `ci.yml`; 11 in `ruff.toml`; 19 in `CLAUDE.md`; 4 in `mkdocs.yml` |
| **Data migrated** | **none** — no stored data, no schema, no external contract, no `qrp/` code |

**Total: 23 files, ~2,050 added and 86 removed, all of it text and tests.**

That is far over the §4.2 thresholds (> 50 lines, > 5 files) on raw size — and
the thresholds are nonetheless the wrong instrument here. Every line is
documentation or an additive test; nothing is load-bearing on stored data or an
external contract, so the whole change reverts by `git revert` of two commits.
This is a genuine two-way door with a large diff, which is exactly the case that
shows why clause (1) — irreversibility — outranks clause (2) — size.

It is Tier 4 regardless, by clause (4): it governs the production-safety surface.
Cheapness of reversal does not lower the tier of a change to the safety model
itself.

## Consequences

### Accepted costs

- **The illusion of a human vetting each ADR is gone.** Tier 1–2 records
  self-accept. Given a 0% ratification rate over fifteen milestones, what is lost
  is the appearance of review, not review. But this is a genuine reduction in
  human oversight and is recorded as such.
- **Two AI roles from the same model family are not statistically independent.**
  A shared blind spot — a wrong prior both inherit — will not be caught by having
  one review the other. This is unresolved. The mitigations (mechanical
  model-independent gates, the Founder on the two red lines, per-phase spot
  audits) are mitigations, not a proof. `governance.md §6` states this in the
  document itself rather than burying it here.
- **The AI-as-independent-reviewer evidence is thin and largely vendor-authored.**
  SOC 2 CC8.1 and financial maker-checker norms still assume a human checker for
  the highest-risk changes. This model therefore does *not* rely on AI
  cross-review for those changes at all.
- **The numeric thresholds (> 50 lines, > 5 files) are proposed defaults, not
  derived optima.** They must be tuned against this project's own reversal-cost
  measurements, and the tuning is itself Tier 4.
- **DORA's approval-board findings are correlational**, drawn from broad industry
  survey data rather than from single-founder-plus-AI teams. They are corroborated
  here by this project's own record, which is the stronger evidence for this team.
- **SR 26-2 is applied by analogy, not obligation.** It is banking guidance aimed
  primarily at institutions above $30B in assets, and it places generative and
  agentic AI outside its own scope. The proportionality principle is what is
  borrowed; the read-across is a reasoned construction, not a compliance claim.
- **Self-accepting ADRs could mask a bad one-way door.** The countermeasure is
  that reversal cost is measured rather than estimated, and that schema and
  stored-data changes are auto-Tier 3 regardless of size.

### Benefits claimed

- Governance debt cannot accumulate: there is no queue to accumulate in.
- The verification disciplines become durable and auditable instead of living in
  prompt text.
- Two previously unautomatable tripwires become mechanical checks.
- `contributing.md` and `governance.md` now answer one question each.

### What would reverse this decision

Recorded so that reversal is a triggered act rather than a mood:

- A defect escapes that *only* a human-approval gate could have caught →
  reintroduce a targeted approval gate for that surface, not blanket ceremony.
- ADR self-acceptance produces an unrecoverable one-way door → tighten the
  auto-Tier-3 triggers.
- Adversarial AI review demonstrably misses a class of error **twice** →
  escalate that class to mandatory Founder review.
- **Either non-delegable red line is crossed by an AI acting alone** → governance
  has failed at its one irreducible job; work halts (`governance.md §10.2`).

## Related

- [`docs/governance-review.md`](../governance-review.md) — the evidence base.
- [`TIER-3-4-SHORTLIST.md`](TIER-3-4-SHORTLIST.md) — the backlog triaged under
  §4.2; what the Founder still has to decide.
- [`RATIFICATION_BRIEF.md`](RATIFICATION_BRIEF.md) — the last artifact the old
  process produced.
- ADR-0005 (contract mutation gate) — the gate this model generalises into
  discipline §8.1.
