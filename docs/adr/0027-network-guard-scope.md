# ADR-0027: `refuse_network`'s stated bound is breached — widen it, or accept it

- **Status:** Proposed — **delegable under G1 on demonstration** (2026-08-12)
- **Tier:** 4 (it changes a standing gate's scope and amends `governance.md` §8.4)
- **Reversal-Cost:** files=UNMEASURED, lines=UNMEASURED — **nothing has been
  implemented, deliberately.** Widening a standing gate's scope is not a Tier 2
  act and M-GATE.2 recorded the breach rather than closing it. What is bounded:
  option (a) is a change to one autouse fixture in `tests/conftest.py` plus the
  §8.4 sentence describing it; option (b) is the §8.4 sentence alone. Both are
  small; the risk is not size but that a widened guard which breaks a legitimate
  local connection gets disabled, and a disabled guard protects nothing.
  **Measure at ratification, against the commit that implements it.**
- **Date:** 2026-08-07
- **Milestone:** M-GATE.2
- **Decision requested:** *`governance.md` §8.4 states a bound that is now
  demonstrably breached. Widen the guard to cover it, or amend §8.4 to state the
  narrower guarantee it actually provides?*

## Re-tiered by ruling G1 — 2026-08-12

**Not implemented here, and deliberately so.**

Ruling G1 (`governance.md` §4.2.1) makes widening `refuse_network` to cover the
transports that currently escape it a **strictly strengthening** change — it
catches strictly more and permits strictly less. Such a change is **Tier 2 and
self-accepts, on demonstration.** This record no longer needs a Founder signature
to proceed along option (a).

**It is not demonstrated.** G1's standard is both halves: observed to **fail on
the input it newly catches** — a `requests` or raw-socket call to a non-loopback
host — and observed to **pass on a negative control** it must not catch, which
here is the loopback traffic the MinIO, Redpanda and Postgres suites depend on.
The negative control is the load-bearing half: a widened guard that breaks a
legitimate local connection gets disabled, and a disabled guard protects nothing.

**Option (b) — amending §8.4 to state the narrower guarantee — remains Tier 4**
and Founder-only, because narrowing a stated guarantee is a weakening whatever
the wording. G1 changes nothing about that direction.

**Status stays Proposed** until the demonstration exists. It is now awaiting
work, not awaiting a signature.

## Context

`governance.md` §8.4 describes the zero-network discipline and, unusually and
creditably, states its own limit in the document:

> `urllib.request.urlopen` is the chokepoint only because no other HTTP client is
> in the lockfile's reach. A future dependency bringing its own transport would
> not be caught, and this fixture would need extending.

**That sentence has never been re-tested.** Since it was written the lockfile
gained scikit-learn and scipy (ADR-0023), and `osv-scanner` arrived as a pinned
binary outside the lockfile entirely (M-SEC.1). M-GATE.2 tested it.

## What was measured

**Method**, stated because an audit whose method is unstated is an assertion:
enumerate all 84 distributions in `uv.lock`; classify each by known role against
a declared table; then probe the fixture empirically with a transport it does not
patch.

Three transport-capable distributions are already locked:

| Distribution | Transport | Caught by the fixture? |
|---|---|---|
| `requests` | its own urllib3-backed session | **No** |
| `urllib3` | raw HTTP connection pooling | **No** |
| `arcticdb` | bundled C++ S3 client — not Python at all | **No** |

The two ADR-0023 packages are clean: **scikit-learn and scipy ship no HTTP
client.** `sklearn.datasets`' corpus fetchers do go over `urllib.request`, so
they are caught rather than escaping.

`osv-scanner` is outside the audit's reach and outside the fixture's: a Go binary
invoked as a subprocess by a script, never from the default suite. The fixture
was never the thing protecting against it.

**The probe.** A raw socket to a closed loopback port reaches the OS and returns
`ConnectionRefusedError` — not the fixture's `AssertionError`. The guard never
sees the connection. The bound is **breached in fact, not in theory**.

## Why this is a decision and not a bug

Because §8.4 is honest about it. The fixture does exactly what the document says
it does, and the document says what it does not do. Nothing is broken; a
*guarantee* is narrower than a reader who skipped the caveat would assume.

Three transport-capable packages have been locked for milestones without
incident, so this is not urgent. It is exactly the kind of quietly-narrowing
guarantee `governance.md` §8.7 exists to surface — and the reason to decide it
now is that P9 brings broker adapters, which is when a real outbound call becomes
plausible rather than hypothetical.

## Options

Presented undecided. **No recommendation is made.**

### (a) Widen the guard to the socket layer

Patch `socket.socket.connect` in addition to `urlopen`, allowing loopback as
today.

- **For:** closes the breach for every Python-originated connection regardless of
  client library. Would catch `requests`, `urllib3` and any future addition
  without a table to maintain.
- **Against:** far more intrusive. ArcticDB's C++ client, subprocesses, and
  anything not going through Python's `socket` module still escape — so the
  guarantee is *wider*, not *complete*, and a guard believed complete is worse
  than one known partial. It also risks breaking legitimate local connections
  (the MinIO and Redpanda container tests), and a guard that breaks real work
  gets disabled, which protects nothing.

### (b) Amend §8.4 to state the guarantee it actually provides

Leave the fixture. Change the document to say the chokepoint covers
`urllib.request` only, name the three locked exceptions, and record that
subprocesses and native clients are out of scope by construction.

- **For:** the cheapest honest option, and §8.7's own remedy — correct the
  summary to match the source. The existing sentence is *nearly* right; it
  predicts the breach but implies it has not happened.
- **Against:** the gap stays open. If a future test does reach the network
  through `requests`, nothing catches it, and the discipline's value is that
  nobody has to remember.

### (c) Widen the guard *and* add a lockfile tripwire

(a), plus a test failing when a transport-capable distribution is added to
`uv.lock` without review — the table from this audit, kept live.

- **For:** the tripwire is the durable half. It converts "somebody must remember
  to re-read §8.4" into a mechanical check, which is the whole point of the
  discipline.
- **Against:** the largest change, and the table is a maintenance burden that
  will drift unless something tests the table too.

## Three-lens checklist (`governance.md` §4.3)

- [x] **Boundaries.** No module tree, Plane or dependency contract is touched by
      any option. `tests/conftest.py` is not a boundary file; §8.4 is.
- [x] **Scientific guarantee.** None directly. The point-in-time law and the
      statistical hurdles are unaffected — though a test silently reaching a live
      source would undermine the reproducibility every other guarantee rests on,
      which is why the discipline exists.
- [ ] **Maintainability.** **Unsure.** (a) risks a guard that breaks legitimate
      work and gets disabled; (c) adds a table that itself needs guarding. (b)
      is maintainable and closes nothing. Escalates.

One "unsure", plus an amendment to `governance.md` itself: Tier 4.

## Consequences of leaving it open

The fixture keeps working exactly as it does today, and §8.4 keeps stating a
bound that reads as predictive when it is now descriptive. The measured breach is
recorded in `docs/dormant_guards.md` and asserted by
`tests/architecture/test_lockfile_transports.py`, so a reader who checks will
find it — but a reader who trusts the summary will not.
