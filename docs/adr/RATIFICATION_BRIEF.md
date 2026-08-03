# ADR Ratification Brief

**Prepared:** 2026-08-03 · **Repository state:** `5f607ba`, Phase 2 closed ·
**Open decisions:** 10 · **Tests standing on them:** 780

`CONTRIBUTING.md` §2.4 requires tri-Authority sign-off — Architecture, Research
and Engineering — for every decision below. That is only practical if the
decisions are presented together, so this brief exists to let the three
Authorities clear the whole backlog in one sitting without opening ten files or
reconstructing five milestones of session history.

**This document ratifies nothing.** It changes no ADR's content or status. Every
recommendation is marked as a recommendation and is the author's, not a decision.

## How to use this brief

1. **§1** ranks the open decisions by what they block and when. Three block
   scheduled work.
2. **§2** names the decisions that must be voted **together** — voting them apart
   produces incoherent outcomes.
3. **§3** is the reversal-cost ledger: what concretely changes if a decision goes
   against the as-built assumption. These are measured figures, not estimates.
4. **§4** gives each ADR in two to three paragraphs. An Authority should not need
   the source ADR to vote.
5. **§5** records discrepancies found on disk during preparation.
6. **§6** is a voting sheet.

---

## 1. Blocking order

Ranked by when a decision is needed, not by how interesting it is.

| ADR | Decision requested | Blocks | Needed by |
|---|---|---|---|
| **0012** | PostgreSQL driver, SQL toolkit, migration tool | **M3.3 Apache AGE knowledge graph**; also P12.3, P12.6 | **Before P3.3** |
| **0010** | Where a risk veto goes in the order FSM (Gap 1); partial-fill self-loop (Gap 2) | **P7.1 Risk Engine** — a veto has no legal transition | **Before P7.1** |
| **0013** | Where the leakage guard lives, and how the learning plane reaches it | **P12** learning plane | **Before P12** |
| **0015** | Kafka client for the Redpanda log | Real broker traffic; P13 monitoring volumes | Before P13 |
| **0004** | Flat `qrp/` vs `src/qrp/` layout | Nothing — but gates 0006, and the mutation gate must move with it | **Window narrowing** |
| **0005** addendum | May `dashboard` import `reporting`? | Nothing now; P13.1 dashboard design | Cheap now, costly at P13 |
| **0006** | Ratify `qrp/config/` code vs root `config/` data | Nothing | After 0004 |
| **0002** | Amend `ROADMAP.md` Rust floor ≥1.64 → ≥1.83 | Nothing — prose only | Any time |
| **0008** | Ports in `core`, implementations in adapters, as the standing pattern | Nothing | Any time |
| **0009** | Stdlib frozen slotted dataclasses in `core`; Pydantic at boundaries | Nothing | Any time |

**Three decisions block scheduled work, not two.** ADR-0010 states it in its own
*Consequences*: "**P7.1 is blocked on Gap 1.** The Risk Engine cannot express a
veto against an existing order without a legal transition." P7.1 falls between
M3.3 and P12, so the blocking sequence is **0012 → 0010 → 0013**.

### Suggested agenda order

**0012, 0010, 0013** first — they gate scheduled milestones. Then **0004 with
0006** as one item, then **0005's addendum**, then **0002, 0008, 0009**, which
ratify as-built reality and should take minutes.

---

## 2. Coupled decisions — vote these together

Four couplings. Splitting any of them across sittings produces an incoherent
result.

### 2.1 — 0004 (layout) governs 0006 (config split) · **vote as one item**

ADR-0006 declares itself *Contingent on ADR-0004*. The code/data split — settings
models importable, YAML not — is unaffected either way, but the **path** of the
code half is not: flat keeps `qrp/config/`, `src/` makes it `src/qrp/config/`.
Ratifying 0006 while 0004 is open ratifies a path that may not exist.

*Recommendation (a recommendation, not a decision): take 0004 first in the same
sitting, then 0006 immediately after.*

