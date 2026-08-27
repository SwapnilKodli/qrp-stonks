"""Failure paths: the store fails loudly, and never through an ArcticDB type.

`roadmap.md` M2.1 lists "MinIO unreachable (must fail loudly)" among the edge
cases. Failing loudly matters more here than in most adapters: a store that
returned an empty frame on a connection error would be indistinguishable from a
store correctly reporting "nothing was knowable then", and the backtest would run
happily on no data.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import cast

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import Instrument, InstrumentId
from qrp.data.historical import (
    EVENT_TS,
    ArcticHistoricalStore,
    CorporateAction,
    CorporateActionKind,
    HistoricalStoreError,
    Lineage,
    MembershipAction,
    MembershipEvent,
    StoreLocation,
)
from qrp.data.historical.arctic_store import _event_ts_bounds, _redact_uri
from qrp.data.historical.universe import members_at
from tests.data.historical.conftest import (
    FrozenClock,
    RecordingLogger,
    bar,
    day,
    frame,
    lmdb_uri,
)


def test_an_unreachable_store_fails_loudly(instrument: Instrument) -> None:
    """A store that cannot be opened raises, and does not read as "no data".

    Silently returning empty would let a backtest run to completion against
    nothing and report a flat equity curve rather than an error.
    """
    unreachable = ArcticHistoricalStore(
        location=StoreLocation(uri="s3://127.0.0.1:1/nonexistent", namespace="test"),
        clock=FrozenClock(),
        logger=RecordingLogger(),
        lineage=Lineage(run_id="r", config_hash="c", correlation_id="x"),
    )

    with pytest.raises(HistoricalStoreError, match="cannot open historical store"):
        unreachable.read(instrument, day(5), adjusted=False)


def test_a_store_error_does_not_leak_the_uri_query_string() -> None:
    """An S3 URI can carry an access key; an error message is a log line."""
    assert (
        _redact_uri("s3://host:bucket?access=AKIA123&secret=shhh") == "s3://host:bucket"
    )
    assert _redact_uri("lmdb:///tmp/x") == "lmdb:///tmp/x"


def test_event_ts_bounds_reject_a_wrong_dtype() -> None:
    """A non-datetime ``event_ts`` means every temporal comparison is suspect."""
    wrong = pl.DataFrame({EVENT_TS: ["2026-01-01"]})

    with pytest.raises(InvariantViolationError, match="not datetimes"):
        _event_ts_bounds(wrong)


def test_event_ts_bounds_returns_the_span() -> None:
    """The audit record's span comes from the frame it describes."""
    earliest, latest = _event_ts_bounds(
        frame(
            [
                bar(event_day=1, available_day=1, close=1.0),
                bar(event_day=4, available_day=4, close=2.0),
            ]
        )
    )

    assert (earliest, latest) == (day(1), day(4))


def test_members_at_matches_reconstruct_universe() -> None:
    """The sequence-taking alias behaves identically."""
    history = [
        MembershipEvent(
            instrument_id=InstrumentId("BBG000AAA"),
            action=MembershipAction.ASSERT,
            event_ts=day(1),
            available_ts=day(1),
            tx_ts=day(1),
        )
    ]

    assert members_at(history, day(5)) == (InstrumentId("BBG000AAA"),)


def test_non_decimal_factor_is_rejected() -> None:
    """A string factor is rejected rather than parsed on the caller's behalf."""
    with pytest.raises(InvariantViolationError, match="must be a Decimal"):
        CorporateAction(
            instrument_id=InstrumentId("BBG000AAA"),
            kind=CorporateActionKind.SPLIT,
            factor=cast("Decimal", "0.5"),
            event_ts=day(1),
            available_ts=day(1),
            tx_ts=day(1),
        )


def test_adjustment_is_a_no_op_without_adjustable_columns(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """A frame with no price columns is returned unchanged.

    Adjustment scales prices; a frame carrying only volume has nothing to scale.
    """
    rows = frame([bar(event_day=1, available_day=1, close=1.0)]).drop("close")
    store.write_prices(instrument, rows)
    store.write_corporate_actions(
        [
            CorporateAction(
                instrument_id=InstrumentId(instrument.figi),
                kind=CorporateActionKind.SPLIT,
                factor=Decimal("0.5"),
                event_ts=day(3),
                available_ts=day(3),
                tx_ts=day(3),
            )
        ]
    )

    assert store.read(instrument, day(10), adjusted=True).height == 1


def test_writing_an_empty_frame_is_rejected(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """Storing nothing is a caller error, not a silent no-op version.

    An empty write would mint a version carrying no rows, which then reads back as
    "nothing was knowable" — indistinguishable from a genuine as-of answer. The
    audit's event-time span has no meaning for an empty frame either, and that is
    where it surfaces.
    """
    empty = frame([bar(event_day=1, available_day=1, close=1.0)]).clear()

    with pytest.raises(InvariantViolationError, match="not datetimes"):
        store.write_prices(instrument, empty)


def test_lmdb_path_is_created_under_the_scratch_directory(tmp_path: Path) -> None:
    """The store creates its backing directory lazily, not at construction.

    No I/O at import or construction time is an architecture constraint, so this
    asserts the directory does not exist until a read or write happens.
    """
    location = StoreLocation(uri=lmdb_uri(tmp_path / "lazy"), namespace="test")
    store = ArcticHistoricalStore(
        location=location,
        clock=FrozenClock(),
        logger=RecordingLogger(),
        lineage=Lineage(run_id="r", config_hash="c", correlation_id="x"),
    )

    assert not (tmp_path / "lazy").exists()

    store.universe_asof(datetime(2026, 1, 5, tzinfo=day(0).tzinfo))

    assert (tmp_path / "lazy").exists()
