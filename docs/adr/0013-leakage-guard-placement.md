# ADR-0013: The leakage guard lives in `qrp.data.validation`

- **Status:** Accepted — **the alternative placement was directed** — ratified
  2026-08-12 by Founder (S. Kodli)
- **Tier:** 3 (`GOVERNANCE.md` §4.2)
- **Reversal-Cost:** files=UNMEASURED, lines=UNMEASURED — the guard's placement
  is ratified or not; moving it is blocked by contract 9 and the `core` purity
  contract, so the reversal is not a refactor but a contract change whose cost is
  dominated by the contract, not the file count. Closing it means costing the
  contract amendment.

> Tier 3 by gating clause (3): the leakage guard enforces the point-in-time law,
> a `skill.md` scientific guarantee. See
> [TIER-3-4-SHORTLIST.md](TIER-3-4-SHORTLIST.md).

**Date:** 2026-08-03 · **Milestone:** `ROADMAP.md` P2.2

## Ratification — 2026-08-12

**Accepted by directing the alternative**, by Founder (S. Kodli) at the M-GOV.1
sitting. §106 offered exactly this: *"or direct an alternative placement before P3
acquires the first consumer outside `qrp.data`."*

**The guard MOVES to a shared top-level package reachable by every plane.**

**The Founder's reasoning is this record's own test, re-run.** The Decision
section below rejects a new top-level package as *"an abstraction built for
later… added before a second consumer outside `qrp.data` exists."* That was
accurate on 2026-08-03. **Three consumers outside `qrp.data` now exist** —
`strategies` (M5.1), `portfolio` (M6.1a), and P8's validation package — and each
of the first two worked around the guard's unreachability by passing the
knowability column name in as a parameter and enforcing the invariant core-side.
The same unblessed pattern, twice. The record's stated condition for the
alternative has been met, so the alternative is directed.

**Nothing below this section has been altered.** The Decision section still argues
for `qrp/data/validation/leakage.py` and still records why a shared package was
rejected. That argument was correct when written and is preserved as filed; a
ratification records assent or direction, and rewriting the reasoning afterwards
to agree with the outcome would corrupt the record and destroy the evidence that
the ADR's own test is what decided it.

**Not decided here:** the package's name, its position in contract 5's exhaustive
layer order, and the `.importlinter` amendment it requires. Those belong to the
milestone that performs the move. **No implementation is authorised by this
ratification.**

## Implementation note — 2026-08-12, ROADMAP.md P2.5

**Implemented as ratified.** No new record was authored: this is a ratified
decision being carried out, the same posture M3.0 took with ADR-0012 and
ADR-0017.

| What | Value |
|---|---|
| Package | **`qrp/knowability`**, a regular package with `__init__.py` |
| Guard module | `qrp/knowability/guard.py` |
| Layer position | **immediately above `qrp.core`**, below everything else |
| Contracts amended | 1 (forbidden list), 2 and 5 (layer order) |
| Production consumer sites migrated | **12**, re-measured by AST |
| Test sites migrated | 4 |
| Old path | `qrp/data/validation/leakage.py` — **deleted**, no shim |

**The name is `knowability`, not `leakage`.** This record wrote *"`qrp.leakage`,
say"* — explicitly tentative. The module's own vocabulary is knowability
(`require_knowable_at_write`, `filter_to_knowable`, `assert_knowable_at`,
`AVAILABLE_TS_COLUMN`), and `CLAUDE.md` forbids inventing a synonym beside an
existing term. *Leakage* names the failure prevented; *knowability* names the
guarantee provided.

**`qrp/data/validation/` was NOT removed** — it still holds `freshness.py`,
`result.py`, `schema.py` and the `FrameValidator`. What was removed is its
re-export of the four guard names, because two import paths for one guard is how
a second implementation eventually arrives.

**What was proved, rather than assumed:**

- A module inside `qrp.learning` importing `qrp.knowability` leaves
  `lint-imports` at **9 kept, 0 broken** — run as a subprocess against the real
  tool, not inferred from reading the contract.
- **Contract 9 is unchanged.** `evaluation`, `learning` and `research_memory`
  still may not import `qrp.data`. The guard simply is not in `qrp.data` any more.
- `qrp.knowability` importing `qrp.data` **breaks contracts 2 and 5**, each with
  its own mutation case proved in both directions.
- Every guard name has **exactly one definition site**, asserted by AST walk with
  a negative control that plants a duplicate and requires the scan to find it.

**Nothing below this note has been altered.** The Consequences still say the
learning plane cannot use the guard. That was true when written and is now
historical rather than current; `governance.md` §7.6 keeps the record's account
intact and this note is where the change is recorded.