### 2.2 — 0004 (layout) and 0005 (mutation gate) share one commit

Both ADRs record this, and it is the sharpest operational hazard in the backlog.
`tests/architecture/_mutation.py` hard-codes `PACKAGE_DIR_NAME = "qrp"` and
`REPO_ROOT = parents[2]`, and copies `REPO_ROOT / PACKAGE_DIR_NAME` for every one
of its **37 mutation cases**. If the layout moves and the harness does not move
with it *in the same commit*, the gate copies a directory that no longer exists
or is empty — and **degrades to checking nothing while reporting green**. That is
precisely the failure ADR-0005 was written to prevent, reproduced inside the gate
itself.

This is not a reason to avoid moving. It is a reason the move must be one atomic
change, and the Authorities should say so in the ratification note.

### 2.3 — 0013 (guard location) interacts with 0008 (ports/adapters) and contract 9

ADR-0013's tension is structural, not stylistic. The leakage guard sits in
`qrp/data/validation/leakage.py`. Contract 9 forbids `qrp.evaluation`,
`qrp.learning` and `qrp.research_memory` from importing `qrp.data`, so the
learning plane cannot reach it. The obvious remedy — move it to `qrp.core` — is
excluded by ADR-0008's pattern and by contract 1: `core` is dependency-free and
the guard is a Polars operation.

So 0013 cannot be decided without deciding what 0008 means in the hard case.
Three coherent outcomes exist, and they are the substance of §4.3.

*Recommendation (a recommendation, not a decision): confirm 0008 first — it is
uncontroversial and it fixes the constraint 0013 must satisfy — then decide 0013
against it.*

### 2.4 — 0012 (Postgres tooling) determines what M3.3 can build

Apache AGE is an extension **over PostgreSQL**, so M3.3's knowledge graph reaches
the database through whatever driver, toolkit and migration tool 0012 selects.
The choice also propagates to P12.3 (research memory, pgvector, bitemporal
quad-columns) and P12.6 (the immutable `validation_history` row the Governance
Gate depends on). Deciding it per-milestone is how a codebase acquires two
drivers and no migration story.

Not coupled to any other open ADR — but coupled to four future milestones, which
is why it leads the agenda.

---

## 3. Reversal-cost ledger

What concretely changes if the decision goes **against** the as-built assumption.
Figures measured on disk at `5f607ba`, not estimated.

| ADR | As-built assumption | Cost of deciding against it — today | In three milestones |
|---|---|---|---|
| **0004** | Flat `qrp/` | `git mv qrp src/qrp`; **8 lines across 5 files** (see below). **Import statements do not change.** | Same line count; growing risk that a wrong `parents[N]` silently degrades the mutation gate |
| **0005** addendum | `dashboard` may **not** import `reporting` | 2 lines: one `.importlinter` delimiter, one mutation case (`test_contract_mutations.py:196–198`) | A P13.1 dashboard already written against whichever assumption its author picked |
| **0006** | `qrp/config/` code, root `config/` data | Zero code — the split holds either way; only the code half's path follows 0004 | Unchanged |
| **0002** | `rust-version = "1.83"` | Zero code. CI, Dockerfile and `Cargo.toml` already pin 1.83 | Unchanged |
| **0008** | Ports in `core`, adapters outside | **54 Protocol declarations** would merge into adapters, breaking contract 1 and the 130-assertion AST purity scan | Architecturally excluded rather than expensive |
| **0009** | 12 frozen slotted dataclasses in `core` | Rewrite **12 value objects** and every hand-written `__post_init__` invariant; add a dependency to `core`, breaking the purity scan and contract 1 | Architecturally excluded rather than expensive |
| **0010** | FSM transcribed exactly; **the gaps remain** | Re-open `qrp/core/order.py`; test matrix 81 → 100 ordered pairs under Option 1B. Kernel currently has **no dependants outside tests** | Every `OrderState` consumer from P7 onward must handle the new terminal |
| **0012** | Nothing built — catalogue deferred | **Zero.** No Postgres dependency was added at M2.1 | Rises only as the missing catalogue is worked around |
| **0013** | Guard in `qrp/data/validation`, **7 import sites** | Relocate the module and update 7 imports; if a new top-level package is needed, `.importlinter` contract 5 is `exhaustive`, so it needs an amendment **and** new mutation cases | **Every P3 intelligence and P4 feature module that guards knowability** — plausibly 20–40 sites by P12 |
| **0015** | No Kafka client; `LocalTransport` behind a 4-method seam | **Zero.** Write the adapter; nothing above `qrp/data/realtime/transport` changes, asserted by `test_the_transport_seam_is_ready_for_the_redpanda_adapter` | Unchanged — the seam is the hedge |

