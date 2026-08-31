"""The ECB euro reference rates, read behind the existing historical port.

ADR-0045 adopts this source. **Attribution is a standing obligation**, quoted
there from the ECB's own disclaimer: *"When such information is distributed or
reproduced, it must appear accurately and the ECB must be cited as the source."*
:data:`ATTRIBUTION` carries that string so a report can render it, and so it
cannot be forgotten by being kept only in a document.

Why a local fetcher seam rather than the EDGAR one
--------------------------------------------------

`qrp/intelligence/filings/client.py` already has an ``HttpFetcher`` Protocol, a
``UrllibFetcher`` and a token-bucket ``RateLimiter``, and reusing them would be
the obvious move. `architecture.md` §3.2 contract 5 forbids it: ``intelligence``
sits **outside** ``data``, so this package may not import it. The seam here is
therefore deliberately minimal — a Protocol over "GET, get bytes and a status
back" — and duplicates the shape, not the policy.

**No dependency is added.** M-INFRA.1 established that stdlib ``urllib.request``
reaches an HTTP endpoint and, crucially, keeps the call **inside**
``refuse_network``'s chokepoint rather than evading it the way a client library's
own transport does.

A status code is not evidence of content
----------------------------------------

The M-DATA.1 survey found BSE returning **HTTP 200 carrying an HTML error page**.
Anything that trusts the status and parses the body will read that as data. So
every response is shape-checked before it is parsed, and the three ways it can be
wrong fail **distinguishably** — :class:`ContentShapeError` carries a ``kind`` so
a caller can tell "the server sent us a web page" from "the server sent us
nothing" from "the server sent us half a file".

Knowability is a property of the fixing, not of the filename
------------------------------------------------------------

The ECB's own page, quoted in ADR-0045: the rate is *"based on the daily
concertation procedure … which normally takes place around 14:10 CET"* and is
*"usually updated at around 16:00 CET every working day"*.

So **a rate labelled with date D is not knowable at the start of D**. Stamping it
at midnight would be the same look-ahead M-CONV.1 refused structurally for a
prediction stamped at its bar's open, arriving through the data layer instead.
:data:`PUBLICATION_HOUR_LOCAL` places availability at the publication time in
**Europe/Berlin**, which resolves CET and CEST correctly rather than assuming a
fixed UTC offset, plus :data:`PUBLICATION_MARGIN` because the source says
*"around"* and "around" is not a guarantee. The margin runs in the conservative
direction only: claiming a rate later than it arrived costs a few hours of
backtest; claiming it earlier is look-ahead.
"""

from __future__ import annotations

import csv
import io
import urllib.error
import urllib.request
import zipfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Final, Protocol
from zoneinfo import ZoneInfo

import polars as pl

from qrp.core.event import Timestamp
from qrp.core.exceptions import QRPError
from qrp.core.instrument import Instrument, InstrumentId
from qrp.knowability.guard import AVAILABLE_TS_COLUMN, require_knowable_at_write

#: The citation the ECB's terms require wherever this data is reproduced.
ATTRIBUTION: Final = (
    "Source: European Central Bank (ECB) euro foreign exchange reference rates"
)

#: The published historical file. A plain HTTPS GET of a zip, no credential.
HISTORICAL_URL: Final = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"

#: The timezone the publication time is quoted in. Named, not offset: the ECB
#: says "CET", and Europe/Berlin resolves CET and CEST across the year, so a
#: summer rate is not stamped an hour early.
PUBLICATION_ZONE: Final = ZoneInfo("Europe/Berlin")

#: "usually updated at around 16:00 CET every working day", quoted in ADR-0045.
PUBLICATION_HOUR_LOCAL: Final = time(16, 0)

#: Added to the publication time because the source says "around". Conservative
#: by construction: it can only make a rate look knowable LATER than it was.
PUBLICATION_MARGIN: Final = timedelta(hours=1)

#: Minimum rows a historical response must carry to be a plausible history. The
#: real file holds ~7,000 daily rows back to 1999; a handful means truncation,
#: and a truncated series that parses is the worst outcome available here.
MIN_HISTORICAL_ROWS: Final = 100

#: Self-imposed ceiling on requests per run. **The ECB publishes no rate limit on
#: either page read** (recorded in ADR-0045 as not found, not as absent). An
#: unbounded loop against a public good is the operator's problem to prevent, so
#: the cap is enforced in code and FAILS rather than throttling silently.
MAX_REQUESTS_PER_RUN: Final = 4


