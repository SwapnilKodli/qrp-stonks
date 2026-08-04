"""Registry versioning, redundancy reporting, the cache, and determinism."""

from __future__ import annotations

import subprocess
import sys
from datetime import timedelta

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.features.cache import CacheKey, InProcessFeatureCache, NullFeatureCache
from qrp.features.redundancy import correlation_report, notable_pairs
from qrp.features.registry import FeatureDefinition, FeatureRegistry
from qrp.features.transforms.bars import BarKind, build_bars
from qrp.features.transforms.fracdiff import memory_retained, weights
from qrp.features.transforms.rolling import rolling_mean, rolling_zscore
from tests.features.conftest import (
    EPOCH,
    log_return_definition,
    make_instrument,
    make_store,
    mean_close_definition,
    tick_history,
)

CAUSALITY = (
    "Reads only the current row, so no window extends past the row it transforms."
)


# --- registry ---------------------------------------------------------------


def test_a_causality_argument_is_required_and_must_be_substantive() -> None:
    """A one-word assertion of causality is not a causality argument."""
    with pytest.raises(InvariantViolationError, match="too short"):
        FeatureDefinition(
            name="thin",
            version=1,
            inputs=("close",),
            transform=lambda f: f["close"],
            causality="causal",
        )


def test_re_registering_identical_content_is_a_no_op() -> None:
    """Importing a definition module twice must not raise."""
    registry = FeatureRegistry()
    registry.register(mean_close_definition())
    registry.register(mean_close_definition())
    assert len(registry) == 1


def test_changing_a_transform_without_bumping_the_version_is_refused() -> None:
    """A changed computation is a new version, never a silent mutation."""
    registry = FeatureRegistry()
    registry.register(mean_close_definition(window=5))

    with pytest.raises(InvariantViolationError, match="NEW VERSION"):
        registry.register(mean_close_definition(window=9))


def test_a_new_version_registers_alongside_its_predecessor() -> None:
    """Versions coexist; history under the old key keeps its meaning."""
    registry = FeatureRegistry()
    first = registry.register(mean_close_definition(window=5))

    second = FeatureDefinition(
        name="mean_close",
        version=2,
        inputs=("close",),
        transform=lambda frame: (
            frame.select(rolling_mean("close", 9)).to_series().rename("value")
        ),
        causality=first.causality,
        window=9,
    )
    registry.register(second)

    assert len(registry) == 2
    assert registry.latest("mean_close").version == 2
    assert registry.get("mean_close", 1).window == 5


def test_the_fingerprint_changes_when_the_transform_body_changes() -> None:
    """Fingerprints cover behaviour, not identity."""
    a = mean_close_definition(window=5)
    b = mean_close_definition(window=5)
    c = mean_close_definition(window=6)

    assert a.fingerprint == b.fingerprint
    assert a.fingerprint != c.fingerprint


def test_a_definition_with_no_inputs_is_refused() -> None:
    """No declared inputs means no knowability to propagate."""
    with pytest.raises(InvariantViolationError, match="no declared inputs"):
        FeatureDefinition(
            name="rootless",
            version=1,
            inputs=(),
            transform=lambda f: f["close"],
            causality=CAUSALITY,
        )


def test_a_zero_or_negative_window_is_refused() -> None:
    """A window must cover at least the row it transforms."""
    with pytest.raises(InvariantViolationError, match="window must be"):
        FeatureDefinition(
            name="backwards",
            version=1,
            inputs=("close",),
            transform=lambda f: f["close"],
            causality=CAUSALITY,
            window=0,
        )


def test_an_unregistered_feature_names_what_is_registered() -> None:
    """A lookup failure should be diagnosable without reading the source."""
    registry = FeatureRegistry()
    registry.register(mean_close_definition())

    with pytest.raises(KeyError, match="mean_close@1"):
        registry.get("mean_close", 7)


# --- cache ------------------------------------------------------------------


