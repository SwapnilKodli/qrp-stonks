# G1-0001: `governance.md` §9.3 names two activation points that did not happen

- **Ruling:** `GOVERNANCE.md` §4.2.1 clause 3 — correction of fact
- **File:** governance.md
- **Reversion-Test:** tests/architecture/test_activation_points_are_factual.py
- **Measurement:** The anti-deployment guard's `candidate_count()` went from **0
  to 63** when `ROADMAP.md` M12.A U2 put the first real code in the learning
  plane; the guard was then observed FAILING on a fixture whose learning-plane
  module calls `set_registered_model_alias` and PASSING on the real tree, and the
  skip was removed at M12.A U3. The no-order-bypasses-Risk guard's scope is
  `live | paper | backtesting | execution`, and `qrp/backtesting/execution.py`
  was the first `ExecutionPort`-referencing module inside it, which is P8.1c.
  Both measurements are recorded in `CLAUDE.md`'s enforcement list, items 3 and
  4, where they have been reported for three milestones.

## Why this qualifies under clause 3

§4.2.1 clause 3 makes a change that *"corrects a constitution's statement of fact
to match measured reality"* **Tier 2 and self-accepting**, and states plainly
that *"file class does not escalate it"* — `BOUNDARY_FILES` detects a boundary
edit but does not decide its tier.

**Clause 1 does not apply.** It governs a change that *"weakens, widens, or
alters what is enforced."* Both guards are active and neither is touched. What
changes is §9.3's account of **when** each became active, which is a historical
claim and nothing else. The normative-invariance check in
`scripts/_g1_claims.py` confirms it mechanically: neither side of either
correction carries a normative token.

**Clause 2 does not apply.** Nothing is weakened, skipped or removed.

## What was false, and in two ways

§9.3 said each guard *"activates in"* a future milestone. Two things were wrong:

1. **The milestone names.** P12.6 and P7.1 are not when either guard activated.
2. **The tense.** Both guards are active *now*. A constitution describing a live
   gate as forthcoming misstates what is enforced today — which is the more
   serious of the two errors, because a reader checking whether the platform is
   protected would conclude it is not yet.

## Why this took three milestones

Reported as blocked at M12.A, M12.B and M-INFRA.1 on the belief that ADR-0025
was open. **ADR-0025 is `Resolved`** — by this very ruling, on 2026-08-12.
`CLAUDE.md` still ends its boundary-files paragraph with "Open as ADR-0025", and
that line was read instead of the record. `scripts/check_tier_gating.py`'s own
docstring carried the same stale sentence and is corrected in the same change;
it is not a boundary file, so it needs no claim.

## Corrections

### 1 — the section still described both guards as pending

The more serious of the two errors. A reader checking whether the platform is
protected would have concluded it is not yet.

- **Was:** ``Two gates in `CLAUDE.md`'s enforcement list guard these lines and are``
- **Now:** ``Two gates in `CLAUDE.md`'s enforcement list guard these lines. Both were``

### 2 — and as awaiting code that now exists

- **Was:** `**skipped-but-collected** until the code they guard exists:`
- **Now:** `**skipped-but-collected** until their code existed, and both are now live:`

### 3 — the anti-deployment guard's milestone

- **Was:** `  code writes a registry alias (activates in P12.6);`
- **Now:** `  code writes a registry alias (**activated at M12.A U3**);`

### 4 — the no-order-bypasses-Risk guard's milestone

- **Was:** `  Engine (activates in P7.1).`
- **Now:** `  Engine (**activated at P8.1c**).`
