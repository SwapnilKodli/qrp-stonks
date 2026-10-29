# ADR-0048: The two market-data agreements — read from source

- **Status:** Proposed
- **Tier:** 3 (`governance.md` §4.2 clause 2 — the path this record would
  release writes external data into durable storage — and §4.3, whose
  *unsure* on the binding question below escalates it)
- **Reversal-Cost:** files=UNMEASURED, lines=UNMEASURED — this record releases
  no code and none is written against it; the market-data path it bears on does
  not exist, so its footprint cannot be measured until a unit builds it. The
  record itself is documentation and reverts with `git revert`.
- **Date:** 2026-10-29
- **Milestone:** M-OBSERVE.1 U1
- **Deciders:** Founder (ratifies), Claude Code (drafts)

## Context

[ADR-0047](0047-alpaca-paper-trading.md) listed two agreements on Alpaca's
disclosures index that govern its market data, recorded both as **UNREAD**, and
said a market-data path may not be built until they are read:

- NASDAQ OMX Global Subscriber Agreement
- NYSE Market Data Display Services Agreement

`qrp/paper` honours that by having no `HistoricalDataPort` at all. This record
reads the two agreements and replaces UNREAD with what they say.

**This is the second reading.** M-OBSERVE.1 U1 was first committed on
2026-09-02 as `839859ed` on a branch that was never pushed; the machine that
held it is not this one, and the commit is not recoverable from the remote.
Nothing below is reconstructed from that commit or from memory of it. Both
documents were fetched again and read again.

**This record makes no compliance claim.** Reading an agreement and quoting it
is not a legal opinion, and neither the Founder nor Claude Code is qualified to
give one. What follows is what the documents say.

## Method

Both PDFs were fetched on 2026-10-29 from the URLs the disclosures index
(<https://alpaca.markets/disclosures>) links:

| document | URL | bytes | SHA-256 |
|---|---|---|---|
| NASDAQ OMX Global Subscriber Agreement | <https://files.alpaca.markets/disclosures/library/NASDAQ+OMX+Global+Subscriber+Agreement.pdf> | 427,324 | `54DC85B3E4A2A4D023A1DE66373F0221F868ECFA8F7638EF122DADE7E46A3B53` |
| NYSE Market Data Display Services Agreement | <https://files.alpaca.markets/disclosures/library/NYSE+Market+Data+Display+Services+Agreement.pdf> | 175,675 | `D5A672E2895C69398B3064E16719354940AA6F585F3C4F22E058FF0A778933E2` |

**The text was read from the files, not from a summary of them.** As at
ADR-0047, no PDF tool was available, so every `FlateDecode` stream was
decompressed and the text operators read directly, with glyph codes mapped
through each PDF's own `ToUnicode` tables (zero mapping conflicts). All ten
NASDAQ pages and all six NYSE pages were recovered. The hashes let a later
reader establish whether the documents have changed since.

**Searched, not assumed.** Occurrences across each document's full text:

| term | NYSE | NASDAQ |
|---|---|---|
| automat- | 0 | 1 — see finding 1 |
| robot / scrap- / crawl / spider | 0 | 0 |
| store / storage / retain / retention / archive | 0 | 0 |
| histor- | 0 | 0 |
| algorithm / non-display / program | 0 | 0 |
| display | 1 — the title only | 1 — see finding 4 |
| deriv- | 2 | 1 |
| commercial | 0 | 0 |
| Alpaca / IEX | 0 | 0 |

## What the documents are

- **NYSE**: headed *"Last Update: March 4, 2013"*, *"EXHIBIT B"*, *"(Usage-Based
  Services/Nonprofessional Subscriber Status) (Electronic Version)"*. The
  vendor's name is a blank: *"[NAME OF VENDOR/BROKER DEALER] ("Vendor")"*.
- **NASDAQ**: headed *"Version 2013.1"*, with an Appendix 1 of governing laws
  by market.

**Neither document names Alpaca, IEX, or any particular feed.** Which of
Alpaca's data products each agreement governs is not established by the
documents and is not asserted here. Nor do the documents establish whether
these 2013 texts are the versions currently in force; that they are the files
Alpaca links is all that was observed.

Both are **subscriber agreements**. They govern receiving and using market
data. They say nothing about routing orders, so nothing here bears on
`qrp/paper`'s order path.