def test_the_cache_evicts_least_recently_used() -> None:
    """A bounded cache stays bounded."""
    cache = InProcessFeatureCache(capacity=2)
    frame = pl.DataFrame({"value": [1.0]})
    keys = [
        CacheKey("f@1", "abc", f"INST{i}", EPOCH + timedelta(minutes=i))
        for i in range(3)
    ]

    for key in keys:
        cache.put(key, frame)

    assert len(cache) == 2
    assert cache.get(keys[0]) is None
    assert cache.get(keys[2]) is not None


def test_a_cached_frame_cannot_be_mutated_through_a_previous_caller() -> None:
    """Clone on the way in and out; aliasing would look like a parity failure."""
    cache = InProcessFeatureCache(capacity=4)
    key = CacheKey("f@1", "abc", "INST", EPOCH)
    original = pl.DataFrame({"value": [1.0, 2.0]})

    cache.put(key, original)
    retrieved = cache.get(key)
    assert retrieved is not None
    retrieved_again = cache.get(key)
    assert retrieved_again is not None
    assert retrieved is not retrieved_again


def test_a_zero_capacity_cache_is_refused() -> None:
    """A cache that can never hit should be expressed as no cache."""
    with pytest.raises(InvariantViolationError, match="capacity"):
        InProcessFeatureCache(capacity=0)


def test_the_null_cache_never_retains() -> None:
    """The explicit no-cache option."""
    cache = NullFeatureCache()
    key = CacheKey("f@1", "abc", "INST", EPOCH)
    cache.put(key, pl.DataFrame({"value": [1.0]}))
    assert cache.get(key) is None
    cache.invalidate(key)
    cache.clear()


# --- redundancy -------------------------------------------------------------


def test_the_redundancy_report_surfaces_a_correlated_pair() -> None:
    """`skill.md` §7: make overlap visible."""
    definitions = (mean_close_definition(window=3), mean_close_definition(window=3))
    store, _, _ = make_store(definitions=(definitions[0], log_return_definition()))
    computed = store.compute(
        [definitions[0], log_return_definition()],
        [make_instrument()],
        EPOCH + timedelta(hours=3),
    )

    report = correlation_report(computed, min_overlap=5)
    assert set(report.columns) == {"left", "right", "correlation", "overlap"}
    assert report.height == 1
    assert -1.0 <= report["correlation"][0] <= 1.0


def test_the_report_never_drops_a_feature() -> None:
    """Reporting only: the registry is untouched by any correlation."""
    definitions = (mean_close_definition(window=3), log_return_definition())
    store, _, registry = make_store(definitions=definitions)
    before = registry.keys()

    computed = store.compute(
        list(definitions), [make_instrument()], EPOCH + timedelta(hours=3)
    )
    report = correlation_report(computed, min_overlap=5)
    notable_pairs(report, threshold=0.0)

    assert registry.keys() == before, (
        "the redundancy report changed the registry. It must report and stop: "
        "which of two correlated features to keep is a research decision "
        "(skill.md 7), and a store that decided it by omission would never tell "
        "the researcher it had."
    )


def test_a_thin_overlap_is_not_reported_as_redundancy() -> None:
    """Two points always correlate perfectly; that is not evidence."""
    definitions = (mean_close_definition(window=3), log_return_definition())
    store, _, _ = make_store(definitions=definitions)
    computed = store.compute(
        list(definitions), [make_instrument()], EPOCH + timedelta(minutes=6)
    )

    report = correlation_report(computed, min_overlap=30)
    assert report.height == 0


def test_the_report_rejects_a_frame_without_the_expected_columns() -> None:
    """A malformed input is refused rather than silently reporting nothing."""
    with pytest.raises(InvariantViolationError, match="needs a"):
        correlation_report(pl.DataFrame({"nope": [1.0]}))


# --- transforms -------------------------------------------------------------


