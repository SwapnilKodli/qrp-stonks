"""M-FYP.1 — the ablation's own conventions, checked on a synthetic ECB file.

The experiment's result is only as good as three conventions it adds on top of
the platform: which return a weekly position is credited with, which currencies
it may hold, and how a weight becomes a converter prediction. Each is pinned
here against numbers small enough to check by hand.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pytest

from experiments.bias_ablation.data import WeeklyPanel, universe_mask, weekly_panel
from experiments.bias_ablation.guarded import (
    CAPITAL,
    PRICE,
    currency_predictions,
    expected_out_of_sample,
)
from experiments.bias_ablation.strategies import (
    annualised_sharpe,
    normalise,
    period_returns,
    search_space,
)

#: Fixing days in the synthetic file; the parser refuses fewer than 100.
DAYS = 140
#: The last day BBB is quoted, like a currency joining the euro.
BBB_LAST = 92
AAA, BBB, CCC = 0, 1, 2


def business_days() -> list[datetime]:
    """Return ``DAYS`` consecutive weekdays from Monday 6 January 2020.

    Returns:
        The fixing dates, oldest first.
    """
    days: list[datetime] = []
    day = datetime(2020, 1, 6)
    while len(days) < DAYS:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


def rate(code: str, index: int) -> float:
    """Return a deterministic synthetic fixing, as the CSV will round it.

    Args:
        code: Currency.
        index: Day number.

    Returns:
        Units of the currency per euro.
    """
    if code == "AAA":
        value = 1.0 + 0.01 * index
    elif code == "BBB":
        value = 2.0 - 0.005 * index
    else:
        value = 3.0 + 0.1 * float(np.sin(index / 3.0))
    return round(value, 6)


def synthetic_csv() -> str:
    """Build an ECB-shaped CSV, newest first, with BBB discontinued part-way.

    Returns:
        The CSV text.
    """
    lines = ["Date,AAA,BBB,CCC,"]
    for index, day in reversed(list(enumerate(business_days()))):
        bbb = f"{rate('BBB', index):.6f}" if index <= BBB_LAST else "N/A"
        lines.append(
            f"{day.date().isoformat()},{rate('AAA', index):.6f},{bbb},"
            f"{rate('CCC', index):.6f},"
        )
    return "\n".join(lines) + "\n"


def friday_indices() -> list[int]:
    """Return the day index of every Friday, the weekly decision days.

    Returns:
        Indices into :func:`business_days`.
    """
    days = business_days()
    # The final Friday has no following fixing to enter at, so it is not a decision.
    return [i for i, day in enumerate(days) if day.weekday() == 4 and i + 1 < len(days)]


@pytest.fixture(scope="module")
def panel() -> WeeklyPanel:
    """Return the weekly panel built from the synthetic file.

    Returns:
        The panel.
    """
    return weekly_panel(synthetic_csv())


def test_decisions_are_the_last_fixing_of_each_week(panel: WeeklyPanel) -> None:
    """Every decision date is a Friday, and each is knowable after its fixing."""
    days = business_days()
    assert [d.replace(tzinfo=None) for d in panel.decision_dates] == [
        days[i] for i in friday_indices()
    ]
    for stamp, known in zip(
        panel.decision_dates, panel.decision_available, strict=True
    ):
        assert known > stamp.replace(tzinfo=UTC) + timedelta(hours=14)


def test_next_bar_enters_after_the_decision(panel: WeeklyPanel) -> None:
    """A position decided on Friday t earns Monday-after-t to Monday-after-t+1."""
    fridays = friday_indices()
    t = 3
    entry, exit_ = fridays[t] + 1, fridays[t + 1] + 1
    expected = rate("AAA", entry) / rate("AAA", exit_) - 1.0
    assert panel.next_bar[t, AAA] == pytest.approx(expected, rel=1e-12)


def test_same_bar_is_the_move_the_signal_saw(panel: WeeklyPanel) -> None:
    """The shortcut credits a position with the week that ends at its decision."""
    fridays = friday_indices()
    t = 3
    expected = rate("AAA", fridays[t - 1]) / rate("AAA", fridays[t]) - 1.0
    assert panel.same_bar[t, AAA] == pytest.approx(expected, rel=1e-12)


def test_a_discontinued_currency_is_marked_at_its_last_quote(
    panel: WeeklyPanel,
) -> None:
    """The period BBB stops in is valued at its final fixing, not dropped."""
    fridays = friday_indices()
    t = next(i for i, f in enumerate(fridays) if f + 1 <= BBB_LAST < fridays[i + 1] + 1)
    entry = fridays[t] + 1
    expected = rate("BBB", entry) / rate("BBB", BBB_LAST) - 1.0
    assert panel.next_bar[t, BBB] == pytest.approx(expected, rel=1e-12)
    assert np.isnan(panel.next_bar[t + 1, BBB])


def test_survivors_only_erases_a_discontinued_currency(panel: WeeklyPanel) -> None:
    """The survivorship shortcut drops BBB for its whole history, not just after."""
    assert not panel.survivors[BBB]
    assert panel.survivors[AAA]
    assert panel.survivors[CCC]
    assert not universe_mask(panel, point_in_time=False)[:, BBB].any()
    point_in_time = universe_mask(panel, point_in_time=True)
    assert point_in_time[0, BBB]
    assert not point_in_time[-1, BBB]


@pytest.mark.parametrize("config", search_space(), ids=lambda c: c.name)
def test_no_rule_reads_a_later_close(panel: WeeklyPanel, config: object) -> None:
    """Rewriting every close after week t leaves the weights up to t unchanged.

    Args:
        panel: The weekly panel.
        config: One configuration from the search.
    """
    from experiments.bias_ablation.strategies import Configuration

    assert isinstance(config, Configuration)
    mask = universe_mask(panel, point_in_time=True)
    original = config.weights(panel, mask)
    cut = panel.weeks // 2
    scrambled = panel.close.copy()
    scrambled[cut + 1 :] = scrambled[cut + 1 :] * np.linspace(
        0.5, 1.5, scrambled[cut + 1 :].size
    ).reshape(scrambled[cut + 1 :].shape)
    altered = config.weights(dataclasses.replace(panel, close=scrambled), mask)
    np.testing.assert_array_equal(original[: cut + 1], altered[: cut + 1])


def test_normalise_scales_gross_exposure_to_one() -> None:
    """Untradable and undefined positions are zeroed before scaling."""
    raw = np.array([[1.0, -1.0, np.nan], [2.0, 0.0, 2.0], [0.0, 0.0, 0.0]])
    mask = np.array([[True, True, True], [True, True, False], [True, True, True]])
    weights = normalise(raw, mask)
    np.testing.assert_allclose(weights[0], [0.5, -0.5, 0.0])
    np.testing.assert_allclose(weights[1], [1.0, 0.0, 0.0])
    np.testing.assert_allclose(weights[2], [0.0, 0.0, 0.0])


def test_an_undefined_return_contributes_nothing() -> None:
    """A held currency with no return that period adds zero, not nan."""
    weights = np.array([[0.5, 0.5]])
    returns = np.array([[0.02, np.nan]])
    assert period_returns(weights, returns)[0] == pytest.approx(0.01)


def test_a_constant_series_has_no_sharpe() -> None:
    """Zero dispersion reports zero rather than dividing by it."""
    assert annualised_sharpe(np.zeros(10)) == 0.0


def test_a_prediction_carries_the_trade_and_the_weighted_return(
    panel: WeeklyPanel,
) -> None:
    """Quantity is the change in weight; the return is weight times move."""
    weights = np.zeros((panel.weeks, len(panel.currencies)))
    weights[1:3, AAA] = 0.5
    weights[3, AAA] = -0.5
    returns = np.full_like(weights, 0.01)
    predictions = currency_predictions(panel, weights, returns, AAA)
    per_unit = CAPITAL.amount / PRICE
    assert [p.quantity for p in predictions] == [
        str((Decimal("0.5") * per_unit).quantize(Decimal(1))),
        "1",
        str((Decimal("1.0") * per_unit).quantize(Decimal(1))),
        str((Decimal("0.5") * per_unit).quantize(Decimal(1))),
    ]
    assert [p.side for p in predictions] == ["BUY", "BUY", "SELL", "BUY"]
    assert [float(p.realised_return) for p in predictions] == pytest.approx(
        [0.005, 0.005, -0.005, 0.0]
    )
    for prediction in predictions:
        assert prediction.available_ts > prediction.bar.close_ts


def test_cscv_reports_the_in_sample_winner_out_of_sample() -> None:
    """A configuration that wins every first half is scored on the second."""
    scores = {
        "steady": tuple(Decimal("0.1") for _ in range(4)),
        "lucky": (Decimal(1), Decimal(1), Decimal(-1), Decimal(-1)),
    }
    in_sample, out_sample = expected_out_of_sample(scores)
    assert in_sample > out_sample