## Findings

### 1. Neither agreement prohibits automated use, storage or retention

Unlike Kraken and NSE ([ADR-0045](0045-zero-cost-historical-price-sources.md)),
**neither document contains a clause against automated access**, and neither
mentions storing, retaining or archiving data. NASDAQ's single *automated*
occurrence concerns a Professional Subscriber furnishing data to customers,
which is not this use:

> "Professional or Business Subscribers may, on a non-continuous basis, furnish
> limited amounts of the Information to customers in written advertisements,
> correspondence or other literature or during voice telephonic conversations
> not entailing computerized voice, automated information inquiry systems or
> similar technologies."

**Silence is not permission.** Not finding a prohibition is reported as exactly
that, and is not read as a licence to store.

### 2. Both prohibit furnishing the data to anyone else

> NYSE ¶5: "Subscriber shall not furnish Market Data to any other person or
> entity."

> NASDAQ §1: "Subscriber may not sell, lease, furnish or otherwise permit or
> provide access to the Information to any other Person or to any other office
> or place."

NASDAQ adds an affirmative duty: *"Subscriber shall take reasonable security
precautions to prevent unauthorized Persons from gaining access to the
Information."*

### 3. Derived data is still the data

This is the finding with the most engineering reach.

> NYSE ¶1: "'Market Data' means … (c) all information that derives from any
> such information."

> NASDAQ §12: "Information also includes any element of Information as used or
> processed in such a way that the Information can be identified, recalculated
> or re-engineered from the processed Information or that the processed
> Information can be used as a substitute for Information."

So a `Bar`, a feature, or a committed test fixture computed from this data is
covered by finding 2 as much as the raw quote is. **That is the difference from
the ECB source in ADR-0045**, whose publisher intends redistribution and whose
real data could be committed as a fixture. It has three consequences:

- **Fixtures for any adapter against this data should be synthetic.** Whether a
  private repository hosted by a third party counts as furnishing is a legal
  reading and is not made here. A synthetic fixture never raises the question.
- **A public demo must never carry it.** The GitHub Pages demo built for the
  project review is synthetic today and must stay so.
- **Reports and logs that print a price inherit the restriction** once anything
  leaves the operator's own machine.

### 4. The non-professional question comes back, in different words

Each agreement has a cheaper non-professional tier. The two define it
differently.

> NYSE ¶9: "'Nonprofessional Subscriber' means any natural person who receives
> market data solely for his/her personal, non-business use and who is not a
> 'Securities Professional.'"

> NYSE ¶11: "If Subscriber is a Nonprofessional Subscriber, he or she shall
> receive Market Data solely for his or her personal, non-business use."

NASDAQ's U.S. definition turns on registration only. A Non-Professional is any
natural person who is not *"(a) registered or qualified in any capacity with
the SEC, the Commodities Futures Trading Commission, any state securities
agency, any securities exchange or association …"*, not an investment adviser,
and not employed by an exempt bank. But §1 then licenses the tier narrowly:

> NASDAQ §1(a): "For Non-Professional or Private Subscriber, the Information is
> licensed only for personal use."

NASDAQ also expects records to be kept: a Non-Professional *"shall comply
promptly with any reasonable request from NASDAQ OMX for information regarding
the Non-Professional Subscriber’s receipt, processing, display and
redistribution of the Information."*

**Whether a single operator's profit-seeking research system is "personal,
non-business use" is the same question ADR-0047 declined to answer**, in
different words. It is declined again here, for the same reason.

The NYSE questionnaire (¶12, questions A–K) is how a vendor determines status.
Several questions are close to this platform, for example *"H. Do you use the
capital of any other individual or entity in the conduct of your trading?"* and
*"J. Have you entered into any agreement to share the profit of your trading
activities …?"*. **They are the Founder's to answer**, about the Founder.

**UNVERIFIED: whether Alpaca determined this account's status.** NYSE ¶10 makes
that determination the vendor's duty before data is provided (*"unless Vendor
first properly determines that Subscriber qualifies"*). Whether it was done is
a fact about the account, not about the documents, and was not checked.

### 5. The data is not guaranteed

> NYSE ¶4: no Disseminating Party "guarantees the timeliness, sequence, accuracy
> or completeness of Market Data".

