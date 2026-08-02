"""Causal cleaning rules.

Every rule here is a **pure function of data knowable at the point of
application**. That is not a style preference — a rule fitted on the whole history
and applied retroactively is look-ahead in a different costume (`skill.md` §8,
§11). A trailing-window rule that has seen tomorrow's prices will flag exactly the
bars that turned out to matter.

The causality argument for each rule is stated in its docstring, because it is the
part a reviewer must check and the part that is invisible in the code.

Rules **flag**; they never assert error and never delete. `skill.md` §3 is
explicit that financial returns are fat-tailed: a ten-sigma move is a genuine
event far more often than it is a fault, and a pipeline that deletes its tails has
removed precisely the observations that determine risk of ruin.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Protocol

import polars as pl

from qrp.core.event import Timestamp
from qrp.data.cleaning.annotations import CleaningAnnotation
from qrp.data.validation.leakage import AVAILABLE_TS_COLUMN
from qrp.data.validation.result import Severity

#: Symbol column every rule scopes its work by.
SYMBOL_COLUMN: Final = "symbol"

#: Valid-time column every rule keys its annotations on.
EVENT_TS_COLUMN: Final = "event_ts"

__all__ = [
    "AVAILABLE_TS_COLUMN",
    "EVENT_TS_COLUMN",
    "SYMBOL_COLUMN",
    "CleaningRule",
    "DuplicateEventRule",
    "TrailingDeviationRule",
]


class CleaningRule(Protocol):
    """A causal, deterministic observation over a frame of knowable rows."""

    @property
    def rule_id(self) -> str:
        """Stable identifier, recorded on every annotation this rule produces."""
        ...

    @property
    def rule_version(self) -> int:
        """Version of this rule's logic, bumped whenever behaviour changes."""
        ...

    def apply(self, frame: pl.DataFrame, tx_ts: Timestamp) -> list[CleaningAnnotation]:
        """Observe a frame and return annotations.

        Args:
            frame: Rows already narrowed to what was knowable.
            tx_ts: When this cleaning run is being recorded, from the injected
                Clock. Never read from the wall clock inside a rule.

        Returns:
            Zero or more annotations. Never a modified frame.
        """
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class DuplicateEventRule:
    """Flags rows sharing a ``(symbol, event_ts)`` with another row.

    **Causality:** the rule compares rows *within the frame it is given*, and that
    frame has already been narrowed to what was knowable at the decision instant.
    It uses no value from outside that set and no parameter fitted elsewhere, so
    it can be applied at any point in history and give the same answer.

    Duplicates are flagged, never dropped. Two rows for one instant may be a feed
    fault or a genuine restatement, and the bitemporal store can hold both; the
    caller decides.
    """

    rule_id: str = "duplicate_event"
    rule_version: int = 1

    def apply(self, frame: pl.DataFrame, tx_ts: Timestamp) -> list[CleaningAnnotation]:
        """Flag every row that shares its ``(symbol, event_ts)`` with another.

        Args:
            frame: Rows already narrowed to what was knowable.
            tx_ts: Recording instant from the injected Clock.

        Returns:
            One annotation per duplicated row group member.
        """
        if not _has_keys(frame):
            return []
        duplicated = (
            frame.group_by([SYMBOL_COLUMN, EVENT_TS_COLUMN])
            .agg(
                pl.len().alias("_count"),
                pl.col(AVAILABLE_TS_COLUMN).max().alias("_available"),
            )
            .filter(pl.col("_count") > 1)
            .sort([SYMBOL_COLUMN, EVENT_TS_COLUMN])
        )
        return [
            CleaningAnnotation(
                rule_id=self.rule_id,
                rule_version=self.rule_version,
                parameters="{}",
                symbol=str(row[SYMBOL_COLUMN]),
                target_event_ts=row[EVENT_TS_COLUMN],
                severity=Severity.REVIEW,
                detail=(
                    f"{row['_count']} rows share event_ts "
                    f"{row[EVENT_TS_COLUMN].isoformat()}; may be a restatement"
                ),
                event_ts=row[EVENT_TS_COLUMN],
                available_ts=row["_available"],
                tx_ts=tx_ts,
            )
            for row in duplicated.iter_rows(named=True)
        ]


