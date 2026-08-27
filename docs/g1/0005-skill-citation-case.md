# G1-0005: `skill.md` cites constitutions in a case that names no file

- **Ruling:** `governance.md` §4.2.1 clause 3 — correction of fact
- **File:** skill.md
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

## Corrections (1)

### 1

- **Was:** ``> **Citation convention.** Cross-document citations are prefixed: `ARCH §N` refers to `ARCHITECTURE.md`. A bare `§N` always refers to this document.``
- **Now:** ``> **Citation convention.** Cross-document citations are prefixed: `ARCH §N` refers to `architecture.md`. A bare `§N` always refers to this document.``
