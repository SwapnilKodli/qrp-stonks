# governance.md — The Constitutional Authority of the Quantitative Research Platform (QRP)

> This document answers one question: **who decides what, and what must be proved
> before a decision takes effect.** `contributing.md` answers a different one —
> *how do I make a well-formed change*. Conflating them is what produced an
> engineering handbook impersonating a firm's org chart, and it is why this file
> exists separately.
>
> This document is itself **Tier 4**. Amending it requires an ADR and Founder
> ratification (§11).

Adopted by [ADR-0018](docs/adr/0018-governance-model.md). The evidence base is
[`docs/governance-review.md`](docs/governance-review.md); this file is the
operative rule, that file is the argument for it.

---

## 1. Purpose and Scope

This document governs:

- who holds authority over each class of decision (§5);
- what tier a change falls into and what that tier requires (§4);
- how effective challenge is preserved without organizational separation (§6);
- the ADR lifecycle (§7);
- the standing verification disciplines that constitute the safety case (§8);
- the two non-delegable production-safety red lines (§9);
- the tripwires that signal governance has gone too loose (§10).

It does **not** govern coding standards, testing policy, git workflow, PR
mechanics, review checklists, performance policy, or observability. Those remain
in `contributing.md`, which this document supersedes only on the subjects listed
above.

**Precedence.** `skill.md` and `architecture.md` invariants outrank this
document. Where this document and `contributing.md` disagree on authority, ADR
lifecycle, or verification discipline, **this document wins**. Where they
disagree on anything else, `contributing.md` wins.

---

## 2. The Team and Its Roles

There is **one human**. Every authority the previous model named separately —
Architecture Authority, Research Authority, Engineering Authority, Documentation
Authority, Principal Engineer, module owner — is the same person. This document
states that plainly rather than preserving a separation that does not exist.

| Role | Who | Scope |
|---|---|---|
| **Founder** | the human | Final accountability for everything. Sole signatory on the two non-delegable red lines (§9). Ratifies Tier 3 and Tier 4. |
| **Claude Chat** | supervising agent | Architecture, research supervision, engineering management, ADR drafting, adversarial review of Claude Code's diffs. |
| **Claude Code** | implementation agent | Implementation, tests, docs, empirical probes, adversarial review of Claude Chat's specifications. |

A control that appears to provide separation of duties but does not is **worse
than none**, because it invites reliance on a safeguard that is not there. The
tri-Authority ceremony was such a control; §6 replaces it with three review
*lenses* and a mandatory cross-role challenge, which are real.

---

## 3. Governing Principle

> **Rigor lives in verification discipline imposed on the agent, not in
> human-approval ceremony. Gate on irreversibility and measured reversal cost,
> not on decision category. Preserve effective challenge; discard organizational
> separation.**

Three lines of evidence support this, and they agree.

**The project's own record is the strongest.** Every real defect this repository
has caught was caught by a verification rule imposed on the agent — not by an
approval gate. §8 lists nine such disciplines and names the defect each one
caught. Over the same period, twelve ADRs were filed and exactly one was
`Accepted`: the approval layer produced a 0% completion rate, three ADRs that
eventually blocked scheduled work, and a dedicated meta-task commissioned purely
to discharge governance debt. A checkpoint that is never exercised is not a
safeguard; it is latency with a ceremony attached.

**The external evidence agrees.** DORA's *Accelerate State of DevOps 2019* found
that external change-approval bodies negatively affect delivery performance —
respondents were 2.6× more likely to be low performers — with no evidence of
lower change-fail rates. Anthropic's own telemetry reports users approved roughly
93% of Claude Code permission prompts, with attention degrading as prompts
accumulate: approval at scale becomes reflex.

**The regulatory analogy licenses the trade.** SR 26-2 (issued 17 Apr 2026,
superseding SR 11-7) reorients model-risk management from calendar-driven uniform
validation toward **proportional, materiality-based** oversight, while preserving
*effective challenge*. Independence is a means; the end is critical analysis by an
informed party who can identify limitations. Applied here **by analogy, not by
regulatory obligation** — see the caveats in `docs/governance-review.md`.

**Two-way and one-way doors.** Most decisions are reversible and should be made
fast; a few are not and deserve deliberation. The project's own empirical
correction to that framing is that decision *category* is a poor proxy for
reversibility and *measurement* is the fix: ADR-0004 was gated as expensive and
measured at **8 lines across 5 files**, while its own text claimed 298 import
sites — an overstatement of roughly 37×.

---

## 4. Decision Tiers

Four tiers keyed to reversibility and blast radius, not job title.

