"""Golden-master reproducibility of point-in-time reads.

The first real content for the harness Milestone 1.2 shipped as a scaffold.

What this defends: `skill.md` §15 requires a result to be reproducible from
(code, data, config, model, trial count). If an as-of read drifts — because new
data arrived, or because the store serialises differently on another machine —
then a validated backtest cannot be re-run, and per `skill.md` §11 an
unreproducible result cannot pass a promotion gate.

The strongest case here is the last one: writing **new, later** data must not
change an **earlier** as-of read. That is what makes a validation result durable
rather than merely repeatable this afternoon.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from qrp.core.instrument import Instrument
from qrp.data.historical import ArcticHistoricalStore, canonicalise
from tests.conftest import GoldenMaster
from tests.data.historical.conftest import bar, day, frame, lmdb_uri

REPO_ROOT = Path(__file__).resolve().parents[3]

#: Committed golden content lives beside the suite, not in `tmp_path`, so it is
#: reviewable in a diff.
GOLDEN_DIR = Path(__file__).parent / "fixtures"

BASELINE_ROWS = [
    bar(event_day=1, available_day=1, close=10.0),
    bar(event_day=2, available_day=2, close=11.5),
    bar(event_day=3, available_day=3, close=9.25),
]


def _seed(store: ArcticHistoricalStore, instrument: Instrument) -> None:
    """Write the baseline series.

    Args:
        store: The store to populate.
        instrument: The instrument to write.
    """
    store.write_prices(instrument, frame(BASELINE_ROWS))


def test_asof_read_matches_the_golden_master(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """A canonical as-of read matches the committed golden file.

    Re-record deliberately with ``QRP_UPDATE_GOLDEN=1`` and review the diff; a
    golden file refreshed reflexively blesses whatever the code just did.
    """
    _seed(store, instrument)

    actual = canonicalise(store.read(instrument, day(5), adjusted=False))

    GoldenMaster(path=GOLDEN_DIR / "asof_day5_unadjusted.golden").compare(actual)


def test_repeated_reads_are_byte_identical(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """Two reads of the same instant serialise identically."""
    _seed(store, instrument)

    first = canonicalise(store.read(instrument, day(5), adjusted=False))
    second = canonicalise(store.read(instrument, day(5), adjusted=False))

    assert first == second


def test_later_writes_do_not_change_an_earlier_asof_read(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """The reproducibility guarantee.

    New data arrives with a later ``available_ts``. An as-of read of the earlier
    instant is unchanged — which is precisely what lets a backtest validated
    months ago be re-run today and produce the same answer.
    """
    _seed(store, instrument)
    before = canonicalise(store.read(instrument, day(5), adjusted=False))

    store.write_prices(
        instrument,
        frame([*BASELINE_ROWS, bar(event_day=20, available_day=20, close=42.0)]),
    )

    assert canonicalise(store.read(instrument, day(5), adjusted=False)) == before


def test_a_later_correction_does_not_change_an_earlier_asof_read(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """A restatement knowable later cannot alter what was knowable earlier.

    The restated row carries the same ``event_ts`` as an existing bar but is only
    knowable at day 30, so a day-5 read is untouched. This is the restatement
    shape that destructive stores get wrong.
    """
    _seed(store, instrument)
    before = canonicalise(store.read(instrument, day(5), adjusted=False))

    store.write_prices(
        instrument,
        frame([*BASELINE_ROWS, bar(event_day=2, available_day=30, close=999.0)]),
    )

    assert canonicalise(store.read(instrument, day(5), adjusted=False)) == before


def test_canonical_read_is_identical_in_a_separate_process(
    store: ArcticHistoricalStore, instrument: Instrument, tmp_path: Path
) -> None:
    """The same read in a fresh interpreter produces identical bytes.

    Cross-process because in-process repetition cannot detect state that survives
    only within one interpreter — a cached frame, an import-order dependency, a
    hash seed. Two machines composing the same read must agree.
    """
    _seed(store, instrument)
    in_process = canonicalise(store.read(instrument, day(5), adjusted=False))

    script = f"""
import sys
sys.path.insert(0, {str(REPO_ROOT)!r})
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import polars as pl
from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency
from qrp.data.historical import (ArcticHistoricalStore, StoreLocation, Lineage,
                                 canonicalise)

class _Clock:
    def now(self): return datetime(2026, 1, 1, tzinfo=UTC)

class _Logger:
    def emit(self, record): pass

store = ArcticHistoricalStore(
    location=StoreLocation(uri={lmdb_uri(tmp_path / "arctic")!r}, namespace="test"),
    clock=_Clock(), logger=_Logger(),
    lineage=Lineage(run_id="r", config_hash="c", correlation_id="x"))
instrument = Instrument(figi=InstrumentId({instrument.figi!r}), symbol="AAPL",
    asset_class=AssetClass.EQUITY, currency=Currency.USD,
    tick_size=Decimal("0.01"), lot_size=Decimal(1))
asof = datetime(2026, 1, 1, tzinfo=UTC) + timedelta(days=5)
sys.stdout.write(canonicalise(store.read(instrument, asof, adjusted=False)))
"""
    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )

    assert completed.stdout == in_process
