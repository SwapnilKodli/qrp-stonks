"""Fixtures for the EDGAR suite.

**No test in this package makes a network call.** `ARCHITECTURE.md` §19 makes SEC
fair access a condition of use, and a suite that reaches EDGAR on every run is a
suite that eventually gets the operator's IP blocked. Every test here is served by
:class:`RecordingFetcher` from a committed fixture, and
``test_architecture.py`` asserts that the real HTTP adapter is never constructed
during a default run.

Time is injected throughout. The rate limiter is driven by
:class:`~tests.conftest.FakeClock`, so "20 requests cap at 10/s" runs instantly
and deterministically rather than sleeping two seconds and flaking on a loaded
machine.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import pytest

from qrp.data.historical import ArcticHistoricalStore, Lineage, StoreLocation
from qrp.intelligence.filings import (
    EdgarClient,
    EdgarSession,
    FilingsIngestor,
    HttpResponse,
    RateLimiter,
)
from tests.conftest import CapturingLogger, FakeClock

#: Committed fixtures live beside the suite so they are reviewable in a diff.
FIXTURE_DIR: Final = Path(__file__).parent / "fixtures"

#: The fixture filer, whose submissions exercise every dissemination branch and
#: include one deliberately malformed row.
FIXTURE_CIK: Final = "0000320193"

#: A filer whose submissions parse without a single problem, so the pipeline's
#: no-annotation path is exercised too.
CLEAN_CIK: Final = "0000000001"

#: Origin used in tests. Never the real EDGAR host — a fixture served from a URL
#: that looks live is one keystroke from becoming live.
TEST_BASE_URL: Final = "https://edgar.invalid"

#: A User-Agent of the shape SEC fair access expects: an identifiable operator
#: and a contact address.
TEST_USER_AGENT: Final = "QRP Research (test) research@example.invalid"

#: Fixed instant every test records at. Never `datetime.now()`.
INGEST_TX_TS: Final = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)

#: Run identity stamped on every captured log line.
LINEAGE: Final = Lineage(
    run_id="run-edgar", config_hash="cfg-edgar", correlation_id="corr-edgar"
)

#: LMDB preallocates its whole map non-sparsely on Windows, so an unbounded map
#: exhausts the disk across a full run. Test URIs only (the P2.1 finding).
LMDB_MAP_SIZE: Final = "64MB"


class RecordingFetcher:
    """An :class:`~qrp.intelligence.filings.HttpFetcher` serving committed fixtures.

    Counts its calls so a test can assert both that the rate limiter was
    exercised and that nothing reached the network.

    Attributes:
        responses: URL suffix to the response returned for it.
        calls: Every URL requested, in order.
    """

    def __init__(self, responses: Mapping[str, HttpResponse]) -> None:
        """Start with a fixed response table.

        Args:
            responses: URL to response.
        """
        self.responses = dict(responses)
        self.calls: list[str] = []

    def get(self, url: str, headers: Mapping[str, str]) -> HttpResponse:
        """Return the fixture response for a URL.

        Args:
            url: The URL requested.
            headers: Request headers. Recorded so a test can assert the
                mandatory ``User-Agent`` was actually sent, not merely
                configured.

        Returns:
            The configured response, or a 404 for an unknown URL.
        """
        self.calls.append(url)
        self.headers_seen = dict(headers)
        return self.responses.get(url, HttpResponse(status=404, headers={}, body=b"{}"))


def load_fixture(name: str) -> bytes:
    """Read a committed fixture file.

    Args:
        name: File name within ``fixtures/``.

    Returns:
        The raw bytes.
    """
    return (FIXTURE_DIR / name).read_bytes()


def submissions_url(cik: str = FIXTURE_CIK) -> str:
    """Return the submissions URL for a CIK under the test origin.

    Args:
        cik: Ten-digit zero-padded CIK.

    Returns:
        The absolute URL.
    """
    return f"{TEST_BASE_URL}/submissions/CIK{cik}.json"


def fixture_document() -> Mapping[str, object]:
    """Return the decoded fixture submissions document.

    Returns:
        The decoded document.
    """
    decoded = json.loads(load_fixture(f"submissions_{FIXTURE_CIK}.json"))
    assert isinstance(decoded, dict)
    return decoded


def lmdb_uri(path: Path) -> str:
    """Build a bounded-map LMDB URI for a scratch directory.

    Args:
        path: Directory to back the store with.

    Returns:
        An ArcticDB LMDB URI carrying an explicit map size.
    """
    return f"lmdb://{path}?map_size={LMDB_MAP_SIZE}"


#: Environment flag that opts a live EDGAR call in. Absent by default, so the
#: default suite cannot reach the network even by accident.
LIVE_FLAG: Final = "QRP_EDGAR_LIVE"


@pytest.fixture(autouse=True)
def refuse_network(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    """Make any outbound HTTP call in this package fail loudly.

    A belt-and-braces guard, not a substitute for the fixtures: every test here
    is already served from committed data. This exists because the failure it
    prevents is expensive and delayed — a suite that quietly reaches EDGAR on
    every run gets the operator's IP blocked, and the block arrives long after
    the commit that caused it.

    ``urllib.request.urlopen`` is the single chokepoint: it is the only path
    :class:`~qrp.intelligence.filings.UrllibFetcher` can take, and it is the only
    HTTP client in the lockfile's reach.

    Lifted for a test explicitly marked ``live``, which is itself skipped unless
    :data:`LIVE_FLAG` is set.

    Args:
        monkeypatch: pytest's patcher, scoped to one test.
        request: Used to detect the ``live`` marker.
    """
    if request.node.get_closest_marker("live") is not None:
        return

    def _refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError(
            "a test attempted an outbound HTTP call. The default suite runs "
            "against committed fixtures only: SEC fair access is a condition of "
            "use, and a suite that reaches EDGAR on every run eventually gets "
            "the operator's IP blocked (ARCHITECTURE.md 19). Mark the test "
            f"`live` and set {LIVE_FLAG}=1 if a live call is genuinely intended."
        )

    monkeypatch.setattr("urllib.request.urlopen", _refuse)


@pytest.fixture
def edgar_clock() -> FakeClock:
    """A clock fixed at the ingestion instant."""
    return FakeClock(current=INGEST_TX_TS)


@pytest.fixture
def edgar_logger() -> CapturingLogger:
    """A logger capturing request and ingestion records."""
    return CapturingLogger()


@pytest.fixture
def edgar_session() -> EdgarSession:
    """A session pointed at the test origin, never the real one."""
    return EdgarSession(
        base_url=TEST_BASE_URL,
        user_agent=TEST_USER_AGENT,
        requests_per_second=10,
        cache_dir=None,
    )


@pytest.fixture
def fetcher() -> RecordingFetcher:
    """A fetcher serving the committed submissions fixture."""
    return RecordingFetcher(
        {
            submissions_url(): HttpResponse(
                status=200,
                headers={"content-type": "application/json"},
                body=load_fixture(f"submissions_{FIXTURE_CIK}.json"),
            )
        }
    )


@pytest.fixture
def edgar_client(
    edgar_session: EdgarSession,
    fetcher: RecordingFetcher,
    edgar_clock: FakeClock,
    edgar_logger: CapturingLogger,
) -> EdgarClient:
    """A client wired to fixtures and a deterministic clock."""
    return EdgarClient(
        session=edgar_session,
        fetcher=fetcher,
        limiter=RateLimiter(per_second=10, capacity=10),
        clock=edgar_clock,
        logger=edgar_logger,
        lineage=LINEAGE,
    )


@pytest.fixture
def clean_ingestor(
    edgar_session: EdgarSession,
    edgar_store: ArcticHistoricalStore,
    edgar_clock: FakeClock,
    edgar_logger: CapturingLogger,
) -> FilingsIngestor:
    """An ingestion pipeline over the filer whose submissions are all well-formed."""
    fetcher = RecordingFetcher(
        {
            submissions_url(CLEAN_CIK): HttpResponse(
                status=200,
                headers={"content-type": "application/json"},
                body=load_fixture(f"submissions_{CLEAN_CIK}.json"),
            )
        }
    )
    return FilingsIngestor(
        client=EdgarClient(
            session=edgar_session,
            fetcher=fetcher,
            limiter=RateLimiter(per_second=10, capacity=10),
            clock=edgar_clock,
            logger=edgar_logger,
            lineage=LINEAGE,
        ),
        store=edgar_store,
        clock=edgar_clock,
        logger=edgar_logger,
        lineage=LINEAGE,
    )


@pytest.fixture
def edgar_store(
    tmp_path: Path, edgar_clock: FakeClock, edgar_logger: CapturingLogger
) -> ArcticHistoricalStore:
    """A hermetic ArcticDB store on LMDB under ``tmp_path``."""
    return ArcticHistoricalStore(
        location=StoreLocation(uri=lmdb_uri(tmp_path / "arctic"), namespace="edgar"),
        clock=edgar_clock,
        logger=edgar_logger,
        lineage=LINEAGE,
    )


@pytest.fixture
def ingestor(
    edgar_client: EdgarClient,
    edgar_store: ArcticHistoricalStore,
    edgar_clock: FakeClock,
    edgar_logger: CapturingLogger,
) -> FilingsIngestor:
    """A ready ingestion pipeline over fixtures and a hermetic store."""
    return FilingsIngestor(
        client=edgar_client,
        store=edgar_store,
        clock=edgar_clock,
        logger=edgar_logger,
        lineage=LINEAGE,
    )
