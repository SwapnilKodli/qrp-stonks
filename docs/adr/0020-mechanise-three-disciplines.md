# ADR-0020: Make the coverage, network and reversal-cost disciplines mechanical

- **Status:** Accepted
- **Tier:** 4 (constitutional — it edits `governance.md` §8)
- **Reversal-Cost:** files=23, lines=929 — MEASURED with
  `git show --numstat c4b1b30` (929 added, 100 removed). All documentation,
  scripts and tests; no `qrp/` code, no stored data, no schema. Reverts by
  `git revert` of one commit.

> **This field was wrong when first written, and the correction is the point.**
> It originally read `files=13, lines=UNMEASURED` — a guess made before the
> commit existed. The measured figure is **23 files**, so the estimate was out by
> 77%. That happened *in the record that mechanised "measure, don't estimate"*,
> which is the most direct possible demonstration of why §8.8 exists and of its
> limit: the structured-field check accepted `files=13` because 13 is a countable
> claim. **It cannot tell a true number from a false one** — only a countable
> claim from a rhetorical one. A human reading `13` against a 23-file diff can
> catch it; the gate cannot. §8.8 says so, and now this record does too.
- **Date:** 2026-08-04
- **Deciders:** Founder (directed in-session)
- **Milestone:** Discipline mechanisation (out-of-band; not a `roadmap.md` phase)
- **Follows:** [ADR-0019](0019-governance-cleanup-cross-links.md)

> **The ADR-0019 precedent applies again.** `scripts/check_tier_gating.py` blocks
> a boundary change to `governance.md` that arrives without a ratified Tier 4
> record. The Founder's in-session direction is the authorisation; this file is
> the record that makes the authorisation legible to the check. Bypassing the
> check was not considered.

## Context

The ADR-0019 audit put every one of the nine standing verification disciplines
against the repository and found three that read as mechanical but were not:

| # | Claimed | Actually |
|---|---|---|
| 8.2 | "genuine 100% coverage on critical paths" | No threshold anywhere. `pytest-cov` installed; no `fail_under` in `pyproject.toml` or CI. |
| 8.4 | "zero-network-calls" | Real, but the `autouse` guard sat in `tests/intelligence/conftest.py` and covered that package only. |
| 8.8 | "measure, don't estimate" | Performance mechanised; **reversal cost not checked at all.** A Tier 3 ADR carrying an estimate passed. |

This is the failure class the disciplines exist to name. A gate reporting `KEPT`
while enforcing nothing produces confidence without protection — and a
*discipline* believed mechanical while being convention does exactly the same,
one level up. §8.8 was the most acute: the project's own record contains a
reversal cost overstated by ~37× (ADR-0004 claimed 298 import sites; the measured
figure was 8 lines in 5 files), and that claim gated a decision as expensive for
ten milestones.

## Decision

Close all three. Each new gate is itself subject to §8.1 — **observed to fire on
a known-bad input before being trusted**.

### 1. §8.2 — `scripts/check_critical_coverage.py`

Nine per-path coverage floors, checked against `coverage.json` in a blocking CI
step. **Not a repository-wide number**: a blanket `fail_under=100` pressures
contributors toward assertion-free tests that execute lines without asserting
anything, which `contributing.md` §17 already rejects on the Inozemtseva & Holmes
(ICSE 2014) evidence that coverage weakly predicts suite effectiveness once suite
size is controlled for.

The path list was **derived from prior commitments in the record**, not invented:

| Source | Path |
|---|---|
| ADR-0009 "`qrp/core` reaches 100%", ADR-0010 "the kernel at 100% branch coverage" | `qrp/core/` |
| `docs/data_cleaning.md` "100% on `qrp/data/validation` and `qrp/data/cleaning`" | both packages |
| ADR-0015 transport "exercised hermetically and at 100% branch coverage" | `qrp/data/realtime/` |
| `governance.md` §8.2 by name: rate limiting, dissemination, vintages, knowability | `sources.py`, `dissemination.py`, `client.py`, `vintages.py`, `knowability.py` |

Every floor is **measured, then pinned where it was found**. Eight are at 100%.

**One is not, and that is reported rather than fixed.**
`qrp/intelligence/filings/client.py` measures **98.22%**; its three uncovered
lines (148, 154, 160) are the live `urllib` transport. §8.4 forbids the default
suite from exercising exactly that code. **The two disciplines are in genuine
tension**, reaching 100% would require either a real network call or a fake that
proves nothing about the real transport, and the floor is therefore pinned at 98
with the tension recorded. It was not raised to force work and not lowered to buy
comfort — both would be §8.8 violations committed by the script meant to enforce
§8.8.

A floor whose path matches no measured file **fails**, rather than passing
vacuously: a renamed module must not silently retire its own floor.

### 2. §8.4 — the guard hoisted to `tests/conftest.py`

Third widening: `filings` → `intelligence` (M3.2) → the tree.

**Scoped by destination, not by an exemption list.** Loopback hosts are permitted
because MinIO and Redpanda are local containers, not third parties. The
alternative — naming the container fixtures as exemptions — was rejected because
such a list rots: it must be edited whenever a container test is added, and the
edit that is forgotten is silent. A destination rule needs no maintenance and
still refuses every real host.

This mattered concretely: `tests/data/historical/test_minio_integration.py:83`
reaches `http://localhost:9010` through `urllib.request.urlopen`. A blanket patch
would have broken it and two Redpanda tests — which the task forbade and which
would have been a real regression dressed as a safety improvement.

