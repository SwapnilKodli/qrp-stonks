"""Shared fixtures for the Risk Engine suite.

Every limit value here is a **test fixture**, not a recommendation. The
configured operating values live in ``config/risk/baseline.yaml`` and are the
Founder's; these exist only so a control can be observed binding and not binding.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

import pytest

from qrp.core.sizing import (
    KellyFraction,
    PositionCap,
    RelativeAllocation,
    VolatilityForecast,
)
from qrp.risk.engine import RiskEngine
from qrp.risk.limits import (
    BookState,
    CorrelationLimit,
    CVaRBudget,
    DrawdownLimit,
    GrossExposureLimit,
    LimitBook,
    NetExposureLimit,
    PositionLimit,
    SectorLimit,
    VolatilityLimit,
)
from qrp.risk.measures import (
    ConditionalValueAtRisk,
    ConfidenceLevel,
    LossSample,
    ValueAtRisk,
)
from qrp.risk.sizing import SizedAllocation, SizingPolicy, size

KNOWN_AT: Final = datetime(2026, 1, 1, tzinfo=UTC)
LEVEL: Final = ConfidenceLevel(Decimal("0.975"))


@pytest.fixture
def quiet_losses() -> LossSample:
    """Return a benign loss distribution.

    Returns:
        Two hundred scenarios of small losses.
    """
    return LossSample(
        losses=tuple(Decimal(index) / Decimal(10000) for index in range(200)),
        available_ts=KNOWN_AT,
    )


@pytest.fixture
def limit_book() -> LimitBook:
    """Return a fully configured control table with generous bounds.

    Returns:
        A book no benign state breaches, so each test can tighten the one
        control it is about and leave the rest silent.
    """
    return LimitBook(
        position=PositionLimit(Decimal("0.15")),
        gross_exposure=GrossExposureLimit(Decimal("2.0")),
        net_exposure=NetExposureLimit(Decimal("1.0")),
        sector=SectorLimit(Decimal("0.30")),
        correlation=CorrelationLimit(Decimal("0.80")),
        volatility=VolatilityLimit(Decimal("0.35")),
        drawdown=DrawdownLimit(Decimal("0.20")),
        cvar=CVaRBudget(Decimal("0.05"), ConditionalValueAtRisk(LEVEL)),
    )


@pytest.fixture
def engine(limit_book: LimitBook) -> RiskEngine:
    """Return an engine over the configured book.

    Args:
        limit_book: The control table.

    Returns:
        The engine, publishing VaR as an inert diagnostic.
    """
    return RiskEngine(limits=limit_book, diagnostic_var=ValueAtRisk(LEVEL))


@pytest.fixture
def benign_state(quiet_losses: LossSample) -> BookState:
    """Return a book inside every bound in :func:`limit_book`.

    Args:
        quiet_losses: The scenario losses.

    Returns:
        The observed book.
    """
    return BookState(
        exposures={"AAA": Decimal("0.10"), "BBB": Decimal("-0.05")},
        sectors={"AAA": "TECH", "BBB": "ENERGY"},
        equity=Decimal("1000000"),
        peak_equity=Decimal("1000000"),
        max_pairwise_correlation=Decimal("0.30"),
        volatility=VolatilityForecast(Decimal("0.18"), KNOWN_AT),
        losses=quiet_losses,
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )


@pytest.fixture
def proposal() -> SizedAllocation:
    """Return a sized allocation from M6.1b, imported rather than reimplemented.

    Returns:
        The sized allocation the engine rules on.
    """
    allocation = RelativeAllocation(
        weights={"AAA": Decimal("1"), "BBB": Decimal("1")},
        asof=KNOWN_AT,
        available_ts=KNOWN_AT,
    )
    policy = SizingPolicy(
        kelly=KellyFraction.quarter(),
        cap=PositionCap(Decimal("0.10")),
        volatility_target=Decimal("0.15"),
        max_leverage=Decimal("2.0"),
    )
    return size(
        allocation,
        {"AAA": Decimal("0.08"), "BBB": Decimal("0.08")},
        VolatilityForecast(Decimal("0.18"), KNOWN_AT),
        policy,
    )