@dataclass(frozen=True, slots=True, kw_only=True)
class TrailingDeviationRule:
    """Flags a price that deviates sharply from its own trailing history.

    **Causality — the argument that matters:** the comparison band is a rolling
    median over the ``window`` bars **strictly preceding** each row, within that
    row's own symbol. Polars' ``rolling_median`` over a sorted frame reads only
    earlier rows, and the result is shifted by one so the row under test never
    contributes to the band that judges it. A bar is therefore assessed using only
    prices that had already printed when it arrived.

    The fitted parameter — the trailing median — is not global. It is recomputed
    per row from prior rows, so it carries the same knowability as the newest bar
    that fed it. That is why the emitted annotation's ``available_ts`` is the
    annotated row's own ``available_ts``: the rule could have fired the moment
    that row became knowable, and not before.

    **Flags, never corrects.** A large deviation is evidence, not a verdict.
    Financial returns are fat-tailed (`skill.md` §3), so the severity is always
    ``REVIEW``.

    Attributes:
        window: Number of preceding bars in the trailing band.
        threshold: Relative deviation from the trailing median above which a row
            is flagged. Supplied from settings, never hardcoded at a call site.
        price_column: Column assessed.
    """

    window: int
    threshold: Decimal
    price_column: str = "close"
    rule_id: str = "trailing_deviation"
    rule_version: int = 1

    def apply(self, frame: pl.DataFrame, tx_ts: Timestamp) -> list[CleaningAnnotation]:
        """Flag rows deviating from their trailing median beyond the threshold.

        Args:
            frame: Rows already narrowed to what was knowable.
            tx_ts: Recording instant from the injected Clock.

        Returns:
            One annotation per flagged row.
        """
        if not _has_keys(frame) or self.price_column not in frame.columns:
            return []
        if frame.height <= self.window:
            return []

        assessed = (
            frame.sort([SYMBOL_COLUMN, EVENT_TS_COLUMN])
            .with_columns(
                # shift(1) is the causality guarantee: the band excludes the row
                # it judges, so no bar helps decide whether it is itself an outlier.
                pl.col(self.price_column)
                .shift(1)
                .rolling_median(window_size=self.window)
                .over(SYMBOL_COLUMN)
                .alias("_band")
            )
            .filter(pl.col("_band").is_not_null() & (pl.col("_band") != 0))
            .with_columns(
                (
                    (pl.col(self.price_column) - pl.col("_band")).abs()
                    / pl.col("_band")
                ).alias("_deviation")
            )
            .filter(pl.col("_deviation") > float(self.threshold))
        )
        return [
            CleaningAnnotation(
                rule_id=self.rule_id,
                rule_version=self.rule_version,
                parameters=self._parameters(),
                symbol=str(row[SYMBOL_COLUMN]),
                target_event_ts=row[EVENT_TS_COLUMN],
                severity=Severity.REVIEW,
                detail=(
                    f"{self.price_column}={row[self.price_column]} deviates "
                    f"{row['_deviation']:.4f} from its trailing median "
                    f"{row['_band']}; flagged for review, not corrected — a large "
                    f"move is often a real event (skill.md 3)"
                ),
                event_ts=row[EVENT_TS_COLUMN],
                available_ts=row[AVAILABLE_TS_COLUMN],
                tx_ts=tx_ts,
            )
            for row in assessed.iter_rows(named=True)
        ]

    def _parameters(self) -> str:
        """Render the rule's parameters canonically for reproduction.

        Returns:
            A stable string recording the window, threshold and column.
        """
        return (
            f'{{"window":{self.window},"threshold":"{self.threshold}",'
            f'"price_column":"{self.price_column}"}}'
        )


def _has_keys(frame: pl.DataFrame) -> bool:
    """Report whether a frame carries the columns every rule needs.

    Args:
        frame: The frame to inspect.

    Returns:
        ``True`` if symbol, event-time and knowability columns are all present.
    """
    return all(
        column in frame.columns
        for column in (SYMBOL_COLUMN, EVENT_TS_COLUMN, AVAILABLE_TS_COLUMN)
    )
