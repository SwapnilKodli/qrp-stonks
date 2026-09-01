# ADR-0047: Alpaca paper trading — the terms, and what paper cannot tell you

- **Status:** Proposed
- **Tier:** 3 (`governance.md` §4.2 — it puts this platform's orders into an
  external venue's system for the first time, and §4.2 clause 1's
  irreversibility test applies to a submitted order: it cannot be un-submitted)
- **Reversal-Cost:** files=19, lines=2965 — **measured at M-PAPER.1 U2**, as
  this line previously undertook. 6 shipped modules and 1327 lines under
  `qrp/paper/`; 7 test modules, 6 fixtures and 1638 lines under `tests/paper/`.
  **The asymmetry worth naming is not the code**: `git revert` removes an
  adapter, and it does not un-place an order that reached a venue.
- **Date:** 2026-09-01
- **Milestone:** `roadmap.md` M-PAPER.1 U1 (filed), U2 (rulings recorded)
- **Deciders:** Founder (ratifies), Claude Code (drafts)

## Founder's rulings, 2026-08-31

Recorded here rather than in the argument below. **The argument is what was
filed; this is what was decided about it**, and the two must stay separable —
otherwise a later reader cannot tell which sentences were the case put and which
were the answer. Nothing under `## Context` or after it has been edited.

1. **Proceed on paper.** Fake money, a single operator, and nothing made
   available to others.
2. **Paper mode is the operating mode, not a stage.** The platform runs
   paper-only across many runs until the Founder has confidence in it. Live
   capital is not a near-term step. This is a design instruction as much as a
   permission: M-PAPER.1 U2's adapter is built for something exercised
   repeatedly rather than once for proof.
3. **A qualified reading of the non-commercial clause is required before live
   capital, not before paper.** The question this record declines to answer
   below stays open, and it gates live capital rather than this milestone.

The finding these rest on is the one filed below and it stands: Alpaca's Terms
contain no `robot`/`spider`/`scrape`/`crawl` clause — **searched, not assumed** —
so unlike Kraken and NSE the mechanism is not prohibited. What applies is
notice-and-discretion, triggered on making a User Application available to
others, which QRP does not do.

**The record's status is unchanged by these rulings.** It remains `Proposed`:
ratification is the Founder's act under `governance.md` §7.2 and recording a
ruling about a record's subject is not the same as accepting the record.

## Context

ADR-0030 forbids expenditure until profitability. An Alpaca **paper-only**
account costs nothing, so paper trading is not a spending decision. It is,
however, the first time this platform's orders reach a system it does not own.

`roadmap.md` P10 makes paper trading the step before live, and `governance.md`
§9 makes deployment to live capital non-delegable. This record covers **paper
only**. Nothing here authorises live trading, and the adapter M-PAPER.1 U2
builds is designed so that a live endpoint is not expressible at all.

**This record makes no compliance claim.** Reading a terms document and quoting
it is not a legal opinion, and neither the Founder nor Claude Code is qualified
to give one. What follows is what the source says.

## Method

Alpaca's disclosures index was read, the operative document identified, and its
clauses **quoted verbatim from Alpaca's own PDF**. The PDF's text layer did not
survive the fetch tool's extraction, so the file was decompressed and its text
operators read directly — the quotes below are from the document, not from a
summary of it.

Nothing here is filled in from marketing copy. `roadmap.md` M-PAPER.1 §0.5 named
the specific trap: Alpaca's docs say *"Anyone globally can create a paper only
account"*, and **that is a signup statement, not the terms governing automated
access by a profit-seeking system.** It is not quoted below because it is not an
operative term.

## What the terms say

From **Alpaca Terms and Conditions**,
<https://files.alpaca.markets/disclosures/library/TermsAndConditions.pdf>.

### The API is part of the Service — programmatic access is contemplated

> "The Alpaca website, Application Programming Interface ("API"), and mobile
> application for Android and iOS (collectively, the "Service") may include or
> make available certain content (the "Content"). Content includes, without
> limitation: (1) account positions, balances, transactions, confirmations, and
> order history; (2) general news and information, comment…"

**There is no clause prohibiting automation.** The words *robot*, *spider*,
*scrape* and *crawl* do not appear in the document — searched, not assumed.

**That is the structural difference from the two sources already excluded**, and
it is worth stating precisely because the surface impression is similar:

| source | mechanism |
|---|---|
| Kraken | **prohibits automation itself**: *"create, use, operate, or employ any bots, robots, parsers, spiders, scripts, programs, routines, or any other forms of automation"* |
| NSE | **prohibits automation itself**: *"You may not conduct any systematic or automated data collection activities … without our express written consent"* |
| Alpaca | **does not prohibit it.** The API is named as part of the Service |

### The clause that does apply — personal and non-commercial usage

Quoted in full, because the whole clause is the point:

