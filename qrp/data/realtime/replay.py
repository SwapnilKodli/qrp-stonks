"""Recording a stream, and replaying it byte-identically.

Determinism is what makes the whole streaming path testable. If a recorded
stream replays to different output on another machine, then nothing downstream of
ingestion can be reproduced either, and `skill.md` §11 makes an unreproducible
result unpromotable — the streaming path would silently disqualify every strategy
validated on it.

Three properties make replay deterministic here, and all three are structural
rather than conventional:

- **No wall clock.** Receipt time comes from the injected ``Clock``, so a replay
  reproduces the original receipt instants rather than inventing new ones.
- **No randomness and no process-local state.** Sequencing and gap detection are
  pure functions of the arrival order.
- **A canonical rendering.** :func:`canonicalise_events` sorts and serialises so
  that two runs holding the same logical content produce the same bytes,
  regardless of dictionary or set iteration order.

This module is also where **2.2's leakage guard is reused rather than
reimplemented**. A recorded stream is materialised as a Polars frame and passed
through :func:`~qrp.data.validation.leakage.require_knowable_at_write` and
:func:`~qrp.data.validation.leakage.filter_to_knowable` — the same functions the
historical store and the cleaning pipeline call. There is one guard in this
platform, and streaming is its third consumer, not a fourth implementation.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

import polars as pl

from qrp.core.bar import Bar
from qrp.core.event import Event, Timestamp
from qrp.data.validation.leakage import (
    filter_to_knowable,
    require_knowable_at_write,
)

#: Columns a recorded stream frame carries. Fixed and ordered, so the canonical
#: rendering does not depend on insertion order.
STREAM_COLUMNS: Final = (
    "event_ts",
    "available_ts",
    "symbol",
    "open",
    "high",
    "low",
    "close",
    "volume",
)


def events_to_frame(events: Sequence[Event]) -> pl.DataFrame:
    """Materialise recorded events as a frame.

    Prices and volumes are rendered as **strings**, not floats. A recorded stream
    is compared byte-for-byte, and float formatting is the classic way for two
    machines to disagree about identical data; ``Money`` already holds exact
    decimals, and stringifying preserves them.

    Args:
        events: The recorded events. Only :class:`~qrp.core.bar.Bar` carries the
            price columns; other event types contribute their timestamps.

    Returns:
        A frame with :data:`STREAM_COLUMNS` and UTC temporal columns. An empty
        input yields an empty frame with the same schema, so downstream filters
        behave identically either way.

    Raises:
        InvariantViolationError: If knowability cannot be established on the
            result — the P2.2 write-time guard, applied here.
    """
    if not events:
        return require_knowable_at_write(_empty_frame())
    frame = pl.DataFrame([_row(event) for event in events]).select(STREAM_COLUMNS)
    return require_knowable_at_write(frame)


def _row(event: Event) -> dict[str, object]:
    """Render one event as a row mapping.

    Args:
        event: The event to render.

    Returns:
        A mapping over :data:`STREAM_COLUMNS`.
    """
    row: dict[str, object] = {
        "event_ts": event.event_ts,
        "available_ts": event.available_ts,
        "symbol": None,
        "open": None,
        "high": None,
        "low": None,
        "close": None,
        "volume": None,
    }
    if isinstance(event, Bar):
        row["symbol"] = event.instrument.symbol
        row["open"] = str(event.open.amount)
        row["high"] = str(event.high.amount)
        row["low"] = str(event.low.amount)
        row["close"] = str(event.close.amount)
        row["volume"] = str(event.volume)
    return row


def _empty_frame() -> pl.DataFrame:
    """Return an empty recorded-stream frame with the canonical schema.

    Returns:
        An empty frame typed so joins and filters behave as usual.
    """
    utc = pl.Datetime(time_unit="us", time_zone="UTC")
    return pl.DataFrame(
        schema={
            "event_ts": utc,
            "available_ts": utc,
            "symbol": pl.String,
            "open": pl.String,
            "high": pl.String,
            "low": pl.String,
            "close": pl.String,
            "volume": pl.String,
        }
    )


def knowable_at(frame: pl.DataFrame, asof: Timestamp) -> pl.DataFrame:
    """Narrow a recorded stream to what was knowable at a decision instant.

    Delegates to :func:`~qrp.data.validation.leakage.filter_to_knowable`. Streaming
    gets no exemption from the point-in-time law merely because its data is
    recent: replaying a stream as of a past instant must return exactly what had
    arrived by then, and no more.

    Args:
        frame: A recorded stream frame.
        asof: The decision instant. Mandatory; there is no default on this path
            and no "latest" variant anywhere.

    Returns:
        Only the rows whose receipt instant is at or before ``asof``.

    Raises:
        InvariantViolationError: If ``asof`` is naive, or knowability cannot be
            established on the frame.
    """
    return filter_to_knowable(frame, asof)


def canonicalise_events(events: Sequence[Event]) -> str:
    """Render recorded events deterministically for comparison.

    Sorted by receipt instant, then valid time, then the remaining columns, so two
    replays of the same logical content serialise identically regardless of the
    order the transport happened to return records in.

    Args:
        events: The recorded events.

    Returns:
        A stable CSV rendering.
    """
    return canonicalise_frame(events_to_frame(events))


def canonicalise_frame(frame: pl.DataFrame) -> str:
    """Render a recorded-stream frame deterministically.

    Args:
        frame: The frame to render.

    Returns:
        A stable CSV rendering.
    """
    return frame.select(STREAM_COLUMNS).sort(list(STREAM_COLUMNS)).write_csv()