### 3.1 — A correction to ADR-0004's own cost estimate

ADR-0004 states that after Phase 2 "the move touches **every import in the
codebase**". **That is overstated, and the Authorities should not weight it.**

Measured: 87 files contain 298 `import qrp…` statements. **None of them would
change under a `src/` move**, because a `src/` layout relocates the package
directory without renaming the package — `import qrp.core.money` resolves
identically either way.

What actually changes is eight lines in five files:

| File | Line | What changes |
|---|---|---|
| `pyproject.toml` | 54 | `python-source = "."` → `"src"` |
| `pyproject.toml` | — | `pythonpath = ["."]` → `["src"]` |
| `mypy.ini` | 8 | `files = qrp,tests` → `src/qrp,tests` |
| `qrp/config/composition.py` | 37 | `parents[2]` → `parents[3]` |
| `tests/architecture/_mutation.py` | 140–141, 161 | tree copy gains the `src/` segment |
| `tests/core/test_ports.py` | 29 | `parents[2] / "qrp" / "core"` gains `src` |

`.importlinter`'s `root_packages = qrp` is **unchanged** — import-linter names the
package, not the path.

This makes the move materially cheaper than ADR-0004 argues, and it means the
"window closing" framing rests on the **mutation-gate hazard** of §2.2 rather than
on import churn. The Authorities may reasonably conclude the window is wider than
the ADR suggests — or that, being this cheap, the move should simply be taken.

---

## 4. Per-ADR briefs

Ordered by the agenda of §1.

### 4.1 — ADR-0012 · PostgreSQL driver, SQL toolkit, migration tool

**Decision:** select a driver, a SQL toolkit (or none), and a migration tool, and
record them in `TECH_STACK.md` §3.5.

`TECH_STACK.md` §3.5 approves **PostgreSQL 17 the database** and evaluates it
against MySQL, CockroachDB and Oracle — but names no driver, no toolkit and no
migration tool. §10 forbids importing anything unlisted. M2.1 therefore had a
choice between inventing three unapproved dependencies and deferring the
catalogue; it deferred, and **no Postgres dependency exists in the lockfile**. The
store, the port and the leakage guarantees were built on ArcticDB and MinIO alone.

The options are narrow and well understood. **Driver:** `psycopg` (v3) or
`asyncpg` — `ARCHITECTURE.md` §2.2's async-first FastAPI surface pulls one way,
while the research and validation planes are batch, where sync is simpler.
**Toolkit:** SQLAlchemy Core gives composable dialect-aware SQL without the ORM
that §3.3 rejected Django REST for; plain SQL is also defensible for a schema this
stable and keeps the bitemporal predicates readable. **Migrations:** Alembic is
conventional with SQLAlchemy; sqitch and dbmate are toolkit-independent. Whichever
is chosen must support append-only, correction-by-new-row discipline
(`ARCHITECTURE.md` §6.3) — a migration that rewrites history in place would break
the audit guarantee outright.

**Reversal cost: zero.** Nothing was built. The cost is entirely forward: four
milestones need this — M3.3 (Apache AGE, `edgelog` schema), P12.3 (research
memory, pgvector), P12.6 (`validation_history`, `research_queue`), and the
metadata catalogue M2.1 skipped. *Recommendation (a recommendation, not a
decision): decide all three together and record them in one §3.5 entry; a
per-milestone answer is how a codebase ends up with two drivers.*

