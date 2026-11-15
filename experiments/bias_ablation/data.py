"""The ECB reference rates, reshaped into the weekly panel the ablation trades.

Every rate is read through ``qrp.data.market.ecb``, the adapter ADR-0045 adopts,
so knowability (:func:`~qrp.data.market.ecb.available_at`) and the discontinued
currencies come from the platform rather than being re-derived here.

Conventions
-----------

The ECB quotes **units of currency X per one euro**. The investor is euro-based
and holds X, so X's return over a period is ``rate_start / rate_end - 1``: X
gains when fewer units of it buy a euro.

Decisions are taken weekly, at the **last fixing of each ISO week**. A decision
uses only fixings up to and including that date. The two timing conventions the
ablation compares are:

* ``same_bar`` — the position decided at week ``t`` is credited with the return
  of the week that **ends** at ``t``. That is the return its own signal was
  computed from: the shift(0)-instead-of-shift(1) bug.
* ``next_bar`` — the position is entered at the **first fixing after** the
  decision date (the decision is not knowable until the ECB publishes at about
  16:00 CET) and held until the first fixing after the next decision date.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final

import numpy as np
import numpy.typing as npt
import polars as pl

from qrp.data.market import ecb

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]

#: Rebalance periods per year, for annualising a weekly Sharpe ratio.
PERIODS_PER_YEAR: Final = 52


@dataclass(frozen=True)
class WeeklyPanel:
    """Weekly decision grid over every currency the ECB has ever quoted.

    Attributes:
        currencies: ISO codes, sorted.
        decision_dates: Last fixing date of each ISO week.
        decision_available: When each decision date's fixing became knowable.
        close: Rate at each decision date, ``nan`` where not quoted. Shape
            ``(weeks, currencies)``.
        same_bar: Return of the week ending at each decision date.
        next_bar: Return from the fixing after decision ``t`` to the fixing
            after decision ``t + 1``, marked at the last available quote when a
            currency stops being quoted mid-period.
        quoted: Whether each currency is quoted at each decision date.
        survivors: Whether each currency is still quoted on the final date.
        last_quote: Each currency's last observation date.
    """

    currencies: tuple[str, ...]
    decision_dates: tuple[datetime, ...]
    decision_available: tuple[datetime, ...]
    close: FloatArray
    same_bar: FloatArray
    next_bar: FloatArray
    quoted: BoolArray
    survivors: BoolArray
    last_quote: tuple[datetime, ...]

    @property
    def weeks(self) -> int:
        """Return the number of weekly decisions.

        Returns:
            Row count of every array.
        """
        return len(self.decision_dates)


def load_text(cache: Path) -> str:
    """Return the ECB historical CSV, fetching it once if the cache is absent.

    Args:
        cache: Where the extracted CSV is kept between runs.

    Returns:
        The CSV text.
    """
    if not cache.exists():
        fetcher = ecb.UrllibFetcher(
            user_agent="qrp-research/0.1 (M-FYP.1 bias ablation)"
        )
        response = fetcher.get(ecb.HISTORICAL_URL)
        text = ecb.read_historical_csv(ecb.require_zip_shape(response))
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(text, encoding="utf-8")
    return cache.read_text(encoding="utf-8")


def daily_matrix(text: str) -> tuple[tuple[datetime, ...], tuple[str, ...], FloatArray]:
    """Parse the CSV through the platform adapter into a dates x currencies matrix.

    Args:
        text: The ECB historical CSV.

    Returns:
        Fixing dates (ascending), currency codes (sorted) and the rate matrix,
        ``nan`` where a currency was not quoted.
    """
    long = ecb.parse_reference_rates(text)
    wide = long.pivot(on="currency", index="date", values="rate").sort("date")
    currencies = tuple(sorted(c for c in wide.columns if c != "date"))
    dates = tuple(wide["date"].to_list())
    matrix = (
        wide.select([pl.col(c).cast(pl.Float64) for c in currencies])
        .to_numpy()
        .astype(np.float64)
    )
    return dates, currencies, matrix


def _carry_forward(matrix: FloatArray) -> FloatArray:
    """Fill each gap with the last observed value, leaving leading gaps empty.

    Args:
        matrix: Dates x currencies.

    Returns:
        A copy with interior and trailing gaps carried forward.
    """
    filled = matrix.copy()
    for row in range(1, filled.shape[0]):
        gap = np.isnan(filled[row])
        filled[row, gap] = filled[row - 1, gap]
    return filled


def weekly_panel(text: str) -> WeeklyPanel:
    """Build the weekly decision panel from the daily fixings.

    Args:
        text: The ECB historical CSV.

    Returns:
        The panel.
    """
    dates, currencies, daily = daily_matrix(text)
    marked = _carry_forward(daily)
    observed = ~np.isnan(daily)
    last_index = [
        int(np.flatnonzero(observed[:, c]).max()) for c in range(len(currencies))
    ]

    weeks: dict[tuple[int, int], int] = {}
    for index, stamp in enumerate(dates):
        iso = stamp.isocalendar()
        weeks[(iso.year, iso.week)] = index
    decision_rows = sorted(weeks.values())
    # The last decision needs a following fixing to enter at and another to exit at.
    decision_rows = [row for row in decision_rows if row + 1 < len(dates)]

    count = len(decision_rows)
    width = len(currencies)
    close = daily[decision_rows].copy()
    quoted = observed[decision_rows].copy()
    same_bar = np.full((count, width), np.nan)
    next_bar = np.full((count, width), np.nan)
    for t in range(count):
        if t > 0:
            start, end = daily[decision_rows[t - 1]], daily[decision_rows[t]]
            same_bar[t] = start / end - 1.0
        if t + 1 < count:
            entry, exit_ = decision_rows[t] + 1, decision_rows[t + 1] + 1
            start = daily[entry]
            end = marked[exit_]
            next_bar[t] = start / end - 1.0
    final = len(dates) - 1
    return WeeklyPanel(
        currencies=currencies,
        decision_dates=tuple(dates[row] for row in decision_rows),
        decision_available=tuple(ecb.available_at(dates[row]) for row in decision_rows),
        close=close,
        same_bar=same_bar,
        next_bar=next_bar,
        quoted=quoted,
        survivors=np.array([last_index[c] == final for c in range(width)]),
        last_quote=tuple(dates[index] for index in last_index),
    )


def universe_mask(panel: WeeklyPanel, *, point_in_time: bool) -> BoolArray:
    """Return which currencies may be traded at each decision.

    Args:
        panel: The weekly panel.
        point_in_time: ``True`` for every currency quoted at that decision,
            including ones later discontinued. ``False`` reproduces the
            survivorship shortcut: only currencies still quoted at the end of the
            sample, and only while they are quoted.

    Returns:
        A ``(weeks, currencies)`` mask.
    """
    if point_in_time:
        return panel.quoted.copy()
    mask: BoolArray = panel.quoted & panel.survivors[np.newaxis, :]
    return mask
