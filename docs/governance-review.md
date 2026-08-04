# Governance Review & Redesign — Quantitative Research Platform (QRP)

*Architecture review and governance redesign. No file modifications are proposed as executable changes; every "edit" below is a specification for a future change, not the change itself, per the instruction: "Do not make any modifications yet."*

## TL;DR
- **The current governance model is miscalibrated to the team it governs.** Its verification disciplines are excellent and must be kept and strengthened; its human-approval ceremony (tri-Authority sign-off, ADR ratification, four-eyes, CODEOWNERS, PR-review SLAs) is dead weight — a 0% ratification rate over 15 milestones proves the approval layer is a queue, not a control. Replace category-based approval with **reversal-cost/irreversibility-based gating**, make ADRs **`Accepted`-at-authorship**, and preserve *effective challenge* through structured adversarial review between Claude Chat and Claude Code.
- **Create a new `GOVERNANCE.md`** as the single constitutional-authority document (who decides what, the decision tiers, the ADR lifecycle, the standing verification disciplines). Strip `CONTRIBUTING.md` back to a mechanical engineering handbook. This split is load-bearing, not cosmetic.
- **The empirical record is decisive and generalizable.** DORA's *Accelerate State of DevOps 2019* found that formal external-approval processes (a CAB or senior manager) have a negative impact on delivery performance, with survey respondents 2.6× more likely to be low performers, and no evidence of lower change-fail rates. Anthropic's own engineering telemetry ("How we contain Claude across products") reports users approved *roughly 93% of permission prompts*, with attention degrading as prompts accumulate. Both point the same way — **rigor belongs in verification, not in approval theatre.**

## Key Findings

1. **The approval layer has a 0% completion rate and is actively generating debt.** Ten of twelve ADRs sat `Proposed` across ~ten milestones; three eventually blocked scheduled work; a dedicated "Ratification Brief" meta-task and two further investigations had to be commissioned purely to discharge governance debt. This is not an execution failure by the Founder — it is a *design* failure. A checkpoint that is never exercised is not a safeguard; it is latency with a ceremony attached.

2. **Every real defect was caught by a verification rule imposed on the agent, not by a human-approval gate.** The deliberate-violation probe caught a silent import-linter delimiter inversion (`:` vs `|`) that left two dependency contracts reporting KEPT while enforcing nothing; verbatim self-verification caught a token-bucket limiter shipping 20 requests in 0.5s against a legally-binding 10/s SEC EDGAR ceiling; "report conflicts, don't resolve them" surfaced that ArcticDB `as_of` is transaction-time not valid-time — a silent look-ahead defect that passed every existing test. This is the single most important structural fact in the review and it dictates the redesign.

3. **The external evidence base agrees with the internal record.** DORA's *Accelerate State of DevOps 2019* found external change-approval bodies negatively affect delivery performance (respondents 2.6× more likely to be low performers) with no evidence of lower change-fail rates; the underlying *Accelerate* research (Forsgren, Humble, Kim, 2018) states external approvals were "negatively correlated with lead time, deployment frequency, and restore time, and had no correlation with change fail rate" and are "worse than having no change approval process at all." Anthropic found users approved roughly 93% of Claude Code permission prompts and that approval fatigue degrades supervision. SR 26-2 (issued April 17, 2026, superseding SR 11-7) reorients model-risk management from calendar-driven, uniform validation to **proportional, materiality-based** oversight while preserving *effective challenge*.

4. **"Effective challenge" is the one thing worth protecting at all costs — and the record proves the AI roles already deliver it.** The agent repeatedly and successfully challenged the architect's specifications (wrong point-in-time model, wrong invariant on scheduled announcements, a cost estimate overstated ~37×, a `validate_schedule`/`validate_schema` naming error). Independent *validation* survives; organizational *separation* does not, and SR 26-2's proportionality doctrine explicitly licenses that trade.

5. **Category-based gating mis-prioritized risk in this project's own history.** An ADR gated as high-cost turned out to cost 8 lines in 5 files; the genuinely expensive change was rising silently at 9 import sites. This maps directly to Bezos's 2015 Amazon shareholder-letter framing — "Some decisions are consequential and irreversible or nearly irreversible – one-way doors... But most decisions aren't like that – they are changeable, reversible – they're two-way doors" — with the project's own empirical correction that *measured* reversal cost, not decision *category*, is the reliable trigger.

