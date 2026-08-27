"""Benchmarks for the feature store.

**Recorded, not budgeted.** `roadmap.md` P4.1 asks for measurements; it sets no
latency target, and inventing one here would create a gate nobody agreed to.
`architecture.md` §20's sub-100 ms budget governs graph traversal, not feature
computation, and borrowing it would be a category error.

These exist so P5, P8 and P12 inherit a baseline rather than a guess, and so a
future regression has something to be a regression against.
"""

from __future__ import annotations

from datetime import timedelta

from pytest_benchmark.fixture import BenchmarkFixture

from qrp.features.cache import InProcessFeatureCache
from qrp.features.transforms.bars import BarKind, build_bars
from qrp.features.transforms.fracdiff import frac_diff
from tests.features.conftest import (
    EPOCH,
    log_return_definition,
    make_instrument,
    make_store,
    mean_close_definition,
    price_history,
    tick_history,
)


def test_offline_batch_compute(benchmark: BenchmarkFixture) -> None:
    """Offline batch: two features over 500 bars.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    definitions = (mean_close_definition(window=20), log_return_definition())
    store, _, _ = make_store(frame=price_history(rows=500), definitions=definitions)
    instruments = [make_instrument()]
    asof = EPOCH + timedelta(days=2)

    benchmark(lambda: store.compute(list(definitions), instruments, asof))


def test_online_single_feature_lookup_on_a_cache_hit(
    benchmark: BenchmarkFixture,
) -> None:
    """Online serving: one feature, one instrument, warm cache.

    The serving path's usual case, and the one the cache exists for.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    definitions = (mean_close_definition(window=20),)
    cache = InProcessFeatureCache(capacity=1024)
    store, _, _ = make_store(
        frame=price_history(rows=500), definitions=definitions, cache=cache
    )
    instruments = [make_instrument()]
    asof = EPOCH + timedelta(days=2)

    store.compute_online(list(definitions), instruments, asof)
    benchmark(lambda: store.compute_online(list(definitions), instruments, asof))


def test_online_single_feature_lookup_on_a_cache_miss(
    benchmark: BenchmarkFixture,
) -> None:
    """Online serving with a cold cache: the recompute cost the cache avoids.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    definitions = (mean_close_definition(window=20),)
    store, _, _ = make_store(frame=price_history(rows=500), definitions=definitions)
    instruments = [make_instrument()]
    asof = EPOCH + timedelta(days=2)

    benchmark(lambda: store.compute_online(list(definitions), instruments, asof))


def test_fractional_differentiation(benchmark: BenchmarkFixture) -> None:
    """Fracdiff over 2000 rows at the configured default order.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    series = price_history(rows=2000)["close"]
    benchmark(lambda: frac_diff(series, 0.4))


def test_dollar_bar_construction(benchmark: BenchmarkFixture) -> None:
    """Dollar bars over 2000 ticks.

    Args:
        benchmark: pytest-benchmark fixture.
    """
    ticks = tick_history(rows=2000)
    benchmark(lambda: build_bars(ticks, BarKind.DOLLAR, 20000.0))
