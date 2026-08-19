"""The vectorized fast screen: cheap, order-independent, and never a decision."""

from __future__ import annotations

from decimal import Decimal
from typing import Final

import polars as pl
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.backtesting.costs import Side
from qrp.backtesting.golden import reference_cost_model
from qrp.backtesting.screen import (
    CoarseCostRate,
    ScreenResult,
    screen,
    survivors,
)
from qrp.core.exceptions import InvariantViolationError
from qrp.core.money import Currency, Money

USD: Final = Currency("USD")
RATE: Final = CoarseCostRate(Decimal("0.002"))


def frame(names: list[str], edges: list[float], notionals: list[float]) -> pl.DataFrame:
    """Build a candidate frame.

    Args:
        names: Candidate identifiers.
        edges: Gross edges.
        notionals: Notionals.

    Returns:
        The frame.
    """
    return pl.DataFrame(
        {"candidate": names, "gross_edge": edges, "notional": notionals}
    )


def test_the_screen_prices_every_candidate() -> None:
    """One result per row, and the arithmetic is the stated one."""
    results = screen(frame(["a", "b"], [100.0, 40.0], [10_000.0, 10_000.0]), RATE)

    assert [result.candidate for result in results] == ["a", "b"]
    assert results[0].coarse_cost == Decimal("20.0")
    assert results[0].coarse_net_edge == Decimal("80.0")


def test_the_result_is_ordered_by_candidate_not_by_row_order() -> None:
    """Two callers with the same data must get the same shortlist."""
    forward = screen(frame(["c", "a", "b"], [10.0, 30.0, 20.0], [1000.0] * 3), RATE)
    reversed_rows = screen(
        frame(["b", "a", "c"], [20.0, 30.0, 10.0], [1000.0] * 3), RATE
    )

    assert [item.candidate for item in forward] == ["a", "b", "c"]
    assert forward == reversed_rows


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    edges=st.lists(
        st.floats(min_value=-500, max_value=500, allow_nan=False, allow_infinity=False),
        min_size=1,
        max_size=12,
    ),
    rotation=st.integers(min_value=0, max_value=11),
)
def test_the_screen_is_order_independent_over_the_candidate_set(
    edges: list[float], rotation: int
) -> None:
    """Rotating the frame's rows cannot change the result.

    Args:
        edges: Gross edges per candidate.
        rotation: How far to rotate the rows.
    """
    names = [f"cand{index:02d}" for index in range(len(edges))]
    notionals = [1000.0] * len(edges)
    offset = rotation % len(edges)

    base = screen(frame(names, edges, notionals), RATE)
    rotated = screen(
        frame(
            names[offset:] + names[:offset],
            edges[offset:] + edges[:offset],
            notionals,
        ),
        RATE,
    )

    assert base == rotated


def test_survivors_are_the_candidates_not_yet_ruled_out() -> None:
    """Core Axiom 1 applied to a coarse model: positive, so not yet excluded."""
    results = screen(frame(["a", "b", "c"], [100.0, 1.0, -50.0], [10_000.0] * 3), RATE)

    assert survivors(results) == ("a",)


def test_survivors_is_ordered() -> None:
    """A shortlist whose order varied would be two shortlists."""
    results = screen(frame(["z", "a"], [100.0, 100.0], [1000.0] * 2), RATE)

    assert survivors(results) == ("a", "z")


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    notional=st.integers(min_value=1, max_value=1_000_000),
    low=st.integers(min_value=1, max_value=50),
    high=st.integers(min_value=51, max_value=200),
)
def test_the_coarse_cost_moves_in_the_same_direction_as_the_full_model(
    notional: int, low: int, high: int
) -> None:
    """Direction only. **No claim of equality** — the screen omits impact.

    A higher rate costs more under the screen, and a larger order costs more
    under the full model. What the screen cannot reproduce is the *shape*: the
    full model's temporary impact grows as the square root of participation, and
    a blended rate is linear in notional. So the screen is systematically
    optimistic about size, and this asserts the ordering it does preserve rather
    than an agreement it does not.

    Args:
        notional: The trade's notional.
        low: The lower coarse rate, in basis points.
        high: The higher coarse rate, in basis points.
    """
    cheap = screen(
        frame(["a"], [0.0], [float(notional)]),
        CoarseCostRate(Decimal(low) / Decimal(10_000)),
    )
    dear = screen(
        frame(["a"], [0.0], [float(notional)]),
        CoarseCostRate(Decimal(high) / Decimal(10_000)),
    )

    assert cheap[0].coarse_cost <= dear[0].coarse_cost


def test_the_full_model_charges_more_than_the_screen_on_a_large_order() -> None:
    """The direction of the screen's optimism, measured rather than asserted.

    The blended rate has no square-root impact term, so on a large order the
    event-driven model charges more. That is why the screen may triage and never
    decide.
    """
    notional = Decimal(100) * Decimal(200_000)
    coarse = screen(frame(["a"], [0.0], [float(notional)]), RATE)[0].coarse_cost
    full = reference_cost_model().evaluate(
        price=Money.of("100", USD),
        quantity=Decimal(200_000),
        side=Side.BUY,
        volatility=Decimal("0.02"),
        market_volume=Decimal(1_000_000),
        financed_days=Decimal(5),
    )

    assert full.total.amount > coarse


def test_a_missing_column_is_refused() -> None:
    """A shortlist drawn from data the screen never read is worse than none."""
    with pytest.raises(InvariantViolationError, match="missing"):
        screen(pl.DataFrame({"candidate": ["a"], "gross_edge": [1.0]}), RATE)


def test_an_empty_frame_is_refused() -> None:
    """Not a finding that nothing survived; no triage at all."""
    empty = pl.DataFrame(
        {"candidate": [], "gross_edge": [], "notional": []},
        schema={
            "candidate": pl.String,
            "gross_edge": pl.Float64,
            "notional": pl.Float64,
        },
    )

    with pytest.raises(InvariantViolationError, match="no triage"):
        screen(empty, RATE)


def test_survivors_of_nothing_is_refused() -> None:
    """An absent screening rather than a shortlist of nothing."""
    with pytest.raises(InvariantViolationError, match="absent screening"):
        survivors([])


@pytest.mark.parametrize("rate", ["-0.001", "1", "1.5"])
def test_a_coarse_rate_outside_the_unit_interval_is_refused(rate: str) -> None:
    """At or above one every trade costs its whole notional.

    Args:
        rate: The rejected rate.
    """
    with pytest.raises(InvariantViolationError, match=r"\[0, 1\)"):
        CoarseCostRate(Decimal(rate))


def test_a_zero_coarse_rate_is_permitted() -> None:
    """The boundary: a costless screen is a legitimate first pass."""
    results = screen(frame(["a"], [10.0], [1000.0]), CoarseCostRate(Decimal(0)))

    assert results[0].coarse_cost == Decimal(0)


def test_the_screen_result_names_its_approximation() -> None:
    """``coarse_net_edge``, never ``net_expected_value``.

    A reader cannot mistake it for the engine's number, which is the cheapest
    part of keeping the two tiers apart.
    """
    fields = set(ScreenResult.__dataclass_fields__)

    assert "coarse_net_edge" in fields
    assert "net_expected_value" not in fields
    assert all(not field.startswith("net_") for field in fields)