```mermaid
flowchart TD
    A[Any change proposed] --> B{"Touches a skill.md axiom, a scientific<br/>guarantee, production safety, or<br/>live-capital deployment?"}
    B -- Yes --> T4["<b>TIER 4 — CONSTITUTIONAL / SAFETY</b><br/>Founder sign-off mandatory<br/>+ ADR + agent adversarial review"]
    B -- No --> C{"Changes an architectural boundary:<br/>module tree, a Plane, a dependency<br/>contract, or a Primary/core technology?"}
    C -- Yes --> T3["<b>TIER 3 — STRUCTURAL</b><br/>Claude Chat drafts Proposed ADR;<br/>Founder ratifies;<br/>measured reversal cost required"]
    C -- No --> D{"Measured reversal cost over threshold,<br/>OR one-way door,<br/>OR affects risk / promotion / sizing?"}
    D -- Yes --> T3
    D -- No --> E{"Boundary-preserving but non-trivial:<br/>new Approved-tier dependency,<br/>cross-module refactor,<br/>new public interface?"}
    E -- Yes --> T2["<b>TIER 2 — ENGINEERING</b><br/>Claude Chat decides autonomously;<br/>Accepted ADR auto-filed;<br/>Founder notified, may veto post-hoc"]
    E -- No --> T1["<b>TIER 1 — IMPLEMENTATION</b><br/>Claude Code autonomous; no ADR;<br/>covered by standing verification gates"]
```

### 4.1 Tier definitions

**Tier 1 — Implementation.** Claude Code autonomous. No approval, no ADR.
Bug fixes, implementation details, tests, docstrings, internal refactors that
preserve public interfaces, performance improvements that preserve behaviour,
cleanup, formatting, naming, folder structure *within* a module, utility
functions, boilerplate.
*Boundary:* must pass every standing verification gate; must not change a public
interface, a dependency contract, or a `tech_stack.md` tier; must not touch
risk, promotion or sizing.

**Tier 2 — Engineering.** Claude Chat autonomous; `Accepted` ADR auto-filed at
authorship; Founder notified with a post-hoc veto.
New Approved-Alternative-tier dependency, small dependency version bumps,
cross-module refactors that preserve boundaries, new internal public interfaces,
choice among approved options, architecture-*preserving* improvements.

**Tier 3 — Structural.** Claude Chat drafts a `Proposed` ADR; **Founder
ratifies** before code depends on it. The ADR must carry a *measured* — not
estimated — reversal cost.
Any change to the module tree, a Plane boundary, an import-linter dependency
contract, stored-data schema, `as_of` semantics, or promotion of a technology to
or from Primary.

**Tier 4 — Constitutional / Safety.** Founder sign-off mandatory and
**non-delegable**.
Amendments to `skill.md`, to `architecture.md` invariants (`asof ≡ decision_ts`),
or to this document; anything touching production safety, the risk veto,
position sizing, or deployment to live capital.

### 4.2 The gating test

A change escalates if **any** of the following holds:

1. **Irreversibility.** It is a one-way door: reversing it would require
   rewriting data already written to durable storage, would break a published
   external contract, or cannot be undone by `git revert` plus redeploy.
   → **Tier 3 minimum; Tier 4 if it touches §9.**
2. **Measured reversal cost above threshold.** The *measured* cost to reverse
   exceeds **> 50 changed lines OR > 5 files OR any schema / stored-data
   migration.** → **Tier 3.**
3. **Scientific-guarantee blast radius.** It could weaken a `skill.md`
   statistical guarantee — the t > 3.0 hurdle, Deflated Sharpe, PBO, CPCV, CVaR,
   HRP, fractional Kelly, or the point-in-time law. → **Tier 3 minimum.**
4. **Production-safety surface.** It touches the risk veto, promotion, sizing, or
   the self-modification prohibition. → **Tier 4.**

Two standing rules override any measurement:

- **A boundary change is never below Tier 3**, however few lines it touches.
- **Any schema or stored-data migration is Tier 3 regardless of LOC.** Durable
  data is the canonical one-way door.

The thresholds in (2) are **proposed defaults, not derived optima**. They are to
be tuned against this project's own reversal-cost measurements over the coming
phases, and the tuning is itself a Tier 4 act on this document.

#### 4.2.1 Direction governs, not file class — ruling G1

**Ratified 2026-08-12 by Founder (S. Kodli) at the M-GOV.1 sitting. Tier 4.**

Three classifications in this document can disagree about the same change: §4.2's
**subject matter**, §8.10's **direction** asymmetry, and `BOUNDARY_FILES`'
**file** classification. Until now nothing said which wins, and the answer that
had been assumed in practice — file class — produced a real deadlock: a Tier 2
dependency addition could not record itself in `tech_stack.md`, so ADR-0023 was
`Accepted`, scipy shipped, and §3.9 did not mention it. That is ADR-0025.

**The precedence is:**

1. **§4.2 clauses (1)–(4) and the two standing rules decide the tier** for any
   change that weakens, widens, or alters what is enforced. A boundary change is
   never below Tier 3; any schema is Tier 3.
2. **§8.10's asymmetry then applies in one direction only.** Weakening, skipping
   or removing a discipline is Tier 4 — that is unchanged and not negotiable.