The real-host literal scan was widened from `tests/intelligence` to the whole
`tests/` tree at the same time, for the same reason: a scan bounded to the one
package that owns the deny-list leaves every other suite free to hardcode a live
endpoint. It passes tree-wide, so no other suite had.

### 3. §8.8 — a structured, machine-checkable reversal cost

`scripts/check_tier_gating.py` gains a phase requiring every Tier 3+ ADR to carry

```
- **Reversal-Cost:** files=<int|UNMEASURED>, lines=<int|UNMEASURED> — <reason>
```

with a substantive reason mandatory whenever a value is `UNMEASURED`, and thirteen
hand-wave words (`significant`, `substantial`, `every import`, `TBD`, …) rejected
by name. Checked on **every** run, not only when the diff touches an ADR, so a
field deleted later cannot slip past a diff-scoped check.

**What this does and does not buy, stated once and plainly.** The check cannot
verify a number is *true*; nothing short of performing the reversal could. It
verifies that a **countable claim** was made instead of a rhetorical one. A
structured field would not have caught ADR-0004's wrong number — but it would
have forced a checkable claim, and being checkable is how the truth was
eventually found. **Enforcing form is not enforcing truth**, and `governance.md`
§8.8 now says so rather than overclaiming a second time.

Applied to all nine Tier 3+ records. **The four the shortlist named unmeasured
were not measured here** — that is analysis, not this task — but marked
`UNMEASURED` with reasons, mostly that the decision itself is unmade so there is
no change to cost yet.

### 4. A correction found while doing it

The shortlist stated that 0012, 0017, 0013 and 0010 had unmeasured reversal
costs. **That was wrong about 0017**, which carries a measured cost in its own §7
(~6 lines, 2 files, verified against an empty `qrp/knowledge/`). Found by reading
the ADRs rather than trusting a summary I had written — §8.7 applied to a document
that had itself skipped it. `TIER-3-4-SHORTLIST.md` now records the correction.

### 5. `scripts/` joined the type gate

`mypy.ini` had `files = qrp,tests`. Two standing CI gates live in `scripts/` and
were type-checked only when passed explicitly on the command line — **the gates
enforcing the disciplines were outside the type gate**. Now `qrp,tests,scripts`,
which took the checked set from 185 files to 187 with no new errors.

### The three-lens checklist

- [x] **Boundaries.** Preserved. No `qrp/` change, no `.importlinter` change, no
      module moves. New files are two scripts and test-tree changes.
- [x] **Scientific guarantee.** Strengthened, not threatened. `skill.md` and
      `tech_stack.md` byte-identical. The leakage guard and knowability model are
      now coverage-pinned, so a regression in either fails CI.
- [x] **Maintainability.** Each new gate carries a probe observed to fire, and
      the meta-test guards all three.

## Consequences

### Accepted costs

- **`filings/client.py` is pinned at 98%, not 100%.** The discipline's heading
  says "genuine 100%" and one path does not meet it. Recorded rather than
  papered over; the alternative was a fake that would prove nothing.
- **8.8 remains partial and always will be.** Form is checkable; truth is not.
  §8.0 labels it "Partial — form enforced, truth not" rather than promoting it.
- **8.5 stays partial.** Making a Definition of Done machine-checkable means
  changing how milestones are written, not adding a script, and nothing in the
  record says the current arrangement has failed.
- **The network guard's chokepoint is `urllib.request.urlopen` only.** That works
  because no other HTTP client is in the lockfile's reach. A future dependency
  bringing its own transport would not be caught, and the fixture would need
  extending. Stated in `governance.md` §8.4 so it is not rediscovered as a
  surprise.
- **Coverage now runs in CI's pytest step**, which lengthens it. Measured at
  ~2m30s with `--cov` against ~2m without — one suite run, not two.
- **The four behavioural disciplines were not attempted.** They are unmechanisable
  in principle: each requires noticing a *premise* is wrong rather than checking a
  rule is met.

### Enforcement status after this change

| Status | Disciplines |
|---|---|
| **Enforced** | 8.1, 8.2, 8.4 |
| **Partial** | 8.5, 8.8 (form only) |
| **Behavioural** | 8.3, 8.6, 8.7, 8.9 |

Three of nine fully mechanical, up from two.

### Probes — every gate observed to fire

| Probe | Injected | Result |
|---|---|---|
| M1 | `continue-on-error: true` on the ruff job | BROKEN |
| M2 | `mypy --strict` run step gutted | BROKEN |
| M3 | `--collect-only` assertion removed | BROKEN |
| M4 | skip marker stripped from the anti-deployment guard | BROKEN |
| M5 | tenth import contract with no mutation case | BROKEN |
| M6 | maturin action removed | BROKEN |
| **M7a** | coverage-floor gate removed from CI | BROKEN |
| **M7b** | `money.py` reported at 91.4% against a 100% floor | BROKEN |
| **M8** | root network guard removed from `tests/conftest.py` | BROKEN |
| **M9** | reversal cost stated as `significant` | BROKEN |

None is UNVERIFIED. All ten were injected into the real repository and reverted.

## Related

- [ADR-0018](0018-governance-model.md) — the model.
- [ADR-0019](0019-governance-cleanup-cross-links.md) — the audit that found these
  three gaps, and the precedent for filing a record rather than bypassing a check.
- [TIER-3-4-SHORTLIST.md](TIER-3-4-SHORTLIST.md) — corrected here; still seven
  records awaiting the Founder, unchanged by this ADR.
