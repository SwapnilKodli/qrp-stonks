"""Causal transforms: information bars, fractional differentiation, rolling stats.

Every transform here is **pure and deterministic** — identical inputs give
identical outputs, in this process and any other. None reads a wall clock; time
enters the platform through the injected ``Clock`` (`ARCHITECTURE.md` §4.6) and
never through ``datetime.now()``.

Every transform is **causal**: no window extends past the row it transforms.
Where a window is deliberately shifted one row off the present, that is stated
and is a different guarantee from causality — see :mod:`.rolling`.
"""

from qrp.features.transforms.bars import BAR_COLUMNS, BarKind, build_bars
from qrp.features.transforms.fracdiff import (
    DEFAULT_WEIGHT_THRESHOLD,
    frac_diff,
    frac_diff_expr,
    memory_retained,
    select_order,
    weights,
)
from qrp.features.transforms.rolling import (
    log_return,
    rolling_mean,
    rolling_std,
    rolling_zscore,
    trailing_mean_excluding_current,
    trailing_std_excluding_current,
)

__all__ = [
    "BAR_COLUMNS",
    "DEFAULT_WEIGHT_THRESHOLD",
    "BarKind",
    "build_bars",
    "frac_diff",
    "frac_diff_expr",
    "log_return",
    "memory_retained",
    "rolling_mean",
    "rolling_std",
    "rolling_zscore",
    "select_order",
    "trailing_mean_excluding_current",
    "trailing_std_excluding_current",
    "weights",
]