3. **A change that strictly *strengthens* a gate, or corrects a constitution's
   statement of fact to match measured reality, is Tier 2 and self-accepts** —
   **provided the strengthening is demonstrated.** File class does not escalate
   it. `BOUNDARY_FILES` remains the mechanism that *detects* a boundary edit; it
   is not the thing that decides its tier.

**The demonstration standard**, which is the one this repository already uses and
not a new invention:

> The change is **observed to fail on the input it newly catches**, and
> **observed to pass on a negative control** that it must not catch.

Both halves are required. A rule with no negative control has twice been shipped
here and twice produced false positives, and a checker that flags everything gets
switched off — which strengthens nothing. **An undemonstrated change does not
qualify under this clause whatever its direction**, and falls back to (1).

A *correction of fact* is demonstrated by citing the measurement that makes the
old text false — not by asserting that it is.

**Why this amendment is itself permitted.** `governance.md` is a boundary file,
so under (1) amending it is Tier 3 minimum and under §7.2 no agent may ratify
that. This amendment is **Founder-directed**: the ruling and its text come from
the Founder at the M-GOV.1 sitting, and the agent's role was to record it. Ruling
G1 does not authorise an agent to amend this document on its own authority, and
nothing here should be read as delegating that. Recorded explicitly because a
future reader will ask, and because ADR-0025's whole finding was that an
unstated precedence gets assumed rather than checked.

**Precedent for (3):** ADR-0005 already treats *adding* the mutation gate as
Tier 2 and *removing* it as Tier 4. G1 generalises that asymmetry rather than
introducing it.

#### 4.2.2 A ratified architecture section does not authorise its schema

**Ratified 2026-08-12 by Founder (S. Kodli). Clarifies the standing rule above.**

*"Any schema or stored-data migration is Tier 3 regardless of LOC"* means what it
says even when the schema is **named inside an architecture section that has
itself been ratified**. Accepting the section accepts the design; it does not
accept the table.

**The precedent is ADR-0012**, which authorised `schema_version` **by name**.
`schema_version` is Tier-3-safe for that reason and no other, and M3.0 built the
migration ledger and no domain schema on exactly that reading.

**Applied consequence:** ratifying ADR-0021 does **not** authorise
`edgelog.kg_edge_events`. M3.3 carries an unwritten prerequisite record, which
belongs with the milestone that designs the table.

### 4.3 The three-lens checklist

Every ADR carries this checklist. It is what survives of the tri-Authority
ceremony: three real review *lenses* in place of three fictional *roles*.

- [ ] **Boundaries.** Does this preserve the module tree, the Five Planes, and
      the dependency contracts?
- [ ] **Scientific guarantee.** Does this threaten any `skill.md` statistical
      standard or the point-in-time law?
- [ ] **Maintainability.** Is this maintainable, tested, and reversible at
      acceptable *measured* cost?

**Any "no" or "unsure" escalates one tier.**

---

## 5. Ownership Map

Final human accountability rests with the Founder for everything. This table
defines who decides and **who may act without waiting**.

| Domain | Proposes / drafts | Challenges | Decides / owns | Founder sign-off? |
|---|---|---|---|---|
| **Research** (statistical standards, estimators) | Claude Chat | Claude Code, via investigation tasks and empirical probes | Founder, on Claude Chat's recommendation | Yes — `skill.md`-level guarantees |
| **Architecture** (module tree, Planes, dependency contracts) | Claude Chat | Claude Code adversarial review | Founder for boundary-*changing*; Claude Chat autonomous for boundary-*preserving* | Only if a boundary, Plane or contract changes |
| **Engineering** (patterns, libraries within a tier) | Claude Chat | Claude Code | Claude Chat, autonomous within `tech_stack.md` tiers | No, unless it changes a tier |
| **Implementation** (code, tests, refactors) | Claude Code | Automated gates + Claude Chat review | Claude Code autonomous | No |
| **Constitutional** (`skill.md`, `architecture.md` invariants, this document) | Claude Chat drafts an ADR | Claude Code adversarial review | Founder | **Yes — always** |
| **Technology selection** | Claude Chat recommends | Claude Code benchmarks | Claude Chat within Approved-Alternative; Founder to add or replace a Primary/core technology | Yes for Primary/core; no within Approved-Alternative |
| **Production safety** (self-modification law, risk veto, sizing) | — | — | Founder + automated gate; **never an AI alone** | **Yes — always, non-delegable** |
| **Deployment** (promotion to live capital) | Claude Chat prepares | Automated promotion gate + Claude Code | Founder | **Yes — always, non-delegable** |

### 5.1 Claude Code's hard boundary

| May decide independently (Tier 1) | Must escalate |
|---|---|
| Bug fixes shipped with a regression test | Anything changing a public interface or dependency contract |
| Implementation details and algorithms within a spec | Adding or replacing a dependency → Claude Chat, Tier 2 |
| Tests, fixtures, docstrings, documentation | Touching the risk veto, promotion or sizing → **Tier 4, Founder** |
| Internal refactors preserving interfaces | Any stored-data schema or `as_of` semantics change → Tier 3 |
| Performance improvements preserving behaviour | Any `skill.md` axiom or scientific guarantee → **Tier 4** |
| Cleanup, formatting, naming, intra-module layout | Weakening or skipping any standing verification gate → **never permitted** |
| Utility functions, boilerplate | Deployment or promotion to live capital → **never, non-delegable** |

