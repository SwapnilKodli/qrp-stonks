# Gate coverage completeness

M-GATE.2 asked whether a gate **can** fail. M-AUDIT.1 asked whether a recorded
defect **would** recur. Neither asks whether a gate covers **the whole surface it
claims to** — and that gap was not hypothetical.

!!! danger "The eighth instance of *green while measuring nothing*"
    Inverting `|` to `:` on `strategies|portfolio|risk` in **both** layers
    contracts left **all 26 mutation cases passing**. Two contracts silently
    stopped enforcing, and the gate built for exactly that defect did not notice.

    It is the first instance found *inside* the gate designed to prevent the
    first.

The cause was not a bug. `CLAUDE.md` stated the rule as *"adding a contract
without a mutation case leaves it unverified"* — the wrong granularity. A
contract can have cases and still leave most of what it forbids unprobed.

## What the enforcement unit actually is

Measured, not assumed. The first attempt at this audit treated every `a | b`
position inside a group as separately mutable. import-linter refuses that:

```
Contract "2. Dependencies point inward toward qrp.core; no layer may import an
outer layer" is not configured correctly:
    layers: Layer cannot have a mixture of independent and non-independent elements.
```

So a group's delimiter is **one setting**, and the **sibling group** is the unit
— a four-member group is one mechanism, not three. That measurement narrowed the
claim surface from a guess to a fact.

## The claim surface

Enumerated by `tests/architecture/claim_surface.py` from `ARCHITECTURE.md` §3.2
and `.importlinter`. **Never from the test file** — a completeness check that
reads the tests to decide what the tests should cover is circular, and would have
called the delimiter gap fully covered. A test asserts that module imports no
`test_*` module.

| Element | Count | Source |
|---|---|---|
| import-linter contracts | 9 | `.importlinter` |
| sibling groups in `layers` contracts | 6 | `.importlinter` |
| explicit `FORBIDDEN` arrows | 5 | `ARCHITECTURE.md` §3.2, second Mermaid graph |
| ordered pairs the contracts express | 172 | derived from both |

The five arrows are parsed from the Mermaid source rather than transcribed.
Transcribing a diagram by hand is how the Order FSM lost two edges (defect 20).

## What the gate enforces

`scripts/check_gate_coverage.py`, CI job **4i**. An uncovered element **fails**;
it does not warn.

| Assertion | Status |
|---|---|
| Every `FORBIDDEN` arrow is expressed by some contract | 5 / 5 |
| Every `FORBIDDEN` arrow has a mutation case | 5 / 5 |
| Every sibling group has a case naming its contract | 6 / 6 |
| Every contract has at least one case | 9 / 9 |
| Ordered-pair coverage has not regressed | 28 / 172, pinned |

An **unexpressed** arrow would be far more serious than a missing case: a missing
case is a test-side omission, while a missing contract means the architecture
forbids something nothing enforces. The gate says so in its own output and stops
short of suggesting a fix, because adding a contract means editing
`.importlinter` — a boundary file, and Tier 3.

### The five groups that had no case, and the one that had none at all

Six groups exist across the two `layers` contracts. Before M-GATE.4:

| Contract | Group | Before |
|---|---|---|
| 2 | `live \| paper` | covered |
| 2 | `strategies \| portfolio \| risk` | covered (added by M-AUDIT.1) |
| 5 | `dashboard \| reporting \| monitoring \| analytics` | covered |
| 5 | **`live \| paper`** | **UNCOVERED** |
| 5 | `strategies \| portfolio \| risk` | covered (added by M-AUDIT.1) |
| 5 | `intelligence \| knowledge` | covered |

Contract 5's `live | paper` is the sharp one. `live-imports-paper` *looks* like it
covers that relationship — but it names **contract 2**. The same package pair was
probed against one contract and not the other, so contract 5's delimiter had
never been observed to do anything at all.

Five cases were added, taking the suite from 28 to 33. Every one was proved in
**both directions**: passing on the real tree, and failing under its own group's
delimiter inverted in a disposable copy. A case that passes in both states proves
nothing and is worse than no case, because it is counted as coverage.

## Why 28 of 172 pairs, and why that is a ratchet

Full pairwise coverage would need 144 further cases. Each runs `lint-imports` in a
subprocess against a copied tree at roughly **1 s**, so that is ~144 s added to
every CI run — for a mechanism the group-level and contract-level assertions
already exercise.

`PAIR_COVERAGE_FLOOR` is therefore pinned at the measured **28**, with the
invocation it was measured under, as a **ratchet**: raising it is welcome,
lowering it fails the gate. That keeps the honest number visible instead of
letting a partial result read as a complete one.

!!! warning "Gap, expensive — left open deliberately"
    144 ordered pairs have no mutation case. Each is a distinct entry in a
    contract's `forbidden_modules` list, and deleting one entry is a silent
    weakening that the remaining cases would not catch. Closing this properly
    needs a cheaper probe than a subprocess per edge — not 144 more subprocesses.

## Doc integrity and `mkdocs --strict`: the division of labour

M-AUDIT.1 introduced a broken ADR link. `check_doc_integrity` reported **OK**;
only `mkdocs build --strict` caught it. Same class of defect, different gate: a
check whose claimed surface is wider than its actual reach.

The cause was precise. `_PATH_IN_CODE_SPAN` matches paths inside **backtick code
spans**, so `` `foo.md` `` was audited and `[0021](0021-...md)` was invisible.

`dead_markdown_links()` closes it: every inline link in every page under `docs/`
plus the root governing documents, resolved **relative to the containing
document**, which is what mkdocs does. 159 links are now checked.

Resolution differs from `dead_references()` on purpose. That function accepts a
suffix match anywhere in the tree, because prose cites module-relative paths like
`filings/client.py`. That latitude is right for prose and wrong for a link, where
the target is an actual location.

### Residual reach difference

| | `check_doc_integrity` | `mkdocs build --strict` |
|---|---|---|
| Inline link targets | **yes** (since M-GATE.4) | yes |
| Paths in code spans | yes | no |
| Root docs outside `docs/` | yes | no |
| Nav completeness / orphans | yes | partial |
| ADR numbering and status | yes | no |
| **Anchor fragments** (`page.md#section`) | **no** | yes |
| Theme and plugin configuration | no | yes |

**Anchors are the residual, and closing them is not cheap** — it means rendering
each page's headings and slugifying them exactly as mkdocs does, which is
reimplementing the tool. Both checks run in CI; neither is redundant.

## What this does not establish

- **No CI run has ever executed.** Job 4i is wired and unproven, like the others.
- **144 ordered pairs remain unprobed**, stated above rather than implied absent.
- The gate proves a case *exists and is collected*. That a case still **fails**
  under mutation is proved by the mutation suite itself, on every run.
