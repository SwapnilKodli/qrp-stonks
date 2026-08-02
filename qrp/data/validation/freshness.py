"""Freshness: is the newest knowable row recent enough to act on?

Staleness is a silent failure. A feed that stops updating does not raise; it just
keeps returning the last value it had, and a strategy trades yesterday's prices
believing them current. `ARCHITECTURE.md` §11.1 gives market-data freshness its
own SLO for exactly that reason.

The threshold is **configuration, never a constant here**: a daily-bar pipeline
and a minute-bar pipeline have different notions of stale, and hardcoding either
would make the check wrong for the other.
"""

from __future__ import annotations

from datetime import timedelta

import polars as pl

from qrp.core.event import Timestamp, require_utc
from qrp.data.validation.leakage import AVAILABLE_TS_COLUMN
from qrp.data.validation.result import Severity, ValidationResult, Violation


def check_freshness(
    frame: pl.DataFrame,
    asof: Timestamp,
    max_staleness: timedelta,
    *,
    column: str = AVAILABLE_TS_COLUMN,
) -> ValidationResult:
    """Report whether the newest knowable row is too old to act on.

    Measured against ``asof`` rather than the wall clock, so the check means the
    same thing in a backtest as in production: "at this decision instant, how
    stale was the freshest thing I knew?"

    An empty frame is stale by definition — knowing nothing is not the same as
    knowing something current, and silently passing would let a dead feed look
    healthy.

    Args:
        frame: The frame to check.
        asof: The decision instant. Mandatory; no default.
        max_staleness: Maximum tolerated age of the newest knowable row. Supplied
            from settings; never a literal at a call site.
        column: Name of the knowability column.

    Returns:
        A result carrying a staleness violation, or an empty result.

    Raises:
        InvariantViolationError: If ``asof`` is naive or the column is absent.
    """
    require_utc(asof, "asof")
    if column not in frame.columns:
        return ValidationResult.of(
            [
                Violation(
                    check="freshness.missing_column",
                    severity=Severity.ERROR,
                    message=f"cannot assess freshness: no {column!r} column",
                    column=column,
                )
            ]
        )

    knowable = frame.filter(pl.col(column) <= asof)
    if not knowable.height:
        return ValidationResult.of(
            [
                Violation(
                    check="freshness.no_knowable_rows",
                    severity=Severity.ERROR,
                    message=(
                        f"no rows were knowable at asof={asof.isoformat()}; a feed "
                        f"that has stopped returns nothing rather than raising"
                    ),
                    column=column,
                )
            ]
        )

    newest = knowable[column].max()
    if not isinstance(newest, type(asof)):
        return ValidationResult.of(
            [
                Violation(
                    check="freshness.unreadable_timestamp",
                    severity=Severity.ERROR,
                    message=f"{column} maximum is not a timestamp",
                    column=column,
                )
            ]
        )

    staleness = asof - newest
    if staleness <= max_staleness:
        return ValidationResult()
    return ValidationResult.of(
        [
            Violation(
                check="freshness.stale",
                severity=Severity.ERROR,
                message=(
                    f"newest knowable row is {staleness} old at "
                    f"asof={asof.isoformat()}, exceeding the configured "
                    f"{max_staleness} tolerance"
                ),
                column=column,
                row_count=knowable.height,
            )
        ]
    )
