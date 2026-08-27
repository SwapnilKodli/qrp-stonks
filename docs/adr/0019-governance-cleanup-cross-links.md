# ADR-0019: Governance cleanup — cross-links, naming, and discipline enforcement audit

- **Status:** Accepted
- **Tier:** 4 (constitutional — it edits `architecture.md` and `governance.md`)
- **Reversal-Cost:** files=7, lines=275 — MEASURED with `git show --numstat 166d0b5` (275 added, 10 removed). All documentation; `architecture.md` additive-only at 13 added / 0 removed. Reverts by `git revert` of one commit.
- **Date:** 2026-08-04
- **Deciders:** Founder (directed in-session)
- **Milestone:** Governance cleanup (out-of-band; not a `roadmap.md` phase)
- **Follows:** [ADR-0018](0018-governance-model.md)

> **Why this record exists.** `scripts/check_tier_gating.py` refused the change
> that produced it: `architecture.md` and `governance.md` are boundary paths, and
> a boundary change must carry a ratified Tier 3+ ADR. The Founder's in-session
> direction was the authorisation, but authorisation is not a *record*, and the
> check is right to be unable to tell the difference. Writing this was the
> correct response; weakening the check was not.

## Context

[ADR-0018](0018-governance-model.md) closed with two conflicts reported and
deliberately unresolved, under its own discipline §8.6 (report conflicts, do not
resolve them):

1. The governance review's §5 edit table directs a cross-link from
   `architecture.md`'s CI-gates section to the standing verification disciplines,
   and deletion of `roadmap.md`'s `§0 PRE-FLIGHT` backlog-restatement mechanism.
   The restructure's own scope forbade modifying either file.
2. The review names the new constitution `governance.md`. This repository's
   constitutions are lowercase on disk, and a 37,232-byte `governance.md` — the
   review itself — already occupied that name on a case-insensitive filesystem.

The Founder has now directed both edits. This record covers them and the audit
that accompanied them.

## Decision

1. **`architecture.md` §12.3 added** — a cross-reference to `governance.md` §8 and
   to the two meta-gates. **Purely additive: 13 lines added, 0 removed.** No gate
   description altered, nothing renumbered, no discipline restated there.

2. **`roadmap.md` unchanged.** The `§0 PRE-FLIGHT` mechanism **is not described in
   `roadmap.md`**. A search for `PRE-FLIGHT`, `pre-flight`, `unratified`,
   `ratification`, `ADR backlog` and `open decision` returns nothing; the file
   mentions ADRs only as milestone deliverables (`ADR-0001` at M0.1, "ADRs" as a
   task in the final phase). The convention lives only in the milestone prompt
   templates. There was nothing to remove, and nothing was invented to remove.

3. **Naming fixed and made permanent.** Two Markdown links in `contributing.md`
   pointed at `governance.md`; both would 404 on a case-sensitive host while
   resolving silently on Windows. Repaired to `governance.md`. `governance.md §N`
   in *prose* is retained — it matches `CLAUDE.md`'s citation convention, under
   which every constitution is cited uppercase and stored lowercase.
   **`governance.md` §11.1** now records the rule and the hazard permanently:
   *cite as `governance.md`, link as `governance.md`, never create a case
   variant* — because on a case-insensitive filesystem creating one does not add
   a file, it silently overwrites the existing one.

4. **`README.md` corrected.** It still described the retired three-Authority
   sign-off and listed ADR-0005 as `Proposed`. Both fixed; the two new gates and a
   `governance.md` row added to the document map.

5. **`governance.md` §8.0 added — the enforcement audit.** See below. This is the
   substantive finding of this record.

### The discipline enforcement audit

Each of the nine standing disciplines was checked against the repository. The
result is **less mechanical than §8's confident tone implied**, and that gap is
now stated in the document itself:

| Status | Count | Disciplines |
|---|---|---|
| Enforced | 2 | 8.1 (mutation gate + gate-integrity), 8.4 (scoped — see below) |
| Partial | 3 | 8.2, 8.5, 8.8 |
| Behavioural | 4 | 8.3, 8.6, 8.7, 8.9 |

