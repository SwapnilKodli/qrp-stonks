"""Exhaustive cover of the leakage boundary and fractional differentiation.

`ROADMAP.md` P4.1 requires 100% branch coverage on these two, and the reason is
specific rather than ceremonial. Both decide whether a value is contaminated by
information nobody had, and both fail **silently** when they are wrong: an
uncovered branch in the leakage boundary is a path on which a look-ahead check
does not happen, and nothing downstream can tell.

Every test here exists to reach a branch, and each says which one.
"""

from __future__ import annotations

from datetime import timedelta

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.data.validation.leakage import AVAILABLE_TS_COLUMN
from qrp.features.parity import ExecutionContext, execute
from qrp.features.registry import FeatureDefinition
from qrp.features.transforms.fracdiff import (
    MAX_WINDOW,
    frac_diff,
    frac_diff_expr,
    memory_retained,
    select_order,
    weights,
)
from tests.features.conftest import EPOCH, mean_close_definition

CAUSALITY = (
    "Reads only the current row, so no window extends past the row it transforms."
)


def _frame(**columns: list[float]) -> pl.DataFrame:
    """Build a frame with a knowable-at-EPOCH timestamp column.

    Args:
        **columns: Numeric columns to include.

    Returns:
        The frame.
    """
    height = len(next(iter(columns.values()))) if columns else 0
    data: dict[str, object] = dict(columns)
    data[AVAILABLE_TS_COLUMN] = [EPOCH] * height
    return pl.DataFrame(data).with_columns(
        pl.col(AVAILABLE_TS_COLUMN).cast(pl.Datetime(time_unit="us", time_zone="UTC"))
    )


# --- the leakage boundary: qrp.features.parity ------------------------------


def test_a_missing_declared_input_is_named_in_the_error() -> None:
    """Branch: ``_require_inputs`` finds a declared column absent.

    An undeclared or missing input would be excluded from the ``available_ts``
    maximum, so the feature would claim to be knowable earlier than it is.
    """
    definition = FeatureDefinition(
        name="needs_two",
        version=1,
        inputs=("close", "sentiment"),
        transform=lambda f: f["close"],
        causality=CAUSALITY,
    )

    with pytest.raises(InvariantViolationError, match=r"sentiment.*absent"):
        execute(
            definition,
            _frame(close=[1.0, 2.0]),
            EPOCH + timedelta(hours=1),
            ExecutionContext.OFFLINE,
        )


def test_a_frame_without_a_knowability_column_is_refused() -> None:
    """Branch: ``_require_inputs`` finds no ``available_ts`` at all."""
    definition = FeatureDefinition(
        name="close_only",
        version=1,
        inputs=("close",),
        transform=lambda f: f["close"],
        causality=CAUSALITY,
    )
    frame = pl.DataFrame({"close": [1.0, 2.0]})

    with pytest.raises(InvariantViolationError, match="knowability cannot be"):
        execute(definition, frame, EPOCH + timedelta(hours=1), ExecutionContext.OFFLINE)


def test_a_single_row_history_computes_without_a_window() -> None:
    """Edge case: one row, window of one."""
    definition = FeatureDefinition(
        name="identity",
        version=1,
        inputs=("close",),
        transform=lambda f: f["close"].rename("value"),
        causality=CAUSALITY,
    )
    out = execute(
        definition,
        _frame(close=[42.0]),
        EPOCH + timedelta(hours=1),
        ExecutionContext.OFFLINE,
    )
    assert out.height == 1
    assert out["value"][0] == 42.0


def test_both_execution_contexts_reach_the_same_branch() -> None:
    """Branch: ``execute`` called with each context, producing equal output."""
    definition = mean_close_definition(window=2)
    frame = _frame(close=[1.0, 2.0, 3.0])
    asof = EPOCH + timedelta(hours=1)

    offline = execute(definition, frame, asof, ExecutionContext.OFFLINE)
    online = execute(definition, frame, asof, ExecutionContext.ONLINE)
    assert offline.equals(online)


# --- fractional differentiation ---------------------------------------------


def test_a_non_positive_weight_threshold_is_refused() -> None:
    """Branch: the threshold guard. A non-positive threshold never truncates."""
    with pytest.raises(InvariantViolationError, match="threshold must be positive"):
        weights(0.4, threshold=0.0)