## Details

### 1. Critique of the Current Governance Model

The current model was written, in its authors' own framing, as "the internal engineering handbook of an elite quantitative research firm." It is a high-quality artifact aimed at the wrong target. The critique below is deliberately unsparing, including where the work was clearly done with care.

**1.1 The three Authorities are one person wearing three hats.** `CONTRIBUTING.md` §2.1 names Architecture, Research, and Engineering as separate Authorities, and §2.4 requires tri-Authority sign-off for constitutional amendments. With a Founder + two AI roles, this separation is fictional. The *ceremony* is real; the *independence* it is supposed to encode is not. This is not harmless — a control that appears to provide separation of duties but does not is worse than an honest acknowledgement that one human holds final authority, because it invites the reviewer to trust a safeguard that isn't there. This is precisely the failure DORA warns of and the SR 11-7 → SR 26-2 lineage guards against: effective challenge requires *objective, informed parties who can identify limitations*; a single person cannot be organizationally independent of themselves.

**1.2 The ratification process is a queue mislabeled as governance.** Twelve ADRs filed, exactly one `Accepted` (the baseline), ten stranded `Proposed`, three eventually blocking scheduled work. The Founder ratified nothing across 15 milestones. Under DORA's evidence this is entirely predictable: heavyweight external approval doesn't improve stability, it just accumulates latency. The `§0 PRE-FLIGHT` sections that grew in every milestone prompt to restate the unratified backlog are the compounding interest on that debt.

**1.3 The dead-letter provisions.** The following `CONTRIBUTING.md` provisions have no referent in a one-human/two-AI team and should be cut or rewritten:
- **CODEOWNERS mapped to the module tree** — there is exactly one owner. CODEOWNERS can survive only as a *machine-readable review-router that assigns Claude Chat as mandatory reviewer*, which is a different mechanism with a different justification.
- **PR size ≤400 LOC** — keep, but re-found it: the justification is not review-queue fairness, it is DORA's small-batch finding, which becomes *more* important under AI-assisted development. DORA's *2024* report found a 25% increase in AI adoption associated with an estimated 1.5% decrease in delivery throughput and a 7.2% decrease in delivery stability, driven substantially by larger batch sizes as AI inflates change volume.
- **Review response within one business day** — a human-SLA fiction; the reviewer is an AI available on demand. Delete.
- **Four-eyes for risk/promotion/sizing** — cannot be discharged by a second human. Must be redesigned (see §3.3); the second "pair of eyes" becomes an AI adversarial-review pass *plus* an automated gate, with the Founder as final signatory only for irreversible/production-safety items.
- **The reviewer → module-owner → Authority → Principal-Engineer escalation path** — four rungs, one person, two AIs. Collapse to a two-rung path: agent-adversarial-review → Founder.
- **"Two reviewers mandatory"** — impossible; redesign as agent-review + gate.

**1.4 What the current model gets right and must not lose.** The verification disciplines are the crown jewels and they are genuinely excellent — they caught every real defect. They are, however, *scattered across prompts* rather than codified as first-class governance, which makes them fragile: a discipline that lives in a prompt template can be silently dropped in a hurried session. This is the strongest argument for a dedicated governance document.

### 2. Redesigned Governance Model

The redesign rests on one empirically-grounded principle drawn directly from the project's own record:

> **Rigor lives in verification discipline imposed on the agent, not in human-approval ceremony. Gate on irreversibility and measured reversal cost, not on decision category. Preserve effective challenge; discard organizational separation.**

**2.1 Ownership map.** Final human accountability rests with the Founder for everything (there is no one else); the table below defines *who decides and who may act without waiting*.

