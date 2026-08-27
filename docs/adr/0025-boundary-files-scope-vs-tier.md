# ADR-0025: `BOUNDARY_FILES` gates whole files, but the tier model gates changes

- **Status:** Resolved by ruling G1 — 2026-08-12, Founder (S. Kodli)
- **Tier:** 3 (`governance.md` §4.2 — it changes what the boundary gate governs)
- **Reversal-Cost:** files=UNMEASURED, lines=UNMEASURED — **the decision is
  unmade, so there is nothing to measure.** No option has been implemented and
  none should be before ratification; the same posture 0010, 0012 and 0024 took
  while open. What is bounded is the *shape*: options (a) and (b) are edits to a
  single tuple and its comment in `scripts/check_tier_gating.py`, so a handful of
  lines in one file plus tests. Option (c) restructures `tech_stack.md`, which is
  a constitution, and is much larger. **Measure at ratification, against the
  commit that implements whichever option is chosen.**
- **Date:** 2026-08-07
- **Raised at:** `roadmap.md` P6.1 (M6.1a), and again at M-GATE.1
- **Decision requested:** *Decide whether `BOUNDARY_FILES` should continue to
  treat every edit to a constitution as a Tier 3 boundary change, or be narrowed
  to the parts of those files that actually define a boundary.*

## Resolution — 2026-08-12

**Resolved, not accepted or rejected.** Founder (S. Kodli) did not choose between this
record's options; the collision it identified was dissolved by a general ruling.

**Ruling G1** (`governance.md` §4.2.1) states the precedence this record found
missing: §4.2 subject matter decides the tier for anything that weakens or
alters enforcement; §8.10's asymmetry keeps weakening at Tier 4; and a change
that **strictly strengthens a gate, or corrects a constitution's statement of
fact to match measured reality, is Tier 2 and self-accepts on demonstration.**
`BOUNDARY_FILES` remains the mechanism that *detects* a boundary edit; it is not
what decides its tier.

**The live consequence is closed.** `tech_stack.md` §3.9 now names SciPy, which
this record's Context called out as the concrete cost of the deadlock —
ADR-0023 was `Accepted`, scipy shipped, and the technology constitution did not
say so. §3.12 moved with ADR-0021 in the same sitting.

**`BOUNDARY_FILES` was not narrowed.** Narrowing a gate is Tier 4 under §8.10 and
this record explicitly warned against it. The file list is unchanged; only the
tier that a *strengthening* edit to those files attracts has changed.

## Context

`scripts/check_tier_gating.py` holds a list of paths whose modification is a
boundary change by definition:

```python
BOUNDARY_PREFIXES = ("qrp/core/",)
BOUNDARY_FILES = frozenset({
    ".importlinter", "skill.md", "skill_extension.md", "architecture.md",
    "architecture_extension.md", "governance.md", "tech_stack.md",
})
```

Touching any of them requires an accompanying ADR declaring **Tier 3 or 4** *and*
`Status: Accepted`, which under `governance.md` §7.2 means Founder ratification
before the change may land.

**The gate is file-scoped. The tier model is change-scoped.** `governance.md`
§4.1 makes a *Primary technology selection* Tier 3. It does not make every
sentence in `tech_stack.md` Tier 3. The gate cannot tell the two apart, because
a path is all it sees.

### The consequence is already real, not hypothetical

M6.1a added `scikit-learn` and `scipy` to the lockfile under
[ADR-0023](0023-portfolio-numerical-dependencies.md). That record is **Tier 2**,
correctly: `tech_stack.md` §3.9 already names scikit-learn **Primary** and §8
lists it **Production Approved**, so the §10.1 decision tree terminates at
"approved tech already covers it". No technology was selected.

The milestone was directed to add a one-line clarification to §3.9 naming SciPy
as scikit-learn's substrate. **It could not.** Any edit to `tech_stack.md` demands
a ratified Tier 3+ record, and ADR-0023 is genuinely Tier 2. The only ways
through were to inflate a routine dependency addition to Tier 3, or to bypass a
standing gate — forbidden at any tier. So the edit was not made and the gap was
reported instead.