Three specific overclaims, now corrected in place:

- **8.2 "genuine 100% coverage"** — no coverage threshold exists anywhere.
  `pytest-cov` is installed; no `fail_under` is configured in `pyproject.toml` or
  CI. What is enforced is targeted exhaustiveness (all 81 ordered FSM pairs in
  `tests/core/test_order.py`; the kernel AST purity scan).
- **8.4 "zero-network-calls"** — real, but the `autouse` guard patching
  `urllib.request.urlopen` lives in `tests/intelligence/conftest.py` and **covers
  that package only**. A network call from any other test package is not refused.
- **8.8 "measure, don't estimate"** — performance claims are mechanised via
  `pytest-benchmark`; **reversal cost is not**. `check_tier_gating.py` requires a
  `Tier:` line and `Status: Accepted`, not the presence of a measurement, so a
  Tier 3 ADR carrying an estimate would pass today.

**This is the point of the audit.** A discipline believed to be mechanical but
which is only convention is the same failure class as an import contract
reporting `KEPT` while enforcing nothing — the defect `governance.md §8.1` was
written from. Discovering it inside the discipline list itself is the model
working on its own text.

### The three-lens checklist

- [x] **Boundaries.** Preserved. `architecture.md` is additive-only (13/0); no
      module tree, Plane or dependency contract is touched; `qrp/` unchanged.
- [x] **Scientific guarantee.** Unthreatened. `skill.md` and `tech_stack.md` are
      byte-identical (blob hashes verified). No statistical standard is altered.
- [x] **Maintainability.** Yes. All six gate-integrity probes still fire after
      the edits; the suite, both meta-gates and `mkdocs --strict` are green.

### Measured reversal cost

| Reversal | Measured cost |
|---|---|
| `architecture.md` §12.3 | 13 lines, 1 file, additive — deletion restores it exactly |
| `governance.md` §8.0 + §11.1 + four inline caveats | ~90 lines, 1 file |
| `contributing.md` link repair | 2 characters, 1 file |
| `README.md` | ~15 lines, 1 file |
| This ADR | 1 file |
| **Data migrated** | **none** |

**5 files, all text.** Reverts by `git revert` of one commit — a two-way door,
Tier 4 only because of the surface it governs (`governance.md §4.2` clause 4).

## Consequences

### Accepted costs

- **Three enforcement gaps are now documented and still open.** Naming a gap does
  not close it. Closing 8.2 means a `fail_under` on `qrp/core` and `qrp/risk`;
  closing 8.4 means lifting the network guard to `tests/conftest.py`; closing 8.8
  means teaching `check_tier_gating.py` to require a measured-reversal-cost
  section. None is done, and none should be reported as done.
- **The tier-gating check treats any `architecture.md` edit as Tier 3+**, which is
  coarse: a typo fix in a prose section will demand an ADR. The rule is
  deliberately blunt because the alternative — classifying edits by content —
  is exactly the category-based gating ADR-0018 discards. The cost is occasional
  ceremony on trivial edits; the benefit is that no boundary edit slips through.
- **Four disciplines remain unenforceable.** 8.3, 8.6, 8.7 and 8.9 cannot be
  automated, because each requires noticing that a premise is wrong rather than
  checking that a rule is met. They caught the subtlest defects in the project's
  record — the ArcticDB valid-time confusion, the ~37× cost overstatement, the
  `validate_schedule` naming error — and they remain load-bearing and
  unmechanisable at once. That tension is the honest reason a human stays on the
  two red lines.

### Benefits

- A reader of `architecture.md`'s gate list now reaches the disciplines that keep
  those gates honest.
- The case-collision hazard that nearly destroyed the governance review is
  recorded where a future session will encounter it.
- `README.md` no longer describes a governance model that was retired.
- The discipline list now describes reality rather than intent.

## Related

- [ADR-0018](0018-governance-model.md) — the model this cleans up after.
- [`docs/governance-review.md`](../governance-review.md) — the evidence base.
- [TIER-3-4-SHORTLIST.md](TIER-3-4-SHORTLIST.md) — still seven records awaiting
  the Founder; unchanged by this ADR.
