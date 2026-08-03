"""A rate-limited JSON source, shared by every intelligence adapter.

Built on ROADMAP.md P3.1's primitives —
:class:`~qrp.intelligence.filings.client.RateLimiter`,
:class:`~qrp.intelligence.filings.client.HttpFetcher` and
:class:`~qrp.intelligence.filings.client.HttpResponse` — rather than beside them.
**A second rate limiter is a second way to get an IP blocked**, and the two would
drift the first time one was tuned.

Why this module exists at all: news and macro both need the same shape — a
session, a bucket, a cache, a structured log line, a bounded ``Retry-After`` — and
the alternative was copying ``EdgarClient`` twice. What differs between sources is
the endpoint, the credential and the payload, which is what
:class:`SourceSession` and the callers parameterise.

**Known coupling, reported rather than hidden.** The primitives live in
``qrp.intelligence.filings.client`` because P3.1 put them there when there was
one consumer. There are now three, so they belong in a neutral module — but
moving them is not an additive change, and M3.2's brief forbids non-additive
edits to them. The import edge is confined to this one module so that hoisting
them later touches exactly one line. A follow-up milestone should do it.

**No HTTP library type crosses this boundary.** ``urllib`` stops at
:class:`~qrp.intelligence.filings.client.UrllibFetcher`, exactly as at P3.1.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Final
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from qrp.core.clock import Clock
from qrp.core.exceptions import InvariantViolationError, QRPError
from qrp.core.logging import LoggerPort, LogLevel, LogRecord
from qrp.data.historical.audit import Lineage
from qrp.intelligence.filings.client import (
    MAX_RETRY_AFTER,
    RETRYABLE_STATUSES,
    SECRET_MARKERS,
    HttpFetcher,
    HttpResponse,
    RateLimiter,
)

#: Query-parameter names that carry a credential and must never be logged.
CREDENTIAL_PARAMETERS: Final = ("api_key", "apikey", "token", "key")

#: Placeholder substituted for a credential in any logged URL.
REDACTED_PARAMETER: Final = "REDACTED"


class SourceFetchError(QRPError):
    """A source request failed in a way the caller must handle.

    A ``qrp.core`` exception rather than an HTTP-library one: the domain must be
    able to handle a failure without importing the transport, the same boundary
    rule P2.3's conformance suite enforces for execution.
    """


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceSession:
    """Access configuration for one intelligence source.

    A local value object rather than the Pydantic settings model, following the
    ``StoreLocation`` precedent from P2.1: the composition root reads settings,
    resolves any secret reference, and builds this — so the adapter never depends
    on the settings library and never sees a reference it has to resolve itself.

    Attributes:
        name: Source identifier, used in log lines and cache paths.
        base_url: Source origin. Settings-driven; never a literal at a call site.
        user_agent: Descriptive operator identification. Sent on every request.
        requests_per_second: Rate ceiling, enforced by a token bucket in code.
        api_key: A **resolved** credential, or ``None`` for an open source. Held
            as a plain string because it has already left the secret store; it is
            never logged and never written to a cache path.
        cache_dir: Where responses are cached, or ``None`` to disable.

    Raises:
        InvariantViolationError: If identification is missing or the User-Agent
            appears to carry a credential.
    """

    name: str
    base_url: str
    user_agent: str
    requests_per_second: float
    api_key: str | None = None
    cache_dir: Path | None = None

    def __post_init__(self) -> None:
        """Validate the source identity and the operator identification.

        Raises:
            InvariantViolationError: If the name or User-Agent is absent, or the
                User-Agent looks like it embeds a secret.
        """
        if not self.name.strip():
            raise InvariantViolationError(
                "a source must be named; the name appears in every log line and "
                "is how an operator attributes a rate-limit breach"
            )
        agent = self.user_agent.strip()
        if not agent:
            raise InvariantViolationError(
                f"a descriptive User-Agent is mandatory for source {self.name!r}: "
                f"it identifies the operator to a third party and several sources "
                f"refuse requests without one (ARCHITECTURE.md 19)"
            )
        if any(marker in agent.lower() for marker in SECRET_MARKERS):
            raise InvariantViolationError(
                "the User-Agent appears to contain a credential. It is sent in "
                "clear text on every request and is recorded in the config hash; "
                "put a contact address there, never a secret."
            )


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceClient:
    """Fetches JSON from one source under its rate ceiling.

    Attributes:
        session: Endpoint, identification, credential and ceiling.
        fetcher: The HTTP seam. No library type escapes it.
        limiter: P3.1's token bucket, shared across calls so the ceiling is
            global to this source.
        clock: The only time source in this module.
        logger: Sink for structured request records.
        lineage: Run identity stamped on every log line.
        waits: Delays the limiter required, in order. Recorded rather than slept
            so a caller can honour them and a test can assert them.
    """

    session: SourceSession
    fetcher: HttpFetcher
    limiter: RateLimiter
    clock: Clock
    logger: LoggerPort
    lineage: Lineage
    waits: list[timedelta] = field(default_factory=list)

    def fetch_json(self, path: str, params: Mapping[str, str]) -> Mapping[str, object]:
        """Fetch and decode a JSON document under the rate limit.

        Args:
            path: Path relative to the session's origin.
            params: Query parameters. The session's credential is appended here
                if it has one, so no caller ever handles it.

        Returns:
            The decoded document.

        Raises:
            SourceFetchError: On a non-200 status, a throttling response, or a
                body that is not a JSON object.
        """
        url = self._url(path, params)
        cached = self._read_cache(url)
        if cached is not None:
            return cached

        response = self._fetch(url)
        try:
            decoded = json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SourceFetchError(
                f"response from {self.session.name} is not valid JSON"
            ) from exc
        if not isinstance(decoded, dict):
            raise SourceFetchError(
                f"expected a JSON object from {self.session.name}; got "
                f"{type(decoded).__name__}"
            )
        self._write_cache(url, response.body)
        return decoded

    def _url(self, path: str, params: Mapping[str, str]) -> str:
        """Build the absolute request URL, appending any credential.

        Args:
            path: Path relative to the origin.
            params: Query parameters.

        Returns:
            The absolute URL.
        """
        query = dict(params)
        if self.session.api_key is not None:
            query["api_key"] = self.session.api_key
        rendered = urlencode(sorted(query.items()))
        base = f"{self.session.base_url.rstrip('/')}/{path.lstrip('/')}"
        return f"{base}?{rendered}" if rendered else base

    def _fetch(self, url: str) -> HttpResponse:
        """Perform one rate-limited request and classify the response.

        Args:
            url: Absolute URL.

        Returns:
            A 200 response.

        Raises:
            SourceFetchError: On any non-200 status.
        """
        wait = self.limiter.reserve(self.clock.now())
        self.waits.append(wait)
        response = self.fetcher.get(url, self._headers())
        self._log(url, response.status, wait)

        if response.status in RETRYABLE_STATUSES:
            raise SourceFetchError(
                f"{self.session.name} asked us to slow down: HTTP "
                f"{response.status}, Retry-After {self.retry_after(response)}. "
                f"Honour it before retrying."
            )
        if response.status != 200:
            raise SourceFetchError(
                f"HTTP {response.status} from {self.session.name} at {redact_url(url)}"
            )
        return response

    def retry_after(self, response: HttpResponse) -> timedelta:
        """Return the bounded delay a response asks for.

        Args:
            response: The response carrying a ``Retry-After`` header.

        Returns:
            The requested delay, clamped to
            :data:`~qrp.intelligence.filings.client.MAX_RETRY_AFTER`. A missing
            or unparseable header yields one second — enough to break a tight
            loop, short enough not to stall a run on a malformed header.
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
            Headers including the operator identification.
        """
        return {
            "User-Agent": self.session.user_agent,
            "Accept": "application/json",
        }

    def _cache_path(self, url: str) -> Path | None:
        """Return the cache file for a URL, or ``None`` if caching is off.

        The credential is stripped before the path is derived, so a key can never
        reach the filesystem through a cache filename.

        Args:
            url: Absolute URL.

        Returns:
            The cache path, or ``None``.
        """
        if self.session.cache_dir is None:
            return None
        key = (
            redact_url(url)
            .removeprefix(self.session.base_url)
            .strip("/")
            .replace("/", "_")
            .replace("?", "_")
            .replace("&", "_")
            .replace("=", "-")
        )
        return self.session.cache_dir / f"{key or 'index'}.json"

    def _read_cache(self, url: str) -> Mapping[str, object] | None:
        """Return a cached document if one exists.

        Args:
            url: Absolute URL.

        Returns:
            The decoded document, or ``None`` on a miss or an unreadable entry.
            A corrupt entry is a miss, never an error: the remedy is to fetch
            again, and failing a run over a bad cache file would make the cache
            worse than no cache.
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
            self._log(url, status=0, wait=timedelta(0), event="source.cache_failed")

    def _log(
        self, url: str, status: int, wait: timedelta, *, event: str = "source.request"
    ) -> None:
        """Emit one structured request record.

        The URL is **redacted** before it is logged: several intelligence sources
        take their credential as a query parameter, and a log line is the easiest
        place in the platform to leak one permanently.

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
                service=f"qrp.intelligence.{self.session.name}",
                event=event,
                run_id=self.lineage.run_id,
                config_hash=self.lineage.config_hash,
                correlation_id=self.lineage.correlation_id,
                fields={
                    "source": self.session.name,
                    "url": redact_url(url),
                    "status": status,
                    "rate_limit_wait_seconds": wait.total_seconds(),
                    "requests_per_second_cap": self.session.requests_per_second,
                },
            )
        )


def redact_url(url: str) -> str:
    """Strip credential-bearing query parameters from a URL.

    Applied before a URL reaches a log line or a cache path. FRED and several
    other sources take their key as ``api_key=``, which makes an unredacted URL
    a credential in plain text in the one artifact most likely to be shipped to
    a log aggregator and retained for a year.

    Args:
        url: The URL to redact.

    Returns:
        The URL with every credential parameter's value replaced.
    """
    parts = urlsplit(url)
    if not parts.query:
        return url
    cleaned = [
        (key, REDACTED_PARAMETER if key.lower() in CREDENTIAL_PARAMETERS else value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
    ]
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(cleaned), parts.fragment)
    )
