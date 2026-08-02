"""The bitemporal column contract, the storage round trip, and the audit.

Also covers the defect this milestone found and fixed: ArcticDB stores through
pandas, and that round trip returns **naive nanosecond** timestamps even when
UTC-aware values went in. Left unrepaired, Polars refuses to compare a naive
column against an aware ``asof`` — so the leakage guard raises instead of
filtering — and any code that coerced silently would be comparing instants with
no defined offset.
"""

from __future__ import annotations

from datetime import datetime

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError, LeakageError
from qrp.core.instrument import Instrument
from qrp.data.historical import (
    AVAILABLE_TS,
    BITEMPORAL_COLUMNS,
    EVENT_TS,
    TX_TS,
    ArcticHistoricalStore,
    canonicalise,
    validate_observation,
)
from qrp.data.historical.bitemporal import normalise_temporal_columns
from tests.data.historical.conftest import RecordingLogger, bar, day, frame


def test_the_triple_is_the_contract() -> None:
    """All three temporal columns are mandatory, and they answer different questions."""
    assert BITEMPORAL_COLUMNS == (EVENT_TS, AVAILABLE_TS, TX_TS)


def test_valid_frame_passes_write_validation() -> None:
    """A well-formed frame is accepted unchanged."""
    rows = frame([bar(event_day=1, available_day=2, close=1.0)])

    assert validate_observation(rows) is rows


def test_knowability_may_equal_the_event() -> None:
    """A live tick is knowable the instant it happens."""
    validate_observation(frame([bar(event_day=1, available_day=1, close=1.0)]))


def test_knowability_before_the_event_is_rejected() -> None:
    """Nothing can be knowable before it happened."""
    with pytest.raises(LeakageError, match="available_ts before event_ts"):
        validate_observation(frame([bar(event_day=5, available_day=1, close=1.0)]))


def test_missing_column_is_rejected() -> None:
    """A frame without the triple cannot be point-in-time correct."""
    rows = frame([bar(event_day=1, available_day=1, close=1.0)]).drop(TX_TS)

    with pytest.raises(InvariantViolationError, match="missing bitemporal columns"):
        validate_observation(rows)


def test_non_datetime_column_is_rejected() -> None:
    """A temporal column that is not a datetime is a schema error."""
    rows = frame([bar(event_day=1, available_day=1, close=1.0)]).with_columns(
        pl.lit("2026-01-01").alias(TX_TS)
    )

    with pytest.raises(InvariantViolationError, match="must be a datetime"):
        validate_observation(rows)


# --- the round-trip repair --------------------------------------------------


def test_naive_columns_are_repaired_to_utc() -> None:
    """A naive column read back from storage is restored to UTC.

    Values are known to be UTC because the write-side guard rejects anything else,
    so the timezone is replaced rather than converted.
    """
    naive = pl.DataFrame(
        {
            EVENT_TS: [datetime(2026, 1, 1)],
            AVAILABLE_TS: [datetime(2026, 1, 2)],
            TX_TS: [datetime(2026, 1, 2)],
        }
    )

    repaired = normalise_temporal_columns(naive)

    for column in BITEMPORAL_COLUMNS:
        dtype = repaired.schema[column]
        assert isinstance(dtype, pl.Datetime)
        assert dtype.time_zone == "UTC"


def test_already_aware_columns_are_left_alone() -> None:
    """Repair is idempotent and does not shift an already-correct instant."""
    aware = frame([bar(event_day=1, available_day=1, close=1.0)])

    assert normalise_temporal_columns(aware).equals(aware)


def test_round_trip_preserves_utc_awareness(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """Reading back through the store yields UTC-aware temporal columns.

    The regression test for the pandas round-trip defect. Without the repair the
    leakage guard cannot even run.
    """
    store.write_prices(
        instrument, frame([bar(event_day=1, available_day=1, close=1.0)])
    )

    result = store.read(instrument, day(5), adjusted=False)

    for column in BITEMPORAL_COLUMNS:
        dtype = result.schema[column]
        assert isinstance(dtype, pl.Datetime)
        assert dtype.time_zone == "UTC", f"{column} lost its timezone in storage"


def test_round_trip_preserves_values(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """Instants survive storage unchanged."""
    store.write_prices(
        instrument, frame([bar(event_day=1, available_day=2, close=7.5)])
    )

    result = store.read(instrument, day(5), adjusted=False)

    assert result[EVENT_TS].to_list() == [day(1)]
    assert result[AVAILABLE_TS].to_list() == [day(2)]
    assert result["close"].to_list() == [7.5]


# --- canonical rendering ----------------------------------------------------


def test_canonicalisation_is_row_order_independent() -> None:
    """Two frames differing only in row order render identically."""
    rows = [
        bar(event_day=1, available_day=1, close=1.0),
        bar(event_day=2, available_day=2, close=2.0),
    ]

    assert canonicalise(frame(rows)) == canonicalise(frame(list(reversed(rows))))


def test_canonicalisation_is_column_order_independent() -> None:
    """Column ordering does not change the canonical form."""
    rows = frame([bar(event_day=1, available_day=1, close=1.0)])
    shuffled = rows.select(sorted(rows.columns, reverse=True))

    assert canonicalise(rows) == canonicalise(shuffled)


# --- the audit --------------------------------------------------------------


def test_a_write_emits_an_audit_record(
    store: ArcticHistoricalStore, instrument: Instrument, audit_logger: RecordingLogger
) -> None:
    """Every write is audited with its lineage."""
    store.write_prices(
        instrument, frame([bar(event_day=1, available_day=1, close=1.0)])
    )

    (record,) = [r for r in audit_logger.records if r.event == "historical.write"]
    assert record.run_id == "run-test"
    assert record.config_hash == "cfg-test"
    assert record.correlation_id == "corr-test"
    assert record.fields["row_count"] == 1
    assert record.fields["version"] == 0


def test_a_read_is_audited_with_its_asof(
    store: ArcticHistoricalStore, instrument: Instrument, audit_logger: RecordingLogger
) -> None:
    """Reads record the decision instant they were made against.

    ``asof`` is the most consequential parameter in the platform; auditing it makes
    the instant a result was computed against provable after the fact.
    """
    store.write_prices(
        instrument, frame([bar(event_day=1, available_day=1, close=1.0)])
    )
    store.read(instrument, day(5), adjusted=False)

    (record,) = [r for r in audit_logger.records if r.event == "historical.read"]
    assert record.fields["asof"] == day(5).isoformat()
    assert record.fields["adjusted"] is False


def test_a_correction_is_a_new_version_not_an_overwrite(
    store: ArcticHistoricalStore, instrument: Instrument, audit_logger: RecordingLogger
) -> None:
    """Corrections append; nothing is mutated in place (ARCHITECTURE.md 6.3)."""
    store.write_prices(
        instrument, frame([bar(event_day=1, available_day=1, close=1.0)])
    )
    store.write_prices(
        instrument, frame([bar(event_day=1, available_day=1, close=2.0)])
    )

    versions = [
        r.fields["version"]
        for r in audit_logger.records
        if r.event == "historical.write"
    ]
    assert versions == [0, 1]
