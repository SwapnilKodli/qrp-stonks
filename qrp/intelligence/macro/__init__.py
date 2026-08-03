"""Vintage-correct macro ingestion (`ROADMAP.md` P3.2).

FRED serves **revised** series; ALFRED serves **vintages** — the values as
published at a past date. Reading a revised value in a historical context is
look-ahead in its purest form: Q1 GDP as known in April differs from Q1 GDP as
known a year later, sometimes by more than the quarter's entire growth rate, and a
backtest on the latter is trading on a number that did not exist.

So every read here is vintage-based. ``available_ts`` is the vintage's release
date; ``event_ts`` is the period the observation covers. A **revision is a new
version, never an overwrite** — the same discipline M3.1 applies to a 10-K/A — so
an April read returns the April value today and forever.

A series without vintage support is **reported and skipped**, never substituted
with the revised series. That substitution is the failure this package exists to
prevent, and it would be invisible in every downstream number.
"""

from __future__ import annotations

from qrp.intelligence.macro.client import (
    OBSERVATIONS_KEY,
    VINTAGE_KEY,
    VINTAGE_QUERY,
    MacroClient,
    parse_observations,
)
from qrp.intelligence.macro.ingest import (
    MACRO_ANNOTATIONS_LIBRARY,
    MACRO_LIBRARY,
    MacroIngestor,
    canonicalise_vintages,
    value_at,
)
from qrp.intelligence.macro.vintages import (
    MISSING_VALUE,
    VINTAGE_COLUMNS,
    VINTAGE_RULE_ID,
    Vintage,
    VintageParseResult,
    annotate_unsupported,
    latest_vintage_per_period,
    parse_period,
    parse_value,
    parse_vintage_date,
    vintages_to_frame,
)

__all__ = [
    "MACRO_ANNOTATIONS_LIBRARY",
    "MACRO_LIBRARY",
    "MISSING_VALUE",
    "OBSERVATIONS_KEY",
    "VINTAGE_COLUMNS",
    "VINTAGE_KEY",
    "VINTAGE_QUERY",
    "VINTAGE_RULE_ID",
    "MacroClient",
    "MacroIngestor",
    "Vintage",
    "VintageParseResult",
    "annotate_unsupported",
    "canonicalise_vintages",
    "latest_vintage_per_period",
    "parse_observations",
    "parse_period",
    "parse_value",
    "parse_vintage_date",
    "value_at",
    "vintages_to_frame",
]