---

## 6. Effective Challenge and Adversarial Review

Organizational separation is discarded; **effective challenge is not**.

**The mechanism.** For every Tier 2 or higher change, the role that did *not*
author it must produce a **written challenge**. Claude Code challenges Claude
Chat's specifications; Claude Chat reviews Claude Code's diffs in a **fresh
context**, seeing the diff and the criteria but not the reasoning that produced
them.

**Why this is legitimate here.** The record shows it works. Claude Code has
repeatedly and successfully challenged the architect's specifications: a wrong
point-in-time model, a wrong invariant on scheduled announcements, a cost
estimate overstated roughly 37×, and a `validate_schedule` / `validate_schema`
naming error carried into a milestone prompt. Independent *validation* survives
even where organizational *separation* does not, and SR 26-2's proportionality
doctrine explicitly licenses that trade.

**Where it fails — stated honestly.** Two AI roles instantiated from the same
model family are **not statistically independent**. A shared blind spot — a wrong
prior both inherit — will not be caught by having one review the other. This is a
real and unresolved limitation, not a solved problem. Three mitigations, none of
which is a proof:

1. The standing verification disciplines (§8) are **mechanical and
   model-independent**. A delimiter inversion is caught by a probe, not by
   judgement.
2. The Founder is the sole human circuit-breaker on the two red lines (§9).
3. `skill.md`'s prohibition on generative models making validation, promotion or
   disposal decisions is preserved **without exception**.

**No AI reviewer may discharge the four-eyes requirement on production-safety or
deployment decisions.** The evidence for AI-as-independent-reviewer is thin and
largely vendor-authored; SOC 2 CC8.1 change-management and financial
maker-checker norms still assume a human checker for the highest-risk changes,
and this model respects that.

**The four-eyes redesign.** For risk, promotion and sizing:
eye 1 = the author (either AI);
eye 2 = the other AI's mandatory written adversarial review;
**plus** a mechanical automated gate that must be *observed to fire* (§8.1);
**plus** the Founder's signature for the promotion or deployment act itself.
The human is retained exactly where the reversal cost is unbounded, and nowhere
else.

**Escalation** collapses from four rungs to two: **agent adversarial review →
Founder**. A contributor who believes a rule is wrong files an ADR proposing the
amendment. Rules change by evidence and argument, never by exception, and **no
rule is waived silently**.

---

## 7. ADR Lifecycle

**7.1 ADRs default to `Accepted` at authorship.** An ADR is a *record of a
decision*, not an *approval gate*; conflating the two is the root defect that
stranded ten records. Nygard's original formulation supports this — records are
numbered sequentially, never reused, never deleted, and are overturned by a
superseding record rather than by withholding acceptance. On a one-human team
there is no review body to move `Proposed` to `Accepted`, which is precisely why
ten sat stranded across roughly ten milestones.

*Gained:* decisions are recorded at the moment of reasoning; the backlog cannot
accumulate; the `§0 PRE-FLIGHT` restatement overhead disappears; reversibility is
preserved by the superseding mechanism.
*Lost:* the illusory sense that a human vetted each one. Given a 0% ratification
rate, nothing real.

**7.2 The narrow class that still requires `Proposed → Founder`** before code may
depend on it: **Tier 3** (boundary, Plane, contract, stored-data schema, `as_of`
semantics, Primary technology) and **Tier 4** (constitutional, safety). These are
the one-way doors. Everything else self-accepts.

**7.3 Granularity.** Apply the architecturally-significant test: expensive to
reverse, crosses a boundary, or constrains future decisions. **Do not** write
ADRs for Tier 1 items — folder structure, formatting, naming, utility functions,
boilerplate, minor refactors, small version bumps. Writing ADRs for these turns
a decision log into noise the team stops reading, which is how a real record gets
missed.

**7.4 The lifecycle.**

```mermaid
stateDiagram-v2
    [*] --> Accepted: Tier 1–2 (self-accepting at authorship)
    [*] --> Proposed: Tier 3–4 only
    Proposed --> Accepted: Founder ratifies (measured reversal cost recorded)
    Proposed --> Rejected: Founder declines
    Accepted --> Superseded: a later ADR reverses it (old record retained)
    Accepted --> Deprecated: no longer relevant
    Superseded --> [*]
    Deprecated --> [*]
    Rejected --> [*]
```

**7.5 Every ADR carries** the three-lens checklist (§4.3), its **tier**, and —
for Tier 3 and above — a **measured** reversal cost. An ADR with no negative
consequences has not been thought through.

**7.6 An ADR is never deleted.** Superseded records remain for the historical
account — the software-engineering mirror of `skill.md §22`, where negative
results and retired knowledge are preserved rather than discarded.

