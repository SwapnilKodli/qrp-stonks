# ADR-0009: Value-object idiom in the domain kernel

- **Status:** Accepted — ratified 2026-08-12 by Founder (S. Kodli)
- **Tier:** 3 (`governance.md` §4.2)
- **Reversal-Cost:** files=10, lines=UNMEASURED — 10 files carry 12 `@dataclass` sites in `qrp/core`, measured during the ADR-0018 triage. The cost of rewriting them to another idiom was never taken. Closing it means porting one value object to the alternative and extrapolating.
- **Date:** 2026-08-02
- **Raised at:** `roadmap.md` P1 M1.1
- **Decision requested:** *Ratify "stdlib frozen slotted dataclasses in `qrp/core`; Pydantic at adapter boundaries", and amend `roadmap.md` M1.1's "Pydantic/attrs value objects" accordingly.*

## Ratification — 2026-08-12

**Accepted as filed** by Founder (S. Kodli) at the M-GOV.1 sitting. Stdlib frozen dataclasses
in `qrp/core`; Pydantic at the boundaries where untrusted input arrives.

Recorded as assent to what was filed. Nothing below has been rewritten.

## Context

`roadmap.md` M1.1 *Objectives* says "**Pydantic/attrs** value objects with
numerical robustness". Neither option is available as written:

1. **`attrs` appears nowhere in `tech_stack.md`.** §10 forbids introducing a
   dependency that is not listed, so it cannot be used without its own ADR.
2. **Pydantic is approved but scoped.** `tech_stack.md` §3.3 places it in the
   Backend & API Framework category — the adapter boundary where untrusted
   external input arrives — not in the domain kernel.

Milestone 1.1 used `@dataclass(frozen=True, slots=True)` with invariants enforced
in `__post_init__`.

## Decision

Ratify stdlib frozen slotted dataclasses as the value-object idiom for
`qrp/core`, with Pydantic reserved for adapter boundaries — where M1.2 in fact
used it, for configuration arriving from YAML and the environment.

## Consequences

### Positive

- **`qrp/core` has zero dependencies.** This is the strongest available reading of
  `architecture.md` §1.3 (the domain depends on nothing) and is now enforced by an
  AST purity scan, not merely intended.
- **Allocation-light**, as `roadmap.md` M1.1 *Performance* requires: `slots=True`
  creates no instance dictionary and blocks attribute injection. Measured
  baselines: `Money` construction 900 ns, `Money.__add__` 1.3 µs, `Bar`
  construction 4.3 µs including the timestamp, currency and OHLC-ordering guards.
- **No new dependency** (`tech_stack.md` §10).
- Pydantic still does validation where validation belongs: at the boundary.

### Negative — accepted

- Invariants are hand-written in `__post_init__` rather than declared. That is
  more code, and each guard must be tested individually — `qrp/core` reaches 100%
  branch coverage partly because those branches had to be written and covered by
  hand.
- No free JSON schema or serialisation for domain types. Serialisation will be an
  adapter concern, which is arguably where it belongs.

### Neutral — a sharp edge worth recording

`@dataclass(frozen=True, slots=True)` has two CPython behaviours that surprised
this milestone and will surprise the next contributor:

1. Zero-argument `super().__post_init__()` **raises `TypeError`** in a slotted
   subclass. `slots=True` rebuilds the class object, so the `__class__` cell the
   compiler captured refers to the pre-slots class. `Bar` and `Fill` therefore
   call `Event.__post_init__(self)` explicitly, with the reason recorded inline.
2. Setting an **unknown** attribute raises `TypeError`, not `FrozenInstanceError`,
   for the same reason. Injection is still impossible; only the exception type is
   an artifact. `tests/core/conftest.py` documents this.

Neither undermines the decision, but both are consequences of it.

## References

- `roadmap.md` P1 M1.1 *Objectives*, *Performance*
- `tech_stack.md` §3.3, §10
- `architecture.md` §1.3
- `docs/domain.md`
