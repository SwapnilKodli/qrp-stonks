"""SEC fair access, enforced in code rather than by politeness.

`ARCHITECTURE.md` §19 makes these access **conditions**: exceeding ten requests a
second, or omitting a descriptive operator ``User-Agent``, gets the operator's IP
blocked from a public data source the whole intelligence layer depends on. A
convention that everyone remembers is not enforcement; a token bucket is.

Every test here drives the limiter with the injected ``Clock``. **There are no
sleeps** — a rate-limit test that actually waits two seconds is slow, and worse,
it flakes on a loaded machine and gets marked flaky rather than fixed.
"""

from __future__ import annotations

import email.message
import io
import json
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import TracebackType

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.intelligence.filings import (
    MAX_RETRY_AFTER,
    EdgarClient,
    EdgarClientError,
    EdgarSession,
    HttpResponse,
    RateLimiter,
    UrllibFetcher,
)
from tests.conftest import CapturingLogger, FakeClock
from tests.intelligence.filings.conftest import (
    FIXTURE_CIK,
    LINEAGE,
    TEST_BASE_URL,
    TEST_USER_AGENT,
    RecordingFetcher,
    submissions_url,
)

#: The SEC published ceiling.
CEILING: float = 10


# --- the token bucket -------------------------------------------------------


def test_a_burst_within_capacity_waits_for_nothing() -> None:
    """Ten requests at one instant are inside one second's allowance."""
    limiter = RateLimiter(per_second=CEILING, capacity=CEILING)
    now = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)

    waits = [limiter.reserve(now) for _ in range(10)]

    assert waits == [timedelta(0)] * 10


def test_the_eleventh_request_in_one_instant_must_wait() -> None:
    """The bucket is empty, so the next token is a tenth of a second away."""
    limiter = RateLimiter(per_second=CEILING, capacity=CEILING)
    now = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
    for _ in range(10):
        limiter.reserve(now)

    assert limiter.reserve(now) == timedelta(seconds=0.1)


def test_twenty_rapid_requests_are_capped_at_ten_per_second() -> None:
    """The fair-access ceiling, asserted as elapsed time.

    Twenty requests issued as fast as possible cannot complete in under one
    second at ten per second. The clock never advances on its own here — the
    caller is modelled as honouring each returned delay, which is what the
    production client does.
    """
    limiter = RateLimiter(per_second=CEILING, capacity=CEILING)
    clock = FakeClock(current=datetime(2026, 3, 2, 12, 0, tzinfo=UTC))
    start = clock.now()

    for _ in range(20):
        wait = limiter.reserve(clock.now())
        if wait:
            clock.advance(wait)

    elapsed = clock.now() - start
    assert elapsed >= timedelta(seconds=1.0), (
        f"20 requests completed in {elapsed}, which exceeds 10/s and would "
        f"trigger an SEC IP block (ARCHITECTURE.md 19)"
    )


def test_tokens_refill_over_time() -> None:
    """A second of quiet restores a full second's allowance."""
    limiter = RateLimiter(per_second=CEILING, capacity=CEILING)
    now = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
    for _ in range(10):
        limiter.reserve(now)

    later = now + timedelta(seconds=1)
    waits = [limiter.reserve(later) for _ in range(10)]

    assert waits == [timedelta(0)] * 10


def test_the_bucket_never_exceeds_its_capacity() -> None:
    """An hour of quiet does not bank an hour of requests."""
    limiter = RateLimiter(per_second=CEILING, capacity=CEILING)
    now = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
    limiter.reserve(now)

    later = now + timedelta(hours=1)
    waits = [limiter.reserve(later) for _ in range(11)]

    assert waits[:10] == [timedelta(0)] * 10
    assert waits[10] > timedelta(0)


