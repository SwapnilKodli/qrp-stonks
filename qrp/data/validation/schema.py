"""Schema, range and monotonicity validation.

The gatekeeper between ingestion and features (ARCHITECTURE.md 4.5). Every check
appends a :class:`~qrp.data.validation.result.Violation` rather than raising, so
one pass reports everything wrong with a frame.

**OHLC ordering is not re-derived here.** ``qrp.core.Bar`` already owns the
invariant ``low <= open, close <= high``; duplicating it in a second place is how
two definitions of "valid" drift apart. This module checks the same relation
against the same rule, and the docstring says so, but `core` remains where the
domain meaning lives.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final

import polars as pl

from qrp.core.event import Timestamp
from qrp.data.validation.leakage import AVAILABLE_TS_COLUMN
from qrp.data.validation.result import Severity, ValidationResult, Violation

#: Price columns whose ordering `core.Bar` constrains.
OHLC_COLUMNS: Final = ("open", "high", "low", "close")


@dataclass(frozen=True, slots=True, kw_only=True)
class DataContract:
    """What a frame must look like to be admitted.

    Satisfies the ``DataContract`` payload marker in
    :mod:`qrp.core.ports._payloads`.

    Attributes:
        required_columns: Columns that must be present.
        symbol_column: Column identifying the instrument, used to scope
            monotonicity and duplicate checks per symbol.
        event_ts_column: Column carrying valid time.
        price_columns: Columns that must be finite and non-negative.
        volume_column: Column that must be non-negative, if present.
        require_monotonic_event_time: Whether event time must be non-decreasing
            within each symbol.
    """

    required_columns: tuple[str, ...]
    symbol_column: str
    event_ts_column: str
    price_columns: tuple[str, ...] = field(default=())
    volume_column: str | None = None
    require_monotonic_event_time: bool = True


def check_required_columns(
    frame: pl.DataFrame, contract: DataContract
) -> list[Violation]:
    """Report any contractually required column that is absent.

    Args:
        frame: The frame to check.
        contract: The expected shape.

    Returns:
        One violation naming every missing column, or an empty list.
    """
    missing = [c for c in contract.required_columns if c not in frame.columns]
    if not missing:
        return []
    return [
        Violation(
            check="schema.missing_columns",
            severity=Severity.ERROR,
            message=f"required columns absent: {missing}",
        )
    ]


def check_temporal_columns_are_utc(frame: pl.DataFrame) -> list[Violation]:
    """Report temporal columns that are naive rather than UTC-aware.

    Milestone 2.1 found the pandas storage round trip silently dropping
    timezones, so nothing is assumed about a frame's dtypes.

    Args:
        frame: The frame to check.

    Returns:
        A violation per naive temporal column.
    """
    return [
        Violation(
            check="schema.naive_timestamp",
            severity=Severity.ERROR,
            message=(
                f"{name} is timezone-naive; a naive timestamp has no defined "
                f"instant, so event ordering and the leakage guard are undefined"
            ),
            column=name,
        )
        for name, dtype in frame.schema.items()
        if isinstance(dtype, pl.Datetime) and dtype.time_zone is None
    ]


def check_prices_are_finite(
    frame: pl.DataFrame, contract: DataContract
) -> list[Violation]:
    """Report null, NaN or infinite values in price columns.

    Args:
        frame: The frame to check.
        contract: Names the price columns.

    Returns:
        A violation per offending column.
    """
    violations: list[Violation] = []
    for column in contract.price_columns:
        if column not in frame.columns:
            continue
        series = frame[column]
        offending = int(series.is_null().sum())
        if series.dtype.is_float():
            offending += int(series.is_nan().fill_null(value=False).sum())
            offending += int(series.is_infinite().fill_null(value=False).sum())
        if offending:
            violations.append(
                Violation(
                    check="range.non_finite_price",
                    severity=Severity.ERROR,
                    message=f"{offending} non-finite or null value(s) in {column}",
                    column=column,
                    row_count=offending,
                )
            )
    return violations


def check_ohlc_ordering(frame: pl.DataFrame) -> list[Violation]:
    """Report bars where ``low <= open, close <= high`` does not hold.

    The same relation ``qrp.core.Bar`` enforces on a single bar, applied
    column-wise to a frame. `core` remains the definition; this is its
    vectorised application.

    Args:
        frame: The frame to check.

    Returns:
        A violation if any row breaks the ordering.
    """
    if not all(column in frame.columns for column in OHLC_COLUMNS):
        return []
    broken = frame.filter(
        (pl.col("low") > pl.col("high"))
        | (pl.col("open") < pl.col("low"))
        | (pl.col("open") > pl.col("high"))
        | (pl.col("close") < pl.col("low"))
        | (pl.col("close") > pl.col("high"))
    )
    if not broken.height:
        return []
    return [
        Violation(
            check="range.ohlc_ordering",
            severity=Severity.ERROR,
            message=(
                f"{broken.height} bar(s) break low <= open, close <= high, the "
                f"invariant qrp.core.Bar enforces"
            ),
            row_count=broken.height,
        )
    ]


def check_volume_non_negative(
    frame: pl.DataFrame, contract: DataContract
) -> list[Violation]:
    """Report negative volume.

    Args:
        frame: The frame to check.
        contract: Names the volume column.

    Returns:
        A violation if any row has negative volume.
    """
    column = contract.volume_column
    if column is None or column not in frame.columns:
        return []
    offending = frame.filter(pl.col(column) < 0).height
    if not offending:
        return []
    return [
        Violation(
            check="range.negative_volume",
            severity=Severity.ERROR,
            message=f"{offending} row(s) have negative {column}",
            column=column,
            row_count=offending,
        )
    ]


def check_event_time_monotonic(
    frame: pl.DataFrame, contract: DataContract
) -> list[Violation]:
    """Report event time going backwards within a symbol.

    Args:
        frame: The frame to check.
        contract: Names the symbol and event-time columns.

    Returns:
        A violation if any symbol's event time decreases.
    """
    if not contract.require_monotonic_event_time:
        return []
    if not _has_columns(frame, (contract.symbol_column, contract.event_ts_column)):
        return []

    regressions = (
        frame.sort([contract.symbol_column])
        .with_columns(
            pl.col(contract.event_ts_column)
            .diff()
            .over(contract.symbol_column)
            .alias("_delta")
        )
        .filter(pl.col("_delta") < 0)
    )
    if not regressions.height:
        return []
    return [
        Violation(
            check="time.non_monotonic_event_ts",
            severity=Severity.ERROR,
            message=(
                f"{regressions.height} row(s) move event time backwards within a "
                f"symbol; the platform runs on a single monotonic event clock"
            ),
            column=contract.event_ts_column,
            row_count=regressions.height,
        )
    ]


def check_duplicate_events(
    frame: pl.DataFrame, contract: DataContract
) -> list[Violation]:
    """Report duplicate ``(symbol, event_ts)`` pairs.

    **Detected and reported, never silently deduplicated.** Two rows for the same
    instant may be a feed fault or a genuine restatement, and the store's
    bitemporal model can hold both; deciding for the caller would discard
    information the caller may need.

    Args:
        frame: The frame to check.
        contract: Names the symbol and event-time columns.

    Returns:
        A violation if duplicates exist.
    """
    if not _has_columns(frame, (contract.symbol_column, contract.event_ts_column)):
        return []
    keys = [contract.symbol_column, contract.event_ts_column]
    duplicated = frame.height - frame.unique(subset=keys).height
    if not duplicated:
        return []
    return [
        Violation(
            check="time.duplicate_event",
            severity=Severity.REVIEW,
            message=(
                f"{duplicated} duplicate (symbol, event_ts) row(s); reported "
                f"rather than deduplicated, since a duplicate may be a genuine "
                f"restatement the bitemporal store can hold"
            ),
            row_count=duplicated,
        )
    ]


def _has_columns(frame: pl.DataFrame, columns: tuple[str, ...]) -> bool:
    """Report whether every named column is present.

    Args:
        frame: The frame to inspect.
        columns: Column names required.

    Returns:
        ``True`` if all are present.
    """
    return all(column in frame.columns for column in columns)


def bars_contract() -> DataContract:
    """Return the contract a price-bar frame must satisfy.

    Returns:
        The standard OHLCV bar contract.
    """
    return DataContract(
        required_columns=("event_ts", AVAILABLE_TS_COLUMN, "tx_ts", "symbol", "close"),
        symbol_column="symbol",
        event_ts_column="event_ts",
        price_columns=OHLC_COLUMNS,
        volume_column="volume",
    )


def validate_structure(
    frame: pl.DataFrame, contract: DataContract, asof: Timestamp
) -> ValidationResult:
    """Run every structural check and return all violations.

    ``asof`` is accepted so this shares the port's signature shape and so a
    future check can be as-of dependent; the leakage checks themselves live in
    :mod:`qrp.data.validation.leakage`.

    Args:
        frame: The frame to validate.
        contract: The expected shape.
        asof: The decision instant. Mandatory; no default.

    Returns:
        Every violation found, in check order.
    """
    del asof
    violations = [
        *check_required_columns(frame, contract),
        *check_temporal_columns_are_utc(frame),
        *check_prices_are_finite(frame, contract),
        *check_ohlc_ordering(frame),
        *check_volume_non_negative(frame, contract),
        *check_event_time_monotonic(frame, contract),
        *check_duplicate_events(frame, contract),
    ]
    return ValidationResult.of(violations)
