"""Schedules that sum exactly, and one benchmark: arrival price."""

from __future__ import annotations

import ast
import dataclasses
import inspect
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest
from hypothesis import given
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.core.money import Currency, Money
from qrp.core.order import OrderSide
from qrp.execution import (
    ArrivalPrice,
    ImplementationShortfallParameters,
    ParticipationRate,
    VolumeProfile,
    implementation_shortfall_schedule,
    participation_schedule,
    slippage_against_arrival,
    twap_schedule,
    vwap_schedule,
)

USD: Final = Currency("USD")
ARRIVAL: Final = ArrivalPrice(price=Money.of("100", USD), side=OrderSide.BUY)


def test_twap_splits_evenly_and_sums_exactly() -> None:
    """`skill.md` §12: even over time, and ignoring volume by design."""
    schedule = twap_schedule(Decimal(1000), 4)

    assert schedule.slice_count == 4
    assert [item.quantity for item in schedule.slices] == [Decimal(250)] * 4
    assert (
        sum((item.quantity for item in schedule.slices), Decimal(0))
        == schedule.total_quantity
    )


def test_an_indivisible_quantity_still_sums_exactly() -> None:
    """The residue lands on the last slice so a reader can see where it went."""
    schedule = twap_schedule(Decimal(100), 3)

    total = sum((item.quantity for item in schedule.slices), Decimal(0))

    assert total == Decimal(100)
    assert schedule.slices[-1].quantity != schedule.slices[0].quantity


def test_vwap_follows_the_supplied_profile() -> None:
    """Scheduling where the liquidity is. **Not** a benchmark."""
    profile = VolumeProfile(shares=(Decimal("0.5"), Decimal("0.3"), Decimal("0.2")))

    schedule = vwap_schedule(Decimal(1000), profile)

    assert [item.quantity for item in schedule.slices] == [
        Decimal(500),
        Decimal(300),
        Decimal(200),
    ]


def test_a_profile_that_does_not_sum_to_one_is_refused() -> None:
    """It would silently rescale the order."""
    with pytest.raises(InvariantViolationError, match="sum to"):
        VolumeProfile(shares=(Decimal("0.5"), Decimal("0.4")))


def test_a_zero_volume_slice_is_refused() -> None:
    """A period with no liquidity is a reason not to schedule there."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        VolumeProfile(shares=(Decimal(1), Decimal(0)))


def test_participation_follows_forecast_volume() -> None:
    """POV: a fixed fraction of what the market is doing."""
    schedule = participation_schedule(
        Decimal(300),
        (Decimal(1000), Decimal(2000), Decimal(1000)),
        ParticipationRate(value=Decimal("0.25")),
    )

    assert [item.quantity for item in schedule.slices] == [
        Decimal(75),
        Decimal(150),
        Decimal(75),
    ]


def test_a_horizon_that_cannot_absorb_the_order_is_a_capacity_finding() -> None:
    """`skill.md` §12: capacity is bounded, and participation is planned."""
    with pytest.raises(InvariantViolationError, match="capacity") as raised:
        participation_schedule(
            Decimal(10_000),
            (Decimal(1000), Decimal(1000)),
            ParticipationRate(value=Decimal("0.1")),
        )

    assert "square-root law" in str(raised.value)


def test_a_participation_rate_above_one_is_refused() -> None:
    """The order would have to be more than all the volume."""
    with pytest.raises(InvariantViolationError, match=r"\(0, 1\]"):
        ParticipationRate(value=Decimal("1.5"))


def test_implementation_shortfall_front_loads_when_risk_averse() -> None:
    """Almgren-Chriss: risk aversion pulls the trajectory forward."""
    patient = implementation_shortfall_schedule(
        Decimal(10_000),
        ImplementationShortfallParameters(
            risk_aversion=Decimal("0.0001"),
            volatility=Decimal("0.02"),
            temporary_impact=Decimal("0.05"),
            slices=6,
        ),
    )
    urgent = implementation_shortfall_schedule(
        Decimal(10_000),
        ImplementationShortfallParameters(
            risk_aversion=Decimal(50),
            volatility=Decimal("0.02"),
            temporary_impact=Decimal("0.05"),
            slices=6,
        ),
    )

    assert urgent.slices[0].quantity > patient.slices[0].quantity


def test_a_nearly_risk_neutral_trajectory_approaches_twap() -> None:
    """The published closed form's own limit, checked rather than asserted."""
    schedule = implementation_shortfall_schedule(
        Decimal(10_000),
        ImplementationShortfallParameters(
            risk_aversion=Decimal("0.000000001"),
            volatility=Decimal("0.02"),
            temporary_impact=Decimal("0.05"),
            slices=5,
        ),
    )

    for item in schedule.slices:
        assert abs(item.quantity - Decimal(2000)) < Decimal(1)


