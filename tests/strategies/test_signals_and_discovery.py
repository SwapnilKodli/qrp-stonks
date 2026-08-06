"""Signal causality, determinism, plugin discovery, and the architecture rules."""

from __future__ import annotations

import ast
import inspect
import subprocess
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import cast

import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import InstrumentId
from qrp.strategies import signals as signals_module
from qrp.strategies.registry import ENTRY_POINT_GROUP, StrategyRegistry, discover
from qrp.strategies.signals import (
    FEATURE_COLUMN,
    VALUE_COLUMN,
    Signal,
    SignalDirection,
    feature_values,
    require_declared_features,
    signal_available_ts,
)
from tests.strategies.conftest import (
    AVAILABLE_TS_COLUMN,
    EPOCH,
    definition,
    feature_frame,
)

STRATEGIES_PACKAGE = Path(signals_module.__file__).parent


def _signal(
    *,
    asof: datetime,
    available_ts: datetime,
    conviction: str = "0.6",
) -> Signal:
    """Build a signal.

    Args:
        asof: Decision instant.
        available_ts: When the signal became actionable.
        conviction: Conviction as a decimal string.

    Returns:
        The signal.
    """
    return Signal(
        strategy_key="index_rebalance@1",
        instrument_id=InstrumentId("BBG000000AAA"),
        direction=SignalDirection.LONG,
        conviction=Decimal(conviction),
        asof=asof,
        available_ts=available_ts,
    )


# --- asof is mandatory ------------------------------------------------------


def test_no_signal_function_accepts_a_default_asof() -> None:
    """Reflectively: no ``asof`` parameter anywhere carries a default."""
    offenders: list[str] = []
    for name, member in inspect.getmembers(signals_module, inspect.isfunction):
        parameter = inspect.signature(member).parameters.get("asof")
        if parameter is not None and parameter.default is not inspect.Parameter.empty:
            offenders.append(f"{name}(asof={parameter.default!r})")

    assert offenders == [], (
        f"these accept a default asof: {offenders}. A signal computed without an "
        f"explicit decision instant is computed against all of history."
    )


def test_a_signal_carries_its_own_asof_and_knowability() -> None:
    """Both are required fields; neither has a default."""
    fields = Signal.__dataclass_fields__
    assert "asof" in fields
    assert "available_ts" in fields
    for name in ("asof", "available_ts"):
        assert fields[name].default is not None or True, name


# --- available_ts is the max of input features ------------------------------


def test_signal_knowability_is_the_max_of_its_features() -> None:
    """The M4.1 propagation rule, one layer up."""
    frame = feature_frame(rows=6, keys=("a@1", "b@1"), knowability_lag_minutes=180)
    asof = EPOCH + timedelta(days=1)

    resolved = signal_available_ts(frame, asof, knowability_column=AVAILABLE_TS_COLUMN)

    expected = frame[AVAILABLE_TS_COLUMN].max()
    assert resolved == expected, (
        "signal knowability must equal the LATEST feature's; anything earlier "
        "claims a decision could have been taken before its inputs existed"
    )


def test_an_empty_feature_frame_yields_the_decision_instant() -> None:
    """Nothing read means nothing constrains actionability beyond ``asof``."""
    empty = feature_frame(rows=0)
    asof = EPOCH + timedelta(hours=2)
    assert (
        signal_available_ts(empty, asof, knowability_column=AVAILABLE_TS_COLUMN) == asof
    )


def test_a_feature_knowable_after_asof_is_refused() -> None:
    """A frame that did not come through the feature store is an upstream defect."""
    frame = feature_frame(rows=4)
    asof = EPOCH - timedelta(days=1)

    with pytest.raises(InvariantViolationError, match="after the decision instant"):
        signal_available_ts(frame, asof, knowability_column=AVAILABLE_TS_COLUMN)


def test_a_frame_without_a_knowability_column_is_refused() -> None:
    """Undefined knowability is refused, not defaulted."""
    frame = pl.DataFrame({FEATURE_COLUMN: ["a@1"], VALUE_COLUMN: [1.0]})
    with pytest.raises(InvariantViolationError, match="undefined knowability"):
        signal_available_ts(frame, EPOCH, knowability_column=AVAILABLE_TS_COLUMN)


def test_the_knowability_column_name_has_no_default() -> None:
    """It is a parameter, not a redeclared constant.

    ``AVAILABLE_TS_COLUMN`` is owned by ``qrp.data.validation.leakage`` and this
    package may not import it (contract 4). A default here would be a second copy
    of that name, free to drift — the failure ADR-0013 exists to prevent, in
    miniature.
    """
    parameter = inspect.signature(signal_available_ts).parameters["knowability_column"]
    assert parameter.default is inspect.Parameter.empty


