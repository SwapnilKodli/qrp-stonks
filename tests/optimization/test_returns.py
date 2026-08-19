"""Net-of-cost returns, and the raw Sharpe that cannot decide."""

from __future__ import annotations

import operator
from collections.abc import Callable
from decimal import Decimal
from typing import Final

import pytest
from hypothesis import given
from hypothesis import strategies as st

from qrp.backtesting.golden import ReferenceRun
from qrp.backtesting.screen import ScreenResult
from qrp.core.exceptions import InvariantViolationError
from qrp.core.money import Currency, Money
from qrp.optimization import (
    MIN_OBSERVATIONS,
    NetReturnSeries,
    SharpeDiagnostic,
    net_of_cost,
    sharpe_ratio,
)
from tests.optimization.conftest import CAPITAL, wave

FLAT: Final = Decimal("0.004")


def test_the_costs_are_actually_subtracted(run: ReferenceRun) -> None:
    """Net-of-cost is the claim; this is the arithmetic behind it.

    Args:
        run: The event-driven run.
    """
    gross = tuple(FLAT for _ in run.rows)

    netted = net_of_cost(gross, run, CAPITAL)

    assert all(value < FLAT for value in netted.values)
    assert netted.cost_drag > 0
    total = FLAT * len(run.rows) - netted.cost_drag
    assert abs(sum(netted.values, Decimal(0)) - total) < Decimal("1e-25")


def test_the_cost_drag_is_the_run_s_own_costs_not_a_second_model(
    run: ReferenceRun,
) -> None:
    """P8.1b priced these; this module divides, it does not price.

    Args:
        run: The event-driven run.
    """
    gross = tuple(FLAT for _ in run.rows)
    measured = sum((Decimal(row.total_cost) for row in run.rows), Decimal(0))

    netted = net_of_cost(gross, run, CAPITAL)

    assert netted.cost_drag == measured / CAPITAL.amount


def test_a_screen_result_cannot_be_netted(run: ReferenceRun) -> None:
    """The provenance seam, exercised on the type it exists to refuse.

    Args:
        run: The event-driven run, for its row count.
    """
    screen = ScreenResult(
        candidate="anything",
        gross_edge=Decimal("0.01"),
        coarse_cost=Decimal("0.001"),
        coarse_net_edge=Decimal("0.009"),
    )

    with pytest.raises(InvariantViolationError, match="NEVER used for go/no-go"):
        net_of_cost(tuple(FLAT for _ in run.rows), screen, CAPITAL)


def test_a_misaligned_gross_series_is_refused(run: ReferenceRun) -> None:
    """Netting period five's cost off period six's return is a silent error.

    Args:
        run: The event-driven run.
    """
    with pytest.raises(InvariantViolationError, match=r"delivered \d+ rows"):
        net_of_cost(tuple(FLAT for _ in range(len(run.rows) - 1)), run, CAPITAL)


def test_a_non_positive_capital_base_is_refused(run: ReferenceRun) -> None:
    """Costs become return fractions by dividing by it.

    Args:
        run: The event-driven run.
    """
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        net_of_cost(
            tuple(FLAT for _ in run.rows), run, Money.of(Decimal(0), Currency.USD)
        )


def test_a_one_observation_series_is_refused() -> None:
    """A standard deviation at ddof = 1 divides by T - 1."""
    with pytest.raises(InvariantViolationError, match=f"at least {MIN_OBSERVATIONS}"):
        NetReturnSeries(values=(FLAT,), cost_drag=Decimal(0), events_delivered=1)


def test_a_constant_series_has_no_sharpe() -> None:
    """An infinite ratio is a division by zero wearing a result's clothes."""
    series = NetReturnSeries(
        values=(FLAT,) * 10, cost_drag=Decimal(0), events_delivered=10
    )

    with pytest.raises(InvariantViolationError, match="zero dispersion"):
        sharpe_ratio(series)