---

## 8. Standing Verification Disciplines

**This is the load-bearing section of this document.** These nine disciplines
caught **every** real defect in this repository's history. They were previously
scattered across milestone prompts, which made them fragile — a discipline that
lives in a prompt template can be silently dropped in a hurried session. They are
codified here as first-class, numbered and mandatory.

Each is stated with the defect it actually caught. Where a discipline's evidence
is a mechanism rather than a named incident, that is said plainly rather than
dressed up.

### 8.0 Which of these are actually enforced

Audited against the repository. **A discipline believed to be mechanical but
which is only convention is the same failure class as a contract reporting `KEPT`
while enforcing nothing** — so the status of each is stated here rather than left
to be inferred from the confident tone of the sections below.

Re-audited after ADR-0020, which closed the three gaps the ADR-0019 audit found.

| # | Discipline | Status | Mechanism |
|---|---|---|---|
| 8.1 | Prove-the-gate-fires | **Enforced** | `tests/architecture/test_contract_mutations.py` + `_mutation.py`; `test_gate_integrity.py::test_every_import_contract_has_a_mutation_case`; CI jobs 4b, 4c |
| 8.2 | Genuine 100% coverage on critical paths | **Enforced** | `scripts/check_critical_coverage.py` — nine per-path floors, every one pinned at a **measured** value, run as a blocking CI step. See the scope note in §8.2. |
| 8.3 | Verbatim self-verification | **Behavioural** | None possible. No mechanism can compel an agent to report real output rather than a claim. |
| 8.4 | Zero-network-calls | **Enforced, tree-wide** | `tests/conftest.py` — an `autouse` fixture patching `urllib.request.urlopen`, allowing loopback so local containers still work, lifted only for `@pytest.mark.live`. The real-host literal scan covers the whole `tests/` tree. |
| 8.5 | Fresh-clone Definition of Done | **Partial** | `scripts/verify_cold_clone.py` clones `HEAD` into a temporary directory and runs every gate in CI order; it is the first thing that has ever *observed* this repository building from cold. The row does **not** move to Enforced: the wording it replaces claimed the CI jobs proved this, and as of 2026-08-12 **no CI run has ever executed** — the workflow file was described, not run. ADR-0026 asks for the move and is held pending a green CI run. |
| 8.6 | Report conflicts, do not resolve them | **Behavioural** | None. |
| 8.7 | Verify, do not assume | **Behavioural** | None, though `docs/adr/README.md` is the designated source of truth for number allocation. |
| 8.8 | Measure, do not estimate | **Partial — form enforced, truth not** | Performance is mechanised (`pytest-benchmark`, `tests/core/test_benchmarks.py`). Reversal cost now requires a structured `Reversal-Cost: files=… lines=…` field on every Tier 3+ ADR, with `UNMEASURED` permitted only alongside a substantive reason. The check **cannot verify a number is true** — only that a countable claim was made instead of a rhetorical one. |
| 8.9 | Deliberate investigation tasks | **Behavioural** | None. |

**Three of nine are fully enforced (8.1, 8.2, 8.4); two are partial (8.5, 8.8);
four are purely behavioural (8.3, 8.6, 8.7, 8.9).**

### Why the remaining gaps stay open

**8.5** would need a DoD to be a machine-readable artifact before a check could
assert it is demonstrable. That is a change to how milestones are written, not a
script, and nothing in the record says the current arrangement has failed.

**8.8 cannot be fully closed by any check.** Verifying that a reversal cost is
*true* means performing the reversal. What the gate does instead is force a
countable claim: ADR-0004 asserted "298 imports" where the measured cost was 8
lines in 5 files, and while a structured field would not have caught the wrong
number, it would have made the claim checkable by someone — which is how the
truth was eventually found. **Enforcing form is not enforcing truth, and this
section will not pretend otherwise.**

**The behavioural four are unmechanisable in principle**, not merely unimplemented.
Each requires noticing that a *premise* is wrong rather than checking that a rule
is met: that ArcticDB's `as_of` means transaction time and not valid time, that a
cost estimate is out by 37×, that a prompt names a function which does not exist.
A check can compare a value to a threshold; it cannot notice that the wrong
question is being asked. These four caught the subtlest defects in the project's
record and they remain load-bearing and unenforceable at once — which is the
honest reason §6 keeps a human on the two red lines rather than trusting this
list to be self-executing.

### 8.1 Prove-the-gate-fires (deliberate-violation probe)

Every new gate must be **observed to fail on a known-bad input** before it is
trusted. A gate reporting `KEPT` is not evidence it enforces anything.

*Caught:* the import-linter delimiter inversion in P0 M0.1. In a `layers`
contract, `|` makes siblings **independent** and `:` makes them
**non-independent**. Using `:` where `|` was meant produced a silently permissive
contract that still reported `KEPT`. Two dependency contracts were enforcing
nothing while passing CI.
*Now standing as:* `tests/architecture/test_contract_mutations.py`, which injects
every forbidden edge from `architecture.md §3.2` and asserts the **named**
contract breaks. Adding a contract without a mutation case leaves it unverified.

