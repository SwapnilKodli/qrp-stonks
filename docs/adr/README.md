# Architecture Decision Records

ADRs live in `docs/adr/NNNN-title.md`, are numbered monotonically, and follow the
**Nygard format**: Status · Context · Decision · Consequences
(`governance.md` §7, `contributing.md` §18).

**ADRs default to `Accepted` at authorship** ([ADR-0018](0018-governance-model.md)).
Only **Tier 3 and Tier 4** records are filed `Proposed` pending Founder
ratification; everything else self-accepts. An ADR is a *record of a decision*,
not an approval gate — conflating the two is what stranded ten records across ten
milestones.

Every ADR carries its **tier** (`governance.md` §4.2), the three-lens checklist
(§4.3), and — for Tier 3 and above — a **measured** reversal cost (§7.5).

Status transitions: **Proposed → Accepted → (Deprecated | Superseded by ADR-NNNN)**.

**An ADR is never deleted.** Superseded records remain for the historical account —
the software-engineering mirror of `skill.md` §22, where negative results and
retired knowledge are preserved rather than discarded.

## Start here — what still needs a signature

**[TIER-3-4-SHORTLIST.md](TIER-3-4-SHORTLIST.md)** is the whole of the outstanding
decision backlog. The ten previously-`Proposed` records were triaged under the
§4.2 gating test: **four self-accepted** (0002, 0004, 0005, 0015) and seven went
to the Founder, of which **0012 and 0017 were ratified on 2026-08-04**.

**Six now await a signature** — 0006, 0008, 0009, 0013 (Tier 3) and 0010, 0021
(Tier 4, non-delegable). Read it first: it is shorter than the index below and it
is the actionable part.

## The ratification brief

**[RATIFICATION_BRIEF.md](RATIFICATION_BRIEF.md)** consolidates all ten open
decisions into one document: ranked by what they block, with the coupled votes
identified, a measured reversal-cost ledger, and a two-to-three paragraph summary
of each so the Founder need not open the source ADRs to vote. It predates the
tier triage; the shortlist above supersedes it as the *agenda*, while this remains
the *evidence*.

Read it before the index below. Three of the ten block scheduled work — **0012**
(gates M3.3), **0010** (gates P7.1) and **0013** (gates P12).

**[0012-DECISION-BRIEF.md](0012-DECISION-BRIEF.md)** supplies the Apache
AGE-specific evidence ADR-0012 could not, because AGE was out of scope when it
was filed. It carries measured driver spikes against a real AGE database and a
finding the roadmap has not costed: **no published image provides PostgreSQL 17
with both AGE and pgvector**, so M3.3 has an unmet infrastructure prerequisite
whichever way ADR-0012 lands. **[ADR-0017](0017-postgres-age-pgvector-image.md)**
files that collision as a decision: both extensions turn out to be PGDG *packages*
installable onto the approved PG17 base, and a measured 2-hop traversal shows
plain SQL meeting the §20 latency budget with ~100× headroom where AGE consumes
39% of it at 1% of the scale.

## Index