| Domain | Proposes / Drafts | Challenges (effective challenge) | Decides / Owns | Founder sign-off required? |
|---|---|---|---|---|
| **Research decisions** (statistical standards, estimators) | Claude Chat (Head of Research) | Claude Code via investigation tasks + empirical probes | Founder, on Claude Chat recommendation | Yes — these are `skill.md`-level scientific guarantees |
| **Architecture decisions** (module tree, planes, dependency contracts) | Claude Chat (Chief Architect) | Claude Code adversarial review | Founder for boundary-changing; Claude Chat autonomous for boundary-*preserving* | Only if a boundary/plane/contract changes |
| **Engineering decisions** (patterns, libraries within a tier) | Claude Chat (Eng Manager) | Claude Code | Claude Chat autonomous within `TECH_STACK.md` tiers | No, unless it changes a tier |
| **Implementation** (code, tests, refactors) | Claude Code | Automated gates + Claude Chat review | Claude Code autonomous | No |
| **Constitutional changes** (`skill.md`, `ARCHITECTURE.md` invariants, `GOVERNANCE.md` itself) | Claude Chat drafts ADR | Claude Code adversarial review | Founder | **Yes — always** |
| **Technology selection** (core tech, new dependency) | Claude Chat recommends | Claude Code benchmarks/investigates | Claude Chat within Approved tier; Founder to add/replace a *Primary* or *core* tech | Yes for core/Primary changes; No within Approved-Alternative |
| **Production safety** (the "production system never modifies itself" law; risk veto; sizing) | — | — | Founder + automated gate; never an AI alone | **Yes — always, non-delegable** |
| **Deployment approval** (promotion to live capital) | Claude Chat prepares | Automated promotion gate + Claude Code | Founder | **Yes — always, non-delegable** |

The two non-negotiable red lines — **production safety** and **deployment to live capital** — are the narrow class where SR 26-2's *effective challenge* genuinely requires a human, because a silent bug loses money invisibly and the reversal cost is unbounded. `skill.md`'s axioms ("the production system never modifies itself"; "generative models may propose but never dispose") are correct and must be preserved verbatim as hard constraints, not softened.

**2.2 Decision tiers (the redesign, not the user's example).** Four tiers keyed to *reversibility and blast radius*, not job title:

```mermaid
flowchart TD
    A[Any change proposed] --> B{Touches skill.md axiom, a scientific guarantee,\nproduction safety, or live-capital deployment?}
    B -- Yes --> T4[TIER 4 — CONSTITUTIONAL / SAFETY\nFounder sign-off mandatory + ADR + agent adversarial review]
    B -- No --> C{Changes an architectural boundary:\nmodule tree, a Plane, a dependency contract,\nor a Primary/core technology?}
    C -- Yes --> T3[TIER 3 — STRUCTURAL\nClaude Chat drafts Accepted ADR; Founder ratifies;\nmeasured reversal cost required in ADR]
    C -- No --> D{Measured reversal cost > threshold\nOR one-way door OR affects risk/promotion/sizing?}
    D -- Yes --> T3
    D -- No --> E{Boundary-preserving but non-trivial:\nnew Approved-tier dependency, cross-module refactor,\nnew public interface?}
    E -- Yes --> T2[TIER 2 — ENGINEERING\nClaude Chat decides autonomously; Accepted ADR auto-filed;\nFounder notified, may veto post-hoc]
    E -- No --> T1[TIER 1 — IMPLEMENTATION\nClaude Code autonomous; no ADR;\ncovered by standing verification gates]
```

- **Tier 1 — Implementation (Claude Code autonomous, no approval, no ADR).** Bug fixes, implementation details, tests, docstrings, internal refactors that preserve public interfaces, performance improvements that preserve behavior, code cleanup, formatting, naming, folder structure within a module, logging-library *usage*, utility functions, boilerplate. Boundary: must pass all standing verification gates; must not change a public interface, a dependency contract, or a `TECH_STACK.md` tier; must not touch risk/promotion/sizing.
- **Tier 2 — Engineering (Claude Chat autonomous, `Accepted` ADR auto-filed, Founder notified with post-hoc veto).** New Approved-Alternative-tier dependency, small dependency version bumps, cross-module refactors preserving boundaries, new internal public interfaces, choice of logging library among approved options, architecture-*preserving* improvements.
- **Tier 3 — Structural (Claude Chat drafts, Founder ratifies, ADR mandatory with measured reversal cost).** Any change to the module tree, a Plane boundary, an import-linter dependency contract, or promotion of a technology to/from Primary. Requires the ADR to contain a *measured* (not estimated) reversal cost.
- **Tier 4 — Constitutional / Safety (Founder sign-off mandatory, non-delegable).** Amendments to `skill.md`, to `ARCHITECTURE.md` invariants (`asof ≡ decision_ts`), to `GOVERNANCE.md`; anything touching production safety, the risk veto, position sizing, or deployment to live capital.

**2.3 The gating criterion (the concrete test).** A change escalates a tier if **any** of the following is true:
1. **Irreversibility:** it is a one-way door — reversing it would require rewriting data written to durable storage, breaking a published external contract, or cannot be reverted by `git revert` + redeploy. This directly applies Bezos's 2015 doctrine that only genuine one-way doors warrant slow, deliberate treatment.
2. **Measured reversal cost > threshold:** the *measured* cost to reverse (lines touched, files touched, data migrated) exceeds a stated threshold — proposed default: **> 50 changed lines OR > 5 files OR any schema/stored-data migration.** The measurement, not an estimate, is authoritative; the ~37× overstatement in the record is the cautionary case.
3. **Scientific-guarantee blast radius:** it could weaken a `skill.md` statistical guarantee (t>3.0 hurdle, Deflated Sharpe, PBO, CPCV, CVaR, HRP, fractional Kelly, the point-in-time law).
4. **Production-safety surface:** it touches risk veto, promotion, sizing, or the self-modification prohibition.

Category (1) and (4) force Tier 4/3; (2) and (3) force Tier 3. Everything else is Tier 1–2. This operationalizes Bezos's insight — spend deliberation only on genuine one-way doors — with the project's own empirical correction that *category* is a poor proxy and *measurement* is the fix.

**2.4 Effective challenge without organizational separation.** SR 26-2's proportionality doctrine is the license: oversight scales to materiality, and independence is a means, not the end — the end is critical analysis by an informed party who can identify limitations. The redesign preserves this through a **mandatory adversarial-review pass**: for every Tier 2+ change, the role that did *not* author it must produce a written challenge (Claude Code challenges Claude Chat's specs; Claude Chat reviews Claude Code's diffs in a fresh context — a pattern Anthropic's own Claude Code guidance endorses, where "a reviewer running in a fresh subagent context sees only the diff and the criteria you give it, not the reasoning that produced it"). This is legitimate precisely because the record shows it *works* — the agent has repeatedly caught the architect's errors.