class EcbError(QRPError):
    """Base for every failure reading the ECB reference rates."""


class ContentShapeError(EcbError):
    """The response was not the file it claimed to be.

    Attributes:
        kind: Which way it was wrong -- ``"html"``, ``"empty"`` or
            ``"truncated"``. Carried as a field so a caller can distinguish the
            three without matching on prose, because they have different causes:
            an HTML body is usually an error page behind a 200, an empty body is
            usually a proxy, and a truncated one is usually a partial transfer.
    """

    def __init__(self, kind: str, message: str) -> None:
        """Record which shape failure occurred.

        Args:
            kind: The discriminator.
            message: The human-readable explanation.
        """
        super().__init__(message)
        self.kind = kind


class RateLimitError(EcbError):
    """More requests were attempted than the self-imposed ceiling allows."""


@dataclass(frozen=True, slots=True)
class HttpResponse:
    """One HTTP response, reduced to what a shape check needs.

    Attributes:
        status: The status code.
        body: The raw bytes. **Not decoded here** -- a shape check has to see
            the bytes to tell a zip from an HTML error page.
        content_type: The declared type, lowercased, or the empty string.
    """

    status: int
    body: bytes
    content_type: str


class Fetcher(Protocol):
    """Make a GET and return the response.

    A three-field seam, the same shape ``qrp/intelligence/filings`` uses, so a
    test can supply bytes without a socket and the default suite makes no
    network call.
    """

    def get(self, url: str) -> HttpResponse:
        """Fetch one URL.

        Args:
            url: The URL.

        Returns:
            The response.
        """
        ...


@dataclass
class UrllibFetcher:
    """The stdlib adapter. No dependency, and inside ``refuse_network``'s reach.

    Attributes:
        user_agent: Sent so the operator is identifiable to the publisher, the
            same courtesy `architecture.md` §19 makes mandatory for EDGAR. It
            carries no credential: it is sent in clear text to a third party.
        timeout_seconds: Bound on a single request.
        requests_made: How many requests this fetcher has performed.
    """

    user_agent: str
    timeout_seconds: float = 60.0
    requests_made: int = 0

    def get(self, url: str) -> HttpResponse:
        """Fetch one URL over HTTPS.

        Args:
            url: The URL.

        Returns:
            The response.

        Raises:
            RateLimitError: If this fetcher has already made
                :data:`MAX_REQUESTS_PER_RUN` requests. Raised rather than
                delayed: a silent throttle on a run that then returns a short
                series is indistinguishable from a short series.
            EcbError: If the request itself fails.
        """
        if self.requests_made >= MAX_REQUESTS_PER_RUN:
            raise RateLimitError(
                f"this run has already made {self.requests_made} request(s), "
                f"which is the self-imposed ceiling of {MAX_REQUESTS_PER_RUN}. "
                f"The ECB publishes no rate limit, so the ceiling exists to stop "
                f"this platform hammering a public good. It FAILS rather than "
                f"waiting, because a throttled run that returns a short series "
                f"is indistinguishable from a short series."
            )
        if not url.lower().startswith("https://"):
            raise EcbError(
                f"refusing to fetch a non-HTTPS URL: {url!r}. This is the check "
                f"S310 asks for, performed one line above the call rather than "
                f"waived: a `file:` or custom scheme reaching urlopen would read "
                f"the local filesystem under the name of a market-data fetch."
            )
        self.requests_made += 1
        request = urllib.request.Request(url, headers={"User-Agent": self.user_agent})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as resp:
                return HttpResponse(
                    status=int(resp.status),
                    body=bytes(resp.read()),
                    content_type=str(resp.headers.get("Content-Type", "")).lower(),
                )
        except urllib.error.URLError as error:
            raise EcbError(f"could not reach {url}: {error}") from error


