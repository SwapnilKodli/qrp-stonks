"""Redundancy reporting — makes overlap visible, and stops there.

`skill.md` §7 is blunt about why this exists: indicators are **measurements, not
strategies**, and most are deterministic transforms of the same price series
carrying little information independent of one another. A store that makes
adding features cheap will accumulate twenty variations on one idea unless the
overlap is put in front of somebody.

**Reporting only. Nothing is pruned.** Which of two correlated features to keep
is a research decision — it depends on economic rationale, on which survives
validation, on which is cheaper to compute — and none of those is knowable here.
A store that silently dropped a feature would be making a research decision by
omission, and the researcher would never learn it had been made.

A high correlation is also not automatically a defect. Two features may be
near-identical in a calm regime and diverge in the one that matters; the report
says *what is true of this sample*, not *what to do about it*.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

import polars as pl

from qrp.core.exceptions import InvariantViolationError
from qrp.features.parity import FEATURE_COLUMN, VALUE_COLUMN

#: Columns of the redundancy report.
REPORT_COLUMNS: Final = ("left", "right", "correlation", "overlap")

#: Correlations at or above this are surfaced as notable. A reporting threshold,
#: not an action threshold: nothing is dropped at any value.
DEFAULT_NOTABLE_CORRELATION: Final = 0.95

#: Fewer overlapping observations than this and a correlation is not reported at
#: all. Two points always correlate perfectly; three nearly always do. Reporting
#: such a pair as redundant would be a false positive dressed up as a
#: measurement.
MIN_OVERLAP: Final = 30


@dataclass(frozen=True, slots=True)
class RedundancyPair:
    """One pair of features and their measured overlap.

    Attributes:
        left: The alphabetically earlier feature key.
        right: The later feature key.
        correlation: Pearson correlation over rows where both are non-null.
        overlap: How many rows that was.
    """

    left: str
    right: str
    correlation: float
    overlap: int


def correlation_report(
    features: pl.DataFrame, *, min_overlap: int = MIN_OVERLAP
) -> pl.DataFrame:
    """Compute pairwise correlation across every feature in a frame.

    Args:
        features: A long frame of ``feature``, ``value`` and a row key, as
            produced by :class:`~qrp.features.store.FeatureStore`.
        min_overlap: Pairs with fewer jointly-observed rows are omitted rather
            than reported on thin evidence.

    Returns:
        A frame of :data:`REPORT_COLUMNS`, sorted by descending absolute
        correlation so the most redundant pair is the first thing read.

    Raises:
        InvariantViolationError: If the frame lacks the expected columns.
    """
    for column in (FEATURE_COLUMN, VALUE_COLUMN):
        if column not in features.columns:
            raise InvariantViolationError(
                f"redundancy report needs a {column!r} column; got "
                f"{sorted(features.columns)}"
            )

    wide = _widen(features)
    names = [c for c in wide.columns if c != "_row"]

    pairs: list[RedundancyPair] = []
    for index, left in enumerate(names):
        for right in names[index + 1 :]:
            both = wide.select([left, right]).drop_nulls()
            if both.height < min_overlap:
                continue
            value = both.select(pl.corr(left, right)).item()
            # Both null AND NaN must be skipped. A constant column has zero
            # variance, so Pearson's denominator is zero and Polars returns
            # **NaN** rather than null — a distinction found by test, not by
            # reading the docs. Admitting it would put NaN in the report, and a
            # NaN correlation reads as a measurement when nothing was measured.
            # Reporting 0.0 instead would be worse still: it asserts
            # independence that was never established.
            if value is None or math.isnan(value):
                continue
            pairs.append(RedundancyPair(left, right, float(value), both.height))

    pairs.sort(key=lambda p: abs(p.correlation), reverse=True)
    return _report_frame(pairs)


def notable_pairs(
    report: pl.DataFrame, *, threshold: float = DEFAULT_NOTABLE_CORRELATION
) -> pl.DataFrame:
    """Return the pairs whose absolute correlation reaches a threshold.

    A filter over the report, for a caller that wants the short list. It still
    drops nothing from the store — the returned frame is a view of what was
    measured, and acting on it remains a research decision.

    Args:
        report: A report from :func:`correlation_report`.
        threshold: Absolute correlation at or above which a pair is notable.

    Returns:
        The filtered report.
    """
    return report.filter(pl.col("correlation").abs() >= threshold)


def _widen(features: pl.DataFrame) -> pl.DataFrame:
    """Pivot a long feature frame to one column per feature.

    Rows are aligned by position within each feature, which is correct because
    every feature in a single store call is computed over the same input frame
    and therefore the same rows in the same order.

    Args:
        features: The long frame.

    Returns:
        A wide frame, one column per feature key plus a ``_row`` ordinal.
    """
    columns: dict[str, pl.Series] = {}
    for key in sorted(set(features[FEATURE_COLUMN].to_list())):
        values = features.filter(pl.col(FEATURE_COLUMN) == key)[VALUE_COLUMN]
        columns[key] = values.cast(pl.Float64).rename(key)

    if not columns:
        return pl.DataFrame({"_row": pl.Series("_row", [], dtype=pl.Int64)})

    height = min(series.len() for series in columns.values())
    trimmed = {name: series.head(height) for name, series in columns.items()}
    trimmed["_row"] = pl.Series("_row", range(height))
    return pl.DataFrame(trimmed)


def _report_frame(pairs: list[RedundancyPair]) -> pl.DataFrame:
    """Build the report frame, preserving schema when empty.

    Args:
        pairs: The measured pairs.

    Returns:
        The report.
    """
    schema: dict[str, pl.DataType] = {
        "left": pl.String(),
        "right": pl.String(),
        "correlation": pl.Float64(),
        "overlap": pl.Int64(),
    }
    if not pairs:
        return pl.DataFrame(schema=schema)
    return pl.DataFrame(
        {
            "left": [p.left for p in pairs],
            "right": [p.right for p in pairs],
            "correlation": [p.correlation for p in pairs],
            "overlap": [p.overlap for p in pairs],
        },
        schema=schema,
    )