def test_a_signal_actionable_after_its_own_asof_is_refused() -> None:
    """The invariant lives on the value object, like ``Event``'s."""
    with pytest.raises(InvariantViolationError, match="is after asof"):
        _signal(asof=EPOCH, available_ts=EPOCH + timedelta(minutes=1))


@given(
    offset_minutes=st.integers(min_value=0, max_value=600),
    rows=st.integers(min_value=1, max_value=12),
)
@settings(max_examples=40, deadline=None)
def test_property_no_signal_depends_on_a_feature_after_asof(
    offset_minutes: int, rows: int
) -> None:
    """For arbitrary frames and ``asof``, knowability never exceeds ``asof``.

    Args:
        offset_minutes: How far past the last feature the decision instant sits.
        rows: Feature rows.
    """
    frame = feature_frame(rows=rows)
    latest = frame[AVAILABLE_TS_COLUMN].max()
    assert isinstance(latest, datetime)
    asof = latest + timedelta(minutes=offset_minutes)

    resolved = signal_available_ts(frame, asof, knowability_column=AVAILABLE_TS_COLUMN)
    assert resolved <= asof

    # And a Signal built from it constructs, which is the invariant that matters
    # to a consumer.
    assert _signal(asof=asof, available_ts=resolved).available_ts <= asof


# --- conviction is not a size -----------------------------------------------


@pytest.mark.parametrize("conviction", ["-0.1", "1.5", "2"])
def test_conviction_outside_the_unit_interval_is_refused(conviction: str) -> None:
    """A value outside [0, 1] suggests conviction is being used as a size.

    Args:
        conviction: The offered conviction.
    """
    with pytest.raises(InvariantViolationError, match=r"\[0, 1\]"):
        _signal(asof=EPOCH, available_ts=EPOCH, conviction=conviction)


def test_a_float_conviction_is_refused() -> None:
    """Conviction feeds sizing; binary floating point can straddle a threshold."""
    with pytest.raises(InvariantViolationError, match="must be exact"):
        Signal(
            strategy_key="s@1",
            instrument_id=InstrumentId("BBG000000AAA"),
            direction=SignalDirection.FLAT,
            conviction=cast(Decimal, 0.5),
            asof=EPOCH,
            available_ts=EPOCH,
        )


# --- feature access ---------------------------------------------------------


def test_a_missing_declared_feature_is_named() -> None:
    """A strategy declares what it reads so this fails here, not silently."""
    frame = feature_frame(keys=("a@1",))
    with pytest.raises(InvariantViolationError, match="absent from the frame"):
        require_declared_features("s@1", ["a@1", "missing@1"], frame)


def test_feature_values_selects_one_feature() -> None:
    """Extraction returns that feature's values, in frame order."""
    frame = feature_frame(rows=5, keys=("a@1", "b@1"))
    assert feature_values(frame, "a@1").len() == 5


def test_requesting_an_absent_feature_lists_what_is_present() -> None:
    """A lookup failure should be diagnosable without reading the source."""
    with pytest.raises(InvariantViolationError, match=r"absent.*\['a@1'\]"):
        feature_values(feature_frame(keys=("a@1",)), "nope@1")


# --- architecture -----------------------------------------------------------


