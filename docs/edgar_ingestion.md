# SEC EDGAR point-in-time ingestion

`ROADMAP.md` P3.1, `ARCHITECTURE.md` §19. The first source in the Market
Intelligence Layer, and the substrate for the knowledge graph (M3.3) and features
(P4).

Three invariants hold in `qrp/intelligence/filings`, each enforced by test:

| Invariant | Enforced by |
|---|---|
| `available_ts` is **derived dissemination time**, never `filingDate` or `reportDate` | `test_pit.py`, `test_properties.py` |
| SEC fair access — ≤10 req/s and a mandatory operator `User-Agent` — is enforced **in code** | `test_client.py` |
| Amendments are **new versions**, never overwrites | `test_pit.py` |

---

## 1. The three-timestamp model

EDGAR exposes three timestamps. They answer three different questions and are not
interchangeable.

| Field | Question it answers | Used as |
|---|---|---|
| `acceptanceDateTime` | When did EDGAR accept the submission? | **Input** to the dissemination derivation |
| `filingDate` | What is the legal filing date? | Fallback for `event_ts` only |
| `reportDate` / `period` | What period does the filing describe? | `event_ts` |

**`available_ts` is derived, never read.** It is the earliest instant the filing
was publicly readable, computed from `acceptanceDateTime` and the form type.

Getting this wrong is the failure this module exists to prevent, and it is
invisible: an artifact timestamped with `reportDate` is well-formed, correctly
typed, passes every schema check — and makes an annual report readable on the last
day of the year it describes. Six weeks of look-ahead on the most heavily traded
disclosure of the year, with nothing raising.

### Why `available_ts >= event_ts` does not hold

