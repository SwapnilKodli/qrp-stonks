"""Exhaustive cover of the registration validator and the lifecycle mapping.

`ROADMAP.md` P5.1 pins coverage floors on these two, and the reason is the same
one that governed M4.1's leakage boundary: both decide whether something may
proceed, and an uncovered branch is a path on which the decision is not made.

A registration validator with an unreached branch is a validator that has never
run on the input it was written for.
"""

from __future__ import annotations

from datetime import timedelta
from importlib.metadata import EntryPoint

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.strategies.registry import StrategyDeclaration, _declare
from qrp.strategies.signals import (
    FEATURE_COLUMN,
    VALUE_COLUMN,
    feature_values,
    require_declared_features,
    signal_available_ts,
)
from tests.strategies.conftest import AVAILABLE_TS_COLUMN, EPOCH, feature_frame


def test_a_declaration_without_a_distribution_still_declares() -> None:
    """Branch: an entry point with no owning distribution.

    ``EntryPoint.dist`` is ``None`` for one constructed directly rather than
    discovered from installed metadata. Discovery must not fall over on it —
    and must still not import the target.
    """
    entry = EntryPoint(
        name="local", value="some.module:Strategy", group="qrp.strategies"
    )

    declared = _declare(entry)

    assert declared == StrategyDeclaration(
        name="local", value="some.module:Strategy", distribution=None
    )
    assert isinstance(declared.value, str), "the target must remain unimported"


def test_a_feature_frame_missing_the_value_column_is_refused() -> None:
    """Branch: ``feature_values`` checks both required columns."""
    frame = pl.DataFrame({FEATURE_COLUMN: ["a@1"]})
    with pytest.raises(InvariantViolationError, match=f"needs a {VALUE_COLUMN!r}"):
        feature_values(frame, "a@1")


def test_a_frame_without_a_feature_column_is_refused_by_the_declaration_check() -> None:
    """Branch: ``require_declared_features`` guards its own precondition."""
    frame = pl.DataFrame({VALUE_COLUMN: [1.0]})
    with pytest.raises(InvariantViolationError, match=f"needs a {FEATURE_COLUMN!r}"):
        require_declared_features("s@1", ["a@1"], frame)


def test_every_declared_feature_present_passes_silently() -> None:
    """Branch: the satisfied path through the declaration check."""
    frame = feature_frame(keys=("a@1", "b@1"))
    require_declared_features("s@1", ["a@1", "b@1"], frame)


def test_an_all_null_knowability_column_is_refused() -> None:
    """Branch: the column is a datetime but every value is null.

    ``max()`` over all-null returns ``None``, not a timestamp. Fail-closed: a
    frame whose knowability cannot be determined is refused rather than treated
    as knowable, which is the same posture ``qrp.data.validation.leakage`` takes
    at its own boundary.
    """
    frame = pl.DataFrame(
        {
            FEATURE_COLUMN: ["a@1", "a@1"],
            VALUE_COLUMN: [1.0, 2.0],
            AVAILABLE_TS_COLUMN: [None, None],
        },
        schema={
            FEATURE_COLUMN: pl.String(),
            VALUE_COLUMN: pl.Float64(),
            AVAILABLE_TS_COLUMN: pl.Datetime(time_unit="us", time_zone="UTC"),
        },
    )
    with pytest.raises(InvariantViolationError, match="not a timestamp"):
        signal_available_ts(
            frame, EPOCH + timedelta(hours=1), knowability_column=AVAILABLE_TS_COLUMN
        )