**Where it fails, stated honestly:** two AI roles instantiated from the same model family are not statistically independent; a shared blind spot (a wrong prior both inherit) will not be caught by having one review the other. This is a real and unresolved limitation. The mitigations are (a) the standing verification gates, which are *mechanical* and model-independent (a delimiter inversion is caught by a probe, not by judgment); (b) the Founder as the sole human circuit-breaker on the two non-delegable red lines; and (c) `skill.md`'s existing prohibition on generative models making validation/promotion/disposal decisions, which this redesign preserves without exception. **No AI reviewer may discharge the four-eyes requirement on production-safety or deployment decisions.** The evidence on AI-as-independent-reviewer is thin and mostly vendor opinion; SOC 2 CC8.1 change-management and financial maker-checker norms still assume a human checker for the highest-risk changes, and this redesign respects that.

**2.5 What replaces the tri-Authority ceremony.** Delete the ceremony; keep the three *questions* it usefully encoded, as a mandatory ADR checklist:
- [ ] **Boundaries:** Does this preserve the module tree, the Five Planes, and the dependency contracts? (Architecture question)
- [ ] **Scientific guarantee:** Does this threaten any `skill.md` statistical standard or the point-in-time law? (Research question)
- [ ] **Maintainability:** Is this maintainable, tested, and reversible at acceptable measured cost? (Engineering question)

Any "no" or "unsure" escalates one tier. This converts three fictional *roles* into three real *review lenses* — the useful content of the ceremony, minus the fiction of separation.

### 3. Decision Matrix — Authority Levels

**3.1 Claude Chat (CTO / Chief Architect / Head of Research / Eng Manager).**

| Function | Authority | Boundary / escalation trigger |
|---|---|---|
| Architecture enforcement | **Autonomous** to enforce; **Tier 3** to change a boundary | Any module-tree/Plane/contract change → Founder ratifies ADR |
| Roadmap enforcement | **Autonomous** | Re-sequencing milestones is autonomous; adding/deleting a *phase* → Founder |
| Code review (of Claude Code) | **Autonomous & mandatory** | Must produce written adversarial review for Tier 2+ |
| Technology recommendations | **Autonomous within Approved tier** | Add/replace Primary or core tech → Tier 4 (Founder) |
| ADR drafting | **Autonomous** — drafts as `Accepted` (Tier 1–2) or `Proposed→Founder` (Tier 3–4) | Tier 3–4 ADRs require Founder ratification before code depends on them |
| Research supervision | **Autonomous** to run/commission | Changing a statistical *standard* → Tier 4 (Founder) |
| QA / repository audits | **Autonomous & encouraged** | May file findings and Tier 1–2 fixes autonomously |
| Milestone planning | **Autonomous** | Constitution-touching milestones flagged Tier 4 |