### 4.2 — ADR-0010 · Two missing edges in the order lifecycle FSM

**Decision:** choose a resolution for each gap, and amend `ARCHITECTURE.md` §10.1
— or confirm the diagram is correct and both gaps are handled outside the FSM.

**Gap 1 is a genuine hole and it blocks P7.1.** §10.1 reaches `REJECTED` only from
`SUBMITTED`, but §9 gives the Risk Engine veto authority *before* submission, and
§10.1 itself places `RISK_APPROVED` between `VALIDATED` and `SUBMITTED`. So an
order can be validated, presented to Risk, refused — and have no legal transition.
It is stranded in `VALIDATED`, neither working nor closed. Three options:
**1A** route vetoes to the existing `REJECTED` (smallest change, but conflates
*our* refusal with the *venue's*, so "how often did Risk veto?" becomes a join
rather than a state query); **1B** add a distinct `VETOED` terminal (one enum
member, test matrix 81 → 100 pairs, veto rate stays directly measurable);
**1C** treat Risk as evaluating *proposed* orders so no `Order` is created
(no FSM change, but contradicts the existing `RISK_APPROVED` state and loses the
record that a specific order was refused).

**Gap 2 is real but not blocking.** §10.1 gives `PARTIALLY_FILLED → {FILLED,
CANCELLED}`, so a second partial fill has no legal transition. **2A** adds a
self-loop; **2B** leaves the FSM alone and tracks filled quantity as data at P9.1.
A self-loop is a transition that changes no state — what changes is accumulated
quantity, which is data, not lifecycle.

**Reversal cost today is the lowest it will ever be:** `qrp/core/order.py` has
100% branch coverage and **no dependants outside tests**. From P7 onward every
consumer of `OrderState` must handle whatever terminal set is chosen.
*Recommendation (a recommendation, not a decision): **1B** — the extra state costs
one enum member and 19 more test pairs, and the alternative permanently blurs a
risk decision against a market event in a platform whose central claim is that the
veto is independent and auditable. **2B**, with a note for P9.1 that if the
execution runtime naturally reaches for `transition(order, PARTIALLY_FILLED)` on
each fill, 2A is a one-line change and should be taken then.*

### 4.3 — ADR-0013 · Where the leakage guard lives

**Decision:** ratify `qrp/data/validation/leakage.py` as the single home of the
knowability guard and accept that the learning plane cannot reach it — or direct
an alternative placement before P3 adds the first consumer outside `qrp.data`.

The guard is the platform's one structural defence against look-ahead
(`skill.md` §8). It is written once and currently imported by **7 sites** across
`qrp/data/historical`, `qrp/data/cleaning` and `qrp/data/realtime`. The
duplication it prevents is not hypothetical: P2.3 found that Polars refuses to
compare aware datetimes whose zones are *named* differently, which was fixed once
for every consumer. A second implementation that agreed today would drift
silently, and the failure mode is a backtest that runs fine and is wrong.

**The tension.** Contract 9 forbids `qrp.evaluation`, `qrp.learning` and
`qrp.research_memory` from importing `qrp.data`. So the learning plane cannot use
the guard. The natural fix — move it to `qrp.core`, where `Event`'s single-row
version of the same rule already lives — is excluded by contract 1 and the AST
purity scan: `core` is dependency-free and the guard is a Polars frame operation.
Admitting Polars into the kernel is the one dependency decision the architecture
is arranged to avoid; reimplementing it row-wise in pure Python is a second
implementation by another name. Three coherent outcomes: **(a)** ratify as-built
and accept that the learning plane receives already-filtered frames — which is
arguably correct anyway, since it is a read-only observer; **(b)** create a
top-level package for the guard, which requires a `.importlinter` amendment
because contract 5 is `exhaustive`, plus new mutation cases; **(c)** relax contract
9 — which would be a constitutional change touching Core Axiom 6 and should not be
done for convenience.

