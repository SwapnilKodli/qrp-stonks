"""The EDGAR client: rate limiting, identification, and the HTTP seam.

`architecture.md` §19 pins SEC fair-access terms. They are **access conditions,
not performance tuning**, and violating them gets the operator's IP blocked from a
public data source the platform depends on:

- **≤10 requests per second**, enforced by a token bucket **in code**. Politeness
  is not enforcement; a loop that happens to be slow today is a block tomorrow.
- **A descriptive ``User-Agent`` identifying the operator is mandatory.** EDGAR
  returns 403 without one. It comes from settings, is never hardcoded, and must
  not carry a secret — it is sent in clear text to a third party on every
  request.
- **``Retry-After`` is honoured** on 429 and 503, with a bounded backoff.

Two design choices follow from those constraints.

**Time is injected.** The bucket is driven by the ``Clock``, never
``datetime.now()``. That is what makes "20 requests are capped at 10/s" a test
that runs instantly and deterministically instead of one that sleeps two seconds
and flakes on a loaded machine.

**Waiting is injected too.** :meth:`RateLimiter.reserve` *returns* the delay a
caller must wait rather than sleeping itself, so the policy is a pure function of
(state, now) and the sleeping is somebody else's problem. Tests assert the delays;
production hands them to a sleeper.

**No HTTP library type crosses this module's boundary.** :class:`HttpFetcher` is a
three-field seam over "make a GET, get bytes back", satisfied here by a stdlib
``urllib`` adapter. Swapping in ``httpx`` later — which `tech_stack.md` §10 would
require an ADR for — changes one class and nothing above it, the same discipline
P2.3 applied to the Kafka transport.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Final, Protocol

from qrp.core.clock import Clock
from qrp.core.event import Timestamp
from qrp.core.exceptions import InvariantViolationError, QRPError
from qrp.core.logging import LoggerPort, LogLevel, LogRecord
from qrp.data.historical.audit import Lineage

#: HTTP statuses that carry a ``Retry-After`` and mean "slow down", not "fail".
RETRYABLE_STATUSES: Final = frozenset({429, 503})

#: Ceiling on any single honoured ``Retry-After``. A hostile or mistaken header
#: of 86400 must not park an ingestion run for a day; it should fail and be seen.
MAX_RETRY_AFTER: Final = timedelta(seconds=120)

#: Substrings that must never appear in a User-Agent. The header is sent in clear
#: text to a third party, so a credential pasted into it is disclosed on every
#: request — and the value is recorded in the config hash besides.
SECRET_MARKERS: Final = ("vault://", "secret", "password", "token", "api_key")


class EdgarClientError(QRPError):
    """An EDGAR request failed in a way the caller must handle.

    A ``qrp.core`` exception rather than ``urllib.error.HTTPError``: the domain
    must be able to handle a failure without importing the HTTP library, which
    is the same boundary rule the execution conformance suite enforces at P2.3.
    """


@dataclass(frozen=True, slots=True, kw_only=True)
class HttpResponse:
    """A response, reduced to what this module needs.

    Attributes:
        status: HTTP status code.
        headers: Response headers, lower-cased keys.
        body: Raw body bytes. Decoding is the caller's business.
    """

    status: int
    headers: Mapping[str, str]
    body: bytes


class HttpFetcher(Protocol):
    """The HTTP seam. Deliberately one method wide."""

    def get(self, url: str, headers: Mapping[str, str]) -> HttpResponse:
        """Perform a GET.

        Args:
            url: Absolute URL to fetch.
            headers: Request headers, including the mandatory ``User-Agent``.

        Returns:
            The response, including non-2xx statuses — this layer reports, it
            does not decide.

        Raises:
            EdgarClientError: On a transport failure.
        """
        ...


@dataclass(frozen=True, slots=True)
class UrllibFetcher:
    """A stdlib ``urllib`` adapter for :class:`HttpFetcher`.

    Stdlib rather than a third-party client because EDGAR needs a GET with a
    custom header and JSON back, which ``urllib`` does without a dependency
    (`tech_stack.md` §10, which names no outbound HTTP client). If streaming,
    connection pooling or HTTP/2 ever matter, the seam above makes that an ADR
    and one class — not a rewrite.

    Attributes:
        timeout_seconds: Socket timeout. An unbounded request can hang an
            ingestion run indefinitely on a half-open connection.
    """

    timeout_seconds: float = 30.0

    def get(self, url: str, headers: Mapping[str, str]) -> HttpResponse:
        """Perform a GET over HTTPS.

        Args:
            url: Absolute ``https://`` URL.
            headers: Request headers.

        Returns:
            The response.

        Raises:
            EdgarClientError: On a transport failure, or a non-HTTPS URL. Plain
                HTTP is refused rather than upgraded: a silent downgrade would
                send the operator-identifying header in clear text.
        """
        if not url.startswith("https://"):
            raise EdgarClientError(
                f"refusing to fetch a non-HTTPS URL: {url!r}. The User-Agent "
                f"identifies the operator and is not sent over plain HTTP."
            )
        request = urllib.request.Request(url, headers=dict(headers), method="GET")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as raw:
                return HttpResponse(
                    status=int(raw.status),
                    headers={k.lower(): v for k, v in raw.headers.items()},
                    body=raw.read(),
                )
        except urllib.error.HTTPError as exc:
            return HttpResponse(
                status=int(exc.code),
                headers={k.lower(): v for k, v in exc.headers.items()},
                body=exc.read(),
            )
        except OSError as exc:
            raise EdgarClientError(f"transport failure fetching {url!r}") from exc


@dataclass(eq=False)
class RateLimiter:
    """A token bucket capping request rate, driven by an injected clock.

    Attributes:
        per_second: Sustained request ceiling. SEC fair access is 10.
        capacity: Burst allowance. Equal to ``per_second`` here, so a burst
            cannot exceed one second's worth.
        tokens: Tokens currently available.
        updated_at: When ``tokens`` was last recomputed, or ``None`` before the
            first reservation.

    Raises:
        InvariantViolationError: If the rate or capacity is not strictly
            positive. There is no "unlimited" setting, by construction.
    """

    per_second: float
    capacity: float
    tokens: float = 0.0
    updated_at: Timestamp | None = None

    def __post_init__(self) -> None:
        """Validate the rate and prime the bucket full.

        Raises:
            InvariantViolationError: If the rate or capacity is non-positive.
        """
        if self.per_second <= 0 or self.capacity <= 0:
            raise InvariantViolationError(
                f"rate limit must be strictly positive; got per_second="
                f"{self.per_second}, capacity={self.capacity}. There is no "
                f"unlimited setting: SEC fair access is a condition of use "
                f"(architecture.md 19)."
            )
        self.tokens = self.capacity

    def reserve(self, now: Timestamp) -> timedelta:
        """Consume a token, returning how long the caller must wait first.

        Pure in effect apart from advancing the bucket: it never sleeps. The
        caller decides how to wait, which is what lets a test assert the policy
        without a real delay.

        The token is consumed **unconditionally**, taking the balance negative
        when the bucket is dry, and the returned delay is how long that debt takes
        to clear. An earlier version reset the balance to zero instead: every
        second request past the burst then found a freshly refilled token and
        waited for nothing, so twenty requests completed in half a second — twice
        the ceiling, from a limiter that looked correct. The debt is what makes
        the rate sustained rather than merely bursty.

        Args:
            now: Current instant, from the injected ``Clock``.

        Returns:
            Zero if a token was available, otherwise the delay until the balance
            returns to zero.
        """
        if self.updated_at is not None:
            elapsed = (now - self.updated_at).total_seconds()
            self.tokens = min(self.capacity, self.tokens + elapsed * self.per_second)
        self.updated_at = now

        self.tokens -= 1.0
        if self.tokens >= 0:
            return timedelta(0)
        return timedelta(seconds=-self.tokens / self.per_second)


@dataclass(frozen=True, slots=True, kw_only=True)
class EdgarSession:
    """Access configuration for EDGAR.

    A local value object rather than the Pydantic settings model, following the
    ``StoreLocation`` precedent from P2.1: the composition root reads settings
    and builds this, so the adapter never depends on the settings library.

    Attributes:
        base_url: EDGAR origin. Settings-driven; never a literal at a call site.
        user_agent: Descriptive operator identification. **Mandatory.**
        requests_per_second: Fair-access ceiling.
        cache_dir: Where fetched responses are cached, or ``None`` to disable.

    Raises:
        InvariantViolationError: If the User-Agent is missing, too vague to
            identify anyone, or appears to contain a credential.
    """

    base_url: str
    user_agent: str
    requests_per_second: float
    cache_dir: Path | None = None

    def __post_init__(self) -> None:
        """Validate the operator identification.

        Raises:
            InvariantViolationError: If the User-Agent is absent, implausibly
                short, or looks like it carries a secret.
        """
        agent = self.user_agent.strip()
        if not agent:
            raise InvariantViolationError(
                "a descriptive User-Agent identifying the operator is mandatory: "
                "EDGAR returns 403 without one, and SEC fair access requires "
                "contactability (architecture.md 19). Set "
                "`intelligence.edgar.user_agent` in configuration."
            )
        if "@" not in agent or len(agent) < 10:
            raise InvariantViolationError(
                f"User-Agent {agent!r} does not identify a contactable operator. "
                f"SEC fair access expects a name and an address, e.g. "
                f"'QRP Research research@example.com'."
            )
        lowered = agent.lower()
        if any(marker in lowered for marker in SECRET_MARKERS):
            raise InvariantViolationError(
                "the User-Agent appears to contain a credential. It is sent in "
                "clear text to a third party on every request and is recorded in "
                "the config hash; put a contact address there, never a secret."
            )


@dataclass(frozen=True, slots=True, kw_only=True)
class EdgarClient:
    """Fetches EDGAR JSON under the fair-access rules.

    Attributes:
        session: Endpoint, identification and rate ceiling.
        fetcher: The HTTP seam. No library type escapes it.
        limiter: Token bucket, shared across calls so the ceiling is global.
        clock: The only time source in this module.
        logger: Sink for structured request records.
        lineage: Run identity stamped on every log line.
        waits: Delays the limiter required, in order. Recorded rather than slept
            so a caller can honour them and a test can assert them.
    """

    session: EdgarSession
    fetcher: HttpFetcher
    limiter: RateLimiter
    clock: Clock
    logger: LoggerPort
    lineage: Lineage
    waits: list[timedelta] = field(default_factory=list)

    def submissions(self, cik: str) -> Mapping[str, object]:
        """Fetch a company's submissions metadata.

        Args:
            cik: Ten-digit zero-padded CIK, e.g. ``0000320193``.

        Returns:
            The decoded submissions document.

        Raises:
            EdgarClientError: If the request fails or the body is not JSON.
        """
        return self.fetch_json(f"{self.session.base_url}/submissions/CIK{cik}.json")

    def fetch_json(self, url: str) -> Mapping[str, object]:
        """Fetch and decode a JSON document under the rate limit.

        Args:
            url: Absolute URL.

        Returns:
            The decoded document.

        Raises:
            EdgarClientError: On a non-200 status, a retryable status, or a body
                that is not a JSON object.
        """
        cached = self._read_cache(url)
        if cached is not None:
            return cached

        response = self._fetch(url)
        try:
            decoded = json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise EdgarClientError(f"response from {url!r} is not valid JSON") from exc
        if not isinstance(decoded, dict):
            raise EdgarClientError(
                f"expected a JSON object from {url!r}; got {type(decoded).__name__}"
            )
        self._write_cache(url, response.body)
        return decoded

    def _fetch(self, url: str) -> HttpResponse:
        """Perform one rate-limited request and classify the response.

        Args:
            url: Absolute URL.

        Returns:
            A 200 response.

        Raises:
            EdgarClientError: On any non-200 status.
        """
        wait = self.limiter.reserve(self.clock.now())
        self.waits.append(wait)
        response = self.fetcher.get(url, self._headers())
        self._log(url, response.status, wait)

        if response.status in RETRYABLE_STATUSES:
            raise EdgarClientError(
                f"EDGAR asked us to slow down: HTTP {response.status} on {url!r}, "
                f"Retry-After {self.retry_after(response)}. Honour it before "
                f"retrying; repeated disregard triggers an IP block "
                f"(architecture.md 19)."
            )
        if response.status != 200:
            raise EdgarClientError(f"HTTP {response.status} fetching {url!r}")
        return response

    def retry_after(self, response: HttpResponse) -> timedelta:
        """Return the bounded delay a response asks for.

        Args:
            response: The response carrying a ``Retry-After`` header.

        Returns:
            The requested delay, clamped to :data:`MAX_RETRY_AFTER`. A missing or
            unparseable header yields one second — enough to break a tight loop,
            short enough not to stall a run on a malformed header.
        """
        raw = response.headers.get("retry-after", "")
        try:
            requested = timedelta(seconds=float(raw))
        except ValueError:
            return timedelta(seconds=1)
        return min(max(requested, timedelta(0)), MAX_RETRY_AFTER)

    def _headers(self) -> Mapping[str, str]:
        """Build the request headers.

        Returns:
            Headers including the mandatory operator identification.
        """
        return {
            "User-Agent": self.session.user_agent,
            "Accept": "application/json",
            "Accept-Encoding": "gzip, deflate",
        }

    def _cache_path(self, url: str) -> Path | None:
        """Return the cache file for a URL, or ``None`` if caching is off.

        The key is the URL's path with separators flattened, not a hash: a cache
        directory a human can read is one a human can audit, and these documents
        are public.

        Args:
            url: Absolute URL.

        Returns:
            The cache path, or ``None``.
        """
        if self.session.cache_dir is None:
            return None
        key = (
            url.removeprefix(self.session.base_url)
            .strip("/")
            .removesuffix(".json")
            .replace("/", "_")
        )
        return self.session.cache_dir / f"{key or 'index'}.json"

    def _read_cache(self, url: str) -> Mapping[str, object] | None:
        """Return a cached document if one exists.

        Args:
            url: Absolute URL.

        Returns:
            The decoded document, or ``None`` on a miss or an unreadable entry.
            A corrupt cache entry is a miss, never an error: the remedy is to
            fetch again, and failing an ingestion run over a bad cache file would
            be the cache making things worse.
        """
        path = self._cache_path(url)
        if path is None or not path.is_file():
            return None
        try:
            decoded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return None
        return decoded if isinstance(decoded, dict) else None

    def _write_cache(self, url: str, body: bytes) -> None:
        """Store a response body, ignoring cache-write failures.

        Args:
            url: Absolute URL.
            body: Raw response body.
        """
        path = self._cache_path(url)
        if path is None:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
        except OSError:
            self._log(
                url, status=0, wait=timedelta(0), event="edgar.cache_write_failed"
            )

    def _log(
        self,
        url: str,
        status: int,
        wait: timedelta,
        *,
        event: str = "edgar.request",
    ) -> None:
        """Emit one structured request record.

        The User-Agent is **not** logged. It is not a secret, but it is personal
        contact data, and contributing.md 21 asks for what is needed to trace a
        request, which the URL and status already give.

        Args:
            url: The URL requested.
            status: HTTP status, or 0 for a non-request event.
            wait: Delay the rate limiter required before this request.
            event: Structured event name.
        """
        self.logger.emit(
            LogRecord(
                timestamp=self.clock.now(),
                level=LogLevel.INFO if status == 200 else LogLevel.WARNING,
                service="qrp.intelligence.filings",
                event=event,
                run_id=self.lineage.run_id,
                config_hash=self.lineage.config_hash,
                correlation_id=self.lineage.correlation_id,
                fields={
                    "url": url,
                    "status": status,
                    "rate_limit_wait_seconds": wait.total_seconds(),
                    "requests_per_second_cap": self.session.requests_per_second,
                },
            )
        )
