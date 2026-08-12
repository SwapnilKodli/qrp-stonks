"""Schema, range, freshness, and leakage guards at the ingestion boundary.

The Validation / Leakage Guard stage of the canonical pipeline
(ARCHITECTURE.md §5): Market Data → Cleaning → **Validation** → Storage.

The knowability guard **used to live here** and moved to :mod:`qrp.knowability`
at ROADMAP.md P2.5, implementing ratified ADR-0013 Option B: contract 9 made it
unreachable from the learning plane while it sat inside ``qrp.data``.

**It is deliberately not re-exported from this package.** One guard, one import
path. Seven implementations of a knowability check are seven chances to get it
silently wrong, and two import paths for one function is how the second one
arrives.

Validation **reports**; it does not decide. Every check appends a
:class:`~qrp.data.validation.result.Violation` and the caller chooses whether to
reject the batch, annotate it, or escalate.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

import polars as pl

from qrp.core.event import Timestamp
from qrp.data.validation.freshness import check_freshness
from qrp.data.validation.result import Severity, ValidationResult, Violation
from qrp.data.validation.schema import (
    OHLC_COLUMNS,
    DataContract,
    bars_contract,
    check_duplicate_events,
    check_event_time_monotonic,
    check_ohlc_ordering,
    check_prices_are_finite,
    check_required_columns,
    check_temporal_columns_are_utc,
    check_volume_non_negative,
    validate_structure,
)

# NOT re-exported. `qrp.knowability` owns the guard and is the ONLY importable
# home for it; this module imports the column name because its own
# `_leakage_violations` reports on that column. Re-exporting the guard here would
# give one function two import paths, which is how a second implementation
# eventually appears -- the failure ADR-0013 exists to prevent.
from qrp.knowability import AVAILABLE_TS_COLUMN


@dataclass(frozen=True, slots=True, kw_only=True)
class FrameValidator:
    """The :class:`~qrp.core.ports.data.DataValidationPort` implementation.

    Runs the structural checks, the freshness check, and the read-time leakage
    check, and returns every violation from all three in one result.

    Attributes:
        max_staleness: Freshness tolerance, supplied from settings. Never a
            literal: a daily-bar pipeline and a minute-bar pipeline disagree about
            what "stale" means.
    """

    max_staleness: timedelta

    def validate(
        self, frame: pl.DataFrame, contract: DataContract, asof: Timestamp
    ) -> ValidationResult:
        """Validate a frame against its contract at a decision instant.

        Args:
            frame: The frame to validate.
            contract: Schema, range and monotonicity expectations.
            asof: Decision instant. Mandatory and without a default: the leakage
                check rejects any row whose ``available_ts`` exceeds it.

        Returns:
            Every violation found — structural, freshness and leakage — rather
            than the first.
        """
        violations = list(validate_structure(frame, contract, asof).violations)
        violations.extend(check_freshness(frame, asof, self.max_staleness).violations)
        violations.extend(self._leakage_violations(frame, asof))
        return ValidationResult.of(violations)

    def _leakage_violations(
        self, frame: pl.DataFrame, asof: Timestamp
    ) -> list[Violation]:
        """Report rows that were not knowable at the decision instant.

        Reported rather than raised so one pass returns the whole picture; a
        caller that wants a hard stop calls
        :func:`~qrp.knowability.assert_knowable_at` directly.

        Args:
            frame: The frame to check.
            asof: The decision instant.

        Returns:
            A leakage violation, or an empty list.
        """
        if AVAILABLE_TS_COLUMN not in frame.columns:
            return []
        unknowable = frame.filter(pl.col(AVAILABLE_TS_COLUMN) > asof).height
        if not unknowable:
            return []
        return [
            Violation(
                check="leakage.unknowable_row",
                severity=Severity.ERROR,
                message=(
                    f"{unknowable} row(s) have {AVAILABLE_TS_COLUMN} after "
                    f"asof={asof.isoformat()}; the platform could not have known "
                    f"them at the decision instant"
                ),
                column=AVAILABLE_TS_COLUMN,
                row_count=unknowable,
            )
        ]


__all__ = [
    "OHLC_COLUMNS",
    "DataContract",
    "FrameValidator",
    "Severity",
    "ValidationResult",
    "Violation",
    "bars_contract",
    "check_duplicate_events",
    "check_event_time_monotonic",
    "check_freshness",
    "check_ohlc_ordering",
    "check_prices_are_finite",
    "check_required_columns",
    "check_temporal_columns_are_utc",
    "check_volume_non_negative",
    "validate_structure",
]
