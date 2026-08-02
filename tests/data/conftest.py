"""Builders shared by the cleaning and validation suites.

Both suites need the same shape of input: rows whose **valid time and knowability
are set independently**, because every leakage bug takes the form "this happened
on day 2, but nobody could have known it until day 9". A builder that derives one
timestamp from the other cannot express that, and so cannot test it.

Nothing here reads a wall clock or draws randomness. `CONTRIBUTING.md` §17 gives
flaky tests zero tolerance, and a data-quality test whose verdict depends on when
it ran is exactly that.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Final

import polars as pl
import pytest

from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency
from qrp.data.cleaning import (
    FLAG_COLUMN,
    CleaningPipeline,
    DuplicateEventRule,
    TrailingDeviationRule,
)
from qrp.data.historical import ArcticHistoricalStore, Lineage, StoreLocation
from tests.conftest import CapturingLogger, FakeClock

#: Fixed epoch for every quality fixture.
QUALITY_EPOCH: Final = datetime(2026, 1, 1, tzinfo=UTC)

#: Trailing window used by the fixture pipeline. Small enough that a handful of
#: rows exercises the rule, large enough that the shift-by-one causality argument
#: is visible in a test's data.
FIXTURE_WINDOW: Final = 3

#: Relative deviation above which the fixture pipeline flags a bar for review.
FIXTURE_THRESHOLD: Final = Decimal("0.25")

#: LMDB preallocates its whole map non-sparsely on Windows, so an unbounded map
#: exhausts the disk across a full run. Test URIs only; production URIs come from
#: settings (see the historical suite's conftest for the original finding).
LMDB_MAP_SIZE: Final = "64MB"


def at(offset: int) -> datetime:
    """Return the instant ``offset`` days after :data:`QUALITY_EPOCH`.

    Args:
        offset: Whole days from the epoch.

    Returns:
        A timezone-aware UTC instant.
    """
    return QUALITY_EPOCH + timedelta(days=offset)


def quality_row(
    *,
    symbol: str = "AAPL",
    event_day: int,
    available_day: int,
    close: float,
    volume: int = 1_000,
) -> dict[str, object]:
    """Build one bar row with valid time and knowability set independently.

    Args:
        symbol: Instrument symbol the row belongs to.
        event_day: Day the bar's period ended — its valid time.
        available_day: Day the platform could first have known it.
        close: Closing price. Also used for open/high/low so the frame satisfies
            the OHLC ordering `qrp.core.Bar` defines.
        volume: Traded volume.

    Returns:
        A row mapping ready for :func:`quality_frame`.
    """
    return {
        "event_ts": at(event_day),
        "available_ts": at(available_day),
        "tx_ts": at(available_day),
        "symbol": symbol,
        "open": close,
        "high": close,
        "low": close,
        "close": close,
        "volume": volume,
    }


def quality_frame(rows: Sequence[dict[str, object]]) -> pl.DataFrame:
    """Build a bar frame from row mappings.

    Args:
        rows: Rows from :func:`quality_row`.

    Returns:
        A Polars frame with UTC temporal columns.
    """
    return pl.DataFrame(list(rows))


def canonical_cleaned(frame: pl.DataFrame) -> str:
    """Render a cleaned frame deterministically for comparison.

    ``qrp.data.historical.canonicalise`` writes CSV, which cannot represent the
    nested flag column a cleaned frame carries, so the flags are flattened to a
    delimited string first. They are already sorted within each row by
    ``apply_annotations``, so the flattening is stable.

    Test infrastructure rather than production code: nothing in the platform
    needs to serialise a cleaned frame, and adding a second public canonicaliser
    for the sake of a test would be an abstraction built for later.

    Args:
        frame: The cleaned frame to render.

    Returns:
        A stable CSV rendering, sorted by every column.
    """
    flattened = (
        frame.with_columns(pl.col(FLAG_COLUMN).list.join("|").alias(FLAG_COLUMN))
        if FLAG_COLUMN in frame.columns
        else frame
    )
    ordered = sorted(flattened.columns)
    return flattened.select(ordered).sort(ordered).write_csv()


def lmdb_uri(path: Path) -> str:
    """Build a bounded-map LMDB URI for a scratch directory.

    Args:
        path: Directory to back the store with.

    Returns:
        An ArcticDB LMDB URI carrying an explicit map size.
    """
    return f"lmdb://{path}?map_size={LMDB_MAP_SIZE}"


def build_pipeline(
    clock: FakeClock, logger: CapturingLogger, *, window: int = FIXTURE_WINDOW
) -> CleaningPipeline:
    """Assemble the standard two-rule pipeline used across the suites.

    Args:
        clock: Supplies the recording instant. Rules never read a wall clock.
        logger: Captures the structured cleaning-run record.
        window: Trailing window for the deviation rule.

    Returns:
        A ready pipeline.
    """
    return CleaningPipeline(
        rules=(
            DuplicateEventRule(),
            TrailingDeviationRule(window=window, threshold=FIXTURE_THRESHOLD),
        ),
        clock=clock,
        logger=logger,
        lineage=Lineage(
            run_id="run-quality",
            config_hash="cfg-quality",
            correlation_id="corr-quality",
        ),
    )


@pytest.fixture
def quality_clock() -> FakeClock:
    """A clock fixed at the quality epoch."""
    return FakeClock(current=QUALITY_EPOCH)


@pytest.fixture
def quality_logger() -> CapturingLogger:
    """A logger capturing cleaning-run and store-audit records."""
    return CapturingLogger()


@pytest.fixture
def pipeline(
    quality_clock: FakeClock, quality_logger: CapturingLogger
) -> CleaningPipeline:
    """The standard cleaning pipeline wired to deterministic fakes."""
    return build_pipeline(quality_clock, quality_logger)


@pytest.fixture
def quality_instrument() -> Instrument:
    """The instrument the quality suites read and write."""
    return Instrument(
        figi=InstrumentId("BBG000B9XRY4"),
        symbol="AAPL",
        asset_class=AssetClass.EQUITY,
        currency=Currency.USD,
        tick_size=Decimal("0.01"),
        lot_size=Decimal(1),
    )


@pytest.fixture
def quality_store(
    tmp_path: Path, quality_clock: FakeClock, quality_logger: CapturingLogger
) -> ArcticHistoricalStore:
    """A hermetic ArcticDB store on LMDB under ``tmp_path``.

    Args:
        tmp_path: pytest scratch directory, unique per test.
        quality_clock: Deterministic clock.
        quality_logger: Capturing logger.

    Returns:
        A ready store; the backing directory is removed with ``tmp_path``.
    """
    return ArcticHistoricalStore(
        location=StoreLocation(uri=lmdb_uri(tmp_path / "arctic"), namespace="quality"),
        clock=quality_clock,
        logger=quality_logger,
        lineage=Lineage(
            run_id="run-quality",
            config_hash="cfg-quality",
            correlation_id="corr-quality",
        ),
    )
