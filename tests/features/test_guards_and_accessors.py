"""The remaining guards and accessors of the feature package.

Not filler. Each of these is a branch that would otherwise be reached first in
production, where a guard that has never executed is a guard nobody has seen
work — the `governance.md` §8.1 argument applied inside a module rather than
across the CI gates.
"""

from __future__ import annotations

import functools
from datetime import timedelta

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.features.cache import CacheKey, InProcessFeatureCache
from qrp.features.redundancy import correlation_report
from qrp.features.registry import FeatureDefinition, FeatureRegistry
from qrp.features.transforms.bars import BarKind, build_bars
from qrp.features.transforms.rolling import rolling_std
from tests.features.conftest import (
    EPOCH,
    make_instrument,
    make_store,
    mean_close_definition,
    price_history,
    tick_history,
)

CAUSALITY = (
    "Reads only the current row, so no window extends past the row it transforms."
)


# --- registry guards --------------------------------------------------------


def test_an_unnamed_feature_is_refused() -> None:
    """A definition with no name cannot be keyed, so it cannot be versioned."""
    with pytest.raises(InvariantViolationError, match="needs a name"):
        FeatureDefinition(
            name="",
            version=1,
            inputs=("close",),
            transform=lambda f: f["close"],
            causality=CAUSALITY,
        )


def test_a_version_below_one_is_refused() -> None:
    """Versions are monotonic from one; zero would order before the first."""
    with pytest.raises(InvariantViolationError, match="version must be"):
        FeatureDefinition(
            name="zeroth",
            version=0,
            inputs=("close",),
            transform=lambda f: f["close"],
            causality=CAUSALITY,
        )


def test_a_callable_without_bytecode_still_fingerprints() -> None:
    """Branch: the fingerprint fallback for a partial or callable instance.

    ``functools.partial`` has no ``__code__``, so the code-object path does not
    apply. Falling back to the qualified name keeps registration working rather
    than raising on a legitimate transform shape.
    """

    def scale(frame: pl.DataFrame, factor: float) -> pl.Series:
        return (frame["close"] * factor).rename("value")

    definition = FeatureDefinition(
        name="scaled",
        version=1,
        inputs=("close",),
        transform=functools.partial(scale, factor=2.0),
        causality=CAUSALITY,
    )
    assert definition.fingerprint


def test_latest_raises_when_no_version_of_a_feature_exists() -> None:
    """Branch: ``latest`` on an unknown name."""
    with pytest.raises(KeyError, match="no version of"):
        FeatureRegistry().latest("never_registered")


def test_the_registry_exposes_its_contents() -> None:
    """Branches: ``fingerprints``, ``__contains__`` and ``__iter__``."""
    registry = FeatureRegistry()
    definition = registry.register(mean_close_definition())

    assert "mean_close@1" in registry
    assert list(registry) == [definition]
    assert registry.fingerprints()["mean_close@1"] == definition.fingerprint


# --- bars, cache, store, rolling, redundancy --------------------------------


def test_a_tick_frame_missing_a_column_is_refused() -> None:
    """Branch: the bar builder's column guard."""
    ticks = tick_history(rows=4).drop("size")
    with pytest.raises(InvariantViolationError, match="missing"):
        build_bars(ticks, BarKind.VOLUME, 100.0)


def test_invalidating_a_cache_entry_removes_it() -> None:
    """Branch: ``InProcessFeatureCache.invalidate``."""
    cache = InProcessFeatureCache(capacity=4)
    key = CacheKey("f@1", "abc", "INST", EPOCH)
    cache.put(key, pl.DataFrame({"value": [1.0]}))
    assert cache.get(key) is not None

    cache.invalidate(key)
    assert cache.get(key) is None
    cache.invalidate(key)  # idempotent


def test_history_that_is_entirely_unknowable_yields_an_empty_frame() -> None:
    """Branch: the store's post-filter empty check.

    A source that returns rows which the guard then removes in full is not an
    error — it is a decision instant before anything was knowable — so an empty,
    correctly-typed frame is the right answer rather than an exception.
    """

    class LeakyHistory:
        """A source that ignores ``asof``, as a misconfigured adapter would."""

        def read(self, instrument: object, asof: object) -> pl.DataFrame:
            """Return rows regardless of knowability."""
            return price_history(rows=5, start=EPOCH + timedelta(days=10))

    definitions = (mean_close_definition(),)
    store, _, _ = make_store(definitions=definitions)
    store.history = LeakyHistory()

    result = store.compute(
        list(definitions), [make_instrument()], EPOCH + timedelta(minutes=1)
    )
    assert result.height == 0, (
        "the store returned rows the guard should have removed; the filter is "
        "the contract of a point-in-time read"
    )


def test_rolling_std_computes_a_trailing_deviation() -> None:
    """Branch: ``rolling_std``'s happy path."""
    frame = pl.DataFrame({"x": [1.0, 2.0, 3.0, 4.0, 5.0]})
    out = frame.select(rolling_std("x", 3).alias("s"))["s"].to_list()
    assert out[0] is None
    assert out[2] == pytest.approx(1.0)


def test_a_report_over_no_features_is_empty_with_a_schema() -> None:
    """Branch: ``_widen`` with nothing to widen."""
    empty = pl.DataFrame(
        {"feature": pl.Series("feature", [], dtype=pl.String), "value": []}
    )
    report = correlation_report(empty, min_overlap=1)
    assert report.height == 0
    assert set(report.columns) == {"left", "right", "correlation", "overlap"}


def test_a_pair_with_an_undefined_correlation_is_skipped() -> None:
    """Branch: ``pl.corr`` returns null on a constant column.

    Skipped rather than reported as zero: a constant series has no correlation
    with anything, and reporting 0.0 would assert independence that was never
    measured.
    """
    rows = 40
    frame = pl.DataFrame(
        {
            "feature": ["flat@1"] * rows + ["varying@1"] * rows,
            "value": [5.0] * rows + [float(i) for i in range(rows)],
        }
    )
    report = correlation_report(frame, min_overlap=5)
    assert report.height == 0
