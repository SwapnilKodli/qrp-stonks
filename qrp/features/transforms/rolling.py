"""Causal rolling statistics.

Two shapes, and the distinction between them is the whole content of this module.

**Trailing, inclusive** (:func:`rolling_mean`, :func:`rolling_std`,
:func:`rolling_zscore`) — the window is ``[t-K+1, t]``. It ends at the row it
transforms. Correct when the statistic *is* the feature: a 20-bar mean is a
property of the last 20 bars, and the most recent one belongs in it.

**Trailing, exclusive** (:func:`trailing_mean_excluding_current`,
:func:`trailing_std_excluding_current`) — the window is ``[t-K, t-1]``, shifted
one row off the present. Correct when the statistic **judges** the row: a
deviation band that included the row under test would let that row justify
itself, and a large enough outlier widens the band that is supposed to catch it.

This is M2.2's ``TrailingDeviationRule`` discipline, named and generalised. Both
shapes are causal — neither reads a row after *t* — and choosing the wrong one is
a correctness bug rather than a leak. `skill.md` §7 is the reason both are here
rather than one: indicators are *measurements*, and a measurement whose window
includes the thing measured is a different measurement.

Nulls until the window is full, never a partial-window value: a partial window
computes a different statistic, and quietly mixing two statistics into one column
is exactly the silent discrepancy the feature store exists to prevent.
"""

from __future__ import annotations

import polars as pl

from qrp.core.exceptions import InvariantViolationError


def _require_window(window: int) -> None:
    """Raise if a window length is unusable.

    Args:
        window: Rows in the window.

    Raises:
        InvariantViolationError: If it is smaller than one.
    """
    if window < 1:
        raise InvariantViolationError(
            f"rolling window must be >= 1; got {window}. A window of 0 rows "
            f"computes from nothing, and a negative window would reach forward."
        )


def rolling_mean(column: str, window: int) -> pl.Expr:
    """Trailing mean over ``[t-window+1, t]``, inclusive of the current row.

    Args:
        column: Column to average.
        window: Rows in the window, including the current one.

    Returns:
        An expression; null until the window is full.
    """
    _require_window(window)
    return (
        pl.col(column)
        .cast(pl.Float64)
        .rolling_mean(window_size=window, min_samples=window)
    )


def rolling_std(column: str, window: int) -> pl.Expr:
    """Trailing standard deviation over ``[t-window+1, t]``, inclusive.

    Args:
        column: Column to measure.
        window: Rows in the window, including the current one.

    Returns:
        An expression; null until the window is full.
    """
    _require_window(window)
    return (
        pl.col(column)
        .cast(pl.Float64)
        .rolling_std(window_size=window, min_samples=window)
    )


def rolling_zscore(column: str, window: int) -> pl.Expr:
    """Standardise a column against its own trailing window, exclusive.

    The window **excludes** the current row, because a z-score judges that row.
    Including it would let an outlier inflate the standard deviation it is being
    measured against, shrinking its own score — the failure M2.2's
    ``TrailingDeviationRule`` was written to avoid.

    Args:
        column: Column to standardise.
        window: Rows in the trailing window, excluding the current one.

    Returns:
        An expression; null until the window is full, and null where the
        trailing deviation is zero rather than dividing by it.
    """
    _require_window(window)
    value = pl.col(column).cast(pl.Float64)
    mean = trailing_mean_excluding_current(column, window)
    deviation = trailing_std_excluding_current(column, window)
    return pl.when(deviation > 0.0).then((value - mean) / deviation).otherwise(None)


def trailing_mean_excluding_current(column: str, window: int) -> pl.Expr:
    """Mean over ``[t-window, t-1]`` — the window ends *before* the current row.

    ``shift(1)`` is the causality guarantee, applied before the aggregation so
    the current row is outside the window rather than merely down-weighted.

    Args:
        column: Column to average.
        window: Rows in the window, excluding the current one.

    Returns:
        An expression; null until the window is full.
    """
    _require_window(window)
    return (
        pl.col(column)
        .cast(pl.Float64)
        .shift(1)
        .rolling_mean(window_size=window, min_samples=window)
    )


def trailing_std_excluding_current(column: str, window: int) -> pl.Expr:
    """Standard deviation over ``[t-window, t-1]``, excluding the current row.

    Args:
        column: Column to measure.
        window: Rows in the window, excluding the current one.

    Returns:
        An expression; null until the window is full.
    """
    _require_window(window)
    return (
        pl.col(column)
        .cast(pl.Float64)
        .shift(1)
        .rolling_std(window_size=window, min_samples=window)
    )


def log_return(column: str, lag: int = 1) -> pl.Expr:
    """Log return over ``lag`` rows, reading only backwards.

    Args:
        column: Price column.
        lag: Rows back to compare against.

    Returns:
        An expression; null for the first ``lag`` rows, and null where either
        price is non-positive rather than producing a domain error.

    Raises:
        InvariantViolationError: If ``lag`` is not positive.
    """
    if lag < 1:
        raise InvariantViolationError(
            f"log-return lag must be >= 1; got {lag}. A lag of 0 is always zero "
            f"and a negative lag would compare against the future."
        )
    price = pl.col(column).cast(pl.Float64)
    previous = price.shift(lag)
    return (
        pl.when((price > 0.0) & (previous > 0.0))
        .then(price.log() - previous.log())
        .otherwise(None)
    )
