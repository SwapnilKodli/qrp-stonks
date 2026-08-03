# News and macro ingestion

`ROADMAP.md` P3.2. Two sources, two knowability problems that are mirror images
of each other, and one shared access layer.

| | Anchor | Guarantee |
|---|---|---|
| **EDGAR** (M3.1) | `acceptanceDateTime`, stamped by the regulator, to the second | Strong — a derived dissemination instant |
| **News** (M3.2) | **none** | **Weaker** — receipt is an *upper bound* on knowability |
| **Macro** (M3.2) | The ALFRED vintage date | Strong on the day, imprecise within it |

That table is the honest summary. The rest of this document explains it.

---

## 1. News: a knowability model without an anchor

EDGAR hands over one authoritative dissemination time. News hands over nothing
comparable, and every candidate is unreliable **in a different direction**:

| Candidate | Why it cannot be trusted |
|---|---|
| Publication time | Publisher-asserted. Rounded to the minute or hour, sometimes **backdated** when a story is edited, occasionally simply wrong. |
| Receipt time | Reliable, but includes vendor latency — later than knowability for anyone who subscribed directly. |
| Syndication time | A wire copy can arrive **before** the originating publisher's own asserted timestamp. |
| Revision time | An edited story often keeps its original timestamp: the text changes, the timestamp does not. |

### The resolution

**`available_ts` is receipt time, from the injected `Clock`.**

Not because it is the earliest — it usually is not — but because it is **the only
timestamp the platform can defend**. Every other candidate is an assertion by a
third party with no obligation to us and, in the backdating case, an incentive to
be wrong. This is P2.3's streaming precedent applied to a source with worse
metadata: knowability is what *we* can prove we held.

**`event_ts` is the publisher's asserted publication time, recorded as-is.** Not
corrected, not clamped, not substituted. A rounded or backdated assertion is data
about the publisher, and it is kept as such.

**Every other candidate survives as provenance.** Discarding a timestamp is
irreversible, and M3.4 will want the syndication lag and the revision history.

### What this model does not guarantee — stated plainly

**`available_ts >= event_ts` does not hold.** A story received before its
asserted publication is the inversion case, and it is normal enough to have its
own flag. Persistence therefore uses `validate_schema`, never
`validate_observation`.

**Receipt is an upper bound, not an exact instant.** A subscriber with a direct
feed knew the story earlier than we did. A conservative consumer should read news
`available_ts` as "no later than this", and a strategy whose edge depends on
sub-second news latency should not be built on this path without a direct feed.

**This is weaker than EDGAR's guarantee, and the difference is not cosmetic.** A
filing's `available_ts` is derived from a regulator's own stamp; a story's is
derived from our network. Treating them as equivalent in a feature is a modelling
error the platform cannot catch for you.

### The flags

Reported through P2.2's annotation model, severity always `REVIEW`. Nothing is
corrected on the strength of a flag.

| Flag | Meaning |
|---|---|
| `received_before_published` | Receipt precedes asserted publication. Backdated on edit, or a syndicated copy outran the original. |
| `revised_after_publication` | Edited after publication while keeping its first timestamp, so `event_ts` describes text that has changed. |
| `syndicated_before_published` | A wire copy predates the original's own timestamp. |
| `no_publication_time` | No assertion at all; `event_ts` falls back to receipt. |

### Worked example — the backdated story

```
publisher asserts   2026-04-15T10:30:00Z
we received it at   2026-04-15T09:05:00Z   <- available_ts
```

`available_ts` is 09:05, so the story is readable from 09:05 — earlier than the
publisher claims it existed. `event_ts` stays at 10:30. Both are kept; an
annotation records the inversion. "Correcting" the publisher would be inventing a
fact, and correcting our receipt would destroy the one thing we know.

---

## 2. The provenance schema

Every candidate reaches storage as its own column. Provenance that lives only in
memory is lost on the first restart.

| Column | Source |
|---|---|
| `event_ts` | Publisher's assertion, or receipt where none was made |
| `available_ts` | **Receipt, from the `Clock`** |
| `tx_ts` | When the platform recorded it |
| `published_ts` | Raw publisher assertion, or null |
| `syndicated_ts` | Raw wire redistribution time, or null |
| `revised_ts` | Raw last-edit time, or null |
| `knowability_flags` | Pipe-delimited flags, empty when unremarkable |
| `story_id`, `source`, `url`, `headline` | Identity and audit |

---

## 3. Deduplication reports; it never merges

Syndication produces the same story at a dozen outlets within minutes. The
tempting operation is to collapse the cluster. **This pipeline does not**, for
three reasons, each a silent failure:

- **Which copy arrived first is information.** A wire beating the originating
  publisher by ninety seconds is a fact about feed latency — the fact a
  latency-sensitive strategy is built on. Merging destroys it.
- **The copies differ.** Wording and accuracy vary; M3.4's extraction will get
  different answers from different members. Choosing one now decides that
  question early and invisibly.
- **A duplicate verdict can be wrong.** Annotating a false cluster costs a
  reviewer a minute; merging one destroys a record.

### What clustering catches, and what it does not

Matching is on the **exact set** of distinguishing tokens after case,
punctuation, stop-word and ordering noise is removed. So it catches the dominant
syndication case — a wire story republished verbatim under a different URL — and
it does **not** catch a genuine rewording:

