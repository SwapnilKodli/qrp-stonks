"""Information-driven bars — tick, volume and dollar.

`skill.md` §5 prefers these to fixed-time bars, and the reason is statistical
rather than aesthetic. Information does not arrive at a constant rate: a
one-minute bar at 03:00 and one at the open sample wildly different amounts of
trading, so a fixed-time series is heteroscedastic by construction and its
returns are further from normal than they need to be. Sampling by *activity* —
every N ticks, every N shares, every N dollars — produces bars carrying
comparable information content, with better-behaved statistical properties.

**These are not features.** They change the row count, so they are not
:data:`~qrp.features.registry.Transform`-shaped. They produce the *input* frames
that features are computed over. The distinction is kept sharp deliberately:
``available_ts`` propagation in :mod:`qrp.features.parity` assumes a
row-preserving transform, and a resampling step that pretended otherwise would
silently break it.

**The causality argument.** A bar closes at the tick that crosses its threshold
and is emitted with that tick's index. It is never revised by later ticks: once
closed, a bar's OHLCV is fixed. A bar still accumulating at the end of the input
is **not emitted at all** — an open bar is not a bar, and emitting a partial one
would publish a value that later data would change, which is the one thing a
point-in-time series may not do.

Each bar's ``available_ts`` is the **maximum** over its constituent ticks — the
bar is knowable only once its last tick is.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from typing import Final

import polars as pl

from qrp.core.exceptions import InvariantViolationError
from qrp.data.validation.leakage import AVAILABLE_TS_COLUMN

#: Columns an emitted bar carries.
BAR_COLUMNS: Final = (
    "bar_index",
    "event_ts",
    AVAILABLE_TS_COLUMN,
    "open",
    "high",
    "low",
    "close",
    "volume",
    "tick_count",
    "dollar_value",
)


#: One accumulated tick: price, size, event time, knowability. Typed rather than
#: left as ``object`` so the max over knowability below is well defined without a
#: suppression.
type AccumulatedTick = tuple[float, float, datetime, datetime]


class BarKind(StrEnum):
    """How a bar decides it is full."""

    TICK = "tick"
    VOLUME = "volume"
    DOLLAR = "dollar"


def _accumulator(kind: BarKind, price: float, size: float) -> float:
    """Return one tick's contribution to a bar's threshold.

    Args:
        kind: The sampling rule.
        price: Trade price.
        size: Trade size.

    Returns:
        The increment: 1 per tick, the size in shares, or the traded value.
    """
    if kind is BarKind.TICK:
        return 1.0
    if kind is BarKind.VOLUME:
        return size
    return price * size


def build_bars(
    ticks: pl.DataFrame,
    kind: BarKind,
    threshold: float,
    *,
    price_column: str = "price",
    size_column: str = "size",
    event_ts_column: str = "event_ts",
) -> pl.DataFrame:
    """Aggregate ticks into information-driven bars.

    Ticks are consumed in the order given; the caller sorts. A bar closes on the
    tick that takes its accumulator to or past ``threshold``, and that tick is
    included in the bar it closes.

    **A trailing partial bar is discarded.** This is the causality guarantee: an
    open bar's close, high, low and volume all still depend on ticks that have
    not arrived, so emitting it would publish a value that later data revises.
    Callers wanting to know a bar is forming should look at the tick stream.

    Args:
        ticks: One row per trade, carrying price, size, event time and
            ``available_ts``.
        kind: Sampling rule.
        threshold: Bar size in ticks, shares or currency units. Must be positive.
        price_column: Column holding the trade price.
        size_column: Column holding the trade size.
        event_ts_column: Column holding the trade's event time.

    Returns:
        A frame with :data:`BAR_COLUMNS`, one row per **closed** bar.

    Raises:
        InvariantViolationError: If the threshold is not positive or a required
            column is absent.
    """
    if threshold <= 0.0:
        raise InvariantViolationError(
            f"bar threshold must be positive; got {threshold}. A non-positive "
            f"threshold closes a bar on every tick or never closes one."
        )
    required = (price_column, size_column, event_ts_column, AVAILABLE_TS_COLUMN)
    missing = [c for c in required if c not in ticks.columns]
    if missing:
        raise InvariantViolationError(
            f"tick frame is missing {missing}; has {sorted(ticks.columns)}"
        )

    rows: list[dict[str, object]] = []
    accumulated = 0.0
    current: list[AccumulatedTick] = []

    for record in ticks.iter_rows(named=True):
        price = float(record[price_column])
        size = float(record[size_column])
        current.append(
            (price, size, record[event_ts_column], record[AVAILABLE_TS_COLUMN])
        )
        accumulated += _accumulator(kind, price, size)

        if accumulated >= threshold:
            rows.append(_close_bar(len(rows), current))
            current = []
            accumulated = 0.0

    # `current` may be non-empty here. It is deliberately dropped: see the module
    # docstring. An open bar is not a bar.
    return _bar_frame(rows, ticks)


def _close_bar(index: int, accumulated: Sequence[AccumulatedTick]) -> dict[str, object]:
    """Materialise one closed bar from its constituent ticks.

    Args:
        index: The bar's ordinal.
        accumulated: The ticks it consumed, in order.

    Returns:
        A mapping over :data:`BAR_COLUMNS`.
    """
    prices = [tick[0] for tick in accumulated]
    sizes = [tick[1] for tick in accumulated]
    return {
        "bar_index": index,
        # The bar is stamped with its CLOSING tick's event time: the instant the
        # bar became complete, not the instant it started.
        "event_ts": accumulated[-1][2],
        # Knowable only once its LAST-KNOWN tick is knowable. Not the closing
        # tick's available_ts — available_ts is not monotonic, so a mid-bar tick
        # can be knowable later than the one that closed it.
        AVAILABLE_TS_COLUMN: max(tick[3] for tick in accumulated),
        "open": prices[0],
        "high": max(prices),
        "low": min(prices),
        "close": prices[-1],
        "volume": sum(sizes),
        "tick_count": len(accumulated),
        "dollar_value": sum(p * s for p, s in zip(prices, sizes, strict=True)),
    }


def _bar_frame(rows: list[dict[str, object]], ticks: pl.DataFrame) -> pl.DataFrame:
    """Build the output frame, preserving the tick frame's temporal dtypes.

    An empty result must still carry the right schema — a downstream join
    against a schema-less empty frame fails in a way that is hard to read.

    Args:
        rows: Closed bars.
        ticks: The source frame, for its datetime dtypes.

    Returns:
        The bar frame.
    """
    schema: dict[str, pl.DataType] = {
        "bar_index": pl.Int64(),
        "event_ts": ticks.schema["event_ts"],
        AVAILABLE_TS_COLUMN: ticks.schema[AVAILABLE_TS_COLUMN],
        "open": pl.Float64(),
        "high": pl.Float64(),
        "low": pl.Float64(),
        "close": pl.Float64(),
        "volume": pl.Float64(),
        "tick_count": pl.Int64(),
        "dollar_value": pl.Float64(),
    }
    if not rows:
        return pl.DataFrame(schema=schema)
    return pl.DataFrame(rows, schema=schema)
