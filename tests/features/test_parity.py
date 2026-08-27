"""The parity gate: offline and online must be the same computation.

`architecture.md` §7 requires one transformation path. These tests are the
*second* line of defence, and it is worth being clear about why they are not the
first.

A test proves the two paths agree **today, on the inputs tested**. The structural
guarantee — one ``transform`` field, one call site, a context that is never read
— proves it for inputs nobody thought to test. So the structural assertions here
(:func:`test_execute_never_reads_the_context`,
:func:`test_only_one_transform_call_site`) matter more than the value
comparisons, because a value comparison that passes tells you about one sample
and a missing branch tells you about all of them.
"""

from __future__ import annotations

import ast
import inspect
from datetime import timedelta
from pathlib import Path

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.features import parity
from qrp.features.cache import InProcessFeatureCache
from qrp.features.parity import ExecutionContext, execute
from qrp.features.registry import FeatureDefinition
from tests.features.conftest import (
    EPOCH,
    log_return_definition,
    make_instrument,
    make_store,
    mean_close_definition,
)

FEATURES_PACKAGE = Path(parity.__file__).parent


# --- structural parity ------------------------------------------------------


def test_execute_never_reads_the_context() -> None:
    """``execute`` accepts the context and must never branch on it.

    This is the load-bearing assertion of the whole milestone. If ``execute``
    ever inspects ``context``, offline and online stop being two views of one
    computation and become two computations that happen to agree — which is the
    condition train/serve skew needs, and which no value comparison would catch
    until the branch was actually taken.
    """
    tree = ast.parse(inspect.getsource(execute))
    reads = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Name)
        and node.id == "context"
        and isinstance(node.ctx, ast.Load)
    ]

    assert reads == [], (
        f"qrp.features.parity.execute reads `context` at line(s) "
        f"{[n.lineno for n in reads]}. The context is carried for lineage and "
        f"must never steer the computation: a branch here makes offline and "
        f"online two implementations, which is exactly what architecture.md 7 "
        f"forbids and what a feature store exists to prevent."
    )


def test_only_one_transform_call_site() -> None:
    """``definition.transform`` is invoked in exactly one place in the package.

    A second call site is a second implementation waiting to diverge, even if it
    starts out identical.
    """
    offenders: dict[str, list[int]] = {}
    for path in sorted(FEATURES_PACKAGE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        lines = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "transform"
        ]
        if lines:
            offenders[path.name] = lines

    assert offenders == {"parity.py": offenders.get("parity.py", [])}, (
        f"`.transform(...)` is called outside qrp/features/parity.py: "
        f"{offenders}. parity.execute is the single transform call site by "
        f"design; another one is a second code path."
    )
    assert len(offenders.get("parity.py", [])) == 1, (
        f"parity.py calls .transform() {len(offenders.get('parity.py', []))} "
        f"times; there must be exactly one call site."
    )


def test_a_feature_cannot_declare_two_implementations() -> None:
    """Registration refuses a definition carrying a second transform."""

    class TwoImplementations(FeatureDefinition):
        """A definition that smuggles in a serving-specific path."""

        online_transform = staticmethod(lambda frame: frame["close"])

    with pytest.raises(InvariantViolationError, match="second implementation"):
        TwoImplementations(
            name="skewed",
            version=1,
            inputs=("close",),
            transform=lambda frame: frame["close"],
            causality=(
                "Reads the current close only, so no window extends past the "
                "row it transforms."
            ),
        )


def test_the_definition_has_no_second_transform_field() -> None:
    """The dataclass offers nowhere to put a second implementation."""
    fields = FeatureDefinition.__dataclass_fields__
    transform_fields = [name for name in fields if "transform" in name]
    assert transform_fields == ["transform"], (
        f"FeatureDefinition has {transform_fields}; exactly one transform field "
        f"must exist, because a second slot is all train/serve skew needs."
    )


# --- value parity -----------------------------------------------------------


