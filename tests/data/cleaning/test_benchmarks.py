"""Baselines for a cleaning pass and an annotated as-of read.

Recorded, **not budgeted**. A budget guessed before any hot path exists is a
number pulled from the air; `CONTRIBUTING.md` §19 is explicit that optimisation
follows a profile. These establish what P4's feature pipeline and P8's backtest
engine will regress against, when there is something real to regress.

The annotated read is the more interesting of the two: it pays for two
knowability filters and a join on top of the raw read already baselined in the
historical suite, and that difference is the price of non-destructive cleaning.
"""

from __future__ import annotations

from pytest_benchmark.fixture import BenchmarkFixture

from qrp.core.instrument import Instrument
from qrp.data.cleaning import CleaningPipeline
from qrp.data.historical import ArcticHistoricalStore
from tests.data.conftest import at, quality_frame, quality_row

#: Roughly two trading years of daily bars, matching the historical suite so the
#: two baselines are comparable.
BAR_COUNT = 500

#: Every fiftieth bar is a spike, so the rule does real work rather than
#: short-circuiting on a series it never flags.
SPIKE_EVERY = 50


def _series() -> list[dict[str, object]]:
    """Build the benchmark series.

    Returns:
        Bars with a periodic spike, knowable on the day they occur.
    """
    return [
        quality_row(
            event_day=index,
            available_day=index,
            close=1000.0 if index % SPIKE_EVERY == 0 else 100.0 + (index % 5),
        )
        for index in range(BAR_COUNT)
    ]


def test_cleaning_pass_baseline(
    benchmark: BenchmarkFixture, pipeline: CleaningPipeline
) -> None:
    """Baseline for one full cleaning pass over two years of daily bars."""
    frame = quality_frame(_series())

    result = benchmark(lambda: pipeline.clean(frame))

    assert result.height == BAR_COUNT


def test_annotated_asof_read_baseline(
    benchmark: BenchmarkFixture,
    quality_store: ArcticHistoricalStore,
    quality_instrument: Instrument,
    pipeline: CleaningPipeline,
) -> None:
    """Baseline for the read a backtest performs once per instrument per run."""
    frame = quality_frame(_series())
    quality_store.write_prices(quality_instrument, frame)
    quality_store.write_annotations(
        quality_instrument,
        pipeline.annotation_frame(
            quality_store.read(quality_instrument, at(BAR_COUNT), adjusted=False)
        ),
    )

    result = benchmark(
        lambda: quality_store.read_annotated(
            quality_instrument, at(BAR_COUNT), adjusted=False
        )
    )

    assert result.height == BAR_COUNT
