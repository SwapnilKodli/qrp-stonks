"""Cleaning annotations: what a rule observed, never what it changed.

`skill.md` §15 requires immutable raw data; `ARCHITECTURE.md` §6.3 requires that
corrections are new rows, never updates. Cleaning obeys the same law as corporate
actions in 2.1: the raw series is never touched, and every decision is a
**versioned, timestamped annotation applied at read time**.

Why destructive cleaning is not merely untidy:

- **Unauditable.** Once a value is overwritten you cannot reconstruct what the
  feed actually said, so "was this a real move or a bad tick?" becomes
  unanswerable.
- **Irreproducible.** A rerun under a newer rule silently changes history, and a
  backtest validated last quarter no longer reproduces (`skill.md` §11).
- **A leakage vector.** A rule derived from later data and applied retroactively
  is look-ahead wearing a maintenance costume.

Each annotation carries the full bitemporal triple, so an annotation created
after a decision instant cannot reach back into a read as-of that instant.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import polars as pl

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.data.validation.result import Severity

#: Columns an annotation frame carries in storage.
ANNOTATION_COLUMNS: Final = (
    "rule_id",
    "rule_version",
    "parameters",
    "symbol",
    "target_event_ts",
    "severity",
    "detail",
    "event_ts",
    "available_ts",
    "tx_ts",
)

#: Column added to a frame when annotations are applied at read time.
FLAG_COLUMN: Final = "cleaning_flags"


@dataclass(frozen=True, slots=True, kw_only=True)
class CleaningAnnotation:
    """One rule's observation about one row, stored as a versioned fact.

    Attributes:
        rule_id: Stable identifier of the rule that fired.
        rule_version: Version of that rule. Bumped when its logic changes, so a
            historical annotation stays attributable to the logic that produced
            it rather than to whatever the rule means today.
        parameters: Canonical rendering of the parameters in force, so an
            annotation can be reproduced exactly.
        symbol: Instrument the annotated row belongs to.
        target_event_ts: Valid time of the row being annotated.
        severity: ``REVIEW`` for anything a human should look at. An outlier rule
            never emits ``ERROR``: financial returns are fat-tailed and a genuine
            ten-sigma move is a real event, not a fault (`skill.md` §3).
        detail: Human-readable description of what was observed.
        event_ts: When the observation became true — the annotated row's instant.
        available_ts: When the platform could first have known this annotation,
            i.e. when the rule ran against knowable data.
        tx_ts: When the annotation was recorded.

    Raises:
        InvariantViolationError: If a timestamp is naive, or the rule identity is
            empty.
    """

    rule_id: str
    rule_version: int
    parameters: str
    symbol: str
    target_event_ts: Timestamp
    severity: Severity
    detail: str
    event_ts: Timestamp
    available_ts: Timestamp
    tx_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate rule identity and every timestamp."""
        if not self.rule_id.strip():
            raise InvariantViolationError(
                "rule_id is mandatory: an annotation that cannot name the rule "
                "that produced it cannot be reviewed or reproduced"
            )
        if self.rule_version < 1:
            raise InvariantViolationError(
                f"rule_version must be positive; got {self.rule_version}"
            )
        for name in ("target_event_ts", "event_ts", "available_ts", "tx_ts"):
            require_utc(getattr(self, name), name)


def annotations_to_frame(annotations: Sequence[CleaningAnnotation]) -> pl.DataFrame:
    """Render annotations as a storable frame.

    Args:
        annotations: The annotations to render. May be empty.

    Returns:
        A frame carrying :data:`ANNOTATION_COLUMNS` with UTC temporal columns.
        An empty input yields an empty frame with the correct schema, so the
        storage layer's checks behave identically either way.
    """
    if not annotations:
        return _empty_annotation_frame()
    return pl.DataFrame(
        [
            {
                "rule_id": a.rule_id,
                "rule_version": a.rule_version,
                "parameters": a.parameters,
                "symbol": a.symbol,
                "target_event_ts": a.target_event_ts,
                "severity": a.severity.value,
                "detail": a.detail,
                "event_ts": a.event_ts,
                "available_ts": a.available_ts,
                "tx_ts": a.tx_ts,
            }
            for a in annotations
        ]
    )


def _empty_annotation_frame() -> pl.DataFrame:
    """Return an empty annotation frame with the canonical schema.

    Returns:
        An empty frame typed so downstream filters and joins behave as usual.
    """
    utc = pl.Datetime(time_unit="us", time_zone="UTC")
    return pl.DataFrame(
        schema={
            "rule_id": pl.String,
            "rule_version": pl.Int64,
            "parameters": pl.String,
            "symbol": pl.String,
            "target_event_ts": utc,
            "severity": pl.String,
            "detail": pl.String,
            "event_ts": utc,
            "available_ts": utc,
            "tx_ts": utc,
        }
    )


def apply_annotations(bars: pl.DataFrame, annotations: pl.DataFrame) -> pl.DataFrame:
    """Attach annotation flags to bars without altering any raw value.

    The read-time application, mirroring how 2.1 applies corporate-action factors:
    the stored series is untouched and the flags are computed on the way out. An
    annotation the caller could not have known at their ``asof`` never reaches
    this function, because the store filtered it on knowability first.

    Args:
        bars: Raw bars, already narrowed to what was knowable.
        annotations: Annotations, already narrowed to what was knowable.

    Returns:
        A new frame with a :data:`FLAG_COLUMN` listing the rule ids that fired for
        each row. Every original column and value is preserved unchanged.
    """
    if bars.is_empty():
        return bars.with_columns(pl.Series(FLAG_COLUMN, [], dtype=pl.List(pl.String)))

    if annotations.is_empty():
        return bars.with_columns(
            pl.lit([], dtype=pl.List(pl.String)).alias(FLAG_COLUMN)
        )

    # Sorted so the flag list is deterministic regardless of the order annotations
    # were produced, stored, or read back in.
    grouped = (
        annotations.sort(["symbol", "target_event_ts", "rule_id"])
        .group_by(["symbol", "target_event_ts"])
        .agg(pl.col("rule_id").alias(FLAG_COLUMN))
    )
    joined = bars.join(
        grouped,
        left_on=["symbol", "event_ts"],
        right_on=["symbol", "target_event_ts"],
        how="left",
    )
    return joined.with_columns(pl.col(FLAG_COLUMN).fill_null([]).alias(FLAG_COLUMN))