| ADR | Title | Tier | Status | Decision requested |
|---|---|---|---|---|
| [0001](0001-architecture-baseline.md) | Architecture baseline | — | Accepted | — |
| [0002](0002-rust-toolchain-floor.md) | Rust toolchain floor | 2 | Accepted | *self-accepted* — amend `roadmap.md` M0.1 to "≥1.83" |
| [0003](0003-arcticdb-production-licensing.md) | ArcticDB production licensing | 3 | **Proposed** — **trigger fired 2026-08-12** | BSL 1.1 vs the vendor FAQ, recorded as a tension. **Recommends nothing** — the alternatives need a research session |
| [0004](0004-repository-layout.md) | Repository layout (D2) | 2 | Accepted | *self-accepted* — the flat layout stands |
| [0005](0005-contract-mutation-gate.md) | Import-contract mutation gate | 2 | Accepted | *self-accepted* — gate is active |
| [0006](0006-configuration-code-data-split.md) | Configuration code/data split | 3 | **Accepted** — ratified 2026-08-12 | Ratify `qrp/config/` code vs root `config/` data |
| [0008](0008-port-protocol-adapter-split.md) | Ports in `core`, implementations in adapters | 3 | **Accepted** — ratified 2026-08-12 | Ratify as the standing pattern for all ports |
| [0009](0009-value-object-idiom.md) | Value-object idiom | 3 | **Accepted** — ratified 2026-08-12 | Ratify stdlib dataclasses in `core`, Pydantic at boundaries |
| [0010](0010-order-fsm-missing-edges.md) | Two missing edges in the order FSM | **4** | Accepted | — ratified 2026-08-04: `VETOED` terminal added; partial-fill self-loop deliberately not |
| [0012](0012-postgres-driver-and-migrations.md) | PostgreSQL driver, toolkit and migrations | 3 | Accepted | — ratified 2026-08-04: psycopg 3, no toolkit, versioned SQL scripts |
| [0013](0013-leakage-guard-placement.md) | The leakage guard lives in `qrp.data.validation` | 3 | **Accepted** — 2026-08-12 | **Ratified by directing the ALTERNATIVE**: the guard moves to a shared package. The record's own test — a second consumer outside `qrp.data` — has been met three times. **Unblocks P12** |
| [0015](0015-kafka-client-selection.md) | Python client for the Redpanda / Kafka-API log | 2 | Accepted | *self-accepted* — the **deferral** is accepted, not a client |
| [0017](0017-postgres-age-pgvector-image.md) | PostgreSQL 17 with both AGE and pgvector | 3 | Accepted | — ratified 2026-08-04: custom image; SQL projection, AGE not load-bearing |
| [0018](0018-governance-model.md) | Tier-based governance model | **4** | Accepted | — Founder-directed adoption |
| [0019](0019-governance-cleanup-cross-links.md) | Governance cleanup: cross-links, naming, discipline audit | **4** | Accepted | — Founder-directed; records that 3 of 9 disciplines are only partially enforced |
| [0020](0020-mechanise-three-disciplines.md) | Mechanise the coverage, network and reversal-cost disciplines | **4** | Accepted | — Founder-directed; closes the three gaps ADR-0019 found |
| [0021](0021-architecture-20-sql-projection.md) | Amend `architecture.md` §20 — SQL projection, AGE as exploration tool | **4** | **Accepted** — 2026-08-12 | §20 is SQL; AGE installed but **not load-bearing**; `tech_stack.md` §3.12 moved with it. Rider: **schema Option B**. **Unblocks M3.3** |
| [0022](0022-ratification-sitting-0012-0017.md) | Record of the 0012 / 0017 ratification sitting | **4** | Accepted | — Founder-directed; records the act, its riders and the dissent declined |
| [0023](0023-portfolio-numerical-dependencies.md) | scikit-learn and SciPy for portfolio allocation | 2 | Accepted | *self-accepted* — scikit-learn is already `tech_stack.md` §3.9 **Primary**; not a selection |
| [0024](0024-sizing-ownership-portfolio-vs-risk.md) | Who owns position sizing — `portfolio` or `risk`? | **4** | **Accepted** — 2026-08-12 | **Option C**: the cap invariant is a frozen type in `qrp/core`; **the applier is `risk`**. **Unblocks M6.1b and P7** |
| [0025](0025-boundary-files-scope-vs-tier.md) | `BOUNDARY_FILES` gates whole files; the tier model gates changes | 3 | **Resolved** by ruling G1 — 2026-08-12 | Dissolved rather than decided. `tech_stack.md` §3.9 now names SciPy; `BOUNDARY_FILES` was **not** narrowed |
| [0026](0026-cold-clone-verification-harness.md) | Move §8.0's 8.5 row from Partial to Enforced | **4** | **Proposed** — held | The 8.5 row does **not** move: no CI run has executed. Becomes a one-line change once CI is green |
| [0027](0027-network-guard-scope.md) | `refuse_network`'s stated bound is breached | **4** | **Proposed** — delegable under G1 | Widening the guard is now **Tier 2 on demonstration**; narrowing §8.4's stated guarantee stays Tier 4 |
| [0028](0028-no-order-guard-discovery-mechanism.md) | The no-order-bypasses-Risk guard discovers order paths by substring | **4** | **Closed by demonstration** — 2026-08-13 | Option (a), structural AST discovery, implemented under ruling G1. Four call shapes caught, three prose forms not; the old substring rule matched all three. Activation unchanged |
| [0029](0029-ratification-sitting-m-gov-1.md) | Record of the M-GOV.1 ratification sitting | **4** | **Accepted** — 2026-08-12 | Six ratifications, ruling G1, schema Option B, and what did not happen: no CI run |
| [0030](0030-zero-expenditure-until-profitability.md) | Zero monetary expenditure until profitable trading | **4** | **Accepted** — 2026-08-12 | Standing constraint binding every `tech_stack.md` §10.1 selection. Fired ADR-0003's reserved trigger |
| [0031](0031-kill-switch-missing-escalation-edge.md) | `architecture.md` §9.3 draws no `NORMAL → HALT_NEW` edge | **3** | **Proposed** — awaiting Founder | A hard breach from a clean book halts on the second observation, not the first. Reported at P7.1b, not added |
| [0032](0032-validation-history-trial-count-persistence.md) | `validation_history` — the immutable table a trial count must survive in | **3** | **Accepted** — 2026-08-27 | The table does not exist; `migrations/` holds one file. P8.3a built the counter in memory to the interface a store would serve. **Recommends nothing**; four options, columns specified |
| [0033](0033-prediction-history-schema.md) | `prediction_history` — the emit-time record every later evaluation reads back | 3 | **Proposed** — awaiting Founder | M12.B U1 built calibration to the interface a store would serve; the record that a prediction was ever made does not survive its process. **ClickHouse, and there is no ClickHouse migration mechanism.** **Recommends nothing**; four options |
| [0034](0034-prediction-outcomes-schema.md) | `prediction_outcomes` — the delayed-label partner, where a revision is a new row | 3 | **Proposed** — awaiting Founder | `skill.md` §19.1's delayed-label problem is structural; an in-memory resolution cannot be delayed. §21.1's `revised_flag` has nowhere to live. **Recommends nothing**; four options |
| [0035](0035-feature-importance-history-schema.md) | `feature_importance_history` — attribution vectors, and the caveat that must travel with them | 3 | **Proposed** — awaiting Founder | §21.1 requires the SHAP correlated-feature caveat *per vector*; §6.4's six columns do not carry one. **Tier 4 if the Founder reads the missing column as part of this decision** — escalation stated, not applied. **Recommends nothing**; four options |
| [0036](0036-model-drift-history-schema.md) | `model_drift_history` — detector output that must stay early-warning, in a column | 3 | **Proposed** — awaiting Founder | M-RUNTIME.1 U2 built PSI; nothing accumulates it. `is_early_warning` is what keeps §21.2's rule attached to the row. §11.4's nine research SLOs have nothing to read. **Recommends nothing**; four options |
| [0037](0037-research-memory-schema.md) | `research_memory` — the anti-forgetting store, where a negative result is the point | 3 | **Accepted** — 2026-08-27 | M12.A U2 computes retirement reasons and drops them. **The only record in the batch whose deferral has a running cost**: every falsified hypothesis not recorded can be paid for twice. **Recommends nothing**; four options |
| [0038](0038-research-queue-schema.md) | `research_queue` — the pre-committed trial budget, and the queue nothing may bypass | 3 | **Accepted** — 2026-08-27 | M12.B U2's decay detector stops one step short of §21.2's automatic launch because this table does not exist. §6.4's `state` enum spans research **and promotion** states in one column. **Tier 4 on option (b)** — escalation stated. **Recommends nothing**; four options |
| [0039](0039-event-impact-database-schema.md) | `event_impact_database` — curated event impacts, read as-of and never as latest | 3 | **Accepted** — 2026-08-27 | §21.1 names it an input and requires an event overlay on every outcome. Read by the feature path as well as the research path, which is what makes its `asof` semantics load-bearing. **Tier 4 on option (a)** — escalation stated. **Recommends nothing**; four options |
| [0040](0040-knowledge-graph-nodes-schema.md) | `knowledge_graph_nodes` — the entities the as-of projection resolves against | 3 | **Accepted** — 2026-08-27 | The smaller half of a pair with 0041, filed separately because 0041's tier is different and bundling would raise this one to meet it. **Recommends nothing**; four options |
| [0041](0041-knowledge-graph-edge-log-schema.md) | `edgelog.kg_edge_events` — the bitemporal source of truth, and where look-ahead enters the graph | **4** | **Accepted** — 2026-08-27 | §20 states the failure in its own words: *"otherwise look-ahead enters through the graph."* A wrong `available_ts` is silent in every backtest reading the projection. §4.3's *unsure* escalates it. **Recommends nothing**; five options, one of them routing the write through `qrp/knowability` |
| [0042](0042-ratification-sitting-p12-c.md) | Record of the P12.C ratification sitting | **4** | **Accepted** — 2026-08-27 | Six PostgreSQL schemas ratified as filed; 0033–0036 (ClickHouse) untouched and still open. Releases M8.3 T7, M3.3, P12.3 and P12.6 |
| [0043](0043-validation-history-name-collision.md) | `validation_history` names two different tables | **3** | **Resolved** — option (b), 2026-08-30 | §6.4 keeps the name and stays unredefined and unbuilt; ADR-0032's per-trial ledger is renamed `trial_ledger`, specified by [0046](0046-trial-ledger-schema.md). Raised at P12.C U1 while writing the migration; the collision was invisible in the record ratified as filed, because 0032 never cites §6.4 |
| [0044](0044-enqueue-is-a-disposal-verb.md) | `enqueue` is on a standing gate's disposal-verb list, and P12.6 requires it | **4** | **Proposed** — awaiting Founder | The gate added `enqueue`/`launch`/`schedule` because `research_queue` was unratified; it was ratified 2026-08-27. Narrowing a gate is Tier 4 regardless. **Recommends nothing**; four options |
| [0045](0045-zero-cost-historical-price-sources.md) | Which zero-cost historical price sources this platform may read | **3** | **Accepted** — ratified 2026-08-31, as filed | Adopts the ECB euro FX reference rates; adopts **no** crypto exchange. Every clause quoted from the publisher's own page; unreadable pages recorded as UNREAD, not inferred. Kraken READ and prohibits automation; Bitstamp and Gemini unreadable. NSE and Alpha Vantage carried as excluded alternatives with their operative clauses. **Makes no compliance claim** |
| [0046](0046-trial-ledger-schema.md) | `trial_ledger` — the per-trial hash-chained table a study's search effort survives in | **3** | **Accepted** — ratified 2026-08-31, as filed | Transcribes the 2026-08-30 ruling on [0043](0043-validation-history-name-collision.md) option (b): §6.4 keeps the name `validation_history` **unredefined and unbuilt**; the per-trial ledger becomes `trial_ledger`. ADR-0032's eight columns carried forward unchanged — count derived from rows, `sharpe` `numeric` not float. Releases v0's failing learning clause and M8.3 T7 |
| [0047](0047-alpaca-paper-trading.md) | Alpaca paper trading — the terms, and what paper cannot tell you | **3** | **Proposed** — awaiting Founder | Terms quoted from Alpaca's own PDF. **No automation prohibition** — unlike Kraken and NSE, which forbid the mechanism. A *personal and non-commercial usage* clause applies and is notice-and-discretion, not prohibition; **whether it binds this use is a legal reading and is not made here**. The two market-data agreements are **UNREAD**, blocking U3. Records what paper cannot tell you: no market impact, no adverse selection, no earned queue position |
| [0048](0048-market-data-agreements.md) | The two market-data agreements — read from source | **3** | **Proposed** — awaiting Founder | Replaces 0047's UNREAD with READ; both PDFs hashed. **Neither prohibits automation**, and neither mentions storage. Both forbid furnishing data to anyone, and **both define derived data as the data**, so fixtures must be synthetic. Non-professional status turns on *"personal, non-business use"*, the same open question as 0047. **Recommends nothing**; asks whether 0047's ruling 3 extends here |