> **Personal and Non-Commercial Usage**
>
> "Other than as set forth herein, you agree to use the Services and Content
> solely for your own personal and non-commercial purposes. Should you wish to
> use the Services and Content for any other purposes, including without
> limitation commercial usage, or making the Services and Content available to
> others through your own application (a "User Application"), you shall provide
> Alpaca with 30 days advance written notice prior to making such User
> Application available to others. Alpaca reserves the right to restrict your
> User Application's connectivity to the Service and Content, and may disallow
> any connectivity entirely, if Alpaca determines the User Application may
> interfere with Alpaca's Services or otherwise be detrimental to Alpaca, as may
> be determined in Alpaca's sole discretion."

**This is a notice-and-discretion clause, not a prohibition.** Where NSE and
Kraken say *you may not*, this says *you shall provide 30 days advance written
notice prior to making such User Application available to others*, and reserves
Alpaca's discretion to restrict.

**Whether this platform's use requires that notice is a legal reading, and it is
not made here.** The clause's notice trigger is written around *"making the
Services and Content available to others"*; QRP is operated by one person and
makes nothing available to anyone. Whether *"commercial usage"* by a
single-operator research system independently triggers the notice is exactly the
question a qualified reader should answer, and exactly the question an
implementer should not answer by default. `governance.md` §8.6 requires the gap
be reported rather than resolved by assumption.

### Not addressed in this document — recorded as not found, not as absent

Searched and **not present** in the Terms and Conditions:

| topic | result |
|---|---|
| paper vs live terms | **not addressed** — the document does not distinguish them |
| market-data redistribution | **not addressed here** |
| rate limits | **not addressed here** |

**Market data has its own agreements**, listed on the disclosures index and
**not read for this record** because M-PAPER.1 U3 is where market data is
decided:

- NASDAQ OMX Global Subscriber Agreement
- NYSE Market Data Display Services Agreement

Those are **UNREAD**. Nothing is asserted about them. U3 must read them before
any market-data path is built, and an unread agreement is not a permissive one.

## What the paper environment is, and is not

Stated here so no result computed against it is read as more than it is.

**What it is.** A simulated venue that accepts the same API calls as live,
issues its own keys and its own base URL, and returns order acknowledgements and
fills against real market prices.

**What it cannot tell you**, and this is the part that matters:

- **Your own market impact is not in it.** A paper fill does not move the book,
  so a strategy that would move the market against itself looks the same at any
  size. `architecture.md`'s square-root impact term is modelling exactly the
  thing paper omits.
- **Adverse selection is not in it.** Paper does not model the counterparty who
  filled you because they knew something. A fill you got in paper is not
  evidence you would have got it.
- **Queue position is simulated, not earned.** Real limit-order fills depend on
  where you actually sat in the queue.
- **A paper fill is not a fill.** It is an acknowledgement from a simulator that
  shares an API with a venue.

**So what paper proves is narrow and worth being precise about:** that the
platform's orders are well-formed enough for a real venue's system to accept,
that the round trip works, and that reconciliation compares our state against
**someone else's** rather than a simulator we wrote. It proves the plumbing. It
proves nothing about execution quality.

## Rejected alternatives, carried with their clauses

Recorded so nobody re-derives them.

**Kraken.** Rejected: prohibits the mechanism.

> "use any web scraping, web harvesting, or data extraction methods to extract
> any data from Our Content; create, use, operate, or employ any bots, robots,
> parsers, spiders, scripts, programs, routines, or any other forms of
> automation to engage in any activity on Our Content"

**NSE.** Rejected: prohibits the mechanism, and its permission is scoped away
from this use.

> "You may not conduct any systematic or automated data collection activities …
> without our express written consent"

Access is for personal, non-commercial use, and "Research Activity" is defined
as being "for purposes other than trading or profit".

**Bitstamp and Gemini.** Recorded **UNREAD** at ADR-0045 and still unread.

## Consequences

**Positive.** The platform can place an order into a real venue's system without
expenditure and without live capital. The paper endpoint is separate from live
by Alpaca's own design, which is what makes the unreachable-live-endpoint
constraint implementable rather than aspirational.

**Negative, stated plainly.**

- **The non-commercial clause is unresolved**, and this record does not resolve
  it. That is the one open question a qualified reader should close.
- **The market-data agreements are unread.** U3 is blocked on reading them.
- **A submitted order cannot be un-submitted.** `git revert` removes an adapter;
  it does not reach into a venue's system.
- **Nothing paper proves transfers to live execution quality.** See above.

## References

- Alpaca Terms and Conditions — the operative document, quoted above
- Alpaca disclosures index — <https://alpaca.markets/disclosures>
- [ADR-0030](0030-zero-expenditure-until-profitability.md) — why a paid feed is
  not taken; a paper account costs nothing
- [ADR-0045](0045-zero-cost-historical-price-sources.md) — the same
  read-the-terms method, and where Kraken and NSE were excluded
- [ADR-0010](0010-order-fsm-missing-edges.md) — `VETOED` is ours, `REJECTED` is
  the venue's; M-PAPER.1 U2 maps an Alpaca rejection to `REJECTED`
- `governance.md` §8.6, §9 — report the gap; live capital is non-delegable