@pytest.mark.parametrize("order", [0.0, 0.1, 0.5, 0.9, 1.0])
def test_fracdiff_weights_start_at_one_and_shrink(order: float) -> None:
    """The recursion is well formed across the admissible range.

    Args:
        order: The differencing order under test.
    """
    computed = weights(order)
    assert computed[0] == 1.0
    assert all(abs(w) <= 1.0 for w in computed)
    assert 0.0 <= memory_retained(order) <= 1.0


@pytest.mark.parametrize("order", [-0.1, 1.1])
def test_an_out_of_range_differencing_order_is_refused(order: float) -> None:
    """Outside [0, 1] the method is not fractional differencing.

    Args:
        order: An inadmissible order.
    """
    with pytest.raises(InvariantViolationError, match=r"\[0, 1\]"):
        weights(order)


@pytest.mark.parametrize("kind", list(BarKind))
def test_every_bar_kind_produces_closed_bars_only(kind: BarKind) -> None:
    """Each sampling rule emits complete bars and nothing else.

    Args:
        kind: The sampling rule under test.
    """
    ticks = tick_history(rows=40)
    threshold = {BarKind.TICK: 5.0, BarKind.VOLUME: 60.0, BarKind.DOLLAR: 6000.0}[kind]
    bars = build_bars(ticks, kind, threshold)

    assert bars.height >= 1
    assert bars["tick_count"].sum() <= ticks.height, (
        "bars consumed more ticks than exist, so a tick was counted twice"
    )
    assert (bars["high"] >= bars["low"]).all()
    assert (bars["high"] >= bars["close"]).all()
    assert (bars["low"] <= bars["open"]).all()


def test_a_non_positive_bar_threshold_is_refused() -> None:
    """A threshold of zero closes a bar on every tick."""
    with pytest.raises(InvariantViolationError, match="threshold must be positive"):
        build_bars(tick_history(rows=4), BarKind.TICK, 0.0)


def test_a_zscore_excludes_the_row_it_judges() -> None:
    """A band that included its subject would let an outlier hide itself."""
    # Mildly varying, so the trailing deviation is small but non-zero, then one
    # extreme value. If the current row entered its own window the deviation
    # would be dominated by that value and the score would collapse toward 1.
    values = [10.0, 11.0] * 5 + [1000.0]
    frame = pl.DataFrame({"x": values})
    scored = frame.select(rolling_zscore("x", 5).alias("z"))["z"].to_list()

    assert scored[-1] is not None
    assert abs(scored[-1]) > 10.0, (
        f"the outlier scored {scored[-1]}, which is small — it was included in "
        f"the deviation it is measured against"
    )


def test_a_zscore_is_null_rather_than_infinite_on_a_flat_window() -> None:
    """A constant trailing window has zero deviation; dividing by it is undefined.

    Null is the honest answer. Returning infinity, or silently substituting a
    small epsilon, would manufacture a signal out of a window that contains no
    information about deviation at all.
    """
    frame = pl.DataFrame({"x": [10.0] * 10 + [1000.0]})
    scored = frame.select(rolling_zscore("x", 5).alias("z"))["z"].to_list()
    assert scored[-1] is None


# --- determinism ------------------------------------------------------------


def test_features_are_identical_across_a_fresh_process() -> None:
    """Cross-process golden master: no hidden per-process state.

    A dict ordering, a hash seed or a cached module-level value would show up
    here and nowhere else.
    """
    script = (
        "import polars as pl;"
        "from datetime import timedelta;"
        "from tests.features.conftest import EPOCH, make_store, "
        "make_instrument, mean_close_definition;"
        "d=(mean_close_definition(window=5),);"
        "s,_,_=make_store(definitions=d);"
        "f=s.compute(list(d),[make_instrument()],EPOCH+timedelta(minutes=25));"
        "print(f.serialize().hex())"
    )
    first = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )
    second = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )

    assert first.stdout == second.stdout
    assert first.stdout.strip(), "the subprocess produced no output"