**Fourteen records await the Founder**, and **ten of them are one decision with
ten parts.** **0003** (ArcticDB licensing), **0026** (held pending a green CI
run), **0027** (delegable under ruling G1, awaiting a demonstration rather than a
signature) and **0031** (the kill switch's missing escalation edge) stand alone.

**0032 and 0033–0041 are the stored-data schema batch** — the complete set
`architecture.md` §6.4 specifies, filed together at M12.B U3 so the remaining
persistence decision is one sitting rather than ten. They are separate records
because they are separable decisions; bundling would force an all-or-nothing
vote. The [Tier 3–4 shortlist](TIER-3-4-SHORTLIST.md) opens with an index naming
which milestone each one releases.

**0032 remains the only one leaving a `roadmap.md` acceptance criterion unmet**
while it waits: M8.3 T7 asks for the trial count to be recorded, and until the
table exists it is not. The other nine block milestones that have not started.

**0028 closed itself on 2026-08-13** — option (a) implemented and demonstrated
under G1, which is what a delegable record looks like when the work lands
rather than the signature.

**Six were ratified at that sitting** — 0006, 0008, 0009, 0013, 0021, 0024 —
and 0025 was **resolved** by ruling G1 rather than decided. See
[ADR-0029](0029-ratification-sitting-m-gov-1.md). No agent may ratify a
Tier 3–4 record and none did.

**0028 was carried as a defect-map entry, not a record, until M-AUDIT.2.** It is
the tenth because an unrecorded obligation is not a smaller one — it is one
nothing surfaces at decision time.

**Two now block scheduled work.** 0024 gates M6.1b and half of P7.1: the same
sizing control — fractional Kelly, hard caps, ATR sizing, volatility targeting —
is assigned to `portfolio` by `architecture.md` §4.9 and to `risk` by §9.2's
pre-trade row. A duplicated safety control does not raise when its two copies
disagree; it sizes wrong while every downstream number stays plausible. M6.1a was
split rather than guessing, so the reversal cost is nil until it is decided.

**And the standing one.** 0013 gates P12: it records a real tension rather
than a preference — the leakage guard lives in `qrp/data`, which contract 9 makes
unreachable from the learning plane, and it cannot move to `core` under the purity
contract. Its import-site count is the input to that decision and it keeps rising.

**0010 was ratified on 2026-08-04**, unblocking P7.1: `VETOED` is now a distinct
terminal reachable from `VALIDATED` and `RISK_APPROVED`, so a risk veto has a
legal transition instead of stranding the order. Its second gap — the
partial-fill self-loop — was deliberately **not** resolved, and the reasoning is
recorded for P9.1 rather than left to be rediscovered.

**0012 and 0017 were ratified on 2026-08-04** ([ADR-0022](0022-ratification-sitting-0012-0017.md)),
clearing M3.3's decision blockers — though M3.3 still needs the image built.
**0021 is the amendment that ratification implies and does not itself grant:**
`architecture.md` §20 still says the projection is AGE, and will keep saying so
until the Founder signs.

### Number allocation

Numbers are allocated from this index, skipping those reserved below for
`tech_stack.md` *Recommendations* Stage 1. **0007, 0011, 0014 and 0016 are
reserved and must not be reused** (0003 was reserved and is now **authored**) — in particular 0003 is ArcticDB licensing, not
the repository layout, which is 0004. The next free number is **0049**.

## Open / proposed, not yet authored

These are recorded here so they are not lost between sessions. They are **not** in
scope for the milestone that surfaced them; each is authored at the tier it earns
under `governance.md` §4.2 when its trigger fires.

All records surfaced through Phase 1 have now been authored; see the index above.

### Reserved by `tech_stack.md` *Recommendations*, Stage 1

| ADR | Subject | Trigger |
|---|---|---|
| ~~0003~~ | ArcticDB production licensing — **AUTHORED 2026-08-12** | ~~Quote exceeds data-infra budget~~ — **FIRED.** [ADR-0030](0030-zero-expenditure-until-profitability.md) sets that budget to zero, and a zero budget is exceeded by any quote |
| 0007 | Dagster → Prefect acquisition (announced 13 Jul 2026) | OSS licence change, forced Dagster+ dependency, or > 2 quarters without a maintenance release |
| 0011 | SR 11-7 → SR 26-2 citation update | Issued 17 Apr 2026; supersedes SR 11-7 and SR 21-8 |
| 0014 | Astral (uv/Ruff) vendor risk post-OpenAI | Any licence change or governance signal |
| 0016 | Secrets/IaC posture: OpenBao and OpenTofu as defaults | Vault/Terraform BSL terms become unacceptable |

## Writing a new ADR

Copy the structure of [0018](0018-governance-model.md), which carries the current
required elements: **Status**, **Tier**, the three-lens checklist, and a
**measured** reversal cost.

An ADR is required whenever a change alters a module boundary, a dependency
contract, or a core technology (`governance.md` §4.2; `tech_stack.md` §10). **Do
not** write one for a Tier 1 item — folder structure, formatting, naming, utility
functions, boilerplate, minor refactors, small version bumps. Writing ADRs for
those turns the log into noise the team stops reading, which is how a real record
gets missed (`governance.md` §7.3).

File it `Accepted` unless it is Tier 3 or 4, in which case it is `Proposed` and
awaits the Founder. Consequences must state the costs accepted, not only the
benefits — an ADR with no negative consequences has not been thought through.