NASDAQ §5–7 disclaim all warranties and cap liability at the lesser of a
prorated month's credit or **$500**. Nothing new is required: M2.3's gap
detection already reports and never repairs, which is the posture these clauses
assume.

### 6. Either agreement can change or end on notice

> NASDAQ §10: "NASDAQ OMX may also alter any term of this Agreement with ninety
> (90) days written notice either to Distributor or Subscriber, and any use
> after such date is deemed acceptance of the new terms."

> NYSE ¶7: "Vendor may terminate this Agreement at any time, whether at the
> direction of the Authorizing SROs or otherwise."

**A reading has a date.** This one is pinned to the hashes above. Anything built
on it should check that the hashes still match, rather than trust this record
indefinitely.

## Not addressed — recorded as not found, not as absent

| topic | result |
|---|---|
| storing or retaining data; building a history | **not addressed** in either |
| algorithmic or non-display use | **not addressed** in either (the NYSE title says *Display Services*; the body never defines display) |
| which Alpaca feed each agreement governs | **not addressed** in either |
| fees for the non-professional tier | **not addressed** — NASDAQ §3 covers taxes and payment mechanics only |

## Decision

**This record replaces UNREAD with READ, and decides nothing else.** It
recommends nothing on the question that gates building:

1. **Does ADR-0047's ruling 3 extend to these agreements?** That ruling put the
   non-commercial reading *before live capital, not before paper*, and it was
   made about Alpaca's Terms. Whether the same placement holds for the
   *"personal, non-business use"* in NYSE ¶9 and the *"personal use"* in
   NASDAQ §1(a) is the Founder's call. It is not extended here by assumption.
2. **The Founder's answers to NYSE ¶12's questions** settle the factual half of
   non-professional status. Nobody else can supply them.

Until both are decided, `qrp/paper` stays as it is, with no
`HistoricalDataPort`. **What changes is why it is blocked:** it was blocked
because nobody had read the agreements; it is now blocked on a decision.

Whatever is decided, findings 2 and 3 already bind: the data and anything
derived from it is furnished to nobody, and fixtures are synthetic.

## Consequences

**Positive.**

- The blocker on Alpaca market data is now a named decision rather than an
  unread document.
- The constraint with the most reach, that derived data counts as the data,
  surfaced before any adapter or fixture existed. Fixing it later would have
  meant purging real-data fixtures from git history.
- Neither agreement contains an anti-automation clause, so the reason Kraken and
  NSE were excluded does not apply here.

**Negative, stated plainly.**

- **The binding question is still open.** The project now has two agreements
  plus Alpaca's Terms all turning on whether this use is personal and
  non-commercial, and none is answered.
- **The texts are from 2013**, and the documents do not establish that they are
  the versions in force.
- **The feed mapping is unknown.** This record cannot say which agreement covers
  which of Alpaca's data products.
- **Synthetic fixtures test the adapter, not the data.** That is a real loss of
  test realism compared with ADR-0045's committed ECB fixture.

## Three-lens checklist (`governance.md` §4.3)

- [x] **Boundaries.** No code, no new dependency, no contract change.
- [x] **Scientific guarantee.** Nothing here touches a `skill.md` standard or
      the point-in-time law. Finding 5's "not guaranteed" fits the existing
      gap-detection posture.
- [ ] **Maintainability — unsure.** The path this record bears on is unbuilt,
      so its reversal cost is unmeasured, and the legal question is
      unanswered. *Unsure* escalates one tier.

## Tier justification

**Tier 3.** Building against this data writes external data into durable
storage (`governance.md` §4.2 clause 2), and §4.3's *unsure* escalates the
record. Filed **`Proposed`**: Tier 3 ratification is the Founder's, and no agent
may ratify it.

## References

- [ADR-0047](0047-alpaca-paper-trading.md) — where these agreements were listed
  and recorded UNREAD, and the ruling whose extension is question 1
- [ADR-0045](0045-zero-cost-historical-price-sources.md) — the same
  read-the-terms method; the ECB fixture that finding 3 contrasts with
- [ADR-0030](0030-zero-expenditure-until-profitability.md) — why a professional
  data tier is not an option
- `governance.md` §8.6 — report the gap rather than resolve it by assumption
