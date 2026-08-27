# G1 claims — correcting a constitution without an ADR

`roadmap.md` P12.4 U3. The one route by which a boundary file changes without a
ratified Tier 3+ record, and the four bounds that keep it from being a bypass.

## The gap this closes

`governance.md` §4.2.1 — **ruling G1**, ratified 2026-08-12 by the Founder,
Tier 4 — clause 3:

> A change that strictly *strengthens* a gate, **or corrects a constitution's
> statement of fact to match measured reality, is Tier 2 and self-accepts** —
> provided the strengthening is demonstrated. File class does not escalate it.
> `BOUNDARY_FILES` remains the mechanism that *detects* a boundary edit; it is
> not the thing that decides its tier.

`scripts/check_tier_gating.py` contained **zero** references to G1, §4.2.1,
strengthening or correction. It demanded a ratified Tier 3+ ADR for *every* edit
to a boundary file, which left the gate **stricter than the ratified policy** —
precisely the deadlock ADR-0025 identified and G1 dissolved.

!!! note "This is conformance, not a weakening"
    Nothing here lowers a bar. It makes a bar the Founder already set reachable
    by the route the Founder already named. `BOUNDARY_FILES` still detects every
    boundary edit; what changed is that detection no longer implies one and only
    one route.

### Why it took three milestones

The `governance.md` §9.3 correction was reported as blocked at **M12.A, M12.B and
M-INFRA.1** on the belief that ADR-0025 was open. **ADR-0025 is `Resolved`** — by
this very ruling, on 2026-08-12. `CLAUDE.md` still ended its boundary-files
paragraph with "Open as ADR-0025", and that line was read instead of the record.
`check_tier_gating.py`'s own docstring carried the same stale sentence. Both are
corrected in the same change; neither is a boundary file.

## The form

```
docs/g1/NNNN-slug.md
```

```markdown
- **Ruling:** governance.md 4.2.1 clause 3 — correction of fact
- **File:** governance.md
- **Reversion-Test:** tests/architecture/test_activation_points_are_factual.py
- **Measurement:** <the measurement that makes the old text false>

## Corrections

### 1
- **Was:** `the exact line as it stood`
- **Now:** `the exact line as it stands`
```

Lines are fenced in backticks so leading and trailing whitespace survives a
Markdown renderer. **One or two backticks** are accepted — two are not a
stylistic option, because a constitution line quoting a filename contains
backticks of its own.

## The four bounds

| bound | refuses |
|---|---|
| **the form** | a claim missing its file, its reversion test or its measurement; a measurement under 80 characters; no corrections; an unmatched `Was:`/`Now:` half |
| **the reversion test exists** | a claim citing a test nobody wrote |
| **diff exactness** | a changed line the claim did not quote, and a quoted line the diff did not change |
| **normative invariance** | a correction whose `Was:` and `Now:` carry different normative tokens |

### Diff exactness — the claim *is* the diff

Every removed line must appear as a declared `Was:`, every added line as a
declared `Now:`, and every declared pair must be used. A diff touching one
undeclared line is refused. This is what stops a claim quoting one honest
correction and carrying an unrelated edit alongside it.

It also means **a correction cannot change the line count**. Reflow the
replacement to the same number of lines, or file an ADR.

### Normative invariance — the bound that does the real work

**Diff exactness alone is not enough.** An author who honestly quotes every
changed line can still be changing a rule. So for each pair the multiset of
normative tokens must be identical:

> `must not`, `must`, `shall not`, `shall`, `may not`, `may`, `cannot`, `never`,
> `always`, `required`, `forbidden`, `prohibited`, `permitted`, `non-delegable`,
> `Tier 1`–`Tier 4`

A rule, a threshold, a tier or a delegation boundary cannot move without moving
one of those tokens. Measured against real cases:

| change | tokens | verdict |
|---|---|---|
| `is Tier 4` → `is Tier 2` | `{tier 4}` vs `{tier 2}` | **refused** |
| `They must stay` → `They may stay` | `{must}` vs `{may}` | **refused** |
| `never below Tier 3` → `below Tier 3` | `{never, tier 3}` vs `{tier 3}` | **refused** |
| `writes no alias` → `may write one` | `{}` vs `{may}` | **refused** |
| `promotion is non-delegable` → `is delegable` | `{non-delegable}` vs `{}` | **refused** |
| `(activates in P12.6)` → `(activated at M12.A U3)` | `{}` vs `{}` | **accepted** |

## Observed in both directions

