"""Deterministic replay, and the leakage guard applied to a recorded stream.

Two guarantees, and the second is the one streaming is most likely to lose.

**Determinism.** A recorded stream replays to byte-identical output, in this
process and in a fresh one. Without it nothing downstream of ingestion can be
reproduced, and `skill.md` §11 makes an unreproducible result unpromotable — the
streaming path would silently disqualify every strategy validated on it.

**Knowability.** Streaming gets no exemption from the point-in-time law because
its data is recent. Replaying a stream as of a past instant returns exactly what
had arrived by then, and the check is **P2.2's guard**, imported and called, not
a streaming-flavoured copy of it.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import timedelta

import polars as pl
import pytest

from qrp.core.event import Event
from qrp.core.exceptions import InvariantViolationError
from qrp.data.realtime import (
    STREAM_COLUMNS,
    LocalTransport,
    RealTimeIngestor,
    canonicalise_events,
    canonicalise_frame,
    events_to_frame,
    knowable_at,
)
from tests.conftest import REPO_ROOT, FakeClock
from tests.data.realtime.conftest import (
    TOPIC,
    publish_all,
    venue_at,
    wire_record,
)

#: A representative stream: several venue instants, distinct prices.
RECORDED = tuple(
    wire_record(sequence=n, venue_millis=n, close=f"10{n}.50") for n in range(6)
)


def record_stream(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> tuple[Event, ...]:
    """Publish and ingest the standard fixture stream.

    Args:
        transport: The log to publish to.
        ingestor: The ingestor under test.

    Returns:
        The events that reached the consumer.
    """
    publish_all(transport, list(RECORDED))
    return ingestor.receive(TOPIC, 0)


# --- determinism ------------------------------------------------------------


def test_two_replays_are_byte_identical(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """Replaying the same log twice produces the same bytes."""
    first = canonicalise_events(record_stream(transport, ingestor))
    second = canonicalise_events(ingestor.receive(TOPIC, 0))

    assert first == second


def test_replay_is_independent_of_arrival_order(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """The canonical rendering sorts, so transport ordering cannot leak in."""
    events = record_stream(transport, ingestor)

    assert canonicalise_events(events) == canonicalise_events(tuple(reversed(events)))


def test_prices_are_rendered_exactly(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """Decimals cross the recording boundary as strings, never as floats.

    Float formatting is the classic way for two machines to disagree about
    identical data, and it would make the cross-process check below flaky rather
    than wrong — which is worse.
    """
    frame = events_to_frame(record_stream(transport, ingestor))

    assert frame.schema["close"] == pl.String
    assert "100.50" in frame["close"].to_list()


def test_the_recorded_frame_has_a_fixed_column_order(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """Column order is declared, not inherited from dictionary iteration."""
    frame = events_to_frame(record_stream(transport, ingestor))

    assert tuple(frame.columns) == STREAM_COLUMNS


def test_an_empty_stream_renders_with_the_same_schema() -> None:
    """The degenerate case behaves identically, so filters need no special path."""
    frame = events_to_frame([])

    assert tuple(frame.columns) == STREAM_COLUMNS
    assert frame.height == 0
    assert canonicalise_frame(frame) == canonicalise_events([])


def test_a_non_bar_event_records_its_timestamps_and_no_prices() -> None:
    """Recording is not bar-specific.

    A ``Fill`` or a future event type contributes its bitemporal pair and leaves
    the price columns null, rather than failing or being silently dropped. The
    streaming path will carry more than bars from P9 onward, and a recorder that
    only understood one event type would quietly lose the rest.
    """
    frame = events_to_frame([Event(event_ts=venue_at(0), available_ts=venue_at(400))])

    assert frame.height == 1
    assert frame["symbol"].to_list() == [None]
    assert frame["close"].to_list() == [None]
    assert frame["event_ts"].to_list() == [venue_at(0)]


def test_a_single_event_replays(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """One event is a stream too."""
    publish_all(transport, [wire_record(sequence=0, venue_millis=0)])

    assert events_to_frame(ingestor.receive(TOPIC, 0)).height == 1


def test_replay_is_deterministic_in_a_separate_process(
    transport: LocalTransport, ingestor: RealTimeIngestor, tmp_path: object
) -> None:
    """The same stream replays identically in a fresh interpreter.

    Cross-process because in-process repetition cannot detect state that survives
    only within one interpreter — a cached frame, an import-order dependency, a
    hash seed. Two machines replaying a validated backtest must agree.
    """
    in_process = canonicalise_events(record_stream(transport, ingestor))

    script = f"""
