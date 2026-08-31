# ADR-0045: Zero-cost historical price sources

- **Status:** Accepted
- **Ratified:** 2026-08-31 by the Founder (S. Kodli), at M13.1 U0.
  **Accepted as filed.** The Context, Decision and Consequences below are
  unchanged from the `Proposed` record -- both limits in Consequences were
  read and accepted knowingly, and they are what was accepted. Rewriting
  the argument while ratifying it would ratify a different record.
- **Tier:** 3
- **Date:** 2026-08-31
- **Milestone:** `roadmap.md` M-DATA.1 U2
- **Deciders:** Founder (ratifies), Claude Code (drafts)
- **Reversal-Cost:** files=5, lines=1303 - measured at M-DATA.1 U3 by
  `git diff --numstat`, not estimated. `qrp/data/market/ecb.py` 507,
  `tests/data/market/test_ecb.py` 375, the committed fixture 415, a scoped
  `ruff.toml` entry 6, one empty package marker. Reversal is deletion plus the
  `ruff.toml` line; nothing is written to durable storage by the adapter itself,
  so no migration is involved.

## Context

Every component of this platform works and **none has seen a real price**. The
event engine, the cost model, the fill model, the risk veto, the composed
decision path, the converter and the trial ledger have only ever run on
generated fixtures. M-DATA.1 exists to close that, and this record fixes which
sources may be read.

ADR-0030 forbids expenditure until profitability, so a licensed feed is not
available. What remains is sources whose publisher **intends** public
redistribution, rather than commercial vendors' free tiers.

**This record makes no compliance claim.** Reading a terms document and quoting
it is not a legal opinion, and neither the Founder nor Claude Code is qualified
to give one. What follows is what the sources say, quoted from the sources, so
that a qualified reader can form a view.

## Method, and what it excludes

Every clause below was **fetched from the publisher's own page and quoted
verbatim**. Nothing here is filled in from a search summary, a secondary
description, or memory. That constraint has already saved this project once: the
first M-DATA.1 attempt recommended a source on a remembered impression of its
terms that the terms did not support.

Where a page could not be read, it is recorded as **UNREAD** and nothing is
asserted about it. An unread source is not a permissive source.

## Decision

**Adopt one source: the ECB euro foreign exchange reference rates.**

**Do not adopt a crypto exchange.** The Founder's ruling of 2026-08-30 named
"one crypto exchange's public market-data API". Four were attempted; the one
whose terms could be read **prohibits the mechanism outright**, and the other
three could not be read from the source. The ruling's premise did not survive
contact with the terms, which is reported rather than worked around.

## Sources

### ECB euro foreign exchange reference rates — ADOPTED

**Terms**, quoted verbatim from
<https://www.ecb.europa.eu/services/disclaimer/html/index.en.html>:

> "Copyright © for the entire content of this website: European Central Bank,
> Frankfurt am Main, Germany."

> "Users of this website may make free use of the information obtained directly
> from it subject to the following conditions:"

> "When such information is distributed or reproduced, it must appear accurately
> and the ECB must be cited as the source."

> "Where the information is incorporated in documents that are sold (regardless
> of the medium), the natural or legal person publishing the information must
> inform buyers, both before they pay any subscription or fee and each time they
> access the information taken from this website, that the information may be
> obtained free of charge through this website."

> "If the information is modified by the user (e.g. by seasonal adjustment of
> statistical data or calculation of growth rates) this must be stated
> explicitly."

**No clause addressing automated access, scraping or robots appears on that
page.** That is a statement about what was read, not a permission.

**Publication and knowability**, quoted verbatim from
<https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html>:

> "based on the daily concertation procedure between central banks across
> Europe, which normally takes place around 14:10 CET"

> "usually updated at around 16:00 CET every working day"

> "every working day, except on TARGET closing days"

| Property | Value | How established |
|---|---|---|
| Coverage | 40 currencies against EUR | the page's own table |
| History depth | 1999-01-04 → 2026-08-28, **7,080 daily rows, 43 columns** | downloaded `eurofxref-hist.zip` and counted |
| Adjustment convention | none — a reference rate is as-fixed; FX has no corporate actions, so no backward adjustment exists to create look-ahead | property of the instrument class |
| Credential | none; the historical file is an unauthenticated HTTPS GET | fetched without credentials, HTTP 200, `application/zip`, 638,177 bytes |
| Rate limits | **no published limit found on either page read** | recorded as not found, not as absent |
| Discontinued instruments | **retained in history** | see below |

**Discontinued-instrument coverage — the method, not an assertion.** The
historical file was downloaded and its columns compared against its newest row.
Twelve currencies carry history but are absent from the most recent observation:

```
BGN  CYP  EEK  LTL  LVL  MTL  ROL  SIT  SKK  HRK  RUB  TRL
```

`RUB` holds **4,333 observations, the last being 2022-03-01 at 117.201**, which
matches the ECB's own statement:

> "The ECB has therefore decided to suspend its publication of a euro reference
> rate for the Russian rouble until further notice. The ECB last published a
> EUR/RUB reference rate on 1 March 2022."

**So survivorship is avoidable here, conditionally.** A universe built from the
historical file is complete. A universe built from *currently quoted* currencies
silently drops twelve. The condition is the platform's to enforce, not the
source's — see M-DATA.1 U4.

### Crypto exchanges — NOT ADOPTED

**Kraken — READ. Prohibits the mechanism.** Quoted verbatim from
<https://www.kraken.com/legal/global-terms>:

> "use any web scraping, web harvesting, or data extraction methods to extract
> any data from Our Content; create, use, operate, or employ any bots, robots,
> parsers, spiders, scripts, programs, routines, or any other forms of
> automation to engage in any activity on Our Content"

> "develop any third-party applications that interact with Our Content without
> our prior written consent"

> "you are permitted to use our services, and Our Content made available to you
> as part of our services, but only for your own benefit"

This is the **same mechanism** that excluded NSE: the prohibition is on
automation itself, not on volume or on redistribution.

**Bitstamp — UNREAD.** <https://www.bitstamp.net/terms-of-use/> returned no
content to the fetch. Nothing is asserted about its terms.

**Gemini — UNREAD.** Both <https://www.gemini.com/legal/user-agreement> and the
`trust-user-agreement` document it links are client-rendered and returned no
agreement text. Nothing is asserted about its terms.

**Consequence.** One of four crypto sources was readable and it prohibits the
mechanism. Adopting an unread source would be exactly the failure this method
exists to prevent, so none is adopted. If a crypto source is wanted, the next
step is reading terms that can be read — not picking one and assuming.


## Ruling on the crypto half — 2026-08-31, Founder

**Crypto is dropped for v0.** Not deferred pending investigation: decided, on the
evidence in this record. One real asset class proves the machine, and revisiting
is a post-v0 question.

The operative clause, quoted from Kraken's global terms and repeated here so a
future reader need not re-derive it or re-fetch a page that may have moved:

> "use any web scraping, web harvesting, or data extraction methods to extract
> any data from Our Content; create, use, operate, or employ any bots, robots,
> parsers, spiders, scripts, programs, routines, or any other forms of
> automation to engage in any activity on Our Content"

The prohibition is on **the mechanism**, not on volume and not on
redistribution — which is the same shape that excluded NSE, and is why no volume
limit or attribution practice can satisfy it. Bitstamp and Gemini were recorded
**UNREAD** and remain so; an unread source is not a permissive one, and the next
step for crypto is terms that can be read, not a source picked and assumed.

## Rejected alternatives, carried with their operative clauses

These are recorded so a future reader need not re-derive why equities were
excluded.

**NSE (National Stock Exchange of India).** Rejected: the prohibition is on the
mechanism, and the permission is scoped away from this use.

> "You may not conduct any systematic or automated data collection activities …
> without our express written consent"

Access is for personal, non-commercial use, and "Research Activity" is defined
as being "for purposes other than trading or profit" — which is not what a
quantitative research platform does.

**Alpha Vantage free tier.** Rejected: its own terms name this use as
commercial. The free tier names "research, testing" and use "on behalf of a
corporation" as commercial use.

**A licensed equity feed.** Not taken. It is an expenditure and therefore an
ADR-0030 decision, which is the Founder's and is not made here.

## Consequences

**Positive.** The platform can read real prices without expenditure, without a
credential, and without a client library — the historical file is a plain HTTPS
GET of a zip, which keeps the call inside `refuse_network`'s chokepoint rather
than evading it through a vendor SDK's own transport.

**Negative, and stated plainly.**

- **One asset class only.** FX reference rates are daily, single-print, and have
  no intraday microstructure. Depth, queue position and market volume are not
  published, so a backtest over this source supplies them from configuration
  rather than from the venue. A cost model fed configured depth is measuring the
  configuration.
- **A reference rate is not a tradable price.** It is a concertation fixing, not
  a quote anyone dealt on. Nothing built on it should be read as an execution
  estimate.
- **No crypto source.** The ruling's second half is unfulfilled, on evidence.
- **Attribution is a standing obligation**, not a one-time act: the ECB must be
  cited as the source wherever this data is reproduced, and any modification
  stated explicitly.

## Tier justification

**Tier 3** under `governance.md` §4.2 clause 2: the change writes external data
into durable storage and its footprint exceeds the 50-line / 5-file threshold.
The reversal cost above was **measured at M-DATA.1 U3** by `git diff --numstat`
once the adapter existed. It was filed `UNMEASURED` with its reason until then,
because `governance.md` §4.2 requires a *measured* cost and an ADR written before
its code can only estimate one.

Filed **`Proposed`**. It is not ratified here; Tier 3 ratification is the
Founder's.