**3.2 Claude Code (implementation engineer).**

| May decide independently (Tier 1) | Hard boundary — must escalate |
|---|---|
| Bug fixes with a regression test | Anything changing a public interface or dependency contract |
| Implementation details / algorithms within a spec | Adding/replacing a dependency (→ Claude Chat, Tier 2) |
| Writing tests, fixtures, docstrings, docs | Touching risk veto / promotion / sizing (→ Tier 4, Founder) |
| Internal refactors preserving interfaces | Any change to stored-data schema or `as_of` semantics (→ Tier 3) |
| Performance improvements preserving behavior | Any `skill.md` axiom or scientific guarantee (→ Tier 4) |
| Code cleanup, formatting, naming, folder layout | Weakening or skipping any standing verification gate (**never permitted**) |
| Utility functions, boilerplate | Deployment / promotion to live capital (**never — non-delegable**) |

**3.3 The four-eyes redesign.** For risk/promotion/sizing (`CONTRIBUTING.md`'s original four-eyes scope): eye 1 = author (either AI); eye 2 = the *other* AI's mandatory adversarial review; **plus** a mechanical automated gate that must be *observed to fire*; **plus** Founder signature for the promotion/deployment act itself. The human is retained exactly where the reversal cost is unbounded and nowhere else.

### 4. ADR Workflow Going Forward

**4.1 ADRs default to `Accepted` at authorship.** This is the central recommendation. Nygard's original 2011 essay ("Documenting Architecture Decisions") already supports it — ADRs are numbered sequentially and never reused, status runs from proposed to accepted and, when overturned, moves to deprecated or superseded with the old record never deleted; they capture decisions "that affect the structure, non-functional characteristics, dependencies, interfaces, or construction techniques" of the system. An ADR is a *record* of a decision, reversible later by a superseding ADR. On a solo/two-person project the `Proposed` status is **meaningless**: there is no review body to move it to `Accepted`, which is exactly why ten sat stranded. A decision record is *memory*, not an *approval gate*; conflating the two is the root defect.

- **Gained:** decisions are recorded at the moment of reasoning (Nygard's actual purpose), the backlog cannot accumulate, `§0 PRE-FLIGHT` overhead disappears, and reversibility is preserved by the superseding mechanism.
- **Lost:** the illusory sense that a human vetted each one. Given the 0% ratification rate, nothing real is lost.

**4.2 The narrow class that still requires `Proposed → Founder` before code depends on it:** Tier 3 (structural: boundary/Plane/contract/Primary-tech changes) and Tier 4 (constitutional/safety). These are the one-way doors. Everything else self-accepts.

**4.3 ADR granularity.** Apply the accepted literature test (Nygard's "architecturally significant"; expensive to reverse, crosses boundaries, or constrains future decisions). **Do not** write ADRs for Tier 1 items — folder structure, formatting, naming, utility functions, boilerplate, minor refactors, small dependency bumps, logging-library usage. Writing ADRs for these is the "trivial and cosmic without the load-bearing" anti-pattern that turns a decision log into noise the team stops trusting.

**4.4 The redesigned lifecycle.**

```mermaid
stateDiagram-v2
    [*] --> Accepted: Tier 1–2 (self-accepting at authorship)
    [*] --> Proposed: Tier 3–4 only
    Proposed --> Accepted: Founder ratifies (measured reversal cost recorded)
    Proposed --> Rejected: Founder declines
    Accepted --> Superseded: later ADR reverses it (old record retained, never deleted)
    Accepted --> Deprecated: no longer relevant
    Superseded --> [*]
    Deprecated --> [*]
    Rejected --> [*]
```

**4.5 Every ADR carries the three-lens checklist (§2.5) and, for Tier 3+, a *measured* reversal cost.**

### 5. Specific Document Edits Required (specification only — do not execute)

| Document | Section | Action | Rationale |
|---|---|---|---|
| **`GOVERNANCE.md`** | (new file) | **CREATE** | Single home for authority, tiers, ADR lifecycle, verification disciplines (§6 outline) |
| `CONTRIBUTING.md` | §2.1 (three Authorities) | **MOVE → `GOVERNANCE.md`**, rewrite as one Founder + two AI roles with three review *lenses* | The three-Authority separation is fictional |
| `CONTRIBUTING.md` | §2.3 (ADR lifecycle) | **MOVE → `GOVERNANCE.md`** and amend to `Accepted`-at-authorship default | Kills the queue |
| `CONTRIBUTING.md` | §2.4 (tri-Authority sign-off) | **DELETE**, replace with three-lens checklist + tier gating | Ceremony without separation |
| `CONTRIBUTING.md` | CODEOWNERS mandate | **REWRITE** as auto-router assigning Claude Chat as mandatory reviewer | One owner; keep the routing function only |
| `CONTRIBUTING.md` | PR size ≤400 LOC | **KEEP**, re-justify on DORA small-batch / AI-instability grounds | Correct rule, wrong original reason |
| `CONTRIBUTING.md` | 1-business-day review SLA | **DELETE** | AI reviewer is on-demand |
| `CONTRIBUTING.md` | Four-eyes for risk/promotion/sizing | **REWRITE** per §3.3 (agent adversarial review + gate + Founder signature) | Can't be two humans |
| `CONTRIBUTING.md` | 4-rung escalation path | **DELETE**, replace with 2-rung: agent-review → Founder | One person, two AIs |
| `CONTRIBUTING.md` | trunk-based dev, Conventional Commits | **KEEP** | Mechanical, sound, team-size-independent |
| `ARCHITECTURE.md` | CI gates section | **CROSS-LINK** to `GOVERNANCE.md` verification-disciplines section; elevate the disciplines to first-class | They caught every real defect; must not live only in prompts |
| `TECH_STACK.md` | ADR-required-for-core-tech rule | **KEEP**, cross-reference the tier model (Primary change = Tier 3/4; Approved-Alternative = Tier 2) | Aligns tech gating with the new tiers |
| `skill.md` | Axioms (self-modification; propose-not-dispose) | **NO CHANGE** — reaffirm verbatim as hard constraints | These are correct and non-negotiable |
| `ROADMAP.md` | `§0 PRE-FLIGHT` backlog restatement | **DELETE** the mechanism | Debt disappears once ADRs self-accept |

### 6. `GOVERNANCE.md` — Yes, and the Complete Outline

**Verdict: yes, create it.** Governance rules belong in **`GOVERNANCE.md`, not `CONTRIBUTING.md`, with `CONTRIBUTING.md` retained for mechanical engineering process.** Rationale: (1) *audience* — `GOVERNANCE.md` answers "who has authority and how are constitutional decisions made"; `CONTRIBUTING.md` answers "how do I make a well-formed change." Conflating them is what produced a contributing guide impersonating a firm's org chart. (2) *stability* — governance changes rarely and is Tier 4; contributing mechanics change often and are Tier 1. (3) DORA's *2025 State of AI-assisted Software Development* names "a clear and communicated AI stance" as the first of seven capabilities that amplify AI's value — a single authoritative document *is* that stance. (4) The standing verification disciplines are currently scattered in prompts and therefore fragile; a governance document makes them durable and auditable.

**Proposed section-by-section outline:**
1. **Purpose & Scope** — what this document governs; its own Tier 4 status.
2. **The Team & Its Roles** — Founder (final human authority, sole signatory on non-delegable red lines); Claude Chat (architecture/research/engineering supervision); Claude Code (implementation). Explicitly states all authorities historically named are one human.
3. **Governing Principle** — rigor in verification, not approval ceremony; gate on reversibility/measured cost, not category (with the two-way/one-way door framing and the SR 26-2 proportionality rationale).
4. **Decision Tiers** — the four tiers and the concrete gating test (§2.3).
5. **Ownership Map** — the §2.1 table (research/architecture/engineering/implementation/constitutional/technology/production-safety/deployment).
6. **Effective Challenge & Adversarial Review** — the mandatory cross-role review, its legitimacy, and its stated failure mode (shared-model blind spots); the two non-delegable human red lines.
7. **ADR Lifecycle** — `Accepted`-at-authorship default; `Proposed→Founder` only for Tier 3–4; granularity rules; the three-lens checklist; measured-reversal-cost requirement; supersede-never-delete.
8. **Standing Verification Disciplines** *(the crown-jewels section — see §7)* — codified, numbered, mandatory.
9. **Production-Safety Red Lines** — verbatim `skill.md` axioms restated as hard constraints; deployment/promotion protocol.
10. **Tripwires & Failure Modes** — the concrete signals that governance has gone too loose (§8).
11. **Amending This Document** — Tier 4; requires an ADR and Founder ratification.

### 7. Preserving & Strengthening the Verification Disciplines

These caught **every** real defect and must be elevated from scattered prompt-text into a numbered, mandatory section of `GOVERNANCE.md` (§8 above). This aligns with Anthropic's own top Claude Code principle — *give the agent an executable way to verify its work*: "Give Claude something that produces a pass or fail, and the loop closes on its own." It also matches DORA's finding that automated detection, not approval, is what protects stability. Codify at minimum:

- [ ] **Prove-the-gate-fires (deliberate-violation probe):** every new gate must be *observed* to fail on a known-bad input before it is trusted. (Caught the import-linter delimiter inversion.)
- [ ] **Genuine-100%-coverage on critical paths:** money arithmetic, enum branches, comparison/division paths. (Caught the `StrEnum`-is-`str` unreached branch.)
- [ ] **Verbatim self-verification:** report actual output, not a claim of success. (Caught the token-bucket EDGAR-limit breach.)
- [ ] **Zero-network-calls gate:** no real-host literals in tests. (Caught twice.)
- [ ] **Fresh-clone Definition of Done:** DoD must be demonstrable end-to-end from a clean checkout. (Revealed the Phase-0 DoD was never demonstrable.)
- [ ] **Report-conflicts-don't-resolve-them:** surface contradictions to the human. (Caught the risk-veto stranded-order edge, the naming error, the ArcticDB transaction-vs-valid-time look-ahead.)
- [ ] **Verify-don't-assume:** read the source of truth (ADR index), not conversational memory.
- [ ] **Measure-don't-estimate:** reversal cost and performance claims must be measured. (Caught the 37× overstatement; measured the graph engine ~40× slower than SQL recursive CTEs — 39ms vs 0.95ms median at 1/100th scale.)
- [ ] **Deliberate-investigation tasks:** commission empirical probes to dissolve constitutional collisions with evidence.

These are model-independent mechanical checks — which is exactly why they, and not human judgment or AI cross-review, are the backbone of the safety case.

### 8. Handling the Current Backlog (10 `Proposed` ADRs, 3 blocking)

**Triage by the new gating criterion — do not bulk-accept, do not individually re-litigate all ten.** Bulk-acceptance would repeat the original sin (treating records as approvals); full re-litigation repeats the debt. Instead:
1. **Sort all ten by tier** using §2.3. Tier 1–2 ADRs → **retroactively marked `Accepted`** at their authorship date (with a note that they self-accept under the new model). This clears the majority immediately.
2. **The three blocking ADRs → decide by blast radius, blockers first.** The one blocking the next milestone is decided now; the one blocking a later phase next; the much-later one last. Each gets a *measured* reversal cost before ratification (the record shows estimates are unreliable).
3. **Any Tier 3–4 among the ten → Founder ratifies in one sitting** using the already-commissioned Ratification Brief, which becomes the last artifact the old process ever produces.

### 9. Failure Modes of the Proposed Model & Tripwires

This platform trades real capital; loosening governance has asymmetric downside. Honest treatment of where the redesign could fail:

| Failure mode | Concrete tripwire (governance has gone too loose) | Response |
|---|---|---|
| **Autonomy creep** — Tier 1–2 silently absorbs Tier 3 changes | A module-tree/contract/`as_of` change ships with no ADR; or an import-linter contract diff appears in a Tier 1 PR | Auto-fail CI: any diff touching boundary files without a linked Tier 3 ADR blocks merge |
| **Verification-gate erosion** (the Anthropic 93%/approval-fatigue analogue) | A gate is skipped, disabled, or its deliberate-violation probe is removed | Gate-integrity meta-test: CI verifies each gate still fires on its known-bad fixture |
| **Shared-model blind spot** defeats adversarial review | Both AI roles agree and both are wrong on a scientific guarantee | Founder spot-audits a random Tier 2 decision per phase; `skill.md` statistical gates are mechanical, not judgment-based |
| **Self-accepting ADRs mask a bad one-way door** | A "reversible" ADR turns out to have written durable data / broken an external contract | Reversal-cost is *measured*, not estimated; schema/stored-data changes are auto-Tier 3 regardless of LOC |
| **Production-safety red line eroded "just this once"** | Any AI-only path to deployment, promotion, sizing, or self-modification appears | Non-negotiable: hard CI block + Founder signature; `skill.md` axioms are unamendable below Tier 4 |
| **Small-batch discipline abandoned under AI velocity** | Median PR LOC trends up across a phase; rework rate rises | Enforce the ≤400 LOC (ideally far smaller) limit; track batch size as a first-class metric (DORA) |

**The master tripwire:** if a real defect ever reaches a state where only a human-approval gate (not a verification discipline) could have caught it, that is evidence the verification layer has a hole — fix the *gate*, do not add back approval ceremony. Conversely, if the two non-delegable red lines are ever crossed by an AI acting alone, governance has failed at its one irreducible job and must halt.

## Recommendations

**Stage 1 — Immediate (this session; specification-approved next session).**
1. Adopt `Accepted`-at-authorship for ADRs; stop filing anything as `Proposed` except Tier 3–4.
2. Triage the ten-ADR backlog per §8: retro-accept Tier 1–2 now; Founder decides the three blockers by blast radius using the existing Ratification Brief.
3. Draft `GOVERNANCE.md` to the §6 outline (Founder ratifies as a Tier 4 act).

**Stage 2 — Structural (next 1–2 milestones).**
4. Migrate authority/ADR/verification content out of `CONTRIBUTING.md` per the §5 edit table; reduce `CONTRIBUTING.md` to mechanical process.
5. Codify the standing verification disciplines as `GOVERNANCE.md` §8 and add the gate-integrity meta-test to CI.
6. Implement the tier-gating CI checks (boundary-file diffs require a linked Tier 3 ADR).

**Stage 3 — Steady state.**
7. Track batch size and rework rate as first-class metrics (DORA); keep PRs small.
8. Founder performs one random Tier 2 spot-audit per phase as a shared-blind-spot check.

**Benchmarks that would change these recommendations:**
- If a defect ever escapes that *only* a human-approval gate could have caught → reintroduce a targeted approval gate for that specific surface (not blanket ceremony).
- If ADR self-acceptance ever produces an unrecoverable one-way door → tighten the auto-Tier-3 triggers (lower the LOC/file thresholds; expand the durable-data definition).
- If adversarial AI review demonstrably misses a class of error twice → escalate that class to mandatory Founder review.

## Caveats

- **The AI-as-independent-reviewer evidence is thin and largely vendor-authored opinion, not peer-reviewed data.** This review deliberately does *not* rely on AI cross-review for the two non-delegable red lines; it relies on mechanical gates and the human. Treat the adversarial-review substitute for organizational separation as a *reasoned bet supported by this project's own record*, not as established practice.
- **Two AI roles from the same model family are not statistically independent.** Shared blind spots are a genuine, unresolved risk; the spot-audit and mechanical gates are mitigations, not a proof.
- **SR 26-2 is banking guidance most directly relevant to institutions over $30B in assets** and explicitly principles-based rather than prescriptive; its application here is by analogy (proportionality and effective challenge), not by regulatory obligation. That principles-based, non-prescriptive character is what makes the analogy sound rather than a stretch. (Note: SR 26-2 also places generative/agentic AI *outside* its own scope, directing institutions to existing risk practices — reinforcing that the AI-governance design here is a reasoned construction, not a regulatory read-across.)
- **DORA's approval-board findings are correlational** and drawn from broad industry survey data, not from single-founder + AI teams specifically; they are corroborated here by the project's own empirical record, which is the stronger evidence for *this* team.
- **The specific numeric thresholds** (>50 LOC, >5 files) are proposed defaults, not derived optima; they should be tuned against the project's own reversal-cost measurements over the next few phases.
- **One tension is genuinely unresolved and should be watched, not declared solved:** independent validation via two same-family models is weaker than human organizational separation. The redesign's wager is that mechanical verification + a human on the two irreducible red lines dominates a fictional separation that produced a 0% ratification rate. The record supports the wager; it does not prove it in perpetuity.