def test_the_shortfall_schedule_sums_exactly() -> None:
    """Float arithmetic in the trajectory, exact decimals out."""
    schedule = implementation_shortfall_schedule(
        Decimal("12345.678"),
        ImplementationShortfallParameters(
            risk_aversion=Decimal(2),
            volatility=Decimal("0.03"),
            temporary_impact=Decimal("0.04"),
            slices=7,
        ),
    )

    assert sum((item.quantity for item in schedule.slices), Decimal(0)) == Decimal(
        "12345.678"
    )


def test_a_one_slice_shortfall_schedule_is_refused() -> None:
    """One slice is an immediate order, with no trajectory to optimise."""
    with pytest.raises(InvariantViolationError, match="at least two slices"):
        ImplementationShortfallParameters(
            risk_aversion=Decimal(1),
            volatility=Decimal("0.02"),
            temporary_impact=Decimal("0.05"),
            slices=1,
        )


@pytest.mark.parametrize("field", ["risk_aversion", "volatility", "temporary_impact"])
def test_every_shortfall_parameter_must_be_positive(field: str) -> None:
    """The decay rate is a square root of their ratio.

    Args:
        field: Which parameter to zero.
    """
    base = ImplementationShortfallParameters(
        risk_aversion=Decimal(1),
        volatility=Decimal("0.02"),
        temporary_impact=Decimal("0.05"),
        slices=4,
    )
    # Bound through a permissive alias, for the reason test_retry.py records.
    replace: Callable[..., ImplementationShortfallParameters] = dataclasses.replace

    with pytest.raises(InvariantViolationError, match="strictly positive"):
        replace(base, **{field: Decimal(0)})


def test_paying_up_on_a_buy_is_positive_slippage() -> None:
    """The sign comes from the side, not from the caller's memory."""
    shortfall = slippage_against_arrival(
        ((Decimal(50), Money.of("101", USD)), (Decimal(50), Money.of("103", USD))),
        ARRIVAL,
    )

    assert shortfall == Decimal(2) / Decimal(100)


def test_selling_into_weakness_is_also_positive_slippage() -> None:
    """A cost is a cost whichever way the order goes."""
    shortfall = slippage_against_arrival(
        ((Decimal(100), Money.of("98", USD)),),
        ArrivalPrice(price=Money.of("100", USD), side=OrderSide.SELL),
    )

    assert shortfall == Decimal(2) / Decimal(100)


def test_beating_the_arrival_price_is_negative_slippage() -> None:
    """Which is the good outcome, and it reads as one."""
    shortfall = slippage_against_arrival(
        ((Decimal(100), Money.of("99", USD)),), ARRIVAL
    )

    assert shortfall < 0


def test_slippage_over_no_fills_is_refused() -> None:
    """A shortfall of zero over no executions is not a good execution."""
    with pytest.raises(InvariantViolationError, match="at least one fill"):
        slippage_against_arrival((), ARRIVAL)


def test_a_non_positive_fill_quantity_is_refused() -> None:
    """A zero-quantity execution is not an execution."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        slippage_against_arrival(((Decimal(0), Money.of("101", USD)),), ARRIVAL)


def test_a_fill_in_another_currency_is_refused() -> None:
    """Converting silently folds an exchange rate into an execution number."""
    with pytest.raises(InvariantViolationError, match="cannot be measured"):
        slippage_against_arrival(
            ((Decimal(10), Money.of("100", Currency("EUR"))),), ARRIVAL
        )


def test_a_zero_arrival_price_is_refused() -> None:
    """It is the denominator."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        ArrivalPrice(price=Money.of("0", USD), side=OrderSide.BUY)


def test_there_is_exactly_one_benchmarking_function() -> None:
    """`skill.md` §12: a VWAP benchmark is influenced by the trade being measured.

    The absence is the guarantee. A large order moves the volume-weighted
    average price it would be graded against, so a VWAP benchmark reports the
    worst executions as adequate -- and there is no function here that offers one.
    """
    tree = ast.parse(Path("qrp/execution/algorithms.py").read_text(encoding="utf-8"))
    names = {
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    }
    benchmarking = {
        name
        for name in names
        if any(token in name for token in ("slippage", "benchmark", "shortfall_of"))
    }

    assert benchmarking == {"slippage_against_arrival"}, sorted(benchmarking)
    for forbidden in (
        "slippage_against_vwap",
        "vwap_benchmark",
        "twap_benchmark",
        "benchmark_price",
    ):
        assert forbidden not in names


def test_no_benchmarking_function_takes_a_benchmark_parameter() -> None:
    """A selectable benchmark is a VWAP benchmark with an extra step."""
    parameters = inspect.signature(slippage_against_arrival).parameters

    assert list(parameters) == ["fills", "arrival"]
    assert parameters["arrival"].annotation == "ArrivalPrice"