### 8.2 Genuine 100% coverage on critical paths

Money arithmetic, enum branches, comparison and division paths carry no
uncovered lines. Coverage is a floor and a gap-finder everywhere else; on these
paths it is a requirement.

*Caught:* a `StrEnum`-is-`str` branch that was unreachable — the comparison could
never take the false arm, which meant the intended check was not being made.

*Enforcement — **mechanical**, via `scripts/check_critical_coverage.py` as a
blocking CI step (ADR-0020).*

Nine per-path floors, **not** a repository-wide number. A blanket `fail_under`
would pressure contributors toward assertion-free tests that execute lines
without checking anything, which `contributing.md` §17 already rejects: coverage
is a floor and a gap-finder, never a KPI. Each floor cites the prior commitment
it enforces — ADR-0009 and ADR-0010 for the kernel, ADR-0015 for the transport,
`docs/data_cleaning.md` for validation and cleaning — and a floor with no stated
source fails its own meta-test.

**Every floor is pinned at a measured value.** Eight sit at 100%.
`qrp/intelligence/filings/client.py` sits at **98%**, and that number is the
honest one: its only uncovered lines are the live `urllib` transport, which §8.4
forbids the default suite from exercising. **The two disciplines are in genuine
tension there** — reaching 100% would require either a real network call or a
fake that proves nothing about the real transport — so the floor records the
tension rather than resolving it by pretending. Raising it was declined; lowering
any floor is a Tier 4 act under §8.10.

### 8.3 Verbatim self-verification

Report the **actual output** of the command, not a claim that it passed. An
estimate presented as a measurement is a fabrication.

*Caught:* the EDGAR token-bucket rate limiter. It reset the balance to zero
instead of consuming unconditionally, so every request past the burst earned a
free refill; 20 requests completed in 0.5 s against a **legally binding 10 req/s
SEC ceiling**. The unit test passed. Reading the actual timing output did not.

### 8.4 Zero-network-calls gate

No real-host literal appears in the default test suite, and nothing in it reaches
an external endpoint. Anything that must is quarantined behind the `live` pytest
marker and excluded by default.

*Caught:* recorded twice in the project record. The EDGAR and news clients are
exercised entirely against local fixtures, so the default suite cannot breach a
third party's rate limit or leak a User-Agent.

*Enforcement — **mechanical and tree-wide** (ADR-0020).* An `autouse` fixture in
the root `tests/conftest.py` patches `urllib.request.urlopen`, so every suite
inherits it by default rather than by someone remembering. This is the guard's
third widening — `filings` → `intelligence` (M3.2) → the tree — and the ADR-0019
audit is what caught that its scope still lagged its own heading.

**Scoped by destination, not by an exemption list.** Loopback is allowed, because
MinIO and Redpanda are local containers rather than third parties, and because a
named-fixture allowlist rots: it needs editing every time a container test is
added, and the edit that is forgotten is silent. A destination rule needs no
maintenance and still refuses every real host. Lifted entirely for
`@pytest.mark.live`, which is itself skipped unless its own flag is set.

The real-host literal scan in `tests/intelligence/test_access_compliance.py` now
covers the whole `tests/` tree for the same reason — a scan bounded to the one
package that happens to own the deny-list leaves every other suite free to
hardcode a live endpoint.

**Its stated bound:** `urllib.request.urlopen` is the chokepoint only because no
other HTTP client is in the lockfile's reach. A future dependency bringing its
own transport would not be caught, and this fixture would need extending.

### 8.5 Fresh-clone Definition of Done

A DoD must be demonstrable end-to-end **from a clean checkout**, not from the
working tree that happens to be warm.

*Caught:* the Phase-0 DoD had never been demonstrable — it passed only against
accumulated local state.

*Enforcement — **partial**.* Every CI job runs `actions/checkout` followed by
`uv sync --locked`, so the **test suite** is continuously proved from a clean
checkout against a locked environment. That a particular milestone's **DoD** is
demonstrable end-to-end is not asserted by anything; it remains a claim the
session makes.

### 8.6 Report conflicts, do not resolve them

When two documents disagree, an interface is ambiguous, or a specification
contradicts an invariant: **surface it and stop.** Do not resolve it by
assumption. A resolved-by-assumption conflict is indistinguishable from a
correct implementation until capital is lost.

*Caught, three times:*
- ArcticDB's `as_of` is **transaction time, not valid time** — a silent
  look-ahead defect that passed every existing test.
- The risk-veto stranded-order edge in the order FSM, which became ADR-0010.
- The `validate_schedule` / `validate_schema` naming error carried into the M3.1
  prompt.

### 8.7 Verify, do not assume

Read the source of truth, not conversational memory. The ADR index, not
recollection, allocates the next number.

