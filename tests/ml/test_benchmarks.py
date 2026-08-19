"""Measured cost of the splitters, with no budget pinned.

`governance.md` §8.8 pins a performance budget with its invocation **and** its
environment, and no CI run has ever executed. The numbers are recorded; no gate
reads them.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

from pytest_benchmark.fixture import BenchmarkFixture

from qrp.ml.validation import (
    BlockBootstrap,
    BlockLength,
    CombinatorialPurgedCV,
    Embargo,
    LabelHorizon,
    PurgedKFold,
)

HORIZON: Final = LabelHorizon(bars=5)
EMBARGO: Final = Embargo(Decimal("0.01"))
SAMPLE: Final = 5_000


def test_one_purged_split(benchmark: BenchmarkFixture) -> None:
    """A single purged, embargoed k-fold cut over five thousand observations.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    splitter = PurgedKFold(folds=5, horizon=HORIZON, embargo=EMBARGO)

    assert len(benchmark(splitter.split, SAMPLE)) == 5


def test_cpcv_path_generation(benchmark: BenchmarkFixture) -> None:
    """C(10, 2) = 45 splits over five thousand observations.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    splitter = CombinatorialPurgedCV(
        groups=10, test_groups=2, horizon=HORIZON, embargo=EMBARGO
    )

    assert len(benchmark(splitter.splits, SAMPLE)) == 45


def test_block_bootstrap_resampling(benchmark: BenchmarkFixture) -> None:
    """Two hundred resamples of a thousand-observation series.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    block = BlockLength(
        bars=12, threshold=Decimal("0.2"), measured_autocorrelation=Decimal("0.3")
    )
    bootstrap = BlockBootstrap(block=block, resamples=200)

    assert len(benchmark(bootstrap.indices, 1_000)) == 200
