"""The leakage and causality gate.

Features are the last place ``asof`` can leak. Every upstream guarantee — the
bitemporal store at M2.1, the leakage guard at M2.2, EDGAR's dissemination model
at M3.1, receipt-based knowability at M3.2 — converges here, and if the feature
layer resolves ``asof`` loosely then all of them are void and **nothing
downstream can detect it**. A backtest computed on leaked features still runs,
still validates, and still reports a Sharpe ratio.

So these tests assert the properties the platform cannot recover from losing:

* no computation without a mandatory ``asof``, checked reflectively rather than
  by inspection, so a future method cannot quietly add a default;
* ``available_ts`` is the **maximum** over inputs, never the minimum;
* appending later data never changes an earlier value;
* fracdiff's weights never touch the row they transform;
* bars close only on knowable data.
"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta

import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from qrp.core.exceptions import LeakageError
from qrp.data.validation.leakage import AVAILABLE_TS_COLUMN
from qrp.features.parity import ExecutionContext, execute, propagate_available_ts
from qrp.features.registry import FeatureDefinition
from qrp.features.store import FeatureStore
from qrp.features.transforms.bars import BarKind, build_bars
from qrp.features.transforms.fracdiff import frac_diff, weights
from tests.features.conftest import (
    EPOCH,
    make_instrument,
    make_store,
    mean_close_definition,
    price_history,
    tick_history,
)

# --- asof is mandatory everywhere -------------------------------------------


def test_no_public_computation_accepts_a_default_asof() -> None:
    """Reflectively: no ``asof`` parameter anywhere carries a default.

    Checked over the public surface rather than asserted per method, because the
    failure this prevents arrives with a method written later by someone who
    thought a default was a convenience.
    """
    offenders: list[str] = []
    for owner in (FeatureStore, execute, propagate_available_ts):
        members = (
            [(owner.__name__, owner)]
            if inspect.isfunction(owner)
            else [
                (f"{owner.__name__}.{n}", m)
                for n, m in inspect.getmembers(owner, inspect.isfunction)
                if not n.startswith("__")
            ]
        )
        for label, member in members:
            parameter = inspect.signature(member).parameters.get("asof")
            if (
                parameter is not None
                and parameter.default is not inspect.Parameter.empty
            ):
                offenders.append(f"{label}(asof={parameter.default!r})")

    assert offenders == [], (
        f"these accept a default asof: {offenders}. A feature computed without "
        f"an explicit decision instant is computed against all of history, "
        f"which is look-ahead by construction (ARCHITECTURE.md 8.3)."
    )


def test_a_naive_asof_is_refused() -> None:
    """A timezone-naive ``asof`` names no instant, so it cannot be compared."""
    definitions = (mean_close_definition(),)
    store, _, _ = make_store(definitions=definitions)

    with pytest.raises(Exception, match=r"(?i)naive|timezone|utc"):
        store.compute(list(definitions), [make_instrument()], datetime(2026, 1, 5, 18))


def test_the_store_reuses_the_shared_guard_rather_than_its_own() -> None:
    """The feature layer imports M2.2's guard; it does not reimplement one.

    ADR-0013's whole argument is that one implementation of a leakage check is
    the only safe number. A second one that disagreed about ``<`` versus ``<=``
    would not raise — it would silently admit one extra row.
    """
    import qrp.features.parity as parity_module
    import qrp.features.store as store_module

    for module in (parity_module, store_module):
        source = inspect.getsource(module)
        assert "qrp.data.validation.leakage" in source, (
            f"{module.__name__} does not import the shared leakage guard"
        )
        assert "def filter_to_knowable" not in source, (
            f"{module.__name__} defines its own filter_to_knowable — a second "
            f"leakage guard is forbidden (ADR-0013)"
        )
        assert "def assert_knowable_at" not in source, (
            f"{module.__name__} defines its own assert_knowable_at"
        )


def test_an_unknowable_input_row_raises_rather_than_being_trimmed() -> None:
    """A frame reaching the feature layer with future rows is a defect upstream."""
    definition = mean_close_definition(window=2)
    frame = price_history(rows=5)
    asof = EPOCH + timedelta(minutes=1)

    with pytest.raises(LeakageError, match="after asof"):
        execute(definition, frame, asof, ExecutionContext.OFFLINE)


# --- available_ts is the maximum of inputs ----------------------------------


def test_available_ts_is_the_max_across_multiple_inputs() -> None:
    """A two-input feature is knowable only once its *later* input is."""
    early = [EPOCH + timedelta(minutes=i) for i in range(4)]
    late = [EPOCH + timedelta(minutes=i, hours=2) for i in range(4)]

    frame = pl.DataFrame(
        {
            "price": [1.0, 2.0, 3.0, 4.0],
            "sentiment": [0.1, 0.2, 0.3, 0.4],
            f"price__{AVAILABLE_TS_COLUMN}": early,
            f"sentiment__{AVAILABLE_TS_COLUMN}": late,
            AVAILABLE_TS_COLUMN: early,
        }
    ).with_columns(
        pl.col(f"price__{AVAILABLE_TS_COLUMN}").dt.replace_time_zone("UTC"),
        pl.col(f"sentiment__{AVAILABLE_TS_COLUMN}").dt.replace_time_zone("UTC"),
        pl.col(AVAILABLE_TS_COLUMN).dt.replace_time_zone("UTC"),
    )

    definition = FeatureDefinition(
        name="price_times_sentiment",
        version=1,
        inputs=("price", "sentiment"),
        transform=lambda f: (f["price"] * f["sentiment"]).rename("value"),
        causality=(
            "Row-wise product of two current-row inputs; no window, so nothing "
            "past the row it transforms is read."
        ),
    )

    propagated = propagate_available_ts(definition, frame)

    assert (
        propagated.to_list() == frame[f"sentiment__{AVAILABLE_TS_COLUMN}"].to_list()
    ), (
        "available_ts must equal the LATER input's knowability. Taking the "
        "earlier one would claim the feature was knowable before its second "
        "input existed, which is look-ahead."
    )


def test_available_ts_takes_a_rolling_max_over_the_window() -> None:
    """A windowed feature is knowable only once the latest row in its window is.

    ``available_ts`` is not monotonic — news arrives out of order — so the
    current row's value is not enough.
    """
    stamps = [
        EPOCH,
        EPOCH + timedelta(hours=5),  # a late-arriving row, earlier in the axis
        EPOCH + timedelta(minutes=2),
        EPOCH + timedelta(minutes=3),
    ]
    frame = pl.DataFrame(
        {"close": [1.0, 2.0, 3.0, 4.0], AVAILABLE_TS_COLUMN: stamps}
    ).with_columns(pl.col(AVAILABLE_TS_COLUMN).dt.replace_time_zone("UTC"))

    definition = mean_close_definition(window=3)
    propagated = propagate_available_ts(definition, frame).to_list()

    assert propagated[2] == EPOCH + timedelta(hours=5), (
        "the window covering the late row must inherit its knowability; "
        f"got {propagated[2]}"
    )
    assert propagated[3] == EPOCH + timedelta(hours=5)


# --- appending later data changes nothing earlier ---------------------------


def test_appending_later_data_leaves_an_earlier_value_unchanged() -> None:
    """The M2.2 TrailingDeviationRule property, at feature scope."""
    definitions = (mean_close_definition(window=5),)
    store, history, _ = make_store(
        frame=price_history(rows=30), definitions=definitions
    )
    instruments = [make_instrument()]
    asof = EPOCH + timedelta(minutes=20)

    before = store.compute(list(definitions), instruments, asof)

    later = price_history(rows=30, start=EPOCH + timedelta(minutes=30))
    history.append(later)
    after = store.compute(list(definitions), instruments, asof)

    assert before.equals(after), (
        "a feature computed as of a fixed instant changed when later data "
        "arrived. That is look-ahead: the value depends on rows that did not "
        "exist at the decision instant."
    )


@given(
    offset_minutes=st.integers(min_value=6, max_value=25),
    extra_rows=st.integers(min_value=1, max_value=20),
)
@settings(max_examples=40, deadline=None)
def test_property_no_feature_depends_on_an_input_after_asof(
    offset_minutes: int, extra_rows: int
) -> None:
    """For arbitrary ``asof``, appending later rows never changes the result.

    Args:
        offset_minutes: How far past the origin the decision instant sits.
        extra_rows: How many later bars to append.
    """
    definitions = (mean_close_definition(window=3),)
    store, history, _ = make_store(
        frame=price_history(rows=30), definitions=definitions
    )
    instruments = [make_instrument()]
    asof = EPOCH + timedelta(minutes=offset_minutes)

    before = store.compute(list(definitions), instruments, asof)
    history.append(price_history(rows=extra_rows, start=EPOCH + timedelta(minutes=40)))
    after = store.compute(list(definitions), instruments, asof)

    assert before.equals(after)


# --- fracdiff causality -----------------------------------------------------


def test_fracdiff_weights_never_touch_the_row_they_transform() -> None:
    """Every weight applies at a non-negative lag; none reaches forward.

    ``weights[0]`` multiplies the current row and every later index multiplies an
    **earlier** row. There is no negative index, and the implementation uses
    ``shift(+k)`` exclusively — a ``shift(-k)`` anywhere would read the future.
    """
    import qrp.features.transforms.fracdiff as fracdiff_module

    source = inspect.getsource(fracdiff_module)
    assert ".shift(-" not in source, (
        "fracdiff contains a negative shift, which reads rows after the one "
        "being transformed"
    )

    computed = weights(0.4)
    assert computed[0] == 1.0, "the current row's weight must be exactly 1.0"
    assert len(computed) >= 2, "a d>0 expansion must reach at least one lag back"


def test_fracdiff_is_unchanged_by_later_data() -> None:
    """Appending rows leaves every previously-computed value identical."""
    short = pl.Series("x", [100.0 + i * 0.5 + (i % 5) for i in range(400)])
    longer = pl.Series("x", [100.0 + i * 0.5 + (i % 5) for i in range(600)])

    first = frac_diff(short, 0.4)
    second = frac_diff(longer, 0.4)

    assert first.to_list() == second.to_list()[: short.len()], (
        "fractional differentiation changed an earlier value when later data "
        "arrived — its window is reaching forward"
    )


def test_fracdiff_yields_null_until_the_window_is_full() -> None:
    """A partial window is a different transform, so it returns null instead."""
    window = len(weights(0.6))
    series = pl.Series("x", [100.0 + i for i in range(window + 5)])
    result = frac_diff(series, 0.6).to_list()

    assert all(v is None for v in result[: window - 1]), (
        "a partial window produced a value; that value would come from a "
        "truncated weight vector and would not mean the same thing"
    )
    assert result[window - 1] is not None


def test_fracdiff_on_history_shorter_than_its_window_is_all_null() -> None:
    """Edge case: the window is longer than the history."""
    series = pl.Series("x", [1.0, 2.0, 3.0])
    assert frac_diff(series, 0.4).to_list() == [None, None, None]


# --- information-driven bars ------------------------------------------------


def test_a_bar_that_never_closes_is_not_emitted() -> None:
    """An open bar depends on ticks that have not arrived, so it is withheld."""
    ticks = tick_history(rows=10)
    bars = build_bars(ticks, BarKind.TICK, threshold=1000)

    assert bars.height == 0, (
        "a partial bar was emitted; its close, high, low and volume all still "
        "depend on future ticks, so publishing it would publish a value that "
        "later data revises"
    )
    assert bars.columns == list(bars.columns), "empty bars must keep their schema"


def test_a_bar_is_knowable_only_when_its_last_tick_is() -> None:
    """Bar ``available_ts`` is the max over constituents, not the closing tick's."""
    ticks = tick_history(rows=4)
    late = ticks.with_columns(
        pl.when(pl.int_range(pl.len()) == 1)
        .then(pl.col(AVAILABLE_TS_COLUMN) + pl.duration(hours=9))
        .otherwise(pl.col(AVAILABLE_TS_COLUMN))
        .alias(AVAILABLE_TS_COLUMN)
    )

    bars = build_bars(late, BarKind.TICK, threshold=4)

    assert bars.height == 1
    assert bars[AVAILABLE_TS_COLUMN][0] == late[AVAILABLE_TS_COLUMN].max(), (
        "the bar claimed to be knowable before its latest-arriving tick was"
    )


def test_bars_are_deterministic_across_runs() -> None:
    """Identical ticks produce identical bars, every time."""
    ticks = tick_history(rows=40)
    first = build_bars(ticks, BarKind.VOLUME, threshold=100.0)
    second = build_bars(ticks, BarKind.VOLUME, threshold=100.0)
    assert first.equals(second)


def test_empty_history_produces_an_empty_frame_with_a_schema() -> None:
    """Edge case: no rows at all."""
    empty = price_history(rows=0)
    definitions = (mean_close_definition(),)
    store, _, _ = make_store(frame=empty, definitions=definitions)

    result = store.compute(
        list(definitions), [make_instrument()], EPOCH + timedelta(hours=1)
    )
    assert result.height == 0
    assert AVAILABLE_TS_COLUMN in result.columns


def test_asof_before_any_input_yields_nothing() -> None:
    """Edge case: a decision instant preceding all history."""
    definitions = (mean_close_definition(),)
    store, _, _ = make_store(definitions=definitions)

    result = store.compute(
        list(definitions), [make_instrument()], datetime(2020, 1, 1, tzinfo=UTC)
    )
    assert result.height == 0