*Caught:* number allocation. `0003` is ArcticDB licensing, **not** the repository
layout, which is `0004`; `0003, 0007, 0011, 0014, 0016` are reserved and must
never be reused. Assuming from memory would have collided.

### 8.8 Measure, do not estimate

Reversal cost and performance claims are **measured**. An estimate is labelled as
an estimate, never presented as a measurement.

*Caught:*
- ADR-0004's own text claimed 298 import sites; the measured reversal cost was
  **8 lines across 5 files** — a `src/` move does not rename the package. An
  overstatement of roughly 37×, which had gated the decision as expensive.
- Apache AGE measured at **39.27 ms median** for a 2-hop traversal at 2k nodes /
  10k edges, against a plain SQL recursive CTE at **0.95 ms median** at 100k
  nodes / 1M edges — roughly 40× slower at one hundredth the scale.

*Enforcement — **form is mechanical; truth is not** (ADR-0020).*

Performance claims are fully mechanised: `pytest-benchmark` is wired and
`tests/core/test_benchmarks.py` runs in the suite.

Reversal cost is now **structurally** enforced. `scripts/check_tier_gating.py`
requires every Tier 3+ ADR to carry a field of the form

```
- **Reversal-Cost:** files=<int|UNMEASURED>, lines=<int|UNMEASURED> — <reason>
```

with a substantive reason mandatory whenever either value is `UNMEASURED`, and
with hand-waves (`significant`, `substantial`, `every import`, `TBD`) rejected by
name.

**Be precise about what that buys.** The check cannot verify a number is *true* —
nothing short of performing the reversal could. It verifies that a **countable
claim** was made instead of a rhetorical one. ADR-0004 asserted "298 imports"
against a measured 8 lines in 5 files; a structured field would not have caught
the wrong number, but it would have made the claim checkable, and being checkable
is how the truth was eventually found. **Enforcing form is not enforcing truth.**

Of the nine Tier 3+ records, three carry measured costs (0017, 0018, 0019), two
carry measured *file* counts with lines outstanding (0006, 0009), and four are
explicitly `UNMEASURED` with a stated reason (0008, 0010, 0012, 0013) — mostly
because the decision itself is unmade, so there is no change to cost yet.

### 8.9 Deliberate investigation tasks

When a constitutional collision appears, commission an empirical probe to
dissolve it with evidence rather than arguing it out on priors. Spikes are
throwaway and provably so: they run in disposable environments, are deleted, and
`pyproject.toml` and `uv.lock` are verified byte-identical afterwards.

*Caught:* the ADR-0012 brief reported that no published image carries PostgreSQL
17 with both AGE and pgvector. The probe commissioned for ADR-0017 found the
finding held at the *image* level and dissolved at the *package* level — both are
PGDG apt packages for PG17, making the "custom image" a **two-line Dockerfile**
rather than a source build, and requiring no constitutional amendment at all.

### 8.10 These disciplines are not waivable

They are **mechanical and model-independent**, which is exactly why they — and
not human judgement or AI cross-review — are the backbone of the safety case.
Weakening, skipping or removing one is never a Tier 1 or Tier 2 act; it is
Tier 4, and §10 treats an unexplained removal as a tripwire.

---

## 9. Production-Safety Red Lines

Two classes of decision are **non-delegable to any AI, under any tier, under any
circumstance**. They are the narrow class where effective challenge genuinely
requires a human, because a silent bug loses money invisibly and the reversal
cost is unbounded.

1. **Production safety** — the self-modification prohibition, the risk veto, and
   position sizing.
2. **Deployment to live capital** — promotion of a model or strategy to trade.

### 9.1 The `skill.md` axioms, restated verbatim as hard constraints

> **The production system never modifies itself directly.**

> **Generative models may propose but never dispose.**

These are **unchanged and unamendable below Tier 4**. This document reaffirms
them; it does not soften, reinterpret, or scope them.

### 9.2 What follows from them

- **No LLM** sits in validation, promotion, sizing, or the risk veto.
- **Every order path traverses the Risk Engine.** The veto must always be able to
  say no.
- **`evaluation`, `learning` and `research_memory` are import-isolated** from
  `strategies`, `risk`, `execution`, `live` and `paper`. No code in those
  packages writes an MLflow registry alias.
- **No path may exist** by which Claude Chat or Claude Code alone promotes a
  model, sizes a position, overrides the risk veto, or deploys to live capital.
  Creating one is not a permitted act of any tier.

### 9.3 The standing gates that enforce this

Two gates in `CLAUDE.md`'s enforcement list guard these lines. Both were
**skipped-but-collected** until their code existed, and both are now live:

- the **anti-deployment test** — no `evaluation` / `learning` / `research_memory`
  code writes a registry alias (**activated at M12.A U3**);
- the **no-order-bypasses-Risk test** — every order path traverses the Risk
  Engine (**activated at P8.1c**).

Their existence *before* the code they guard is the point. **They must stay
collected. Deleting either is a §10 tripwire, not a cleanup.**

---

## 10. Tripwires and Failure Modes

