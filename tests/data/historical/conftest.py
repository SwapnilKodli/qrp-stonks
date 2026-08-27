"""Fixtures for the historical-store suite.

Every test here runs against ArcticDB's **LMDB** backend in ``tmp_path``: real
ArcticDB, real versioning, real as-of semantics, but hermetic and with no
container. That keeps the suite deterministic, which `contributing.md` §17
requires — a container-dependent test that flakes is not retried here, it is a
defect.

The MinIO/S3 path is exercised separately in ``test_minio_integration.py``, which
skips when the container is absent rather than failing or retrying.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Final

import polars as pl
import pytest

from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.logging import LoggerPort, LogRecord
from qrp.core.money import Currency
from qrp.data.historical import (
    AVAILABLE_TS,
    EVENT_TS,
    TX_TS,
    ArcticHistoricalStore,
    Lineage,
    StoreLocation,
)

#: Epoch for every fixture. Fixed, never `datetime.now()`: a test whose result
#: depends on when it runs cannot be reproduced from its inputs.
EPOCH: Final = datetime(2026, 1, 1, tzinfo=UTC)


def day(offset: int) -> datetime:
    """Return the instant ``offset`` days after :data:`EPOCH`.

    Args:
        offset: Whole days from the epoch.

    Returns:
        A timezone-aware UTC instant.
    """
    return EPOCH + timedelta(days=offset)


def bar(*, event_day: int, available_day: int, close: float) -> dict[str, object]:
    """Build one price row with an explicit knowability day.

    Separating ``event_day`` from ``available_day`` is the whole point of the
    fixture: it lets a test express "this happened on day 2 but nobody could have
    known until day 9", which is the shape every leakage bug takes.

    Args:
        event_day: Day the bar's period ended — its valid time.
        available_day: Day the platform could first have known it.
        close: Closing price.

    Returns:
        A row mapping ready for a Polars frame.
    """
    return {
        EVENT_TS: day(event_day),
        AVAILABLE_TS: day(available_day),
        TX_TS: day(available_day),
        "close": close,
    }


def frame(rows: list[dict[str, object]]) -> pl.DataFrame:
    """Build a price frame from row mappings.

    Args:
        rows: Rows from :func:`bar`.

    Returns:
        A Polars frame with UTC temporal columns.
    """
    return pl.DataFrame(rows)


class RecordingLogger:
    """A :class:`~qrp.core.logging.LoggerPort` capturing audit records."""

    def __init__(self) -> None:
        """Start with no captured records."""
        self.records: list[LogRecord] = []

    def emit(self, record: LogRecord) -> None:
        """Capture one record.

        Args:
            record: The emitted record.
        """
        self.records.append(record)

    def events(self) -> list[str]:
        """Return the captured event names in order."""
        return [record.event for record in self.records]


class FrozenClock:
    """A deterministic :class:`~qrp.core.clock.Clock` fixed at the epoch."""

    def now(self) -> datetime:
        """Return the fixed instant."""
        return EPOCH


#: LMDB preallocates its whole map, and on Windows that allocation is not sparse,
#: so a full test run creating dozens of stores exhausts the disk. Bounding it
#: keeps the suite hermetic. Production URIs come from settings and are unaffected.
LMDB_MAP_SIZE: Final = "64MB"


def lmdb_uri(path: Path) -> str:
    """Build a bounded-map LMDB URI for a scratch directory.

    Args:
        path: Directory to back the store with.

    Returns:
        An ArcticDB LMDB URI carrying an explicit map size.
    """
    return f"lmdb://{path}?map_size={LMDB_MAP_SIZE}"


@pytest.fixture
def audit_logger() -> RecordingLogger:
    """A logger capturing every audit record the store emits."""
    return RecordingLogger()


@pytest.fixture
def store(tmp_path: Path, audit_logger: RecordingLogger) -> ArcticHistoricalStore:
    """A hermetic ArcticDB store on LMDB under ``tmp_path``.

    Args:
        tmp_path: pytest scratch directory, unique per test.
        audit_logger: Capturing logger.

    Returns:
        A ready store; the backing directory is removed with ``tmp_path``.
    """
    return ArcticHistoricalStore(
        location=StoreLocation(uri=lmdb_uri(tmp_path / "arctic"), namespace="test"),
        clock=FrozenClock(),
        logger=audit_logger,
        lineage=Lineage(
            run_id="run-test", config_hash="cfg-test", correlation_id="corr-test"
        ),
    )


@pytest.fixture
def instrument() -> Instrument:
    """A representative equity instrument."""
    return Instrument(
        figi=InstrumentId("BBG000B9XRY4"),
        symbol="AAPL",
        asset_class=AssetClass.EQUITY,
        currency=Currency.USD,
        tick_size=Decimal("0.01"),
        lot_size=Decimal(1),
    )


@pytest.fixture
def delisted_instrument() -> Instrument:
    """An instrument that will be delisted mid-history.

    Its presence in a past universe read is the survivorship test: a store that
    only knows today's survivors cannot return it.
    """
    return Instrument(
        figi=InstrumentId("BBG000GONE00"),
        symbol="DEAD",
        asset_class=AssetClass.EQUITY,
        currency=Currency.USD,
        tick_size=Decimal("0.01"),
        lot_size=Decimal(1),
    )


def logger_port_check(logger: RecordingLogger) -> LoggerPort:
    """Narrow the recording logger to the port it satisfies.

    Args:
        logger: The recording logger.

    Returns:
        The same object, typed as the port.
    """
    return logger
