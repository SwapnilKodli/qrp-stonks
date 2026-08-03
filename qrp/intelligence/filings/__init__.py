"""SEC EDGAR point-in-time filings ingestion (`ROADMAP.md` P3.1).

Three invariants hold here, each enforced by test rather than by convention:

**``available_ts`` is derived dissemination time.** Never ``filingDate``, never
``reportDate``. EDGAR's three timestamps answer three different questions, and
using the wrong one is look-ahead that produces a well-formed, correctly typed,
silently early artifact. The derivation lives in
:mod:`qrp.intelligence.filings.dissemination` and is a pure total function of
``acceptanceDateTime`` and form type.

**SEC fair access is enforced in code.** A token bucket caps requests at the
configured ceiling, and a descriptive operator ``User-Agent`` is mandatory —
`ARCHITECTURE.md` §19 makes both conditions of access, not performance tuning.
Exceeding them gets the operator's IP blocked from a public source the platform
depends on. No live EDGAR call runs in the default test suite.

**Amendments are new versions.** A 10-K/A links to the accession it amends and is
stored alongside it. The original stays readable at any ``asof`` predating the
amendment (`ARCHITECTURE.md` §6.3).

Entity resolution is **CIK only** and prefers precision to recall: an ambiguous
or unknown mention returns an explicit
:class:`~qrp.intelligence.filings.entities.UnresolvedMention`, never a probable
match. A wrong link silently corrupts every downstream join; a missing one is
merely absent.

XBRL financial-statement extraction is **not** in this milestone — submissions
metadata only.
"""

from __future__ import annotations

from qrp.intelligence.filings.client import (
    MAX_RETRY_AFTER,
    RETRYABLE_STATUSES,
    EdgarClient,
    EdgarClientError,
    EdgarSession,
    HttpFetcher,
    HttpResponse,
    RateLimiter,
    UrllibFetcher,
)
from qrp.intelligence.filings.dissemination import (
    EASTERN,
    NEXT_DAY_RELEASE,
    OWNERSHIP_CUTOFF,
    OWNERSHIP_FORMS,
    STANDARD_CUTOFF,
    Dissemination,
    DisseminationRule,
    derive_available_ts,
    derive_dissemination,
    is_business_day,
    is_ownership_form,
    next_business_day,
    observed_federal_holidays,
)
from qrp.intelligence.filings.entities import (
    CikResolver,
    CompanyRecord,
    ResolvedCik,
    UnresolvedMention,
    UnresolvedReason,
    normalise,
    pad_cik,
)
from qrp.intelligence.filings.ingest import (
    FILING_ANNOTATIONS_LIBRARY,
    FILING_COLUMNS,
    FILINGS_LIBRARY,
    FilingsIngestor,
    canonicalise_filings,
    filings_to_frame,
)
from qrp.intelligence.filings.parsing import (
    PARSE_RULE_ID,
    Filing,
    ParseResult,
    link_amendments,
    parse_acceptance,
    parse_event_date,
    parse_submissions,
)

__all__ = [
    "EASTERN",
    "FILINGS_LIBRARY",
    "FILING_ANNOTATIONS_LIBRARY",
    "FILING_COLUMNS",
    "MAX_RETRY_AFTER",
    "NEXT_DAY_RELEASE",
    "OWNERSHIP_CUTOFF",
    "OWNERSHIP_FORMS",
    "PARSE_RULE_ID",
    "RETRYABLE_STATUSES",
    "STANDARD_CUTOFF",
    "CikResolver",
    "CompanyRecord",
    "Dissemination",
    "DisseminationRule",
    "EdgarClient",
    "EdgarClientError",
    "EdgarSession",
    "Filing",
    "FilingsIngestor",
    "HttpFetcher",
    "HttpResponse",
    "ParseResult",
    "RateLimiter",
    "ResolvedCik",
    "UnresolvedMention",
    "UnresolvedReason",
    "UrllibFetcher",
    "canonicalise_filings",
    "derive_available_ts",
    "derive_dissemination",
    "filings_to_frame",
    "is_business_day",
    "is_ownership_form",
    "link_amendments",
    "next_business_day",
    "normalise",
    "observed_federal_holidays",
    "pad_cik",
    "parse_acceptance",
    "parse_event_date",
    "parse_submissions",
]