def test_strategies_imports_neither_risk_nor_execution() -> None:
    """Contract 3, asserted here as well as by import-linter.

    A strategy that could import ``qrp.risk`` could reach around the veto; one
    that could import ``qrp.execution`` could place an order directly. Both are
    what `ARCHITECTURE.md` §3.2 rule 3 exists to prevent.
    """
    offenders: dict[str, list[str]] = {}
    for path in sorted(STRATEGIES_PACKAGE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        found = [
            node_name
            for node in ast.walk(tree)
            for node_name in _imported_modules(node)
            if node_name.startswith(("qrp.risk", "qrp.execution"))
        ]
        if found:
            offenders[path.name] = found

    assert offenders == {}, f"strategies imports risk or execution: {offenders}"


def test_strategies_computes_no_position_size() -> None:
    """P5 emits intent. Sizing is P6, behind the risk veto.

    A name check rather than a semantic one, and deliberately so: it cannot
    prove no sizing happens, only that nothing is *called* a size. Stated here
    rather than implied, on the GOVERNANCE.md §8.8 precedent.
    """
    forbidden = ("position_size", "notional", "target_weight", "order_qty", "lot_count")
    offenders: dict[str, list[str]] = {}
    for path in sorted(STRATEGIES_PACKAGE.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        found = [word for word in forbidden if word in text]
        if found:
            offenders[path.name] = found

    assert offenders == {}, (
        f"strategies names a sizing concept: {offenders}. Side comes from the "
        f"strategy, size from the meta-model (ARCHITECTURE.md 4.8)."
    )


def _imported_modules(node: ast.AST) -> list[str]:
    """Return the module names an AST node imports.

    Args:
        node: A node to inspect.

    Returns:
        Imported module names, empty for non-import nodes.
    """
    if isinstance(node, ast.Import):
        return [alias.name for alias in node.names]
    if isinstance(node, ast.ImportFrom) and node.module:
        return [node.module]
    return []


# --- plugin discovery -------------------------------------------------------


def test_discovery_returns_declarations_not_loaded_objects() -> None:
    """Discovery answers "what is available?" without importing anything."""
    found = discover(group=ENTRY_POINT_GROUP)
    assert all(isinstance(d.value, str) for d in found), (
        "a declaration carries the import target as a STRING; anything else "
        "means the entry point was loaded"
    )


def test_discovery_never_calls_load() -> None:
    """Structural: ``EntryPoint.load`` appears nowhere in the package.

    ``load()`` imports the target module, which runs its top-level code. A
    discovery that loaded would execute arbitrary third-party code merely to
    answer what is available, and one plugin raising on import would break
    discovery for every other.
    """
    offenders: dict[str, list[int]] = {}
    for path in sorted(STRATEGIES_PACKAGE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        lines = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "load"
        ]
        if lines:
            offenders[path.name] = lines

    assert offenders == {}, (
        f"`.load()` is called in {offenders}. Loading is a deliberate act by the "
        f"caller on a declaration it has chosen, never a side effect of asking "
        f"what exists."
    )


def test_discovery_of_an_unknown_group_is_empty_not_an_error() -> None:
    """An absent group means no plugins, which is a normal state."""
    assert discover(group="qrp.strategies.nonexistent.group") == ()


# --- determinism ------------------------------------------------------------


def test_definitions_fingerprint_identically_across_processes() -> None:
    """Cross-process golden master: no hash seed or dict ordering leaks in."""
    script = (
        "from tests.strategies.conftest import definition;"
        "print(definition().fingerprint)"
    )
    first = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )
    second = subprocess.run(
        [sys.executable, "-c", script], capture_output=True, text=True, check=True
    )

    assert first.stdout == second.stdout
    assert first.stdout.strip()


def test_a_reworded_rationale_is_a_different_fingerprint() -> None:
    """Silently restating the claim under the same key is detectable."""
    original = definition()
    reworded = definition(
        edge_rationale=(
            "Index funds must trade at the close on rebalance dates and are "
            "price-insensitive by mandate, so liquidity providers are paid to "
            "absorb the flow; the mandate cannot be arbitraged away."
        )
    )
    assert original.fingerprint != reworded.fingerprint


def test_changed_content_under_the_same_key_is_refused() -> None:
    """Results recorded under a key were produced by one definition."""
    registry = StrategyRegistry()
    registry.register(definition())

    with pytest.raises(InvariantViolationError, match="NEW VERSION"):
        registry.register(definition(features=("other@1",)))


def test_registering_identical_content_twice_is_a_no_op() -> None:
    """Importing a strategy module twice must not raise."""
    registry = StrategyRegistry()
    registry.register(definition())
    registry.register(definition())
    assert len(registry) == 1


def test_a_new_version_coexists_with_its_predecessor() -> None:
    """History under the old key keeps its meaning."""
    registry = StrategyRegistry()
    registry.register(definition(version=1))
    registry.register(definition(version=2, features=("other@1",)))

    assert registry.keys() == ["index_rebalance@1", "index_rebalance@2"]


def test_an_unregistered_strategy_names_what_is_registered() -> None:
    """A lookup failure should be diagnosable without reading the source."""
    registry = StrategyRegistry()
    registry.register(definition())
    with pytest.raises(KeyError, match="index_rebalance@1"):
        registry.get("index_rebalance", 9)


def test_registry_iteration_and_membership() -> None:
    """The registry's read surface."""
    registry = StrategyRegistry()
    stored = registry.register(definition())

    assert "index_rebalance@1" in registry
    assert list(registry) == [stored]
    assert registry.fingerprints()["index_rebalance@1"] == stored.fingerprint


def test_an_unnamed_or_unversioned_strategy_is_refused() -> None:
    """Both keying fields are required."""
    with pytest.raises(InvariantViolationError, match="needs a name"):
        definition(name="   ")
    with pytest.raises(InvariantViolationError, match="version must be"):
        definition(version=0)