def test_the_expansion_stops_at_the_hard_ceiling() -> None:
    """Branch: the loop exhausts ``MAX_WINDOW`` without the threshold firing.

    A very small ``d`` converges so slowly that the weights never fall below a
    tiny threshold. The ceiling exists so the transform's cost depends on the
    data rather than on a configuration value.
    """
    computed = weights(0.01, threshold=1e-300)
    assert len(computed) == MAX_WINDOW


def test_the_expression_form_matches_the_series_form() -> None:
    """Branch: ``frac_diff_expr``. Two entry points, one computation."""
    values = [100.0 + i * 0.5 + (i % 4) for i in range(120)]
    order, threshold = 0.5, 1e-2

    via_series = frac_diff(pl.Series("x", values), order, threshold=threshold)
    via_expr = pl.DataFrame({"x": values}).select(
        frac_diff_expr("x", order, threshold=threshold).alias("x")
    )["x"]

    assert via_series.to_list() == pytest.approx(via_expr.to_list(), nan_ok=True)


def test_memory_retained_is_zero_when_the_expansion_is_a_single_weight() -> None:
    """Branch: ``d=0`` truncates immediately, so nothing precedes the row."""
    assert weights(0.0) == [1.0]
    assert memory_retained(0.0) == 0.0


def test_select_order_returns_the_first_usable_candidate_and_its_knowability() -> None:
    """Branch: a candidate succeeds. The chosen ``d`` is knowable at ``asof``."""
    series = pl.Series("x", [100.0 + i * 0.7 + (i % 5) for i in range(200)])
    asof = EPOCH + timedelta(hours=4)

    order, knowable_from = select_order(
        series, asof, candidates=(0.3, 0.6), threshold=1e-2
    )

    assert order in (0.3, 0.6)
    assert knowable_from == asof, (
        "a SELECTED d sees data, so it carries its own knowability — it is "
        "knowable exactly from the instant whose history it was chosen against"
    )


def test_select_order_with_no_candidates_is_refused() -> None:
    """Branch: the empty-candidates guard."""
    with pytest.raises(InvariantViolationError, match="at least one candidate"):
        select_order(pl.Series("x", [1.0, 2.0]), EPOCH, candidates=())


def test_select_order_reports_rather_than_defaulting_when_nothing_works() -> None:
    """Branch: every candidate fails.

    A silently substituted order would change what the feature means without
    saying so, which is worse than refusing.
    """
    with pytest.raises(InvariantViolationError, match="no candidate order"):
        select_order(
            pl.Series("x", [1.0, 2.0]), EPOCH, candidates=(0.4,), threshold=1e-2
        )


def test_select_order_rejects_a_constant_series() -> None:
    """Branch: a candidate produces zero variance, so it is not usable."""
    flat = pl.Series("x", [5.0] * 200)
    with pytest.raises(InvariantViolationError, match="no candidate order"):
        select_order(flat, EPOCH, candidates=(0.5,), threshold=1e-2)


# --- rolling guards ---------------------------------------------------------


@pytest.mark.parametrize("window", [0, -3])
def test_a_rolling_window_below_one_is_refused(window: int) -> None:
    """Branch: the shared window guard.

    Args:
        window: An inadmissible window length.
    """
    from qrp.features.transforms.rolling import rolling_mean, rolling_std

    for builder in (rolling_mean, rolling_std):
        with pytest.raises(InvariantViolationError, match="window must be"):
            builder("x", window)


def test_a_log_return_lag_below_one_is_refused() -> None:
    """Branch: the lag guard. A negative lag would compare against the future."""
    from qrp.features.transforms.rolling import log_return

    with pytest.raises(InvariantViolationError, match="lag must be"):
        log_return("x", 0)


def test_a_log_return_is_null_where_a_price_is_non_positive() -> None:
    """Branch: the domain guard, rather than a math-domain error."""
    from qrp.features.transforms.rolling import log_return

    frame = pl.DataFrame({"x": [10.0, 0.0, 20.0]})
    out = frame.select(log_return("x", 1).alias("r"))["r"].to_list()
    assert out[1] is None
    assert out[2] is None