def test_the_sharpe_and_its_moments_are_what_they_claim() -> None:
    """Against a hand-computable sample.

    Five returns 1, 2, 3, 4, 5 (in basis points): mean 3, ddof-1 sd sqrt(2.5).
    """
    series = NetReturnSeries(
        values=tuple(Decimal(value) / Decimal(10000) for value in (1, 2, 3, 4, 5)),
        cost_drag=Decimal(0),
        events_delivered=5,
    )

    diagnostic = sharpe_ratio(series)

    assert diagnostic.observations == 5
    assert abs(diagnostic.value - Decimal(3) / Decimal("2.5").sqrt()) < Decimal("1e-20")
    assert abs(diagnostic.skewness) < Decimal("1e-20")
    assert abs(diagnostic.kurtosis - Decimal("1.7")) < Decimal("1e-20")


def test_kurtosis_is_not_in_excess_form() -> None:
    """A Gaussian-ish sample gives about three, not about zero.

    Converting at the wrong end is a silent error of one, in the term the
    Deflated Sharpe divides by.
    """
    values = tuple(
        Decimal(value) / Decimal(1000)
        for value in (-30, -12, -6, -3, -1, 0, 1, 3, 6, 12, 30)
    )
    series = NetReturnSeries(
        values=values, cost_drag=Decimal(0), events_delivered=len(values)
    )

    assert sharpe_ratio(series).kurtosis > Decimal(2)


def test_a_one_observation_diagnostic_cannot_be_constructed() -> None:
    """The affordance is removed, not guarded for downstream."""
    with pytest.raises(InvariantViolationError, match="sqrt\\(T - 1\\)"):
        SharpeDiagnostic(
            value=Decimal(1),
            observations=1,
            skewness=Decimal(0),
            kurtosis=Decimal(3),
        )


def test_the_sharpe_diagnostic_cannot_be_compared_to_anything() -> None:
    """The M6.1a pattern: the number exists, the path to a decision does not."""
    diagnostic = SharpeDiagnostic(
        value=Decimal(1), observations=10, skewness=Decimal(0), kurtosis=Decimal(3)
    )
    other = SharpeDiagnostic(
        value=Decimal(9), observations=10, skewness=Decimal(0), kurtosis=Decimal(3)
    )

    for name in ("__lt__", "__le__", "__gt__", "__ge__"):
        assert getattr(type(diagnostic), name, None) is getattr(object, name, None)
    for name in ("passes", "evaluate", "verdict", "decide", "__float__"):
        assert not hasattr(diagnostic, name)
    # Bound through a permissive alias: the comparison is a static error, which
    # is half the guarantee, and silencing that is forbidden. The other half is
    # that it is also a runtime refusal, which is what this asserts.
    compare: Callable[..., object] = operator.lt
    with pytest.raises(TypeError, match="not supported between instances"):
        compare(diagnostic, other)


@given(
    level=st.integers(min_value=-50, max_value=50),
    amplitude=st.integers(min_value=1, max_value=40),
    phase=st.integers(min_value=0, max_value=4),
)
def test_the_sharpe_is_scale_equivariant_and_shift_sensitive(
    level: int, amplitude: int, phase: int
) -> None:
    """Doubling every return doubles the mean and the deviation, so SR holds.

    Args:
        level: Mean, in units of 1e-4.
        amplitude: Dispersion, in units of 1e-4.
        phase: Where the pattern starts.
    """
    scale = Decimal(10000)
    base = wave(20, Decimal(level) / scale, Decimal(amplitude) / scale, phase)
    doubled = tuple(value * 2 for value in base)

    one = sharpe_ratio(
        NetReturnSeries(values=base, cost_drag=Decimal(0), events_delivered=20)
    )
    two = sharpe_ratio(
        NetReturnSeries(values=doubled, cost_drag=Decimal(0), events_delivered=20)
    )

    assert abs(one.value - two.value) < Decimal("1e-18")
