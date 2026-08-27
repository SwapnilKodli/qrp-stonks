# G1-0004: `governance.md` cites constitutions in a case that names no file

- **Ruling:** `governance.md` §4.2.1 clause 3 — correction of fact
- **File:** governance.md
- **Reversion-Test:** tests/architecture/test_citations_resolve_case_sensitively.py
- **Measurement:** `ls` of the repository root shows the constitutions are lower-case on disk: architecture.md, architecture_extension.md, contributing.md, governance.md, roadmap.md, skill.md, skill_extension.md, tech_stack.md. The upper-case spellings corrected below name no file. This was invisible on NTFS, which resolves both, and was measured by the first CI run this repository ever executed -- GitHub Actions run 33057577883 on ubuntu-latest -- where check_doc_integrity reported five constitutions as referenced paths that do not exist, and twelve tests in job 5 failed with FileNotFoundError.

## Why this qualifies under clause 3

Clause 3 reaches a correction of a constitution's **statement of fact** to
match measured reality, makes it Tier 2 and self-accepting, and states that
file class does not escalate it. A citation asserts that a file by that name
exists; `ls` says it does not. Correcting the spelling changes which characters
name the document and nothing else — the document referred to is the same one.

**Clause 1 does not apply.** Nothing here weakens, widens or alters what is
enforced. `scripts/_g1_claims.py`'s normative-invariance check confirms it
mechanically: every pair below carries an identical multiset of normative
tokens, so no rule, threshold, tier or delegation boundary moves.

**Clause 2 does not apply.** Nothing is weakened, skipped or removed.

## Corrections (17)

### 1

- **Was:** `# GOVERNANCE.md — The Constitutional Authority of the Quantitative Research Platform (QRP)`
- **Now:** `# governance.md — The Constitutional Authority of the Quantitative Research Platform (QRP)`

### 2

- **Was:** ``> before a decision takes effect.** `CONTRIBUTING.md` answers a different one —``
- **Now:** ``> before a decision takes effect.** `contributing.md` answers a different one —``

### 3

- **Was:** ``in `CONTRIBUTING.md`, which this document supersedes only on the subjects listed``
- **Now:** ``in `contributing.md`, which this document supersedes only on the subjects listed``

### 4

- **Was:** ``**Precedence.** `skill.md` and `ARCHITECTURE.md` invariants outrank this``
- **Now:** ``**Precedence.** `skill.md` and `architecture.md` invariants outrank this``

### 5

- **Was:** ``document. Where this document and `CONTRIBUTING.md` disagree on authority, ADR``
- **Now:** ``document. Where this document and `contributing.md` disagree on authority, ADR``

### 6

- **Was:** ``disagree on anything else, `CONTRIBUTING.md` wins.``
- **Now:** ``disagree on anything else, `contributing.md` wins.``

### 7

- **Was:** ``interface, a dependency contract, or a `TECH_STACK.md` tier; must not touch``
- **Now:** ``interface, a dependency contract, or a `tech_stack.md` tier; must not touch``

### 8

- **Was:** ``Amendments to `skill.md`, to `ARCHITECTURE.md` invariants (`asof ≡ decision_ts`),``
- **Now:** ``Amendments to `skill.md`, to `architecture.md` invariants (`asof ≡ decision_ts`),``

### 9

- **Was:** ``| **Engineering** (patterns, libraries within a tier) | Claude Chat | Claude Code | Claude Chat, autonomous within `TECH_STACK.md` tiers | No, unless it changes a tier |``
- **Now:** ``| **Engineering** (patterns, libraries within a tier) | Claude Chat | Claude Code | Claude Chat, autonomous within `tech_stack.md` tiers | No, unless it changes a tier |``

### 10

- **Was:** ``| **Constitutional** (`skill.md`, `ARCHITECTURE.md` invariants, this document) | Claude Chat drafts an ADR | Claude Code adversarial review | Founder | **Yes — always** |``
- **Now:** ``| **Constitutional** (`skill.md`, `architecture.md` invariants, this document) | Claude Chat drafts an ADR | Claude Code adversarial review | Founder | **Yes — always** |``

### 11

- **Was:** ``every forbidden edge from `ARCHITECTURE.md §3.2` and asserts the **named**``
- **Now:** ``every forbidden edge from `architecture.md §3.2` and asserts the **named**``

### 12

- **Was:** ``without checking anything, which `CONTRIBUTING.md` §17 already rejects: coverage``
- **Now:** ``without checking anything, which `contributing.md` §17 already rejects: coverage``

### 13

- **Was:** `` `GOVERNANCE.md`, and one must never be created. ``
- **Now:** `` `governance.md`, and one must never be created. ``

### 14

- **Was:** ``uppercase per `CLAUDE.md`'s citation convention. So `GOVERNANCE.md §8` in running``
- **Now:** ``uppercase per `CLAUDE.md`'s citation convention. So `governance.md §8` in running``

### 15

- **Was:** ``text is correct and intended; a **Markdown link** to `GOVERNANCE.md` is not, and``
- **Now:** ``text is correct and intended; a **Markdown link** to `governance.md` is not, and``

### 16

- **Was:** ``Windows, whose filesystem is case-insensitive: writing `GOVERNANCE.md` there does``
- **Now:** ``Windows, whose filesystem is case-insensitive: writing `governance.md` there does``

### 17

- **Was:** ``**Rule:** cite as `GOVERNANCE.md`, link as `governance.md`, and never create a``
- **Now:** ``**Rule:** cite as `governance.md`, link as `governance.md`, and never create a``