**This is the fastest-rising reversal cost in the backlog.** Today it is 7
imports. Every P3 intelligence module and P4 feature module that guards
knowability adds one, and P3 begins next. *Recommendation (a recommendation, not a
decision): **(a)** — ratify the placement, record that the learning plane receives
filtered frames rather than filtering them, and revisit only if P12 finds a case
that genuinely needs the guard inside the learning plane.*

### 4.4 — ADR-0015 · Kafka client for the Redpanda log

**Decision:** select the Kafka-API client for `TECH_STACK.md` §3.15, or direct
that the selection wait for P13's measured volumes.

`TECH_STACK.md` §3.15 selects Redpanda "for operational simplicity and Kafka-API
reversibility, **not** latency claims", and names the Kafka wire protocol as the
streaming seam — but names no Python client. P2.3 therefore built the transport as
an adapter behind a deliberately narrow four-method Protocol (`publish`,
`consume`, `commit`, `committed_offset`) with an in-process implementation that
satisfies the whole contract.

`confluent-kafka` is the throughput leader and is **synchronous**, while
`RealTimeDataPort.stream` returns an `AsyncIterator`. Bridging them needs a thread
bridge, which puts a **second concurrency model** into the ingestion path with its
own ordering, shutdown and backpressure semantics — real machinery, untested, and
not what M2.3 was for. `aiokafka` is pure-Python asyncio, Apache-2.0, and matches
the declared surface with no bridge, at lower throughput. `kafka-python` is out on
maintenance.

**Reversal cost: zero.** No dependency was added; writing the adapter changes
nothing above the seam, and a test asserts the seam has not widened.
*Recommendation (a recommendation, not a decision): **`aiokafka`** — it matches the
declared surface without a bridge and carries no vendor entanglement, and the
reversibility hedge that justified Redpanda applies equally to it. Revisit only on
a measured throughput requirement, via a superseding ADR with a benchmark behind
it.*

### 4.5 — ADR-0004 · Repository layout (decision D2)

**Decision:** ratify the as-built flat layout and amend `ARCHITECTURE.md` §3.1's
indentation to match — or direct a move to `src/qrp/`.

`ARCHITECTURE.md` §3.1 draws one tree rooted at `qrp/` containing both the Python
packages *and* `rust/`, `docs/`, `tests/`, `config/`. That cannot be read
literally — no Python package contains a Cargo workspace — so the only coherent
reading is that `qrp/` in the diagram denotes *the repository*. M0.1 built the
flat layout because `ROADMAP.md` M0.1's own task list enumerates those directories
without the `qrp/` prefix. The ambiguity has been carried since.

**The dissent is substantive.** With a flat layout, `import qrp` from the
repository root resolves to the *working-directory source tree*, not the installed
distribution. For a pure-Python project that is untidy; for a **maturin-built
mixed Python/Rust project it is a correctness hazard**, because `maturin develop`
places the compiled extension into the source tree, so working tree and installed
package are the same files. A `src/` layout forces the suite to exercise the
installed artifact — the same test-what-you-deploy argument the platform applies
everywhere else. Against that: `pythonpath = ["."]` already makes imports
deterministic, CI's Python jobs run `uv sync --no-install-project` deliberately,
and the `wheels` job builds the real artifact separately.

**See §3.1 for a correction to this ADR's own cost estimate** — the move is
8 lines in 5 files, not "every import in the codebase". *Recommendation (a
recommendation, not a decision): decide it in this sitting either way. If moving,
the mutation-gate harness must move in the same commit (§2.2). Given the measured
cost, the argument for deferring further is weak — the decision should be made on
its merits rather than on a cost that turns out to be small.*

### 4.6 — ADR-0005 · Import-contract mutation gate (and its addendum)