@given(
    quantity=st.integers(min_value=1, max_value=1_000_000),
    slices=st.integers(min_value=1, max_value=40),
)
def test_every_twap_schedule_sums_to_its_parent(quantity: int, slices: int) -> None:
    """Over arbitrary shapes: no quantity is invented or lost.

    Args:
        quantity: The parent quantity.
        slices: How many periods.
    """
    schedule = twap_schedule(Decimal(quantity), slices)

    assert sum((item.quantity for item in schedule.slices), Decimal(0)) == Decimal(
        quantity
    )
    assert all(item.quantity > 0 for item in schedule.slices)


def test_a_non_positive_parent_quantity_is_refused() -> None:
    """There is nothing to schedule."""
    with pytest.raises(InvariantViolationError, match="strictly positive parent"):
        twap_schedule(Decimal(0), 4)


def test_a_zero_slice_twap_is_refused() -> None:
    """A schedule with no periods sends nothing."""
    with pytest.raises(InvariantViolationError, match="at least one slice"):
        twap_schedule(Decimal(100), 0)


def test_an_empty_volume_forecast_is_refused() -> None:
    """There is no horizon to participate in."""
    with pytest.raises(InvariantViolationError, match="at least one period"):
        participation_schedule(Decimal(10), (), ParticipationRate(value=Decimal("0.5")))


def test_a_non_positive_forecast_volume_is_refused() -> None:
    """A period with no volume cannot absorb a fraction of it."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        participation_schedule(
            Decimal(10),
            (Decimal(100), Decimal(0)),
            ParticipationRate(value=Decimal("0.5")),
        )


def test_an_empty_volume_profile_is_refused() -> None:
    """A profile with no slices schedules nothing."""
    with pytest.raises(InvariantViolationError, match="at least one slice"):
        VolumeProfile(shares=())


def test_a_zero_quantity_slice_cannot_be_constructed() -> None:
    """A slice that sends nothing is not a child order."""
    from qrp.execution.algorithms import ScheduleSlice

    with pytest.raises(InvariantViolationError, match="is not a child order"):
        ScheduleSlice(index=0, quantity=Decimal(0))


def test_a_schedule_with_no_slices_cannot_be_constructed() -> None:
    """An empty schedule executes nothing while reporting that a plan exists."""
    from qrp.execution.algorithms import ExecutionSchedule

    with pytest.raises(InvariantViolationError, match="has no slices"):
        ExecutionSchedule(algorithm="twap", slices=(), total_quantity=Decimal(10))


def test_a_schedule_that_does_not_sum_to_its_parent_is_refused() -> None:
    """Unworked quantity and invented quantity both look like rounding."""
    from qrp.execution.algorithms import ExecutionSchedule, ScheduleSlice

    with pytest.raises(InvariantViolationError, match="against a parent order"):
        ExecutionSchedule(
            algorithm="twap",
            slices=(ScheduleSlice(index=0, quantity=Decimal(9)),),
            total_quantity=Decimal(10),
        )


def test_a_schedule_whose_rounding_overshoots_still_sums_exactly() -> None:
    """The rebuild branch, reached by measurement rather than by construction.

    At 2.8e-9 across four slices the three quantized allocations sum to 3e-9,
    so the residue on the final slice is negative and that slice is dropped.
    Without the rebuild the schedule would work 3e-9 against a parent of 2.8e-9
    -- more quantity than was ordered, looking exactly like a rounding artefact.
    """
    schedule = twap_schedule(Decimal("2.8e-9"), 4)

    assert schedule.slice_count == 3
    assert sum((item.quantity for item in schedule.slices), Decimal(0)) == Decimal(
        "2.8e-9"
    )
    assert all(item.quantity > 0 for item in schedule.slices)


def test_a_quantity_too_small_to_slice_still_produces_one_slice() -> None:
    """The residue always lands somewhere, so a schedule is never empty.

    Every earlier allocation rounds to nothing at 1e-12 across forty periods,
    and the whole parent quantity lands on the final slice.
    """
    schedule = twap_schedule(Decimal("1e-12"), 40)

    assert schedule.slice_count == 1
    assert schedule.slices[0].quantity == Decimal("1e-12")


def test_a_profile_that_drops_a_slice_still_sums_exactly() -> None:
    """The residue moves to the last surviving slice rather than vanishing.

    A share small enough to round to zero is dropped, and the quantity it would
    have carried has to go somewhere. It goes to the final slice, so the
    schedule still sums to its parent.
    """
    profile = VolumeProfile(
        shares=(
            Decimal("0.9999999999"),
            Decimal("0.0000000001"),
        )
    )

    schedule = vwap_schedule(Decimal("0.000001"), profile)

    assert sum((item.quantity for item in schedule.slices), Decimal(0)) == Decimal(
        "0.000001"
    )
    assert schedule.slice_count == 1
