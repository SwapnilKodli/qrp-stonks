# ADR-0029: Record of the M-GOV.1 ratification sitting

- **Status:** Accepted
- **Tier:** 4 (it records constitutional amendments to `governance.md`,
  `architecture.md` and `tech_stack.md`, and a standing governance ruling)
- **Reversal-Cost:** files=6, lines=UNMEASURED — MEASURED by file count over the
  sitting's own commit: `governance.md`, `architecture.md`, `tech_stack.md`, and
  three derived documents (`docs/adr/README.md`,
  `docs/adr/TIER-3-4-SHORTLIST.md`, `STONKS.md`). The line count is not taken
  because reversing a *sitting* is not a text operation: each decision below
  reverses on its own terms and at its own cost, and several — ADR-0024's
  Option C in particular — are cheap only until the code that depends on them is
  written. **The costs that matter are recorded on the individual records, not
  aggregated here**, and aggregating them would produce a number that describes
  nothing.
- **Date:** 2026-08-12
- **Milestone:** M-GOV.1
- **Signatory:** Founder (S. Kodli)

> Follows the precedent of [ADR-0022](0022-ratification-sitting-0012-0017.md):
> a sitting that decides several records gets one record of the sitting, so the
> act is auditable as an act rather than reconstructed from six status lines.

## Context

Ten records awaited a signature, three of them blocking scheduled work. The
backlog had grown across twelve hardening milestones during which **no feature
code was written**, and two of the ten — 0025 and 0026 — existed only because a
governance rule made a Tier 2 act impossible to record.

The Founder held the sitting on 2026-08-12 and decided all ten, issued one
general ruling, and added one standing constraint.

**The agent's role in this record is transcription.** Nothing below was decided
by Claude Code, and `governance.md` §7.2 forbids an agent ratifying a Tier 3–4
record. Where a decision selected an option, the option is named; where it
reversed a record's own recommendation, that is stated plainly rather than
smoothed over.

## Decisions

### Ratified as filed

| ADR | Decision |
|---|---|
| **0006** | `qrp/config/` holds configuration *code*; root `config/` holds configuration *data*. |
| **0008** | Ports declared in `qrp/core`; implementations in adapters. The standing pattern for every future port. |
| **0009** | Stdlib frozen dataclasses in `qrp/core`; Pydantic at the boundaries. |

Each stands as authored. No option was offered and none was chosen.

### Ratified with an option selected

**ADR-0024 — Option C.** The cap invariant becomes a **frozen value object in
`qrp/core`**, reachable by both `portfolio` and `risk` because both already
depend inward on `core`. **The applier is `risk`.** This resolves the
`architecture.md` §4.9 / §9.2 collision in favour of §9.2's pre-trade row, and
keeps sizing inside the module holding the veto — `governance.md` §9's
non-delegable red line. `SizedIntent` therefore originates in `risk`; what it
contains is M6.1b's question, not this sitting's.

**Unblocks M6.1b, and P7.**

**ADR-0021 — accepted with two riders.** `architecture.md` §20 is amended: the
as-of projection is **SQL**, and Apache AGE is installed as an exploration tool
and is **not load-bearing**. `tech_stack.md` §3.12 moves with it. The measured
basis is recorded in both: a 2-hop as-of traversal took **0.95 ms** via recursive
CTE at 100k nodes / 1M edges, against AGE's **39.27 ms** at one-hundredth that
scale.

**Unblocks M3.3**, whose infrastructure M3.0 has already built.

### Ratified by directing the alternative

**ADR-0013 — the guard moves.** The record recommended that the leakage guard
stay in `qrp/data/validation/leakage.py` and rejected a shared top-level package
as *"an abstraction built for later… added before a second consumer outside
`qrp.data` exists."*