**A vocabulary collision, reported not resolved:** `qrp.intelligence.news.knowability`
already existed and is a *different* thing — the model deriving when a news story
became knowable, not a guard. The dotted paths are distinct so there is no import
ambiguity, and the single-definition test proves there is no duplicated logic.
Whether two modules should share the term is a naming question this milestone
records rather than settles.

## Context

`ROADMAP.md` P2.1 enforced `available_ts <= asof` inside `ArcticHistoricalStore`.
That was correct for the milestone and insufficient for the platform. The
knowability filter is not a storage concern; it is the platform's single
structural defence against look-ahead (`skill.md` §8, `ARCHITECTURE.md` §8.3), and
**every** producer of timestamped data has to pass it:

| Milestone | Producer | Timestamped artifact |
|---|---|---|
| P2.1 | `qrp.data.historical` | Price bars, corporate actions, universe events |
| P2.2 | `qrp.data.cleaning` | Cleaning annotations |
| P3 | `qrp.intelligence` | Extracted claims, sentiment, entity resolutions |
| P3 | `qrp.knowledge` | Graph edges, edge-log entries |
| P4 | `qrp.features` | Computed features |

The failure mode of a duplicated guard is silent. A second implementation that
disagrees with the first about a boundary case — `<` versus `<=`, a null,
a differently-named time zone — does not raise. The backtest still runs; it just
trades on information nobody had, and every downstream number stays plausible.

P2.2 therefore had to decide **where the one implementation lives**. Three
candidates were considered.

## Decision

The guard lives in **`qrp/data/validation/leakage.py`**, exposing three functions
(`require_knowable_at_write`, `filter_to_knowable`, `assert_knowable_at`) and
owning the `AVAILABLE_TS_COLUMN` constant. `qrp.data.historical.bitemporal`
imports both rather than declaring its own; `filter_knowable` there is now a
delegating wrapper that keeps the storage-facing name.

The alternatives, and why they were rejected:

**`qrp.core`** — the natural home for a platform-wide invariant, and where
`Event`'s single-row version of the same rule already lives. Rejected because
`core` is dependency-free by contract 1 and by an AST purity scan: standard
library only, no I/O, no wall-clock read, no randomness. The guard is a Polars
frame operation. Putting it in `core` would mean either admitting Polars into the
kernel — the one dependency decision the whole architecture is arranged to avoid
— or reimplementing it row-wise in pure Python, which is a second implementation
by another name.

**A new top-level package** (`qrp.leakage`, say) — reachable from anywhere in the
layer order. Rejected as an abstraction built for later (`CLAUDE.md`, YAGNI): it
would be a package containing one module, added before a second consumer outside
`qrp.data` exists, and contract 5 is `exhaustive`, so it would also require a
`.importlinter` amendment for a package with no other content.

**Per-package copies** — rejected on the grounds stated in Context.

## Consequences

### Accepted

- **The learning plane cannot use the guard.** Contract 9 forbids
  `qrp.evaluation`, `qrp.learning` and `qrp.research_memory` from importing
  `qrp.data`. If P11–P12 code ever needs a knowability filter it must either
  receive already-filtered frames — which is the correct shape anyway, since the
  learning plane is a read-only observer — or the guard must move, which is this
  ADR being superseded rather than quietly amended.
- **`qrp.data.historical` now depends on `qrp.data.validation`.** An intra-package
  edge that import-linter does not constrain, so it is recorded here instead. The
  direction is deliberate and must not reverse: validation knows nothing about
  storage.
- **Every future consumer inherits a `qrp.data` dependency.** Permitted for
  `intelligence` and `knowledge` by contract 7, and for `features` by contract 5.
  Verified, not assumed: `lint-imports` reports 9 kept, 0 broken.

### Gained

- One implementation, one set of boundary decisions, one place to fix a defect.
  P2.2 already found one: Polars refuses to compare two aware datetimes whose
  zones are *named* differently, so an `Asia/Tokyo` column met an opaque
  `SchemaError` instead of a leakage verdict. Fixed once, for every consumer.
- The reusability claim is testable and tested. The suite exercises the guard
  against a synthetic P3-shaped artifact sharing no column with a price bar, and
  against one whose knowability column is called `known_from`.
- `AVAILABLE_TS_COLUMN` has one owner, so a store and a validation gate cannot
  end up disagreeing about which column carries knowability.

### Not decided here

Whether `assert`-mode or `filter`-mode is correct at a given boundary. P2.2's
convention — storage filters, a gate between pipeline stages asserts — is
documented in [`docs/data_cleaning.md`](../data_cleaning.md) and is a usage
guideline, not a contract.

## Decision requested

Ratify `qrp/data/validation/leakage.py` as the single home of the knowability
guard, and accept that the learning plane is outside its reach — or direct an
alternative placement before P3 acquires the first consumer outside `qrp.data`.
