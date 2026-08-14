"""Sensitivity to cost assumptions — a mechanism, not a report someone writes.

`skill.md` §11 lists the defences against the cost/impact-omission failure mode
as *"realistic cost + square-root impact + **sensitivity to cost assumptions**"*.
The third is the one usually left as an intention. It is mechanised here so a
strategy's dependence on its own cost assumptions is a computed number rather
than a paragraph.

Why it varies one parameter at a time
-------------------------------------

Because the question being asked is *which* assumption the result rests on. A
joint sweep answers a different and larger question — how much of the parameter
space survives — and `roadmap.md` puts that at P8.3 with the statistical gates,
where the multiple-testing correction to go with it also lives. Reporting a
one-at-a-time sweep as though it were a joint one would be exactly the
overconfidence `skill.md` §11 is about.

Net EV, not cost
----------------

The output is **expected value net of the frictions**, because a cost that
doubles matters only in proportion to the edge it eats. `skill.md` Core Axiom 1:
if EV ≤ 0 after realistic costs, there is no trade regardless of win rate.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

from qrp.backtesting.costs import CostModel, Side, TradeCost
from qrp.backtesting.impact import SquareRootImpact, TemporaryImpactExponent
from qrp.core.exceptions import InvariantViolationError
from qrp.core.money import Money

#: Schedule fields the harness can sweep. Impact parameters are handled
#: separately because they live on the impact models, not the schedule.
SCHEDULE_PARAMETERS = (
    "half_spread",
    "commission_rate",
    "exchange_fee_rate",
    "regulatory_fee_rate",
    "tax_rate",
    "financing_rate_annual",
    "slippage_rate",
)

#: Impact parameters the harness can sweep.
IMPACT_PARAMETERS = ("impact_coefficient", "impact_exponent")

#: Everything sweepable, in a stable order.
SWEEPABLE_PARAMETERS = (*SCHEDULE_PARAMETERS, *IMPACT_PARAMETERS)


@dataclass(frozen=True, slots=True)
class TradeScenario:
    """The trade a sensitivity sweep is run against.

    Attributes:
        price: Decision price.
        quantity: Order size.
        side: Buy or sell.
        volatility: σ over the horizon.
        market_volume: ``V`` over the horizon.
        financed_days: Financing period.
        gross_edge: Expected gross profit before frictions, in the same currency
            as ``price``. Required: a sensitivity sweep with no edge to erode
            reports how costs vary, which is not the question.
    """

    price: Money
    quantity: Decimal
    side: Side
    volatility: Decimal
    market_volume: Decimal
    financed_days: Decimal
    gross_edge: Money


@dataclass(frozen=True, slots=True)
class SensitivityPoint:
    """One evaluation in a sweep.

    Attributes:
        parameter: Which parameter was varied.
        value: What it was set to.
        cost: The decomposed cost at that value.
        net_expected_value: Gross edge minus total cost.
        golden_master_safe: Whether this point's arithmetic is bit-reproducible.
            A sweep over the exponent leaves this ``False`` everywhere except at
            one half, which is the point of carrying it.
    """

    parameter: str
    value: Decimal
    cost: TradeCost
    net_expected_value: Money
    golden_master_safe: bool


def vary(model: CostModel, parameter: str, value: Decimal) -> CostModel:
    """Return the model with one parameter changed.

    Args:
        model: The base model.
        parameter: One of :data:`SWEEPABLE_PARAMETERS`.
        value: The new value.

    Returns:
        A new model. The original is untouched.

    Raises:
        InvariantViolationError: If the parameter is not sweepable. Silently
            ignoring an unknown name would produce a flat sweep that reads as
            "this assumption does not matter".
    """
    if parameter in SCHEDULE_PARAMETERS:
        return replace(model, schedule=model.schedule.with_rate(parameter, value))
    if parameter == "impact_coefficient":
        return replace(model, temporary=replace(model.temporary, coefficient=value))
    if parameter == "impact_exponent":
        return replace(
            model,
            temporary=SquareRootImpact(
                coefficient=model.temporary.coefficient,
                exponent=TemporaryImpactExponent(value),
            ),
        )
    raise InvariantViolationError(
        f"{parameter!r} is not a sweepable cost parameter. The sweepable set is "
        f"{list(SWEEPABLE_PARAMETERS)}. Ignoring an unknown name would produce a "
        f"flat sweep, which reads as 'this assumption does not matter'."
    )


def sweep(
    model: CostModel,
    scenario: TradeScenario,
    parameter: str,
    values: Sequence[Decimal],
) -> tuple[SensitivityPoint, ...]:
    """Vary one parameter across a stated range and report net EV at each value.

    Args:
        model: The base cost model.
        scenario: The trade to price.
        parameter: One of :data:`SWEEPABLE_PARAMETERS`.
        values: The values to try, in the order they should be reported.

    Returns:
        One point per value.

    Raises:
        InvariantViolationError: If no values are supplied. An empty sweep is not
            a result showing no sensitivity; it is no result.
    """
    if not values:
        raise InvariantViolationError(
            f"a sweep of {parameter!r} over zero values is not a finding of no "
            f"sensitivity, it is an absent measurement."
        )
    points: list[SensitivityPoint] = []
    for value in values:
        varied = vary(model, parameter, value)
        cost = varied.evaluate(
            price=scenario.price,
            quantity=scenario.quantity,
            side=scenario.side,
            volatility=scenario.volatility,
            market_volume=scenario.market_volume,
            financed_days=scenario.financed_days,
        )
        points.append(
            SensitivityPoint(
                parameter=parameter,
                value=value,
                cost=cost,
                net_expected_value=scenario.gross_edge - cost.total,
                golden_master_safe=varied.is_golden_master_safe,
            )
        )
    return tuple(points)


def breakeven(points: Sequence[SensitivityPoint]) -> Decimal | None:
    """Return the first swept value at which net EV stops being positive.

    `skill.md` Core Axiom 1: *if EV ≤ 0 after realistic costs, there is no trade,
    regardless of win rate.* This reports where that line is crossed, which is
    the number an operator actually acts on.

    Args:
        points: A sweep, in the order it was run.

    Returns:
        The first value whose net EV is not strictly positive, or ``None`` if the
        trade survives every value swept. ``None`` means *"not within this
        range"*, never *"never"*.
    """
    for point in points:
        if point.net_expected_value.amount <= 0:
            return point.value
    return None
