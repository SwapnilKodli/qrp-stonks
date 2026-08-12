# ADR-0003: ArcticDB production licensing — the reserved trigger has fired

- **Status:** Proposed — awaiting Founder
- **Tier:** 3 (`GOVERNANCE.md` §4.2 — it bears on a dependency contract and on
  `qrp.data.historical`, the platform's system of record)
- **Reversal-Cost:** files=UNMEASURED, lines=UNMEASURED — **nothing has been
  decided or changed, deliberately.** The cost depends entirely on which
  resolution is chosen, and the options have not been evaluated: obtaining a
  licence costs no files; migrating off ArcticDB touches
  `qrp/data/historical/**` and everything reading through it, and would
  invalidate the M5.1 and M6.1a benchmark baselines measured against it.
  **Measure at ratification, against the commit that implements the chosen
  resolution.** A number now would be a guess presented as a measurement, which
  §8.8 forbids.
- **Date:** 2026-08-12
- **Milestone:** M-GOV.1
- **Decision requested:** *The number reserved for this record carried the
  trigger "quote exceeds data-infra budget." [ADR-0030](0030-zero-expenditure-until-profitability.md)
  sets that budget at zero, so the trigger has fired. What is the resolution?*

> **This record recommends nothing.** The alternatives need a research session
> this is not, and the central question in it is legal rather than technical.
> `docs/adr/README.md` has reserved 0003 for exactly this since Phase 0.

## Context

`ArcticHistoricalStore` is the platform's bitemporal point-in-time store — the
system of record behind `asof` reads, survivorship-free universe reconstruction
and as-of corporate-action application. It has been in the tree since P2.1.

The number 0003 was reserved with a stated trigger: **"quote exceeds data-infra
budget."** ADR-0030, ratified at the same sitting as this record is filed, sets
the budget to **zero** until QRP demonstrates profitable trading. A zero budget
is exceeded by any non-zero quote, so the trigger has fired without a quote
having been sought.

## Evidence

### The licence text shipped with the pinned version

**Source:** `LICENSE.txt`, distributed inside `arcticdb-6.20.0.dist-info`, which
is the version pinned in `uv.lock`. Quoted verbatim.

- **Licence:** Business Source License 1.1
- **Licensor:** Man Group Operations Limited
- **Licensed Work:** ArcticDB
- **Change License:** Apache License, version 2.0

**Additional Use Grant**, verbatim:

> You may make use of the Licensed Work under the terms of this License, provided
> that you may not use the Licensed Work for a Database Service.
>
> A "Database Service" is a commercial offering that allows third parties (other
> than your employees and contractors) to access the functionality of the
> Licensed Work by creating tables whose schemas are controlled by such third
> parties.

**Terms**, verbatim:

> The Licensor hereby grants you the right to copy, modify, create derivative
> works, redistribute, and make non-production use of the Licensed Work. The
> Licensor may make an Additional Use Grant, above, permitting limited production
> use.

**Change Date**, verbatim:

> For ArcticDB version 1.0 and all later version releases the change date is two
> years as of the release date of the respective version with the two-year term
> beginning for each individual version on the release date.

…and the standard BSL clause that follows:

> Effective on the Change Date, or the fourth anniversary of the first publicly
> available distribution of a specific version of the Licensed Work under this
> License, whichever comes first…

**The Change Date for 6.20.0 specifically is not recorded here**, because the
licence states it as a rule relative to that version's release date and the
release date is not stated in the shipped text. It is **two years from 6.20.0's
release**, whenever that was. Computing or inferring the date is exactly what
§8.8 forbids; it is obtainable from the release notes the licence points to.

### Two characterisations that do not agree

**This is recorded as a tension, and it is not resolved here.**

| Source | What it says |
|---|---|
| **The licence text above** | Grants copy, modify, derivative works, redistribute and **non-production use**; the Additional Use Grant then permits use **generally**, excluding only operating a *Database Service* — a commercial offering letting third parties create tables. |
| **The vendor's FAQ, as supplied by the Founder** | Free use covers **personal, academic and non-commercial** use; a commercial licence agreement is required for **any business use** — naming **research environments, development, and any activity from which economic benefit is derived.** |

**The gap is material and runs in one direction.** Read on the licence text alone,
the Additional Use Grant appears permissive: a research platform that does not
offer a database service to third parties is not obviously excluded. Read on the
FAQ, a research environment is named as requiring a paid licence.

Note also that the M-GOV.1 sitting's own framing described BSL as permitting
"non-production use" and requiring a paid licence for "production use", and as
converting "four years from first publication at the latest." **The shipped
licence differs on both points** — its Additional Use Grant permits more than
non-production use, and its Change Date is **two** years, not four, with four
being BSL 1.1's outer bound rather than this licensor's term. Recorded because
the argument should rest on the licence in the lockfile, not on a paraphrase.

**Which reading binds is a legal question, not an engineering one, and it is not
this record's to answer.** Whether a vendor FAQ can narrow an Additional Use
Grant is precisely the kind of question that needs qualified advice.

**This record makes no statement about whether the project's current use of
ArcticDB is compliant or non-compliant.** It states what the documents say.

## Blast radius, factually

- **`qrp.data.historical.ArcticHistoricalStore`** — the bitemporal store itself,
  its MinIO/LMDB backends and its `asof` / `tx_asof` contract.
- **Everything downstream of it**: universe reconstruction, corporate-action
  as-of factors, the golden-master PIT snapshots, and every feature and signal
  path that reads history.
- **The M5.1 and M6.1a benchmark baselines**, which were measured against it. A
  substitution invalidates them as comparisons; they would need re-measuring, not
  translating.
- **`.importlinter` contract 4** already confines the dependency: only
  `qrp.data` may import an adapter, and `tests/data/historical/test_asof_contract.py`
  asserts by AST walk that **no package outside `qrp.data.historical` imports
  `arcticdb`.** The seam exists and is enforced; this record does not have to
  establish it.

## Options, unevaluated

Listed so the shape of the decision is visible. **None is recommended, and none
has been costed.**

- **Obtain a commercial licence.** Directly contradicts ADR-0030 until profit is
  demonstrated.
- **Seek qualified advice on which reading binds**, and proceed on that.
- **Wait for the Change Date**, after which the pinned version becomes Apache-2.0.
  Two years from 6.20.0's release; the date is obtainable and not recorded here.
- **Migrate to an alternative** behind the existing seam.
- **Continue and revisit at the profitability threshold**, when ADR-0030 lifts.

**Evaluating these is out of scope for this record** and was explicitly excluded
from the milestone that filed it.

## Three-lens checklist

- [x] **Boundaries.** Nothing is touched. `qrp/data` is unchanged; the record is
      evidence, not a change.
- [x] **Scientific guarantee.** None threatened *by this record*. A future
      migration would threaten the point-in-time law's implementation, which is
      why the seam and its AST-enforced isolation are recorded above.
- [ ] **Maintainability.** **Unsure**, and unmeasurable until an option is
      chosen. That is why the reversal cost is UNMEASURED with a reason rather
      than estimated.

## Decision requested

*Which resolution, and on what timeline?* The trigger has fired; the record is
now visible at decision time rather than sitting in a reserved number. **Nothing
was migrated, no alternative was evaluated, and `qrp/data` was not touched.**
