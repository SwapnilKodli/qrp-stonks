"""Baselines for the two reads a backtest performs most.

Recorded, **not budgeted**. A budget guessed before any hot path exists would be
a number pulled from the air; `contributing.md` §19 is explicit that optimisation
follows a profile. These establish the baseline P8's event-driven engine will
regress against, when there is something real to regress.
"""

from __future__ import annotations

from pytest_benchmark.fixture import BenchmarkFixture

from qrp.core.instrument import Instrument
from qrp.data.historical import ArcticHistoricalStore, MembershipAction, MembershipEvent
from tests.data.historical.conftest import bar, day, frame

#: Roughly two trading years of daily bars.
BAR_COUNT = 500


def test_single_symbol_asof_read_baseline(
    benchmark: BenchmarkFixture, store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """Baseline for the read a backtest performs once per instrument per run."""
    store.write_prices(
        instrument,
        frame(
            [
                bar(event_day=index, available_day=index, close=100.0 + index)
                for index in range(BAR_COUNT)
            ]
        ),
    )

    result = benchmark(lambda: store.read(instrument, day(BAR_COUNT), adjusted=False))

    assert result.height == BAR_COUNT


def test_universe_reconstruction_baseline(
    benchmark: BenchmarkFixture, store: ArcticHistoricalStore
) -> None:
    """Baseline for rebuilding membership from an append-only history.

    Cost scales with the number of events, not the number of current members,
    which is the price of being able to answer a past date at all.
    """
    from qrp.core.instrument import InstrumentId

    history = [
        MembershipEvent(
            instrument_id=InstrumentId(f"BBG{index:09d}"),
            action=MembershipAction.ASSERT,
            event_ts=day(index % 100),
            available_ts=day(index % 100),
            tx_ts=day(index % 100),
        )
        for index in range(BAR_COUNT)
    ]
    store.write_membership(history)

    result = benchmark(lambda: store.universe_asof(day(100)))

    assert len(result) == BAR_COUNT