def test_an_unlimited_rate_cannot_be_configured() -> None:
    """There is no setting that means "as fast as you like"."""
    for per_second, capacity in ((0, 10), (-1, 10), (10, 0)):
        with pytest.raises(InvariantViolationError, match="strictly positive"):
            RateLimiter(per_second=per_second, capacity=capacity)


def test_the_client_records_every_wait(edgar_client: EdgarClient) -> None:
    """Waits are recorded rather than slept, so a caller can honour them."""
    edgar_client.submissions(FIXTURE_CIK)

    assert edgar_client.waits == [timedelta(0)]


# --- operator identification ------------------------------------------------


def test_a_missing_user_agent_fails_loudly() -> None:
    """EDGAR returns 403 without one; failing early says why."""
    with pytest.raises(InvariantViolationError, match="mandatory"):
        EdgarSession(
            base_url=TEST_BASE_URL, user_agent="   ", requests_per_second=CEILING
        )


@pytest.mark.parametrize("agent", ["qrp", "QRP Research", "bot"])
def test_a_user_agent_without_a_contact_is_refused(agent: str) -> None:
    """Fair access expects a contactable operator, not just a name.

    Args:
        agent: A User-Agent lacking a contact address.
    """
    with pytest.raises(InvariantViolationError, match="contactable operator"):
        EdgarSession(
            base_url=TEST_BASE_URL, user_agent=agent, requests_per_second=CEILING
        )


@pytest.mark.parametrize(
    "agent",
    [
        "QRP vault://qrp/edgar#token research@example.invalid",
        "QRP Research password=hunter2 research@example.invalid",
        "QRP api_key=abc123 research@example.invalid",
    ],
)
def test_a_user_agent_carrying_a_credential_is_refused(agent: str) -> None:
    """The header is sent in clear text to a third party on every request.

    It is also recorded in the config hash. A credential there is disclosed
    twice over, and neither disclosure is recoverable.

    Args:
        agent: A User-Agent that appears to embed a secret.
    """
    with pytest.raises(InvariantViolationError, match="credential"):
        EdgarSession(
            base_url=TEST_BASE_URL, user_agent=agent, requests_per_second=CEILING
        )


def test_the_user_agent_is_actually_sent(
    edgar_client: EdgarClient, fetcher: RecordingFetcher
) -> None:
    """Configured is not the same as sent."""
    edgar_client.submissions(FIXTURE_CIK)

    assert fetcher.headers_seen["User-Agent"] == TEST_USER_AGENT


def test_the_user_agent_is_not_logged(
    edgar_client: EdgarClient, edgar_logger: CapturingLogger
) -> None:
    """It is personal contact data, and the URL already traces the request."""
    edgar_client.submissions(FIXTURE_CIK)

    rendered = json.dumps([dict(r.fields) for r in edgar_logger.records])
    assert TEST_USER_AGENT not in rendered


# --- Retry-After ------------------------------------------------------------


@pytest.mark.parametrize("status", [429, 503])
def test_a_throttling_response_is_reported_not_swallowed(
    status: int,
    edgar_session: EdgarSession,
    edgar_clock: FakeClock,
    edgar_logger: CapturingLogger,
) -> None:
    """Being asked to slow down is a condition to honour, not an error to retry.

    Args:
        status: The throttling status returned.
        edgar_session: Access configuration pointed at the test origin.
        edgar_clock: Deterministic clock.
        edgar_logger: Capturing logger.
    """
    fetcher = RecordingFetcher(
        {
            submissions_url(): HttpResponse(
                status=status, headers={"retry-after": "30"}, body=b"{}"
            )
        }
    )
    client = EdgarClient(
        session=edgar_session,
        fetcher=fetcher,
        limiter=RateLimiter(per_second=CEILING, capacity=CEILING),
        clock=edgar_clock,
        logger=edgar_logger,
        lineage=LINEAGE,
    )

    with pytest.raises(EdgarClientError, match="slow down"):
        client.submissions(FIXTURE_CIK)


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("30", timedelta(seconds=30)),
        ("0", timedelta(0)),
        ("", timedelta(seconds=1)),
        ("soon", timedelta(seconds=1)),
        ("-5", timedelta(0)),
        ("86400", MAX_RETRY_AFTER),
    ],
)
def test_retry_after_is_bounded_and_total(
    header: str, expected: timedelta, edgar_client: EdgarClient
) -> None:
    """A hostile or malformed header must not park a run for a day.

    Args:
        header: The raw ``Retry-After`` value.
        expected: The delay that should be honoured.
        edgar_client: The client under test.
    """
    response = HttpResponse(status=429, headers={"retry-after": header}, body=b"{}")

    assert edgar_client.retry_after(response) == expected