**The state that leaves behind:** ADR-0023 is `Accepted`, scikit-learn and scipy
are in `uv.lock` and imported by `qrp/portfolio`, and **`tech_stack.md` §3.9 does
not mention scipy.** The technology constitution is silent about a dependency the
platform now ships. That is the cost of the current design, and it is paid in the
document that is supposed to be authoritative.

### Why this is not simply a bug to fix

Two rules in `governance.md` §4.2 pull opposite ways here:

- *"A boundary change is never below Tier 3, however few lines it touches."*
  Read strictly, a one-line edit to a constitution is a boundary change.
- The four gating clauses are about the **nature of the change** — irreversibility,
  measured cost, scientific blast radius, production-safety surface. A
  clarification that adds no tier entry and changes no selection triggers none of
  them.

The gate implements the first reading because it is the only one a path list can
express. Whether that is *correct* or merely *convenient* is a governance
question, not a parsing defect — which is why M-GATE.1 fixed the tier parser and
left this alone.

## Options

Presented undecided. **No recommendation is made.**

### (a) Narrow the gate to tier-defining regions

Treat only the Primary / Approved-Alternative / Rejected tables — and equivalent
normative sections in the other constitutions — as boundary regions. Prose edits
outside them fall to Tier 2.

- **For:** aligns the gate with what §4.1 actually says is Tier 3. A Tier 2
  dependency addition could record itself where readers look.
- **Against:** the gate would need to parse document structure, and a check that
  parses prose is the failure M-GATE.1 just removed from the tier parser. It also
  creates a judgement call — "is this section normative?" — inside a gate whose
  value is that it makes none.

### (b) Keep the gate broad; accept that constitution edits escalate

Leave `BOUNDARY_FILES` as it is. A Tier 2 record that wants to touch a
constitution files a companion Tier 3 record, or waits.

- **For:** no gate change, no parsing, no judgement call. Fail-closed, which is
  the right default for a boundary. The gate has caught real things and its
  authority comes partly from having no exceptions.
- **Against:** the documented state above persists — constitutions drift out of
  step with the lockfile because keeping them current is more expensive than the
  change being recorded. Over time that makes `tech_stack.md` less trustworthy,
  which is the opposite of what gating it was meant to achieve.

### (c) Split each constitution into a gated normative file and an ungated companion

`tech_stack.md` keeps the tier tables and the decision tree; a companion document
carries entries, clarifications and substrate notes. Only the former is a
boundary file.

- **For:** the boundary becomes a real file boundary, so the gate stays
  path-scoped and needs no parsing. Makes explicit which parts are constitutional.
- **Against:** the largest change by far, and it restructures a constitution —
  Tier 4 in its own right. Splitting a document that is currently read as one
  risks the two halves disagreeing, which is the failure ADR-0021 is open about
  for `architecture.md` §20.

## Three-lens checklist (`governance.md` §4.3)

- [ ] **Boundaries.** **Unsure — this is the question.** (a) and (c) change what
      counts as a boundary; (b) leaves it. Escalates.
- [x] **Scientific guarantee.** No `skill.md` standard is affected. The
      point-in-time law, the statistical hurdles and the veto are untouched by
      any option.
- [ ] **Maintainability.** **Unsure.** (b) is free today and accrues drift; (a)
      puts parsing into a gate; (c) is a constitutional restructure. Escalates.

Two "unsure" answers escalate; combined with a change to what the boundary gate
governs, the record is Tier 3.

## Consequences of leaving it open

- `tech_stack.md` §3.9 continues not to mention scipy, while `qrp/portfolio`
  imports it. Anyone reading the technology constitution to learn what the
  platform depends on gets an incomplete answer.
- Every future Tier 2 dependency addition meets the same wall and will either
  escalate or leave the same gap. The next one is already visible: `statsmodels`
  for the ADF test in `select_order` (M4.1's second carried-forward item).

## Decision requested

Choose (a), (b) or (c) — or direct that the one-line §3.9 clarification be made
under a companion Tier 3 record, which resolves the immediate gap without
settling the general question.

**`BOUNDARY_FILES` was not modified by M-GATE.1** and must not be modified before
this record is ratified.
