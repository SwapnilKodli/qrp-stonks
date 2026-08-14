"""The sensitivity harness: `skill.md` §11's third defence, mechanised."""

from __future__ import annotations

from decimal import Decimal

import pytest

from qrp.backtesting.costs import CostModel
from qrp.backtesting.sensitivity import (
    SCHEDULE_PARAMETERS,
    SWEEPABLE_PARAMETERS,
    TradeScenario,
    breakeven,
    sweep,
    vary,
)
from qrp.core.exceptions import InvariantViolationError


@pytest.mark.parametrize("parameter", SWEEPABLE_PARAMETERS)
def test_every_sweepable_parameter_moves_the_answer(
    model: CostModel, scenario: TradeScenario, parameter: str
) -> None:
    """A parameter that changes nothing is one the sweep cannot report on.

    Args:
        model: The base model.
        scenario: The trade to price.
        parameter: The parameter under sweep.
    """
    low, high = (
        (Decimal("0.4"), Decimal("0.7"))
        if parameter == "impact_exponent"
        else (Decimal("0.001"), Decimal("0.01"))
    )
    points = sweep(model, scenario, parameter, [low, high])

    assert len(points) == 2
    assert points[0].net_expected_value != points[1].net_expected_value


def test_a_higher_cost_assumption_lowers_net_expected_value(
    model: CostModel, scenario: TradeScenario
) -> None:
    """Monotone in the direction that matters.

    Args:
        model: The base model.
        scenario: The trade to price.
    """
    points = sweep(
        model,
        scenario,
        "half_spread",
        [Decimal("0.0001"), Decimal("0.0005"), Decimal("0.002")],
    )
    values = [point.net_expected_value.amount for point in points]

    assert values == sorted(values, reverse=True)


def test_the_sweep_reports_where_the_edge_dies(
    model: CostModel, scenario: TradeScenario
) -> None:
    """Core Axiom 1: if EV is not positive after costs, there is no trade.

    Args:
        model: The base model.
        scenario: The trade to price.
    """
    points = sweep(
        model,
        scenario,
        "slippage_rate",
        [Decimal("0.0001"), Decimal("0.005"), Decimal("0.05")],
    )

    assert breakeven(points) == Decimal("0.05")


def test_breakeven_reports_none_when_the_trade_survives_the_range(
    model: CostModel, scenario: TradeScenario
) -> None:
    """``None`` means *not within this range*, never *never*.

    Args:
        model: The base model.
        scenario: The trade to price.
    """
    points = sweep(
        model, scenario, "commission_rate", [Decimal("0.0001"), Decimal("0.0002")]
    )

    assert breakeven(points) is None


def test_the_exponent_sweep_marks_every_point_but_one_half_unsafe(
    model: CostModel, scenario: TradeScenario
) -> None:
    """The §0.2 marking survives the sweep, which is the point of carrying it.

    Args:
        model: The base model.
        scenario: The trade to price.
    """
    points = sweep(
        model,
        scenario,
        "impact_exponent",
        [Decimal("0.4"), Decimal("0.5"), Decimal("0.6"), Decimal("0.7")],
    )

    assert [point.golden_master_safe for point in points] == [False, True, False, False]


def test_varying_leaves_the_original_model_untouched(model: CostModel) -> None:
    """A sweep must not mutate the model it is sweeping.

    Args:
        model: The base model.
    """
    original = model.schedule.half_spread

    varied = vary(model, "half_spread", Decimal("0.05"))

    assert model.schedule.half_spread == original
    assert varied.schedule.half_spread == Decimal("0.05")


def test_an_unknown_parameter_is_refused_rather_than_ignored(
    model: CostModel,
) -> None:
    """A silently ignored name produces a flat sweep, which reads as 'no effect'.

    Args:
        model: The base model.
    """
    with pytest.raises(InvariantViolationError, match="not a sweepable"):
        vary(model, "brokerage", Decimal("0.01"))


def test_the_schedule_refuses_a_name_that_is_not_a_rate(model: CostModel) -> None:
    """``tax_on_sells_only`` is a policy flag, not a rate, and is not swept.

    Args:
        model: The base model.
    """
    with pytest.raises(InvariantViolationError, match="not a rate on this schedule"):
        model.schedule.with_rate("tax_on_sells_only", Decimal("1"))


def test_an_empty_sweep_is_refused(model: CostModel, scenario: TradeScenario) -> None:
    """Zero values is an absent measurement, not a finding of no sensitivity.

    Args:
        model: The base model.
        scenario: The trade to price.
    """
    with pytest.raises(InvariantViolationError, match="absent measurement"):
        sweep(model, scenario, "half_spread", [])


def test_the_sweepable_set_covers_every_schedule_rate() -> None:
    """A rate nobody can sweep is a cost assumption nobody can question."""
    assert set(SCHEDULE_PARAMETERS) <= set(SWEEPABLE_PARAMETERS)
    assert "impact_coefficient" in SWEEPABLE_PARAMETERS
    assert "impact_exponent" in SWEEPABLE_PARAMETERS
    assert len(SWEEPABLE_PARAMETERS) == 9


def test_each_point_carries_the_full_decomposition(
    model: CostModel, scenario: TradeScenario
) -> None:
    """A sweep point is auditable per component, not just per total.

    Args:
        model: The base model.
        scenario: The trade to price.
    """
    point = sweep(model, scenario, "tax_rate", [Decimal("0.01")])[0]

    assert len(point.cost.named_components()) == 9
    assert point.cost.tax.amount > 0
    assert point.net_expected_value == scenario.gross_edge - point.cost.total