**Decision:** ratify the gate as a sixth mandatory CI gate; **and separately**,
answer the addendum's question: may `dashboard` import `reporting`?

The gate exists because M0.1's acceptance criterion — "`lint-imports` passes with
all contracts" — turned out to be satisfiable by contracts enforcing nothing.
Contracts 2 and 5 used `:` believing it meant "independent"; import-linter's
semantics are the reverse. Both reported `KEPT` while constraining nothing, and
were exposed only by a manual probe. An exit-code assertion would not have caught
it: the probe broke four contracts at once, so contract 3 masked contracts 2 and
5. The gate therefore asserts **per named contract**, across 37 cases, and has
been **observed to fire** — inverting one delimiter leaves plain `lint-imports`
reporting "9 kept, 0 broken" while the gate fails and names the contract.

The gate costs ~17 s locally and grows with the matrix and the tree size; the
documented remediations are a session-scoped tree copy or `pytest-xdist` (the
latter needing its own §10 justification). It also carries a scoped Ruff ignore
for the subprocess invocation, recorded as configuration rather than an inline
`# noqa`.

**The addendum is a separate vote and should not be nodded through.**
`ARCHITECTURE.md` §3.2 places `dashboard`, `reporting` and `monitoring` in one
layer and says nothing about whether they may import one another; contract 5
currently uses `|`, forbidding it, and a mutation case asserts that. But a P13.1
dashboard rendering a tearsheet almost certainly wants what `reporting` already
produces, and under the strict reading it would have to duplicate that logic or
route it through `live`/`paper`. *Recommendation (a recommendation, not a
decision): ratify the gate; and on the addendum, **relax that one layer to `:`** —
duplicated knowledge is the anti-pattern `CONTRIBUTING.md` §23 names first, and
the change is 2 lines today versus a written dashboard at P13.*

### 4.7 — ADR-0006 · Configuration code/data split

**Decision:** ratify `qrp/config/` as configuration **code** and root `config/` as
Hydra YAML **data** with no `__init__.py`, and amend `ARCHITECTURE.md` §3.1's
single `config/` entry to name both.

§3.1 lists one directory described as "Hydra configs, Pydantic settings, risk
profiles" — mixing YAML data with Python code. M1.2 built them as two, and a test
(`test_config_directory_is_data_not_a_python_package`) keeps root `config/` free
of `__init__.py`.

That absence is load-bearing. An `__init__.py` there would invite
`from config.env.live import datastores` — reading a settings value directly,
bypassing both Hydra composition and the `config_hash` that binds a run to its
configuration. The result would be a run whose behaviour depended on a value never
included in its hash, silently breaking `ARCHITECTURE.md` §13's reproducibility
guarantee. The cost is two directories named `config`, mitigated by a one-line
rule: root is data, `qrp/` is code.

**Reversal cost: zero code.** *Recommendation (a recommendation, not a decision):
ratify, immediately after 0004 in the same sitting (§2.1).*

### 4.8 — ADR-0002 · Rust toolchain floor

**Decision:** amend `ROADMAP.md` P0 M0.1 *Failure Modes* from "pin Rust ≥1.64" to
"≥1.83".

Two constitutions disagree: `ROADMAP.md` M0.1 says ≥1.64, `TECH_STACK.md` §3.1
says PyO3 0.29+ requires ≥1.83, and §9 restates it as a load-bearing chain. They
cannot both be satisfied — a 1.64 toolchain cannot compile PyO3 0.29. This is now
**verified rather than assumed**: at Phase 1 closeout the workspace built for the
first time, `pyo3 = "0.29"` resolved to v0.29.0 and compiled under rustc 1.97.1.
The ≥1.64 figure appears to predate the PyO3 0.29 selection.

`rust-version = "1.83"` is already pinned in `rust/Cargo.toml` as the interim
resolution, CI sets `RUST_TOOLCHAIN: "1.83"`, and the dev Dockerfile pins
1.83.0. **Ratification changes prose only — zero code.** *Recommendation (a
recommendation, not a decision): amend. It is the cheapest item on the agenda and
removes a direct contradiction between two immutable documents.*