# --- responses --------------------------------------------------------------


def test_a_successful_fetch_decodes_json(edgar_client: EdgarClient) -> None:
    """The happy path returns the decoded document."""
    document = edgar_client.submissions(FIXTURE_CIK)

    assert document["cik"] == "320193"


def test_an_unknown_url_raises_a_core_exception(edgar_client: EdgarClient) -> None:
    """A 404 surfaces as ``QRPError``, never ``urllib.error.HTTPError``.

    The domain must be able to handle a failure without importing the HTTP
    library — the same boundary rule the P2.3 conformance suite enforces.
    """
    with pytest.raises(EdgarClientError, match="HTTP 404"):
        edgar_client.fetch_json(f"{TEST_BASE_URL}/submissions/CIK0000000000.json")


def test_a_non_json_body_is_reported(
    edgar_session: EdgarSession, edgar_clock: FakeClock, edgar_logger: CapturingLogger
) -> None:
    """An HTML error page where JSON was expected fails with a clear message."""
    fetcher = RecordingFetcher(
        {
            submissions_url(): HttpResponse(
                status=200, headers={}, body=b"<html>rate limited</html>"
            )
        }
    )
    client = EdgarClient(
        session=edgar_session,
        fetcher=fetcher,
        limiter=RateLimiter(per_second=CEILING, capacity=CEILING),
        clock=edgar_clock,
        logger=edgar_logger,
        lineage=LINEAGE,
    )

    with pytest.raises(EdgarClientError, match="not valid JSON"):
        client.submissions(FIXTURE_CIK)


def test_a_json_array_is_rejected(
    edgar_session: EdgarSession, edgar_clock: FakeClock, edgar_logger: CapturingLogger
) -> None:
    """Valid JSON of the wrong shape is still wrong."""
    fetcher = RecordingFetcher(
        {submissions_url(): HttpResponse(status=200, headers={}, body=b"[1, 2]")}
    )
    client = EdgarClient(
        session=edgar_session,
        fetcher=fetcher,
        limiter=RateLimiter(per_second=CEILING, capacity=CEILING),
        clock=edgar_clock,
        logger=edgar_logger,
        lineage=LINEAGE,
    )

    with pytest.raises(EdgarClientError, match="expected a JSON object"):
        client.submissions(FIXTURE_CIK)


# --- caching ----------------------------------------------------------------


def test_a_cached_response_avoids_a_second_request(
    tmp_path: Path, fetcher: RecordingFetcher, edgar_clock: FakeClock
) -> None:
    """The cheapest way to stay under the ceiling is not to make the request."""
    session = EdgarSession(
        base_url=TEST_BASE_URL,
        user_agent=TEST_USER_AGENT,
        requests_per_second=CEILING,
        cache_dir=tmp_path / "edgar",
    )
    client = EdgarClient(
        session=session,
        fetcher=fetcher,
        limiter=RateLimiter(per_second=CEILING, capacity=CEILING),
        clock=edgar_clock,
        logger=CapturingLogger(),
        lineage=LINEAGE,
    )

    first = client.submissions(FIXTURE_CIK)
    second = client.submissions(FIXTURE_CIK)

    assert first == second
    assert len(fetcher.calls) == 1