**The Founder directed the alternative, on the record's own test.** That test has
since been met: `strategies` (M5.1), `portfolio` (M6.1a) and P8's validation
package are three consumers outside `qrp.data`, and the first two each worked
around the guard's unreachability by passing the knowability column name in as a
parameter — the same unblessed pattern twice.

**ADR-0013's Decision section was not rewritten.** A ratification records assent
or direction; editing the argument afterwards to agree with the outcome would
destroy the evidence that the record's own condition is what decided it.

**Unblocks P12**, and creates work: the package's name, its layer position under
contract 5's `exhaustive` order, and the `.importlinter` amendment it needs are
**not decided here.**

## Ruling G1 — direction governs, not file class

Recorded in full at `governance.md` §4.2.1.

Three classifications could disagree about one change: §4.2's **subject matter**,
§8.10's **direction**, and `BOUNDARY_FILES`' **file class**. Nothing said which
won, and the answer assumed in practice — file class — produced a real deadlock.

**A change that strictly strengthens a gate, or corrects a constitution's
statement of fact to match measured reality, is Tier 2 and self-accepts —
provided the strengthening is demonstrated.** The demonstration standard is the
one this repository already uses: **observed to fail on the input it newly
catches, and observed to pass on a negative control.** Both halves. An
undemonstrated change does not qualify whatever its direction.

**Weakening remains Tier 4.** §8.10 is untouched, `BOUNDARY_FILES` was not
narrowed, and G1 does not delegate constitutional amendment to any agent — this
amendment is itself Founder-directed, and says so in its own text.

### What G1 disposed of

| ADR | Effect |
|---|---|
| **0025** | **Resolved.** The collision it identified is dissolved rather than decided. `tech_stack.md` §3.9 now names SciPy. |
| **0026** | **Held.** The 8.5 row does **not** move to Enforced — see below. |
| **0027** | **Delegable on demonstration.** Widening `refuse_network` is now Tier 2; option (b), narrowing §8.4's stated guarantee, stays Tier 4. |
| **0028** | **Delegable on demonstration.** Options (a) and (c) are now Tier 2; option (b) needs an `.importlinter` amendment and stays Tier 3. |

**Neither 0027 nor 0028 was implemented at this sitting.** Both are now awaiting
work rather than a signature, and the demonstration standard applies to each.

## Schema Option B

**A ratified architecture section does not authorise its schema.** Recorded at
`governance.md` §4.2.2 as a clarification of the existing *"any schema is Tier 3
regardless of LOC"* rule.

Accepting ADR-0021 does **not** authorise `edgelog.kg_edge_events`. The precedent
is **ADR-0012**, which authorised `schema_version` **by name** — which is exactly
why M3.0 built the migration ledger and no domain schema.

**M3.3 therefore carries an unwritten prerequisite record.** It is not authored
here: it belongs with the milestone that designs the table.

## What did not happen

**No CI run.** The sitting's first phase was to push `main` to a git remote and
obtain the first CI run in the project's history. **The push did not complete** —
no credential for the target account exists on this machine in a form a
non-interactive shell can use. The count of CI runs remains **zero**, `roadmap.md`
M0.1's *"CI < 10 min cold"* criterion remains **unmeasured on real CI hardware**,
and ADR-0026 is held for that reason.

**No implementation of anything ratified.** No sizing type, no guard move, no
`.importlinter` amendment, no edge-log schema. Each is its own session.

## Consequences

**Unblocked:** M3.3 (0021) · M6.1b and P7 (0024) · P12 (0013).

**Created:** the leakage package's placement and its contract amendment; the
edge-log schema record; the demonstrations 0027 and 0028 now need; and — via
[ADR-0030](0030-zero-expenditure-until-profitability.md) — the licensing question
recorded as [ADR-0003](0003-arcticdb-production-licensing.md).

**Records still open after this sitting: three.** 0026 (awaiting a CI run), 0027
and 0028 (awaiting demonstrations), plus the newly-filed 0003 (awaiting
research). None blocks a scheduled milestone.