### 4.9 — ADR-0008 · Ports in `core`, implementations in adapters

**Decision:** ratify that a `ROADMAP.md` file listing under `qrp/core/` denotes
the **port**, not the adapter — and adopt it as the standing pattern.

M1.2 listed `qrp/core/di.py` and `qrp/core/logging.py` alongside "OTel
logging/tracing/metrics bootstrap" and a "DI container + plugin discovery". But
M1.1 had just established, and an AST scan now enforces, that `qrp/core` imports
nothing internal or external and performs no I/O. An OTel bootstrap is both; a
wired container resolves adapters, which §3.2 rule 4 forbids the domain from
importing. Implementing the file list literally would have broken the invariant
M1.1 had just proved. The files exist at the named paths; their contents were
split, with ports in `core` and adapters in `qrp/config/`.

**Reversal is architecturally excluded rather than expensive:** merging the 54
Protocol declarations back into adapters would break contract 1 and the
130-assertion purity scan. The real cost of ratifying is a reader following
`ROADMAP.md` literally finding less in `qrp/core/di.py` than the text implies,
and having to follow a docstring pointer.

*Recommendation (a recommendation, not a decision): ratify. It generalises to
P9's `BrokerPort` and every future port, so answering once removes a question
that would otherwise be re-litigated per milestone. §2.3 notes that confirming
this first also fixes the constraint ADR-0013 must satisfy.*

### 4.10 — ADR-0009 · Value-object idiom in the domain kernel

**Decision:** ratify "stdlib frozen slotted dataclasses in `qrp/core`; Pydantic at
adapter boundaries", and amend `ROADMAP.md` M1.1's "Pydantic/attrs value objects".

Neither option in M1.1's text was available as written. **`attrs` appears nowhere
in `TECH_STACK.md`**, so §10 forbids it without its own ADR. **Pydantic is
approved but scoped** to §3.3's Backend & API category — the adapter boundary
where untrusted external input arrives — not the domain kernel. M1.1 used
`@dataclass(frozen=True, slots=True)` with invariants in `__post_init__`, giving
`qrp/core` zero dependencies and allocation-light construction (measured: `Money`
900 ns, `Money.__add__` 1.3 µs, `Bar` 4.3 µs including all guards).

The accepted cost is that invariants are hand-written rather than declared, and
there is no free JSON schema for domain types — serialisation becomes an adapter
concern, which is arguably where it belongs. The ADR also records two CPython
sharp edges worth carrying forward: zero-argument `super().__post_init__()` raises
`TypeError` in a slotted subclass (so `Bar` and `Fill` dispatch explicitly), and
setting an unknown attribute raises `TypeError` rather than `FrozenInstanceError`.

**Reversal is architecturally excluded rather than expensive:** 12 value objects
would need rewriting, and a Pydantic dependency in `core` would break contract 1
and the purity scan. *Recommendation (a recommendation, not a decision): ratify.*

---

## 5. Discrepancies found on disk

Reported, not corrected — this brief modifies no existing ADR.

**5.1 — The conversational list was accurate.** The ten open ADRs on disk are
0002, 0004, 0005, 0006, 0008, 0009, 0010, 0012, 0013, 0015, all `Proposed`.
ADR-0001 is `Accepted`. No ADR exists that was never discussed, and no discussed
decision is unfiled.

**5.2 — "0005-addendum" is not a separate document.** The conversational list
names it as a distinct item. On disk it is a section *within* ADR-0005
(`## Addendum (Phase 1 closeout)`), which asks a question — may `dashboard` import
`reporting`? — genuinely separable from ratifying the gate itself. Treated here as
**one ADR with two independent votes**; §6's sheet reflects that.