def test_a_corrupt_cache_entry_is_a_miss_not_an_error(
    tmp_path: Path, fetcher: RecordingFetcher, edgar_clock: FakeClock
) -> None:
    """A bad cache file is a miss, never an error.

    Failing an ingestion run over an unreadable cache entry would be the cache
    making things worse than no cache at all. The remedy is to fetch again.
    """
    cache = tmp_path / "edgar"
    cache.mkdir()
    # The exact path the client will look at. Writing a *different* name would
    # make this test pass as an ordinary cache miss and never exercise the
    # corrupt-entry branch at all — which is what it did before the cache key
    # was checked against the code.
    (cache / f"submissions_CIK{FIXTURE_CIK}.json").write_text("{not json", "utf-8")
    session = EdgarSession(
        base_url=TEST_BASE_URL,
        user_agent=TEST_USER_AGENT,
        requests_per_second=CEILING,
        cache_dir=cache,
    )
    client = EdgarClient(
        session=session,
        fetcher=fetcher,
        limiter=RateLimiter(per_second=CEILING, capacity=CEILING),
        clock=edgar_clock,
        logger=CapturingLogger(),
        lineage=LINEAGE,
    )

    assert client.submissions(FIXTURE_CIK)["cik"] == "320193"
    assert len(fetcher.calls) == 1


def test_the_cache_path_matches_what_the_client_writes(
    tmp_path: Path, fetcher: RecordingFetcher, edgar_clock: FakeClock
) -> None:
    """A written entry is found again on the next call.

    Asserted on the file the client actually created rather than on a name a test
    guessed: a mismatch turns every cache hit into a silent miss, and the only
    symptom is a request rate closer to the SEC ceiling than intended.
    """
    cache = tmp_path / "edgar"
    session = EdgarSession(
        base_url=TEST_BASE_URL,
        user_agent=TEST_USER_AGENT,
        requests_per_second=CEILING,
        cache_dir=cache,
    )
    client = EdgarClient(
        session=session,
        fetcher=fetcher,
        limiter=RateLimiter(per_second=CEILING, capacity=CEILING),
        clock=edgar_clock,
        logger=CapturingLogger(),
        lineage=LINEAGE,
    )
    client.submissions(FIXTURE_CIK)

    written = sorted(path.name for path in cache.iterdir())

    assert written == [f"submissions_CIK{FIXTURE_CIK}.json"]


def test_a_cache_write_failure_does_not_fail_the_fetch(
    tmp_path: Path, fetcher: RecordingFetcher, edgar_clock: FakeClock
) -> None:
    """A read-only or occupied cache path degrades to no caching, not an error.

    The cache is an optimisation for staying under the rate ceiling. Failing an
    ingestion run because it could not be written would make the optimisation
    more dangerous than its absence.
    """
    blocked = tmp_path / "not-a-directory"
    blocked.write_text("occupied", encoding="utf-8")
    logger = CapturingLogger()
    client = EdgarClient(
        session=EdgarSession(
            base_url=TEST_BASE_URL,
            user_agent=TEST_USER_AGENT,
            requests_per_second=CEILING,
            cache_dir=blocked / "edgar",
        ),
        fetcher=fetcher,
        limiter=RateLimiter(per_second=CEILING, capacity=CEILING),
        clock=edgar_clock,
        logger=logger,
        lineage=LINEAGE,
    )

    assert client.submissions(FIXTURE_CIK)["cik"] == "320193"
    assert any(r.event == "edgar.cache_write_failed" for r in logger.records)


# --- the transport adapter --------------------------------------------------