def require_zip_shape(response: HttpResponse) -> bytes:
    """Refuse a response that is not actually a zip archive.

    **A status code is not evidence of content.** The M-DATA.1 survey found BSE
    answering 200 with an HTML error page; anything that trusts the status reads
    that page as data.

    Args:
        response: The response to check.

    Returns:
        The body, once it is established to be a zip.

    Raises:
        ContentShapeError: With ``kind`` of ``"empty"`` or ``"html"``.
        EcbError: If the status itself is not 200.
    """
    if response.status != 200:
        raise EcbError(f"HTTP {response.status} from the ECB historical file")
    if not response.body:
        raise ContentShapeError(
            "empty",
            "the response body is empty. A 200 with no bytes is not an empty "
            "dataset, it is a failed transfer or an interposed proxy, and "
            "treating it as 'no rows' would silently produce an empty universe.",
        )
    head = response.body[:512].lstrip().lower()
    if head.startswith((b"<!doctype", b"<html")) or b"<html" in head:
        raise ContentShapeError(
            "html",
            f"the response is an HTML document, not a zip archive, despite "
            f"HTTP {response.status} and Content-Type {response.content_type!r}. "
            f"This is the exact shape the M-DATA.1 survey found BSE returning: "
            f"a 200 carrying an error page. A status code is not evidence of "
            f"content.",
        )
    if not response.body.startswith(b"PK"):
        raise ContentShapeError(
            "html",
            f"the response does not begin with a zip local-file signature and "
            f"is not recognisably HTML either; Content-Type was "
            f"{response.content_type!r}. Refusing rather than guessing.",
        )
    return response.body


def read_historical_csv(archive: bytes) -> str:
    """Extract the single CSV member from the published archive.

    Args:
        archive: The zip bytes.

    Returns:
        The CSV text.

    Raises:
        ContentShapeError: With ``kind`` ``"truncated"`` if the archive cannot
            be opened or holds no member.
    """
    try:
        bundle = zipfile.ZipFile(io.BytesIO(archive))
        members = bundle.namelist()
    except zipfile.BadZipFile as error:
        raise ContentShapeError(
            "truncated",
            f"the archive begins like a zip but cannot be opened ({error}), "
            f"which is what a partial transfer looks like. Refused rather than "
            f"parsed, because half a price history parses.",
        ) from error
    if not members:
        raise ContentShapeError(
            "truncated", "the archive holds no members, so there is no file to read."
        )
    return bundle.read(members[0]).decode("utf-8")


def available_at(observation_date: datetime) -> datetime:
    """Return the instant a rate dated ``observation_date`` became knowable.

    Publication time in **Europe/Berlin**, so CET and CEST resolve correctly
    rather than being assumed a fixed offset, plus :data:`PUBLICATION_MARGIN`
    because the source says "around".

    Args:
        observation_date: The date the rate is labelled with.

    Returns:
        A timezone-aware UTC instant.
    """
    local = datetime.combine(
        observation_date.date(), PUBLICATION_HOUR_LOCAL, tzinfo=PUBLICATION_ZONE
    )
    return (local + PUBLICATION_MARGIN).astimezone(ZoneInfo("UTC"))


def parse_reference_rates(text: str) -> pl.DataFrame:
    """Parse the historical CSV into a knowability-stamped long frame.

    The published file is wide -- one column per currency -- which is a
    presentation choice, not a model. It is melted to one row per
    (date, currency) so a missing quote is an absent row rather than an empty
    cell, and so a discontinued currency's history survives as rows.

    Args:
        text: The CSV text.

    Returns:
        Columns ``date``, ``currency``, ``rate``, ``available_ts``.

    Raises:
        ContentShapeError: With ``kind`` ``"truncated"`` if the file holds fewer
            than :data:`MIN_HISTORICAL_ROWS` data rows.
    """
    rows = [row for row in csv.reader(io.StringIO(text)) if row and row[0].strip()]
    if len(rows) - 1 < MIN_HISTORICAL_ROWS:
        raise ContentShapeError(
            "truncated",
            f"the historical file holds {max(len(rows) - 1, 0)} data row(s), "
            f"below the {MIN_HISTORICAL_ROWS} a plausible history carries. The "
            f"published file goes back to 1999. A short series that PARSES is "
            f"the worst outcome available here: every downstream number stays "
            f"plausible and is computed over a fraction of the sample.",
        )
    header = [cell.strip() for cell in rows[0]]
    dates: list[datetime] = []
    currencies: list[str] = []
    rates: list[float] = []
    for row in rows[1:]:
        stamp = datetime.fromisoformat(row[0].strip())
        for index in range(1, len(header)):
            if index >= len(row):
                continue
            cell = row[index].strip()
            if not cell or cell == "N/A":
                continue
            dates.append(stamp)
            currencies.append(header[index])
            rates.append(float(cell))
    frame = pl.DataFrame(
        {
            "date": dates,
            "currency": currencies,
            "rate": rates,
            AVAILABLE_TS_COLUMN: [available_at(stamp) for stamp in dates],
        }
    ).with_columns(pl.col(AVAILABLE_TS_COLUMN).dt.replace_time_zone("UTC"))
    return require_knowable_at_write(frame)