**5.3 — ADR-0005 contains a stale cross-reference.** Line 117 reads: *"That
ambiguity is unresolved and pending **ADR-0003**."* The layout ambiguity is
**ADR-0004**; number 0003 is reserved for ArcticDB production licensing, as
`docs/adr/README.md` states explicitly. ADR-0005 was authored before the reserved
block was fixed. The reference is stale, not a second open decision. *Suggested
handling: correct it in whatever commit ratifies 0005, since amending a ratified
record afterwards is worse.*

**5.4 — Reserved numbers confirmed intact.** 0003, 0007, 0011, 0014 and 0016 have
no file on disk and remain reserved for `TECH_STACK.md` *Recommendations* Stage 1
triggers. Next free number is **0017**.

**5.5 — ADR-0003 remains open and unauthored.** ArcticDB production licensing.
Its trigger — a quote exceeding the data-infra budget, or upstream cadence
stalling beyond two quarters — has not fired. Nothing in Phases 0–2 depends on it.
Restated here so it is not lost.

---

## 6. Voting sheet

Eleven votes across ten ADRs (0005 carries two).

| # | ADR | Question | Author's recommendation |
|---|---|---|---|
| 1 | 0012 | Driver? Toolkit? Migration tool? | Decide all three together; no default offered |
| 2 | 0010 Gap 1 | 1A `REJECTED` / 1B `VETOED` / 1C no `Order` | **1B** |
| 3 | 0010 Gap 2 | 2A self-loop / 2B quantity as data | **2B**, revisit at P9.1 |
| 4 | 0013 | (a) ratify as-built / (b) new top-level package / (c) relax contract 9 | **(a)** |
| 5 | 0015 | `aiokafka` / `confluent-kafka` / defer to P13 | **`aiokafka`** |
| 6 | 0004 | Flat `qrp/` / move to `src/qrp/` | Decide now either way; cost is 8 lines |
| 7 | 0006 | Ratify the code/data split | **Ratify** (after vote 6) |
| 8 | 0005 gate | Ratify as a sixth mandatory CI gate | **Ratify** |
| 9 | 0005 addendum | `dashboard → reporting`: forbid / permit | **Permit** (relax to `:`) |
| 10 | 0002 | Amend `ROADMAP.md` to ≥1.83 | **Amend** |
| 11 | 0008 | Ratify ports-in-`core` as the standing pattern | **Ratify** |
| 12 | 0009 | Ratify stdlib dataclasses in `core` | **Ratify** |

Votes 6 and 7 are one item (§2.1). Vote 11 should precede vote 4 (§2.3). If the
sitting is short, votes 1, 2 and 4 are the ones that unblock scheduled work.

### Constitutional amendments implied

Six of these require editing an immutable document, which is itself a
tri-Authority act under `CONTRIBUTING.md` §2.4:

| Vote | Document | Change |
|---|---|---|
| 2 | `ARCHITECTURE.md` §10.1 | Add the veto edge(s) / `VETOED` state |
| 6 | `ARCHITECTURE.md` §3.1 | Distinguish repository root from the `qrp/` package |
| 7 | `ARCHITECTURE.md` §3.1 | Name both `config/` locations |
| 8 | `ARCHITECTURE.md` §12 | Add a sixth mandatory gate (ADR-0005 does not edit it) |
| 10 | `ROADMAP.md` P0 M0.1 | Rust floor ≥1.64 → ≥1.83 |
| 12 | `ROADMAP.md` P1 M1.1 | "Pydantic/attrs value objects" → stdlib dataclasses |
| 1, 5 | `TECH_STACK.md` §3.5, §3.15 | Record the selected tooling |

---

## References

- `CONTRIBUTING.md` §2.2, §2.3, §2.4, §13, §17, §23
- `ARCHITECTURE.md` §3.1, §3.2, §6.3, §6.4, §9, §10.1, §12, §13, §18
- `skill.md` §8, §15, §16, Core Axiom 6
- `TECH_STACK.md` §3.1, §3.3, §3.5, §3.15, §9, §10
- [ADR index](README.md) — statuses and reserved numbers