### Accepting a qualifying claim

```
check_tier_gating: boundary change to ['governance.md'] is carried by
G1 claim(s) ['docs/g1/0001-governance-9-3-activation-points.md']
under governance.md 4.2.1 clause 3. OK
```

### Refusing a rule change dressed as a correction

The demonstration below planted a real edit to `governance.md` and **declared it
honestly in the claim**, so diff exactness passed. Normative invariance caught it
anyway:

```
check_tier_gating: G1 CLAIM REFUSED.

docs/g1/0001-governance-9-3-activation-points.md correction 5 changes normative
force, so it is not a correction of fact:
    was: 'collected. Deleting either is a §10 tripwire, not a cleanup.**'  -> []
    now: 'collected. Deleting either may be a §10 tripwire, not a cleanup.**'  -> ['may']

governance.md 4.2.1 clause 3 reaches a constitution's statement of FACT. A change
that adds, removes or alters a rule, a threshold, a tier or a delegation boundary
is clause 1's, and clause 1 keeps it at Tier 3 or above.
```

**That is the property worth stating plainly:** a determined author who quotes
every changed line still cannot land a rule change through this route.

## What claim 0001 corrected

`governance.md` §9.3 was wrong in two ways, not one.

**The tense.** It said two gates *"are skipped-but-collected until the code they
guard exists"*. Both are active and have been observed firing. A reader checking
whether the platform is protected would have concluded it is not yet — the more
serious of the two errors.

**The milestones.** It named P12.6 and P7.1 as the activation points. Measured:

- The **anti-deployment guard** activated at **M12.A U3**. Its
  `candidate_count()` went from 0 to 63 when M12.A U2 put the first real code in
  the learning plane, and the guard was then observed failing on a planted
  learning-plane alias write and passing on the real tree. P12.4 U2 strengthened
  that evidence: the probe now copies the shipped `qrp/ml/registry/client.py`
  rather than a hand-written fixture.
- The **no-order-bypasses-Risk guard** activated at **P8.1c**. Its scope is
  `live | paper | backtesting | execution`, and `qrp/backtesting/execution.py`
  was the first `ExecutionPort`-referencing module inside it.

Both measurements were recorded in `CLAUDE.md`'s enforcement list, items 3 and 4,
where they sat for three milestones while §9.3 could not be edited.

## Two limits M-CI.2 found by using the route in anger

G1-0001 was one correction to one file. M-CI.2 corrected **1,659 citations across
317 files**, five of them boundary files, and that scale found what a single
claim could not.

### A claim names one `File:`, and `BOUNDARY_PREFIXES` is a directory

`scripts/check_tier_gating.py` treats **two** things as boundary changes: the
named `BOUNDARY_FILES`, and anything under `BOUNDARY_PREFIXES` — today
`qrp/core/`. A claim declares a single `File:`, so it can carry the first and
**cannot express the second**.

M-CI.2's sweep corrected docstring citations in **19 `qrp/core/` modules**. Every
one is a boundary change by path, none changes an interface, and no claim can
name them. Ruling G1's own logic applies — *"`BOUNDARY_FILES` remains the
mechanism that detects a boundary edit; it is not the thing that decides its
tier"* — but the claim form implements only the file half.

**Recorded, not fixed.** Extending the form to a path prefix is a change to the
one mechanism that lets a constitution move without an ADR, and that is not a
thing to design under time pressure.

### A boundary file can be corrected more than once

`governance.md` now carries **two** claims: 0001 for §9.3's activation points and
0004 for the citation case. `claims_authorise` built its lookup with a dict
comprehension, which silently kept one and then refused the change because that
claim did not declare the other's lines.

The fix is that the **highest-numbered claim for a target authorises**. An older
claim's corrections are already applied and therefore absent from the diff, so
requiring their union to match would fail on precisely the corrections that
already succeeded. The older claims stay in `docs/g1/` as the record of what they
authorised at the time.

### And one that was not a G1 limit at all

The tier gate **passed the real run without consulting a single claim.** Phase 2
accepts *any* ratified Tier 3+ ADR present in the changed set, and the mechanical
citation fix incidentally touched 22 of them. The G1 route was verified
separately by calling `claims_authorise` directly.

That is the project's signature defect — a gate reporting green while measuring
something other than what it claims — in the gate that guards the constitutions.
It predates the G1 route: phase 2's rule has never required the ADR to be *about*
the boundary change. **Reported, not changed**, because tightening it is a
gate-semantics decision rather than a fix.
