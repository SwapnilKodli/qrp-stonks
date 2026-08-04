"""Fixtures for the feature-store suite.

Plain builder functions rather than pytest fixtures wherever Hypothesis consumes
them: a function-scoped fixture inside a ``@given`` test trips
``HealthCheck.function_scoped_fixture``, and the M2.3 precedent is to restructure
rather than suppress the health check.

Every frame here carries an ``available_ts``, because a frame without one cannot
pass the leakage guard and a fixture that dodged the guard would be testing a
path production never takes.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import polars as pl
import pytest

from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency
from qrp.data.validation.leakage import AVAILABLE_TS_COLUMN
from qrp.features.cache import FeatureCache, NullFeatureCache
from qrp.features.registry import FeatureDefinition, FeatureRegistry
from qrp.features.store import FeatureStore, HistorySource
from qrp.features.transforms.rolling import log_return, rolling_mean

#: A fixed origin. Nothing in this suite reads a wall clock.
EPOCH = datetime(2026, 1, 5, 14, 30, tzinfo=UTC)


def make_instrument(symbol: str = "AAA") -> Instrument:
    """Build a deterministic instrument.

    Args:
        symbol: Ticker symbol, also used to derive a distinct FIGI.

    Returns:
        The instrument.
    """
    return Instrument(
        figi=InstrumentId(f"BBG{symbol:0>9}"[:12]),
        symbol=symbol,
        asset_class=AssetClass.EQUITY,
        currency=Currency("USD"),
        tick_size=Decimal("0.01"),
        lot_size=Decimal("1"),
    )


def price_history(
    rows: int = 60,
    *,
    start: datetime = EPOCH,
    knowability_lag_seconds: int = 0,
) -> pl.DataFrame:
    """Build a deterministic price history.

    Prices follow a fixed non-monotonic pattern rather than a straight line, so a
    rolling statistic over them has non-zero variance and a correlation between
    two different features is not trivially 1.

    Args:
        rows: Number of bars.
        start: First bar's event time.
        knowability_lag_seconds: How long after its event time each bar became
            knowable. Zero means knowable when it happened.

    Returns:
        A frame of ``event_ts``, ``available_ts``, ``close`` and ``volume``.
    """
    event = [(start + timedelta(minutes=i)).replace(tzinfo=UTC) for i in range(rows)]
    available = [e + timedelta(seconds=knowability_lag_seconds) for e in event]
    close = [100.0 + (i % 7) - 0.35 * (i % 3) + 0.1 * i for i in range(rows)]
    volume = [1000.0 + 25.0 * (i % 11) for i in range(rows)]
    # The schema is declared rather than inferred so `rows=0` still produces
    # correctly-typed columns. Inference on empty lists yields `null`, and a
    # zero-row fixture that silently changed dtype would fail for a reason that
    # has nothing to do with what the test is checking.
    return pl.DataFrame(
        {
            "event_ts": event,
            AVAILABLE_TS_COLUMN: available,
            "close": close,
            "volume": volume,
        },
        schema=_history_schema(),
    )


def _history_schema() -> dict[str, pl.DataType]:
    """Return the price-history schema, so an empty frame keeps its dtypes."""
    stamp = pl.Datetime(time_unit="us", time_zone="UTC")
    return {
        "event_ts": stamp,
        AVAILABLE_TS_COLUMN: stamp,
        "close": pl.Float64(),
        "volume": pl.Float64(),
    }


def tick_history(rows: int = 40, *, start: datetime = EPOCH) -> pl.DataFrame:
    """Build a deterministic tick tape for bar construction.

    Args:
        rows: Number of trades.
        start: First trade's event time.

    Returns:
        A frame of ``event_ts``, ``available_ts``, ``price`` and ``size``.
    """
    event = [(start + timedelta(seconds=i)).replace(tzinfo=UTC) for i in range(rows)]
    stamp = pl.Datetime(time_unit="us", time_zone="UTC")
    return pl.DataFrame(
        {
            "event_ts": event,
            AVAILABLE_TS_COLUMN: event,
            "price": [100.0 + (i % 5) * 0.25 for i in range(rows)],
            "size": [10.0 + (i % 4) * 5.0 for i in range(rows)],
        },
        schema={
            "event_ts": stamp,
            AVAILABLE_TS_COLUMN: stamp,
            "price": pl.Float64(),
            "size": pl.Float64(),
        },
    )


class FrameHistory:
    """A :class:`~qrp.features.store.HistorySource` over an in-memory frame.

    A genuine adapter: it performs the same point-in-time read the bitemporal
    store does — filter to what was knowable, return the rest — over a frame
    rather than over ArcticDB. The store cannot tell the difference, which is
    the point of the seam.
    """

    def __init__(self, frame: pl.DataFrame) -> None:
        """Wrap a frame.

        Args:
            frame: The rows to serve, ascending by event time.
        """
        self._frame = frame
        self.reads = 0

    def read(self, instrument: Instrument, asof: datetime) -> pl.DataFrame:
        """Return the rows knowable at a decision instant.

        Args:
            instrument: Ignored; this source serves one instrument's history.
            asof: The decision instant.

        Returns:
            The knowable rows.
        """
        self.reads += 1
        return self._frame.filter(
            pl.col(AVAILABLE_TS_COLUMN).dt.convert_time_zone("UTC") <= asof
        )

    def append(self, frame: pl.DataFrame) -> None:
        """Append later rows, as a live feed would.

        Args:
            frame: Rows to add.
        """
        self._frame = pl.concat([self._frame, frame], how="vertical")


def mean_close_definition(window: int = 5) -> FeatureDefinition:
    """A trailing mean of the close, inclusive of the current bar.

    Args:
        window: Bars in the window.

    Returns:
        The definition.
    """
    return FeatureDefinition(
        name="mean_close",
        version=1,
        inputs=("close",),
        transform=lambda frame: (
            frame.select(rolling_mean("close", window)).to_series().rename("value")
        ),
        causality=(
            "Trailing mean over [t-window+1, t]. The window ends at the row it "
            "transforms and reads no row after it, so appending later bars "
            "cannot change an earlier value."
        ),
        window=window,
    )


def log_return_definition() -> FeatureDefinition:
    """A one-bar log return.

    Returns:
        The definition.
    """
    return FeatureDefinition(
        name="log_return",
        version=1,
        inputs=("close",),
        transform=lambda frame: (
            frame.select(log_return("close", 1)).to_series().rename("value")
        ),
        causality=(
            "Compares the current close against the previous bar's via shift(1). "
            "shift is strictly backwards; no future bar is read at any row."
        ),
        window=2,
    )


def make_store(
    frame: pl.DataFrame | None = None,
    *,
    definitions: tuple[FeatureDefinition, ...] = (),
    cache: FeatureCache | None = None,
) -> tuple[FeatureStore, FrameHistory, FeatureRegistry]:
    """Assemble a store over an in-memory history.

    Args:
        frame: History to serve; a default price history when omitted.
        definitions: Definitions to register.
        cache: Online cache; a non-retaining one when omitted.

    Returns:
        The store, its history source, and its registry.
    """
    history = FrameHistory(price_history() if frame is None else frame)
    registry = FeatureRegistry()
    for definition in definitions:
        registry.register(definition)

    store = FeatureStore(
        registry=registry,
        history=history,
        clock=_FrozenClock(),
        cache=NullFeatureCache() if cache is None else cache,
    )
    return store, history, registry


class _FrozenClock:
    """A clock fixed at :data:`EPOCH`.

    The store takes a ``Clock`` for lineage stamping and never for a default
    ``asof``. This fixture makes that testable: if anything ever derived an
    ``asof`` from the clock, every point-in-time test here would collapse to one
    instant and start failing.
    """

    def now(self) -> datetime:
        """Return the fixed instant."""
        return EPOCH


@pytest.fixture
def instrument() -> Instrument:
    """A deterministic instrument."""
    return make_instrument()


__all__ = [
    "EPOCH",
    "FrameHistory",
    "HistorySource",
    "log_return_definition",
    "make_instrument",
    "make_store",
    "mean_close_definition",
    "price_history",
    "tick_history",
]
