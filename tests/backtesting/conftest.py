"""Shared fixtures for the cost-model suite.

Every rate here is a **test fixture**, not a recommendation. `Y` in particular is
calibrated against real execution data this repository does not have; the value
used in tests is chosen for arithmetic legibility, and the configured one is the
Founder's.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

import pytest

from qrp.backtesting.costs import CostModel, CostSchedule, Side
from qrp.backtesting.impact import (
    LinearPermanentImpact,
    SquareRootImpact,
    TemporaryImpactExponent,
)
from qrp.backtesting.sensitivity import TradeScenario
from qrp.core.money import Currency, Money

USD: Final = Currency("USD")


@pytest.fixture
def schedule() -> CostSchedule:
    """Return a fully specified friction schedule.

    Returns:
        Every rate set, none defaulted.
    """
    return CostSchedule(
        half_spread=Decimal("0.0005"),
        commission_rate=Decimal("0.0002"),
        exchange_fee_rate=Decimal("0.00003"),
        regulatory_fee_rate=Decimal("0.0000229"),
        tax_rate=Decimal("0.005"),
        tax_on_sells_only=False,
        financing_rate_annual=Decimal("0.05"),
        slippage_rate=Decimal("0.0001"),
    )


@pytest.fixture
def model(schedule: CostSchedule) -> CostModel:
    """Return the default model: square-root temporary, linear permanent.

    Args:
        schedule: The friction schedule.

    Returns:
        The cost model.
    """
    return CostModel(
        temporary=SquareRootImpact(
            coefficient=Decimal("1"), exponent=TemporaryImpactExponent.square_root()
        ),
        permanent=LinearPermanentImpact(coefficient=Decimal("0.1")),
        schedule=schedule,
    )


@pytest.fixture
def scenario() -> TradeScenario:
    """Return a trade to price.

    Returns:
        A 10,000-share buy at 100 into a million-share market.
    """
    return TradeScenario(
        price=Money.of("100", USD),
        quantity=Decimal(10_000),
        side=Side.BUY,
        volatility=Decimal("0.02"),
        market_volume=Decimal(1_000_000),
        financed_days=Decimal(5),
        gross_edge=Money.of("20000", USD),
    )