```
"Zeta Group to acquire Eta Systems for 2 billion"        -> cluster A
"ZETA GROUP TO ACQUIRE ETA SYSTEMS FOR 2 BILLION."       -> cluster A  (caught)
"Eta Systems to be acquired by Zeta Group in 2bn deal"   -> cluster B  (missed)
```

That is a deliberate direction of error. Catching rewordings needs stemming or a
similarity threshold, and a threshold is exactly where precision gets traded away
quietly — the same argument M3.1 makes for entity resolution. **Since nothing is
ever merged, a missed cluster loses no data at all**; an over-eager one would
assert a relationship that does not hold.

Clustering is deterministic and order-independent: the same set of stories yields
the same clusters however they arrived, which is what makes a replay reproducible.

---

## 4. Macro: vintages, the mirror-image problem

FRED serves **revised** series. ALFRED serves **vintages** — the values as they
stood at a past date. Reading a revised value in a historical context is
look-ahead in its purest form, and `skill.md` §8 names it as the canonical
point-in-time trap.

| Field | Meaning |
|---|---|
| `event_ts` | The period the observation covers |
| `available_ts` | **The vintage date** — when that value was first published |

A revision is a **new version, never an overwrite** (`ARCHITECTURE.md` §6.3), the
same discipline M3.1 applies to a 10-K/A.

### Worked example — a revision

```
Q1 2026 published 2026-04-29 -> 22610.500
Q1 2026 revised   2026-05-28 -> 22588.300
```

Both rows are stored, sharing an `event_ts` of 2026-01-01 and differing in
`available_ts`.

| Read | Returns | Why |
|---|---|---|
| as of 2026-03-15 | *nothing* | Q1 had not been published |
| as of 2026-05-15 | **22610.500** | the revision did not exist yet |
| as of 2026-06-15 | 22588.300 | the revision is now knowable |
| as of 2026-05-15, **run today** | **22610.500** | still — that is the point |

`series_asof` does this in two steps, in this order: P2.2's leakage guard narrows
to vintages released at or before `asof`, then the latest vintage *within that
narrowed set* is taken. `all_vintages_asof` is the audit view, showing superseded
vintages too.

### Precision, honestly

ALFRED reports a vintage as a **date, not an instant**. It is anchored at UTC
midnight on that date. That is conservative in the right direction — treating a
value as knowable from the start of its release day can make a backtest
optimistic by hours, whereas anchoring at end-of-day would hide a value genuinely
published that morning. **A strategy trading intraday on a macro release needs the
release time, which ALFRED does not provide, and must not rely on this field.**

### A series without vintage support

**Reported and skipped. Never substituted with the revised series.** Substituting
would answer a different question silently, and the error would be invisible in
every downstream number. If one observation lacks a vintage date, the whole series
is skipped: partial ingestion would look authoritative for the rows that did
parse.

---

## 5. Access compliance

Rate limits and terms of use are **conditions of access**, not tuning knobs
(`ARCHITECTURE.md` §19).

- **One rate limiter.** M3.1's token bucket, reused. A second limiter is a second
  way to breach a ceiling, and the two would diverge the first time one was tuned.
  Asserted by identity in `tests/intelligence/test_access_compliance.py`.
- **One HTTP seam.** M3.1's `HttpFetcher`, behind `qrp/intelligence/sources.py`.
  No transport type crosses a port boundary.
- **The credential never persists.** FRED takes its key as a query parameter, so
  every URL is redacted before it reaches a log line *or* a cache filename — the
  two places a leaked key outlives the run.
- **Zero network calls in the default suite.** Enforced by an autouse guard over
  the whole `tests/intelligence` tree, plus a scan asserting no test module or
  fixture names a real source host. That scan caught a genuine defect at M3.1.
- **Live tests are opt-in**, marked `live` and skipped unless their own
  environment flag is set.

### Scope

**GDELT or committed fixtures only.** Commercial vendors — RavenPack/Bigdata,
LSEG, Benzinga, Dow Jones — are out of scope: licensing is unresolved and
`TECH_STACK.md` §3.23 isolates them behind adapters for a later milestone.

---

## 6. Configuration

Nothing is hardcoded. The FRED credential is a **Vault reference**; the resolved
value never appears in configuration, in the config hash, or in a log.

```yaml
intelligence:
  news:
    base_url: https://api.gdeltproject.org
    user_agent: QRP Research (dev) research@example.com
    requests_per_second: 5
    cache_dir: .cache/gdelt
  macro:
    base_url: https://api.stlouisfed.org
    user_agent: QRP Research (dev) research@example.com
    requests_per_second: 5
    api_key: vault://qrp/dev/fred#api_key
    cache_dir: .cache/alfred
```

---

## 7. What is deliberately not here

**No NER, no relation extraction, no event typing, no sentiment.** Those are
M3.4. This milestone answers *when a story was knowable*, never *what it means* —
and the line matters, because a classifier's output would inherit whatever
knowability error the timestamp carried.

**No knowledge graph.** M3.3, blocked on ADR-0012.

---

## Related

- [`docs/edgar_ingestion.md`](edgar_ingestion.md) — the strong-anchor case, for
  comparison
- [`docs/data_cleaning.md`](data_cleaning.md) — the annotation model both sources
  reuse, and the leakage guard
- [ADR-0012](adr/0012-postgres-driver-and-migrations.md) — blocks M3.3
- [ADR-0013](adr/0013-leakage-guard-placement.md) — the guard's placement; this
  milestone adds consumers to it
