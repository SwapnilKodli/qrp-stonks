"""Fixtures for the strategy-framework suite."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import polars as pl

from qrp.data.validation.leakage import AVAILABLE_TS_COLUMN
from qrp.strategies.lifecycle import RetirementCriteria
from qrp.strategies.registry import StrategyDefinition
from qrp.strategies.signals import FEATURE_COLUMN, VALUE_COLUMN

#: A fixed origin. Nothing in this suite reads a wall clock.
EPOCH = datetime(2026, 1, 5, 14, 30, tzinfo=UTC)

#: A rationale that actually states an inefficiency, for use where the test is
#: about something else. Long enough to clear the length floor, and a real claim
#: rather than filler — a fixture that used lorem ipsum would be teaching the
#: wrong thing by example.
GOOD_RATIONALE = (
    "Index-tracking funds must buy at the close on rebalance dates regardless of "
    "price, and are price-insensitive by mandate. Liquidity providers demand "
    "compensation for absorbing that flow, which persists because the mandate "
    "cannot be arbitraged away."
)


def criteria(
    *,
    max_drawdown: str = "0.20",
    min_sharpe: str = "0.5",
    max_days_underwater: int = 90,
) -> RetirementCriteria:
    """Build retirement criteria.

    Args:
        max_drawdown: Drawdown limit as a decimal string.
        min_sharpe: Sharpe floor as a decimal string.
        max_days_underwater: Underwater-day limit.

    Returns:
        The criteria.
    """
    return RetirementCriteria(
        max_drawdown=Decimal(max_drawdown),
        min_sharpe=Decimal(min_sharpe),
        max_days_underwater=max_days_underwater,
    )


def definition(
    *,
    name: str = "index_rebalance",
    version: int = 1,
    edge_rationale: str = GOOD_RATIONALE,
    features: tuple[str, ...] = ("mean_close@1",),
) -> StrategyDefinition:
    """Build a strategy definition.

    Args:
        name: Strategy name.
        version: Strategy version.
        edge_rationale: The economic rationale.
        features: Declared feature dependencies.

    Returns:
        The definition.
    """
    return StrategyDefinition(
        name=name,
        version=version,
        edge_rationale=edge_rationale,
        retirement_criteria=criteria(),
        features=features,
    )


def feature_frame(
    rows: int = 8,
    *,
    keys: tuple[str, ...] = ("mean_close@1",),
    knowability_lag_minutes: int = 0,
) -> pl.DataFrame:
    """Build a computed feature frame in the M4.1 output shape.

    Args:
        rows: Rows per feature.
        keys: Feature keys to include.
        knowability_lag_minutes: How long after its event each row became
            knowable, applied to the **last** key only, so a multi-feature frame
            has a genuine maximum rather than a tie.

    Returns:
        A long frame of ``feature``, ``value`` and ``available_ts``.
    """
    stamp = pl.Datetime(time_unit="us", time_zone="UTC")
    frames = []
    for index, key in enumerate(keys):
        lag = knowability_lag_minutes if index == len(keys) - 1 else 0
        frames.append(
            pl.DataFrame(
                {
                    FEATURE_COLUMN: [key] * rows,
                    VALUE_COLUMN: [100.0 + i * 0.5 + index for i in range(rows)],
                    AVAILABLE_TS_COLUMN: [
                        EPOCH + timedelta(minutes=i + lag) for i in range(rows)
                    ],
                },
                schema={
                    FEATURE_COLUMN: pl.String(),
                    VALUE_COLUMN: pl.Float64(),
                    AVAILABLE_TS_COLUMN: stamp,
                },
            )
        )
    return pl.concat(frames, how="vertical")


__all__ = [
    "AVAILABLE_TS_COLUMN",
    "EPOCH",
    "GOOD_RATIONALE",
    "criteria",
    "definition",
    "feature_frame",
]