A filing is frequently an **announcement about the future** (an 8-K naming a
future effective date) or a **report about the past** (a 10-K's period end). The
ordering guard `qrp.core.Event` applies would reject the first case outright.

So two things follow:

- **`Filing` is not a `core.Event`.** It carries the bitemporal triple and
  validates each timestamp as UTC, but not the ordering.
- **Persistence uses `validate_schema`, not `validate_observation`.** The same
  distinction P2.1 drew for corporate actions announced ahead of their ex-date.

> **Naming note.** The milestone brief specified `validate_schedule`. No such
> function exists; M2.1 shipped `validate_schema` (announcement-safe) and
> `validate_observation` (enforces the ordering). `validate_schema` is what the
> brief describes, and is what this module uses.

---

## 2. The dissemination rules, with a worked example each

Times are **Eastern**, resolved through `zoneinfo` so daylight saving is handled.
A fixed −05:00 offset would be an hour wrong for eight months of the year, which
straddles the cutoff.

| Rule | Condition | Result |
|---|---|---|
| `SAME_DAY` | Ordinary form, business day, **≤ 17:30 ET** | `available_ts` = acceptance |
| `SAME_DAY_OWNERSHIP` | Forms **3/4/5** (and `/A`), business day, **≤ 22:00 ET** | `available_ts` = acceptance |
| `NEXT_BUSINESS_DAY` | Past the applicable cutoff | Next business day, **06:00 ET** |
| `NON_BUSINESS_DAY` | Accepted on a weekend or federal holiday | Next business day, **06:00 ET** |

All four examples below are drawn from the committed fixture. Friday **13
February 2026** is the reference date; Monday **16 February** is Washington's
Birthday, so the weekend roll and the holiday roll compose.

### `SAME_DAY` — one second inside the cutoff

```
form              10-K
acceptance        Fri 2026-02-13 17:29:59 ET   (2026-02-13 22:29:59 UTC)
available_ts      Fri 2026-02-13 17:29:59 ET   (2026-02-13 22:29:59 UTC)
```
Readable that evening. The boundary is **inclusive** — 17:30:00 exactly is still
same-day.

### `NEXT_BUSINESS_DAY` — one second past it

```
form              10-Q
acceptance        Fri 2026-02-13 17:30:01 ET   (2026-02-13 22:30:01 UTC)
available_ts      Tue 2026-02-17 06:00:00 ET   (2026-02-17 11:00:00 UTC)
```
**Tuesday, not Monday.** Two seconds of acceptance-time difference against the
`SAME_DAY` example produce four days of availability difference.

### `SAME_DAY_OWNERSHIP` — the documented exception

```
form              4
acceptance        Fri 2026-02-13 19:00:00 ET   (2026-02-14 00:00:00 UTC)
available_ts      Fri 2026-02-13 19:00:00 ET   (2026-02-14 00:00:00 UTC)
```
An ordinary form accepted at the same instant would roll to Tuesday. The
extension runs to 22:00 ET; past that, ownership forms roll like anything else.

### `NON_BUSINESS_DAY` — outside the acceptance window

```
form              10-K
acceptance        Sat 2026-02-14 11:00:00 ET
available_ts      Tue 2026-02-17 06:00:00 ET
```
EDGAR does not accept filings on weekends, so this should not occur in real data.
The function is **total** anyway: an out-of-window acceptance must resolve to
something defensible rather than raise on the one filing nobody anticipated.

### Form classification is exact, not a prefix

`40-F` starts with a 4 and is **not** an ownership form. A `startswith`
implementation would give it a 22:00 cutoff and release it four and a half hours
early. Amendments inherit their parent's schedule: `4/A` is an ownership form.

An **unrecognised** form is treated as ordinary — the conservative reading, since
17:30 is the earlier cutoff and nothing releases early.

---

## 3. The holiday calendar

EDGAR closes on **federal** holidays. That set differs from NYSE trading
holidays: Good Friday closes the exchange but not the government.

**Computed from the statutory rules, not enumerated.** A literal table would need
extending every year and would be silently wrong the first year nobody remembered.
Rules are correct for any year in the window:

- fixed-date holidays with the weekend-observation rule (Saturday → preceding
  Friday, Sunday → following Monday);
- nth-weekday holidays (MLK, Washington's Birthday, Memorial, Labor, Columbus,
  Thanksgiving);
- Juneteenth from 2021.

One edge case is handled explicitly: a New Year's Day falling on a Saturday is
observed on the **preceding Friday**, which lands in December of the previous
year. Without it, 31 December 2021 would be a business day when the government was
closed.

### Coverage window

**Valid from 1971** — when the uniform Monday-holiday act took effect — with
Juneteenth from **2021**. EDGAR itself begins in 1993, comfortably inside the
window. A year before 1971 raises rather than guessing: returning a
plausible-looking set for 1960 would be fabricating a fact about a legal regime
that did not exist.

### Maintenance burden, stated plainly

**Congress creating or abolishing a federal holiday requires a code change here.**
That has happened once since 1983 (Juneteenth, 2021). There is no way to avoid it
without depending on a maintained calendar package, which `TECH_STACK.md` §10
would require an ADR for and which this milestone declined to add. The failure
mode is benign and visible: a new holiday would be treated as a business day, so
a filing would be marked available a day early on that day only — caught by the
first person who looks, rather than silently wrong forever.

---

## 4. SEC fair access

`ARCHITECTURE.md` §19 pins these as **access conditions, not performance tuning**.
Violating them gets the operator's IP blocked from a public source the whole
intelligence layer depends on.

### ≤10 requests per second, enforced by a token bucket

Politeness is not enforcement. A loop that happens to be slow today is a block
tomorrow. `RateLimiter` is a token bucket driven by the injected `Clock`:
`reserve(now)` **returns the delay** the caller must wait rather than sleeping, so
the policy is a pure function of (state, now) and a test can assert twenty
requests take at least a second without waiting a second.

The token is consumed **unconditionally**, taking the balance negative when the
bucket is dry. An earlier version reset it to zero instead; every second request
past the burst then found a freshly refilled token and waited for nothing, so
twenty requests completed in half a second — twice the ceiling, from a limiter
that looked correct. The debt is what makes the rate sustained rather than merely
bursty.

### A descriptive `User-Agent` is mandatory

EDGAR returns 403 without one. It is **settings-driven, never hardcoded**, and
validated at construction: absent, too vague to identify anyone, or apparently
carrying a credential all fail loudly. It is deliberately **not** a `SecretRef` —
it is sent in clear text to a third party on every request, so it must never hold
a secret, and keeping it visible in the hashed configuration is the point. It is
not logged: it is personal contact data, and the URL already traces the request.

### `Retry-After` is honoured, and bounded

429 and 503 are reported as "slow down", not swallowed. The delay is clamped to
120 s: a hostile or mistaken `Retry-After: 86400` must not park an ingestion run
for a day. A missing or unparseable header yields one second — enough to break a
tight loop, short enough not to stall on a malformed header.

### No live call in the default test suite

Every test runs against committed fixtures. A package-scoped autouse fixture
patches `urllib.request.urlopen` to fail loudly, so an accidental live call is a
test failure rather than traffic. Fixtures are served from `edgar.invalid` — a
reserved TLD that can never resolve — and a test asserts no other module in the
suite names the real host.

One `live`-marked test exercises the real endpoint, **skipped unless
`QRP_EDGAR_LIVE=1`**. It exists so the live path is deliberately exercisable: a
client nobody has ever pointed at the real endpoint is a client that fails the
first time it matters.

---

## 5. Amendments are new versions

`ARCHITECTURE.md` §6.3: corrections are new rows, never overwrites. A 10-K/A does
not mutate the 10-K.

Each amendment links to the latest earlier filing of the same base form via
`amends`. EDGAR does not state the link in submissions metadata, so it is
inferred — and where it cannot be inferred, `amends` stays `None` rather than
pointing at a guess.

The consequence that matters: an as-of read predating the amendment returns only
the original. That is what lets a backtest validated in February be re-run in June
and produce the same answer, even though the filer has since restated.

---

## 6. Entity resolution: CIK only, precision over recall

`ARCHITECTURE.md` §19 states the preference and the reason. **A wrong link is
worse than a missing one**: it silently corrupts every downstream join, and the
resulting feature computes, the backtest runs, and the number looks reasonable —
attached to the wrong company. A missing link is merely absent, and absence is
visible.

`CikResolver` returns `ResolvedCik` on an exact, unambiguous match and
`UnresolvedMention` on anything else:

| Reason | Meaning |
|---|---|
| `no_match` | Nothing matched the normalised surface form |
| `ambiguous` | Two issuers share the form — candidates recorded for a human |
| `not_yet_known` | A match exists but was not knowable at `asof` |
| `empty` | The mention was unusable |

There is **no confidence score and no threshold**, because a threshold is a place
to quietly trade precision away. Corporate suffixes are not stripped: "Delta Air
Lines" and "Delta Apparel" differ, and a normaliser aggressive enough to be useful
is aggressive enough to collide.

Resolution is **as-of**: a registry loaded today cannot resolve a mention as of
last year, or the future enters the backtest through the entity layer, where no
leakage guard is looking for it.

**Scope is CIK only.** LEI and FIGI mapping is `ROADMAP.md` P3.2.

---

## 7. What this milestone does not do

- **No XBRL** — submissions metadata only. Financial-statement extraction is
  separate work.
- **No knowledge graph.** M3.3 is blocked by ADR-0012 (Postgres tooling), and
  this milestone deliberately avoids Postgres so it is not blocked too.
- **No news, macro or alternative data** — later P3 milestones.
- **No NER or relation extraction** — P3.2.
- **No new dependency.** Stdlib `urllib` suffices for a GET with a custom header
  and JSON back, so `TECH_STACK.md` §10's bar was not reached. The
  `HttpFetcher` seam makes adopting `httpx` later one class and an ADR.

---

## Related

- [`docs/data_cleaning.md`](data_cleaning.md) — the leakage guard this module is
  the fourth consumer of, and the annotation model parse failures reuse
- [`docs/historical_store.md`](historical_store.md) — the bitemporal store behind
  persistence
- [`docs/realtime_ingestion.md`](realtime_ingestion.md) — the same receipt-versus-
  event-time distinction, for streaming
- [ADR-0012](adr/0012-postgres-driver-and-migrations.md) — blocks M3.3
