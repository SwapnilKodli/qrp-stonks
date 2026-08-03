"""Fixtures for the news suite.

Receipt time is **driven, never observed**: the clock is a
:class:`~tests.conftest.FakeClock` fixed at a chosen instant, so every story's
``available_ts`` is a value the test picked. That matters more here than
elsewhere — the whole knowability model rests on receipt, and a test whose receipt
instant depended on when it ran could not express a backdated story at all.

The fixture feed's receipt instant sits **between** its candidate publication
times, so the ordinary case, the backdated case and the untimed case are all
reachable from one page.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import pytest

from qrp.data.historical import ArcticHistoricalStore, Lineage, StoreLocation
from qrp.intelligence.filings.client import HttpResponse, RateLimiter
from qrp.intelligence.news import NewsClient, NewsIngestor
from qrp.intelligence.sources import SourceClient, SourceSession
from tests.conftest import CapturingLogger, FakeClock
from tests.intelligence.filings.conftest import RecordingFetcher

#: Committed fixtures live beside the suite so they are reviewable in a diff.
FIXTURE_DIR: Final = Path(__file__).parent / "fixtures"

#: The fixture feed.
FEED: Final = "wire"

#: Origin used in tests. A reserved TLD that can never resolve, so a fixture URL
#: cannot become live by accident.
TEST_BASE_URL: Final = "https://news.invalid"

#: Operator identification of the shape a public source expects.
TEST_USER_AGENT: Final = "QRP Research (test) research@example.invalid"

#: When the fixture page was received. Chosen to sit **after** the ordinary
#: story's asserted publication (09:00Z) and **before** the backdated story's
#: (10:30Z), so one page exercises both directions of the inversion.
RECEIVED_TS: Final = datetime(2026, 4, 15, 9, 5, tzinfo=UTC)

#: Run identity stamped on every captured log line.
LINEAGE: Final = Lineage(
    run_id="run-news", config_hash="cfg-news", correlation_id="corr-news"
)

#: LMDB preallocates its whole map non-sparsely on Windows (the P2.1 finding).
LMDB_MAP_SIZE: Final = "64MB"


def load_fixture(name: str) -> bytes:
    """Read a committed fixture file.

    Args:
        name: File name within ``fixtures/``.

    Returns:
        The raw bytes.
    """
    return (FIXTURE_DIR / name).read_bytes()


def fixture_page() -> Mapping[str, object]:
    """Return the decoded fixture feed page.

    Returns:
        The decoded page.
    """
    decoded = json.loads(load_fixture("feed_wire.json"))
    assert isinstance(decoded, dict)
    return decoded


def feed_url(feed: str = FEED) -> str:
    """Return the URL the client will request for a feed.

    Args:
        feed: Feed identifier.

    Returns:
        The absolute URL, with parameters ordered as the client orders them.
    """
    return f"{TEST_BASE_URL}/api/v2/doc/doc?feed={feed}"


@pytest.fixture
def news_clock() -> FakeClock:
    """A clock fixed at the fixture page's receipt instant."""
    return FakeClock(current=RECEIVED_TS)


@pytest.fixture
def news_logger() -> CapturingLogger:
    """A logger capturing request and ingestion records."""
    return CapturingLogger()


@pytest.fixture
def news_session() -> SourceSession:
    """A session pointed at the test origin, never a real one."""
    return SourceSession(
        name="news",
        base_url=TEST_BASE_URL,
        user_agent=TEST_USER_AGENT,
        requests_per_second=5,
        cache_dir=None,
    )


@pytest.fixture
def news_fetcher() -> RecordingFetcher:
    """A fetcher serving the committed feed fixture."""
    return RecordingFetcher(
        {
            feed_url(): HttpResponse(
                status=200,
                headers={"content-type": "application/json"},
                body=load_fixture("feed_wire.json"),
            )
        }
    )


@pytest.fixture
def news_client(
    news_session: SourceSession,
    news_fetcher: RecordingFetcher,
    news_clock: FakeClock,
    news_logger: CapturingLogger,
) -> NewsClient:
    """A feed client wired to fixtures and a deterministic clock."""
    return NewsClient(
        source=SourceClient(
            session=news_session,
            fetcher=news_fetcher,
            limiter=RateLimiter(per_second=5, capacity=5),
            clock=news_clock,
            logger=news_logger,
            lineage=LINEAGE,
        )
    )


@pytest.fixture
def news_store(
    tmp_path: Path, news_clock: FakeClock, news_logger: CapturingLogger
) -> ArcticHistoricalStore:
    """A hermetic ArcticDB store on LMDB under ``tmp_path``."""
    return ArcticHistoricalStore(
        location=StoreLocation(
            uri=f"lmdb://{tmp_path / 'arctic'}?map_size={LMDB_MAP_SIZE}",
            namespace="news",
        ),
        clock=news_clock,
        logger=news_logger,
        lineage=LINEAGE,
    )


@pytest.fixture
def news_ingestor(
    news_client: NewsClient,
    news_store: ArcticHistoricalStore,
    news_clock: FakeClock,
    news_logger: CapturingLogger,
) -> NewsIngestor:
    """A ready ingestion pipeline over fixtures and a hermetic store."""
    return NewsIngestor(
        client=news_client,
        store=news_store,
        clock=news_clock,
        logger=news_logger,
        lineage=LINEAGE,
    )
