"""Fixtures for the macro suite.

The fixture series is built around one revision, because that is the case the
whole package exists to get right: Q1 2026 published on **2026-04-29** and revised
on **2026-05-28**. A read as of any date in between must return the April value,
today and in ten years.

The API key in these fixtures is a placeholder that grants access to nothing. It
is here to exercise redaction, not to authenticate — and a test asserts it never
reaches a log line or a cache path.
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
from qrp.intelligence.macro import MacroClient, MacroIngestor
from qrp.intelligence.sources import SourceClient, SourceSession
from tests.conftest import CapturingLogger, FakeClock
from tests.intelligence.filings.conftest import RecordingFetcher

#: Committed fixtures live beside the suite so they are reviewable in a diff.
FIXTURE_DIR: Final = Path(__file__).parent / "fixtures"

#: The fixture series, carrying one revision.
SERIES: Final = "GDPC1"

#: A series with no vintage history, which must be reported and skipped.
NO_VINTAGE_SERIES: Final = "NOVINTAGE"

#: Origin used in tests. A reserved TLD that can never resolve.
TEST_BASE_URL: Final = "https://alfred.invalid"

#: Operator identification of the shape a public source expects.
TEST_USER_AGENT: Final = "QRP Research (test) research@example.invalid"

#: A placeholder credential. Grants access to nothing; present so redaction has
#: something distinctive to strip and a test has something to search for.
TEST_API_KEY: Final = "fixture-key-0000000000000000"

#: Fixed instant every test records at. Never `datetime.now()`.
TX_TS: Final = datetime(2026, 8, 1, 12, 0, tzinfo=UTC)

#: Run identity stamped on every captured log line.
LINEAGE: Final = Lineage(
    run_id="run-macro", config_hash="cfg-macro", correlation_id="corr-macro"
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


def fixture_document(series: str = SERIES) -> Mapping[str, object]:
    """Return a decoded ALFRED fixture response.

    Args:
        series: Series identifier.

    Returns:
        The decoded response.
    """
    decoded = json.loads(load_fixture(f"alfred_{series}.json"))
    assert isinstance(decoded, dict)
    return decoded


def series_url(series: str = SERIES) -> str:
    """Return the URL the client will request for a series.

    Parameters are sorted, matching :meth:`SourceClient._url`, and the credential
    is appended last by that method — so this reproduces the exact string the
    fetcher will be handed.

    Args:
        series: Series identifier.

    Returns:
        The absolute URL.
    """
    return (
        f"{TEST_BASE_URL}/fred/series/observations"
        f"?api_key={TEST_API_KEY}&file_type=json&output_type=4"
        f"&series_id={series}"
    )


@pytest.fixture
def macro_clock() -> FakeClock:
    """A clock fixed at the recording instant."""
    return FakeClock(current=TX_TS)


@pytest.fixture
def macro_logger() -> CapturingLogger:
    """A logger capturing request and ingestion records."""
    return CapturingLogger()


@pytest.fixture
def macro_session() -> SourceSession:
    """A session carrying the placeholder credential."""
    return SourceSession(
        name="macro",
        base_url=TEST_BASE_URL,
        user_agent=TEST_USER_AGENT,
        requests_per_second=5,
        api_key=TEST_API_KEY,
        cache_dir=None,
    )


@pytest.fixture
def macro_fetcher() -> RecordingFetcher:
    """A fetcher serving both committed ALFRED fixtures."""
    return RecordingFetcher(
        {
            series_url(SERIES): HttpResponse(
                status=200,
                headers={"content-type": "application/json"},
                body=load_fixture(f"alfred_{SERIES}.json"),
            ),
            series_url(NO_VINTAGE_SERIES): HttpResponse(
                status=200,
                headers={"content-type": "application/json"},
                body=load_fixture(f"alfred_{NO_VINTAGE_SERIES}.json"),
            ),
        }
    )


@pytest.fixture
def macro_client(
    macro_session: SourceSession,
    macro_fetcher: RecordingFetcher,
    macro_clock: FakeClock,
    macro_logger: CapturingLogger,
) -> MacroClient:
    """An ALFRED client wired to fixtures and a deterministic clock."""
    return MacroClient(
        source=SourceClient(
            session=macro_session,
            fetcher=macro_fetcher,
            limiter=RateLimiter(per_second=5, capacity=5),
            clock=macro_clock,
            logger=macro_logger,
            lineage=LINEAGE,
        )
    )


@pytest.fixture
def macro_store(
    tmp_path: Path, macro_clock: FakeClock, macro_logger: CapturingLogger
) -> ArcticHistoricalStore:
    """A hermetic ArcticDB store on LMDB under ``tmp_path``."""
    return ArcticHistoricalStore(
        location=StoreLocation(
            uri=f"lmdb://{tmp_path / 'arctic'}?map_size={LMDB_MAP_SIZE}",
            namespace="macro",
        ),
        clock=macro_clock,
        logger=macro_logger,
        lineage=LINEAGE,
    )


@pytest.fixture
def macro_ingestor(
    macro_client: MacroClient,
    macro_store: ArcticHistoricalStore,
    macro_clock: FakeClock,
    macro_logger: CapturingLogger,
) -> MacroIngestor:
    """A ready ingestion pipeline over fixtures and a hermetic store."""
    return MacroIngestor(
        client=macro_client,
        store=macro_store,
        clock=macro_clock,
        logger=macro_logger,
        lineage=LINEAGE,
    )