def test_offline_and_online_are_byte_identical() -> None:
    """Every registered feature agrees across contexts, byte for byte."""
    definitions = (mean_close_definition(), log_return_definition())
    store, _, _ = make_store(definitions=definitions)
    instruments = [make_instrument()]
    asof = EPOCH + timedelta(hours=3)

    offline = store.compute(list(definitions), instruments, asof)
    online = store.compute_online(list(definitions), instruments, asof)

    assert offline.equals(online), (
        f"offline and online disagree.\noffline:\n{offline}\nonline:\n{online}"
    )
    assert offline.serialize() == online.serialize(), (
        "frames compare equal but do not serialise identically, so a dtype or "
        "column order differs — schema parity is part of the guarantee"
    )


@pytest.mark.parametrize("state", ["cold", "miss-then-hit", "warm"])
def test_parity_holds_across_cache_states(state: str) -> None:
    """A cache may change how often a value is computed, never what it is.

    Args:
        state: Which cache condition to exercise.
    """
    definitions = (mean_close_definition(),)
    cache = InProcessFeatureCache(capacity=16)
    store, _, _ = make_store(definitions=definitions, cache=cache)
    instruments = [make_instrument()]
    asof = EPOCH + timedelta(hours=3)

    offline = store.compute(list(definitions), instruments, asof)

    if state == "warm":
        # Populate, so the measured call is a hit.
        store.compute_online(list(definitions), instruments, asof)
    elif state == "miss-then-hit":
        # Populate, then drop the entry, so the measured call is a miss against
        # a cache that is otherwise live — the state a TTL expiry produces.
        store.compute_online(list(definitions), instruments, asof)
        cache.clear()

    online = store.compute_online(list(definitions), instruments, asof)

    assert offline.equals(online), f"parity broke in the {state!r} cache state"


def test_a_cold_cache_and_a_warm_cache_return_the_same_values() -> None:
    """Clearing the cache changes nothing observable except the hit counter."""
    definitions = (mean_close_definition(),)
    cache = InProcessFeatureCache(capacity=16)
    store, _, _ = make_store(definitions=definitions, cache=cache)
    instruments = [make_instrument()]
    asof = EPOCH + timedelta(hours=3)

    warm_first = store.compute_online(list(definitions), instruments, asof)
    warm_second = store.compute_online(list(definitions), instruments, asof)
    assert cache.hits >= 1, "the second online call should have hit the cache"

    cache.clear()
    cold = store.compute_online(list(definitions), instruments, asof)

    assert warm_first.equals(warm_second)
    assert warm_first.equals(cold)


def test_the_cache_key_covers_asof() -> None:
    """Two different decision instants may never share a cached value.

    A cache key missing ``asof`` would serve a value computed for one instant in
    answer to a question about another — look-ahead delivered by an optimisation.
    """
    definitions = (mean_close_definition(),)
    cache = InProcessFeatureCache(capacity=16)
    store, _, _ = make_store(definitions=definitions, cache=cache)
    instruments = [make_instrument()]

    early = store.compute_online(
        list(definitions), instruments, EPOCH + timedelta(minutes=20)
    )
    late = store.compute_online(
        list(definitions), instruments, EPOCH + timedelta(minutes=50)
    )

    assert early.height < late.height, (
        "a later asof must see more history; identical heights suggest the "
        "cache answered the second question with the first question's value"
    )


def test_execute_rejects_a_transform_that_changes_the_row_count() -> None:
    """A row-changing transform is a resampling step, not a feature."""
    definition = FeatureDefinition(
        name="truncating",
        version=1,
        inputs=("close",),
        transform=lambda frame: frame["close"].head(2),
        causality=(
            "Reads only the current row, so no window extends past the row it "
            "transforms."
        ),
    )
    frame = pl.DataFrame(
        {
            "close": [1.0, 2.0, 3.0],
            "available_ts": [EPOCH, EPOCH, EPOCH],
        }
    ).with_columns(pl.col("available_ts").dt.replace_time_zone("UTC"))

    with pytest.raises(InvariantViolationError, match="row-preserving"):
        execute(definition, frame, EPOCH + timedelta(hours=1), ExecutionContext.OFFLINE)