import sys
sys.path.insert(0, {str(REPO_ROOT)!r})
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency
from qrp.data.historical import Lineage
from qrp.data.realtime import (BarDecoder, LocalTransport, RealTimeIngestor,
                               StreamConfig, TransportRecord, canonicalise_events)

EPOCH = datetime(2026, 3, 2, 14, 30, tzinfo=UTC)

class _Clock:
    def now(self): return EPOCH + timedelta(milliseconds=400)

class _Logger:
    def emit(self, record): pass

instrument = Instrument(figi=InstrumentId("BBG000B9XRY4"), symbol="AAPL",
    asset_class=AssetClass.EQUITY, currency=Currency.USD,
    tick_size=Decimal("0.01"), lot_size=Decimal(1))
transport = LocalTransport()
for n in range(6):
    close = "10" + str(n) + ".50"
    transport.publish("{TOPIC}", TransportRecord(
        topic="{TOPIC}", offset=0, sequence=n,
        venue_ts=EPOCH + timedelta(milliseconds=n),
        payload={{"open": close, "high": close, "low": close,
                  "close": close, "volume": "1000"}}))
ingestor = RealTimeIngestor(transport=transport,
    decoder=BarDecoder(instrument=instrument), clock=_Clock(),
    config=StreamConfig(queue_capacity=64), logger=_Logger(),
    lineage=Lineage(run_id="r", config_hash="c", correlation_id="x"))
sys.stdout.write(canonicalise_events(ingestor.receive("{TOPIC}", 0)))
"""
    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )

    assert completed.stdout == in_process


# --- the leakage guard, reused ----------------------------------------------


def test_a_recorded_stream_passes_the_p22_write_guard(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """``events_to_frame`` runs P2.2's write-time guard before returning."""
    frame = events_to_frame(record_stream(transport, ingestor))
    dtype = frame.schema["available_ts"]

    assert frame["available_ts"].null_count() == 0
    assert isinstance(dtype, pl.Datetime)
    assert dtype.time_zone == "UTC"


def test_replaying_as_of_a_past_instant_excludes_later_arrivals(
    transport: LocalTransport, ingestor: RealTimeIngestor, stream_clock: FakeClock
) -> None:
    """The knowability leg, on the streaming path.

    Two batches received five seconds apart. A replay as of the first instant
    returns only the first batch — not because the streaming code says so, but
    because :func:`~qrp.data.validation.leakage.filter_to_knowable` does.

    The consumer reads **forward** from the offset it left off at, which is what a
    real one does and what makes the receipt instants differ. Re-reading from
    zero would re-stamp every record at the current instant — correct behaviour,
    since a re-read genuinely is a fresh receipt, but it would model a restart
    rather than a stream.
    """
    publish_all(transport, list(RECORDED[:3]))
    early = ingestor.receive(TOPIC, 0)
    first_receipt = stream_clock.now()

    stream_clock.advance(timedelta(seconds=5))
    publish_all(transport, list(RECORDED[3:]))
    late = ingestor.receive(TOPIC, len(early))

    everything = (*early, *late)
    replayed = knowable_at(events_to_frame(everything), first_receipt)

    assert len(everything) == len(RECORDED)
    assert replayed.height == len(early)
    assert replayed["available_ts"].max() == first_receipt


def test_replaying_before_anything_arrived_returns_nothing(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """Knowing nothing is a legitimate answer, not an error."""
    frame = events_to_frame(record_stream(transport, ingestor))

    assert knowable_at(frame, venue_at(0)).height == 0


def test_replaying_with_a_naive_asof_is_rejected(
    transport: LocalTransport, ingestor: RealTimeIngestor
) -> None:
    """The decision instant is checked as strictly on this path as on any other."""
    from datetime import datetime

    frame = events_to_frame(record_stream(transport, ingestor))

    with pytest.raises(InvariantViolationError):
        knowable_at(frame, datetime(2026, 3, 2, 14, 30))


def test_the_guard_is_p22s_and_not_a_second_implementation() -> None:
    """The streaming replay path calls the one guard, by identity.

    Asserted rather than assumed: a second leakage check that agreed with the
    first today would drift from it silently, and the failure mode is a backtest
    that runs fine and is wrong (ADR-0013).
    """
    import qrp.data.realtime.replay as replay
    from qrp.data.validation import filter_to_knowable, require_knowable_at_write

    # `vars()` rather than attribute access: the names are imported for use, not
    # re-exported, and `mypy --strict` is right to refuse the attribute form.
    bound = vars(replay)

    assert bound["filter_to_knowable"] is filter_to_knowable
    assert bound["require_knowable_at_write"] is require_knowable_at_write