This platform trades real capital; loosening governance has asymmetric downside.
Each row is a concrete, observable signal that the model has failed — not a
worry, a detector.

| Failure mode | Tripwire (observable) | Response |
|---|---|---|
| **Autonomy creep** — Tier 1–2 silently absorbs Tier 3 | A module-tree, dependency-contract, schema or `as_of` change ships with no linked Tier 3 ADR; an `.importlinter` diff appears in a Tier 1 change | **CI auto-fail**: any diff touching a boundary file without a linked Tier 3+ ADR blocks the merge (§10.1) |
| **Verification-gate erosion** — the 93%-approval-fatigue analogue | A gate is skipped, disabled, made non-blocking, or its deliberate-violation probe is removed | **Gate-integrity meta-test**: CI verifies each gate still exists and still fires on its known-bad fixture (§10.1) |
| **Shared-model blind spot** defeats adversarial review | Both AI roles agree, and both are wrong, on a scientific guarantee | Founder spot-audits one random Tier 2 decision per phase; `skill.md` statistical gates stay mechanical, never judgement-based |
| **Self-accepting ADRs mask a one-way door** | An ADR filed `Accepted` as "reversible" turns out to have written durable data or broken an external contract | Reversal cost is **measured**, never estimated; schema and stored-data changes are auto-Tier 3 regardless of LOC (§4.2) |
| **Red line eroded "just this once"** | Any AI-only path to deployment, promotion, sizing, or self-modification appears in the tree | **Non-negotiable**: hard CI block plus Founder signature. `skill.md` axioms are unamendable below Tier 4 |
| **Small-batch discipline abandoned under AI velocity** | Median change size trends up across a phase; rework rate rises | Enforce the ≤ 400 LOC ceiling (target far smaller); track batch size as a first-class metric |

### 10.1 The two mechanical tripwires

The first two rows are the only ones that can be automated, and both are:

- **`tests/architecture/test_gate_integrity.py`** — asserts every standing gate
  is still present, still blocking, and still has a deliberate-violation probe.
- **`scripts/check_tier_gating.py`**, wired into CI — fails any change that
  touches a boundary file without a linked Tier 3+ ADR.

The remaining four rows require the Founder to look. They are recorded here so
that looking is a scheduled act rather than a hope.

### 10.2 The master tripwire

> **If a real defect ever reaches a state where only a human-approval gate — not
> a verification discipline — could have caught it, that is evidence the
> verification layer has a hole. Fix the *gate*. Do not add back approval
> ceremony.**
>
> **Conversely: if either non-delegable red line (§9) is ever crossed by an AI
> acting alone, governance has failed at its one irreducible job and work must
> halt.**

### 10.3 What would change this model

- A defect escapes that *only* a human-approval gate could have caught →
  reintroduce a targeted approval gate **for that specific surface**, not blanket
  ceremony.
- ADR self-acceptance produces an unrecoverable one-way door → tighten the
  auto-Tier-3 triggers: lower the LOC and file thresholds, widen the
  durable-data definition.
- Adversarial AI review demonstrably misses a class of error **twice** →
  escalate that class to mandatory Founder review.

---

## 11. Amending This Document

This document is **Tier 4**. Amending it requires:

1. an ADR, drafted `Proposed`, carrying the three-lens checklist (§4.3) and a
   measured reversal cost;
2. adversarial review by the role that did not draft it (§6);
3. **Founder ratification.** No AI may amend this document, and no AI may ratify
   an amendment to it.

The `skill.md` axioms restated in §9.1 are not amendable *through* this document
at all — amending them is an amendment to `skill.md`, which is itself Tier 4 and
requires the same Founder signature.

### 11.1 A standing note on this file's name

**This file is `governance.md`, lowercase, at the repository root.** There is no
`governance.md`, and one must never be created.

Every constitution here is lowercase on disk — `skill.md`, `architecture.md`,
`roadmap.md`, `contributing.md`, `tech_stack.md` — while prose cites them in
uppercase per `CLAUDE.md`'s citation convention. So `governance.md §8` in running
text is correct and intended; a **Markdown link** to `governance.md` is not, and
will 404 on any case-sensitive host even though it resolves on Windows and macOS.
Two such links shipped in `contributing.md` and had to be repaired.

The hazard is worse than a broken link. The primary development environment is
Windows, whose filesystem is case-insensitive: writing `governance.md` there does
not create a second file, it **silently overwrites this one**. That very nearly
destroyed a 37,232-byte review document during the restructure, which is why the
review now lives at [`docs/governance-review.md`](docs/governance-review.md)
rather than at the root.

**Rule:** cite as `governance.md`, link as `governance.md`, and never create a
case variant of either.

**Unresolved, and to be watched rather than declared solved:** independent
validation via two same-model-family agents is weaker than human organizational
separation. This model's wager is that mechanical verification plus a human on
the two irreducible red lines dominates a fictional separation that produced a 0%
ratification rate. The record supports the wager. It does not prove it in
perpetuity.