@dataclass(frozen=True, slots=True)
class EcbReferenceRates:
    """The ECB reference rates, satisfying ``HistoricalDataPort``.

    The port is **reused, not forked**: P8.1c's parity property depends on there
    being exactly one execution-facing historical interface, and a second one
    with the same shape would make "backtest and live read the same way" a claim
    nothing checks.

    Attributes:
        rates: The parsed long frame.
    """

    rates: pl.DataFrame

    def read(
        self, instrument: Instrument, asof: Timestamp, *, adjusted: bool
    ) -> pl.DataFrame:
        """Read one currency's history as knowable at ``asof``.

        Args:
            instrument: The instrument; its ``figi`` carries the currency code.
            asof: Decision instant. Mandatory.
            adjusted: Required by the port. **Both values return the same rows,
                and that is a property of the asset class rather than an
                omission**: FX reference rates have no corporate actions, so no
                adjustment factors exist to apply. There is nothing here that
                could produce the backwards-adjustment look-ahead the flag
                exists to control.

        Returns:
            The rows for that currency knowable at ``asof``.
        """
        del adjusted
        return self.rates.filter(
            (pl.col("currency") == str(instrument.figi))
            & (pl.col(AVAILABLE_TS_COLUMN) <= asof)
        ).sort("date")

    def universe_asof(self, asof: Timestamp) -> Sequence[InstrumentId]:
        """Reconstruct the quoted universe as it stood at ``asof``.

        **Survivorship-free by construction, because it is built from history.**
        A currency the ECB has since stopped quoting still has rows before its
        last fixing, so it appears in any ``asof`` before that date -- which is
        the whole reason the universe is derived from the file rather than from
        the newest row. ADR-0045 records twelve such currencies.

        Args:
            asof: Decision instant. Mandatory.

        Returns:
            The currencies with at least one observation knowable at ``asof``.
        """
        known = self.rates.filter(pl.col(AVAILABLE_TS_COLUMN) <= asof)
        return [InstrumentId(code) for code in sorted(set(known["currency"].to_list()))]

    def corporate_actions_asof(
        self, instrument: Instrument, asof: Timestamp
    ) -> pl.DataFrame:
        """Return the corporate actions applicable at ``asof``: none, always.

        Empty **by construction, not by omission**. A currency has no splits,
        dividends or spin-offs, so there is no factor history that could be
        applied backwards. Stated here so a reader does not mistake an empty
        frame for an unimplemented method.

        Args:
            instrument: The instrument. Unused.
            asof: Decision instant. Unused.

        Returns:
            An empty frame with the factor columns.
        """
        del instrument, asof
        return pl.DataFrame({"date": [], "factor": []})


def load_from_response(response: HttpResponse) -> EcbReferenceRates:
    """Validate, parse and wrap one historical response.

    Args:
        response: The fetched response.

    Returns:
        The adapter.
    """
    return EcbReferenceRates(
        rates=parse_reference_rates(read_historical_csv(require_zip_shape(response)))
    )


def fetch_historical(
    fetcher: Fetcher, *, url: str = HISTORICAL_URL
) -> EcbReferenceRates:
    """Fetch and load the published historical file.

    Args:
        fetcher: The HTTP seam. Injected so the default suite can supply bytes.
        url: The URL to read.

    Returns:
        The adapter.
    """
    return load_from_response(fetcher.get(url))


def discontinued_at(rates: pl.DataFrame, asof: Timestamp) -> Mapping[str, datetime]:
    """Return currencies whose last observation precedes ``asof``, with that date.

    The mechanical form of ADR-0045's finding. A currency here was quoted once
    and is not any more, so a universe built from *currently quoted* names would
    silently omit it.

    Args:
        rates: The parsed frame.
        asof: Decision instant.

    Returns:
        Currency to its last observation date.
    """
    known = rates.filter(pl.col(AVAILABLE_TS_COLUMN) <= asof)
    if known.is_empty():
        return {}
    latest = known["date"].max()
    last = known.group_by("currency").agg(pl.col("date").max().alias("last"))
    stale = last.filter(pl.col("last") < latest)
    return dict(zip(stale["currency"].to_list(), stale["last"].to_list(), strict=True))