class _FakeRawResponse:
    """The shape ``urlopen`` returns: a context manager with status and body.

    Stands in for ``http.client.HTTPResponse`` so the adapter's mapping can be
    exercised without a socket. Deliberately minimal — it implements only what
    :meth:`UrllibFetcher.get` actually touches, so a change in what the adapter
    reads fails here rather than passing against a fake that anticipated it.

    Attributes:
        status: The HTTP status to report.
        headers: The response headers.
    """

    def __init__(self, status: int, headers: email.message.Message) -> None:
        """Record what the fake should report.

        Args:
            status: The HTTP status.
            headers: The response headers.
        """
        self.status = status
        self.headers = headers

    def read(self) -> bytes:
        """Return the response body."""
        return b'{"ok": true}'

    def __enter__(self) -> _FakeRawResponse:
        """Enter the context manager, as ``urlopen``'s result does."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Leave the context manager without suppressing anything."""
        return None


def test_the_stdlib_adapter_refuses_plain_http() -> None:
    """A silent downgrade would send the operator-identifying header in clear.

    Asserted without a network call: the scheme check happens before any socket
    is opened, which is exactly why it is safe to test here.
    """
    with pytest.raises(EdgarClientError, match="non-HTTPS"):
        UrllibFetcher().get("http://edgar.invalid/x.json", {})


def test_the_stdlib_adapter_maps_a_success_to_a_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 200 becomes an ``HttpResponse`` with lower-cased header names.

    ``urlopen`` is patched rather than called: the mapping from urllib's response
    object to ours is our code and worth covering, while the socket underneath is
    not ours to test. The autouse ``refuse_network`` guard already forbids the
    real call, so this asserts the adapter without weakening §8.4.

    Header lower-casing matters because callers look up ``retry-after`` by that
    name, and HTTP header names are case-insensitive on the wire.
    """
    headers = email.message.Message()
    headers["Retry-After"] = "3"
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda *_a, **_k: _FakeRawResponse(200, headers)
    )

    response = UrllibFetcher().get("https://edgar.invalid/x.json", {})

    assert response.status == 200
    assert response.headers == {"retry-after": "3"}
    assert response.body == b'{"ok": true}'


def test_the_stdlib_adapter_returns_an_http_error_rather_than_raising(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 429 is a *response*, not an exception.

    urllib raises ``HTTPError`` for any 4xx/5xx, but the retry and back-off logic
    above needs the status and ``Retry-After`` to decide. Translating it back into
    a response is what keeps that decision in one place instead of split between
    the adapter and its caller.
    """
    headers = email.message.Message()
    headers["Retry-After"] = "7"
    error = urllib.error.HTTPError(
        "https://edgar.invalid/x.json",
        429,
        "Too Many Requests",
        headers,
        io.BytesIO(b"slow down"),
    )

    def _raise(*_args: object, **_kwargs: object) -> object:
        raise error

    monkeypatch.setattr(urllib.request, "urlopen", _raise)

    response = UrllibFetcher().get("https://edgar.invalid/x.json", {})

    assert response.status == 429
    assert response.headers == {"retry-after": "7"}
    assert response.body == b"slow down"


def test_the_stdlib_adapter_translates_a_transport_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A socket failure surfaces as ``EdgarClientError``, with the cause kept.

    The translation exists so callers handle one error type rather than urllib's;
    ``from exc`` is asserted because a swallowed cause turns a DNS failure and a
    refused connection into the same unactionable message.
    """

    def _raise(*_args: object, **_kwargs: object) -> object:
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", _raise)

    with pytest.raises(EdgarClientError, match="transport failure") as caught:
        UrllibFetcher().get("https://edgar.invalid/x.json", {})

    assert isinstance(caught.value.__cause__, TimeoutError)


def test_the_request_asks_for_json(
    edgar_client: EdgarClient, fetcher: RecordingFetcher
) -> None:
    """EDGAR serves JSON; asking for it explicitly avoids an HTML error page.

    Asserted on what the fetcher actually received rather than on the client's
    internals — the wire is the contract.
    """
    edgar_client.submissions(FIXTURE_CIK)

    assert fetcher.headers_seen["Accept"] == "application/json"
