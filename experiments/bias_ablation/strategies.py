"""The rule-based configurations the search runs, and the benchmark.

Every configuration maps the panel's closes, up to and including a decision
date, to portfolio weights at that date. Gross exposure is normalised to one, so
a weekly portfolio return is a fraction of capital. **No configuration reads a
return at or after its own decision date** -- the same-bar arm's look-ahead comes
from which return the weights are credited with, never from the weights.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from experiments.bias_ablation.data import BoolArray, FloatArray, WeeklyPanel


@dataclass(frozen=True)
class Configuration:
    """One point in the search: a named rule and its parameters.

    Attributes:
        name: Stable trial name, recorded in the ledger.
        family: Strategy family, for reporting.
        weights: Maps (panel, tradable mask) to a ``(weeks, currencies)`` weight
            matrix.
    """

    name: str
    family: str
    weights: Callable[[WeeklyPanel, BoolArray], FloatArray]


def value_in_euro(panel: WeeklyPanel) -> FloatArray:
    """Return each currency's value in euro at each decision: ``1 / rate``.

    Args:
        panel: The weekly panel.

    Returns:
        Prices, ``nan`` where not quoted.
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        value: FloatArray = 1.0 / panel.close
    return value


def trailing_return(panel: WeeklyPanel, weeks: int) -> FloatArray:
    """Return the trailing ``weeks``-week return known at each decision.

    Args:
        panel: The weekly panel.
        weeks: Lookback length.

    Returns:
        ``(weeks, currencies)`` returns, ``nan`` before the lookback is filled.
    """
    price = value_in_euro(panel)
    out = np.full_like(price, np.nan)
    out[weeks:] = price[weeks:] / price[:-weeks] - 1.0
    return out


def trailing_mean(panel: WeeklyPanel, weeks: int) -> FloatArray:
    """Return the trailing ``weeks``-week mean price known at each decision.

    Args:
        panel: The weekly panel.
        weeks: Window length.

    Returns:
        Moving averages, ``nan`` until the window is full.
    """
    price = value_in_euro(panel)
    out = np.full_like(price, np.nan)
    for t in range(weeks - 1, price.shape[0]):
        out[t] = price[t - weeks + 1 : t + 1].mean(axis=0)
    return out


def normalise(raw: FloatArray, mask: BoolArray) -> FloatArray:
    """Zero untradable or undefined positions, then scale gross exposure to one.

    Args:
        raw: Unscaled positions.
        mask: Tradable currencies.

    Returns:
        Weights whose absolute values sum to one in every week with a position.
    """
    weights = np.where(mask & ~np.isnan(raw), raw, 0.0)
    gross = np.abs(weights).sum(axis=1, keepdims=True)
    scaled: FloatArray = np.divide(
        weights, gross, out=np.zeros_like(weights), where=gross > 0
    )
    return scaled


def time_series_momentum(lookback: int) -> Configuration:
    """Long currencies that rose over the lookback, short those that fell.

    Args:
        lookback: Weeks.

    Returns:
        The configuration.
    """

    def weights(panel: WeeklyPanel, mask: BoolArray) -> FloatArray:
        return normalise(np.sign(trailing_return(panel, lookback)), mask)

    return Configuration(f"tsmom|L={lookback}", "time-series momentum", weights)


def reversal(lookback: int) -> Configuration:
    """Short-term reversal: bet against the last ``lookback`` weeks' move.

    Args:
        lookback: Weeks.

    Returns:
        The configuration.
    """

    def weights(panel: WeeklyPanel, mask: BoolArray) -> FloatArray:
        return normalise(-np.sign(trailing_return(panel, lookback)), mask)

    return Configuration(f"reversal|L={lookback}", "short-term reversal", weights)


def cross_sectional_momentum(lookback: int, legs: int) -> Configuration:
    """Long the ``legs`` best performers, short the ``legs`` worst.

    Args:
        lookback: Ranking window, weeks.
        legs: Names per side.

    Returns:
        The configuration.
    """

    def weights(panel: WeeklyPanel, mask: BoolArray) -> FloatArray:
        score = trailing_return(panel, lookback)
        raw = np.zeros_like(score)
        for t in range(score.shape[0]):
            eligible = np.flatnonzero(mask[t] & ~np.isnan(score[t]))
            if eligible.size < 2 * legs:
                continue
            order = eligible[np.argsort(score[t, eligible], kind="stable")]
            raw[t, order[-legs:]] = 1.0
            raw[t, order[:legs]] = -1.0
        return normalise(raw, mask)

    return Configuration(
        f"xsmom|L={lookback}|k={legs}", "cross-sectional momentum", weights
    )


def moving_average_cross(fast: int, slow: int) -> Configuration:
    """Long when the fast average is above the slow one, short otherwise.

    Args:
        fast: Fast window, weeks.
        slow: Slow window, weeks.

    Returns:
        The configuration.
    """

    def weights(panel: WeeklyPanel, mask: BoolArray) -> FloatArray:
        signal = np.sign(trailing_mean(panel, fast) - trailing_mean(panel, slow))
        return normalise(signal, mask)

    return Configuration(f"macross|{fast}/{slow}", "moving-average crossover", weights)


def buy_and_hold() -> Configuration:
    """Hold every tradable currency in equal weight: the benchmark.

    Returns:
        The configuration. It is reported, never selected.
    """

    def weights(panel: WeeklyPanel, mask: BoolArray) -> FloatArray:
        return normalise(np.ones_like(panel.close), mask)

    return Configuration("benchmark|buy-and-hold", "benchmark", weights)


def search_space() -> tuple[Configuration, ...]:
    """Return every rule-based configuration the search evaluates.

    Fixed before any result was seen. The ML configuration is added separately
    because its weights depend on the validation scheme.

    Returns:
        24 configurations.
    """
    return (
        *(time_series_momentum(lookback) for lookback in (1, 2, 4, 8, 13, 26, 52)),
        *(reversal(lookback) for lookback in (1, 2, 4, 8, 13)),
        *(
            cross_sectional_momentum(lookback, legs)
            for lookback in (4, 13, 26, 52)
            for legs in (3, 5)
        ),
        *(
            moving_average_cross(fast, slow)
            for fast, slow in ((4, 13), (8, 26), (13, 52), (4, 52))
        ),
    )


def period_returns(weights: FloatArray, returns: FloatArray) -> FloatArray:
    """Return the portfolio's per-period gross return.

    A position whose return is undefined for the period contributes zero.

    Args:
        weights: ``(weeks, currencies)`` weights.
        returns: ``(weeks, currencies)`` returns credited to those weights.

    Returns:
        One return per week.
    """
    contribution = np.where(np.isnan(returns), 0.0, weights * returns)
    total: FloatArray = contribution.sum(axis=1)
    return total


def annualised_sharpe(series: FloatArray) -> float:
    """Return mean over standard deviation, annualised by sqrt(52).

    A **diagnostic**, used only for the naive arms that never reach a gate.

    Args:
        series: Weekly returns.

    Returns:
        The annualised Sharpe ratio, or 0 for a constant series.
    """
    deviation = float(series.std(ddof=1))
    if deviation == 0.0:
        return 0.0
    return float(series.mean()) / deviation * float(np.sqrt(52))
