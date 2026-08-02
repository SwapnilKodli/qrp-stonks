"""Point-in-time bitemporal loaders and as-of corporate-action application.

The ArcticDB adapter behind :class:`~qrp.core.ports.data.HistoricalDataPort`. This
is the only package in the platform that imports ``arcticdb``, and no ArcticDB
type crosses the port boundary — both asserted by test, so the Apache Iceberg
fallback in `TECH_STACK.md` §3.7 stays a bounded adapter swap.

Every read applies **two** temporal legs: ArcticDB ``as_of`` for transaction time,
and an explicit ``available_ts <= asof`` predicate for knowability. See
:mod:`qrp.data.historical.bitemporal` for why either one alone leaks.
"""

from __future__ import annotations

from qrp.data.historical.arctic_store import (
    ACTIONS_LIBRARY,
    ADJUSTABLE_COLUMNS,
    ANNOTATIONS_LIBRARY,
    PRICES_LIBRARY,
    UNIVERSE_LIBRARY,
    ArcticHistoricalStore,
    HistoricalStoreError,
    StoreLocation,
)
from qrp.data.historical.audit import (
    Lineage,
    ReadAuditRecord,
    WriteAuditRecord,
    emit_read_audit,
    emit_write_audit,
)
from qrp.data.historical.bitemporal import (
    AVAILABLE_TS,
    BITEMPORAL_COLUMNS,
    EVENT_TS,
    TX_TS,
    canonicalise,
    filter_knowable,
    validate_observation,
    validate_schema,
)
from qrp.data.historical.corporate_actions import (
    NO_ADJUSTMENT,
    CorporateAction,
    CorporateActionKind,
    cumulative_factor,
    knowable_actions,
)
from qrp.data.historical.universe import (
    MembershipAction,
    MembershipEvent,
    reconstruct_universe,
)

__all__ = [
    "ACTIONS_LIBRARY",
    "ADJUSTABLE_COLUMNS",
    "ANNOTATIONS_LIBRARY",
    "AVAILABLE_TS",
    "BITEMPORAL_COLUMNS",
    "EVENT_TS",
    "NO_ADJUSTMENT",
    "PRICES_LIBRARY",
    "TX_TS",
    "UNIVERSE_LIBRARY",
    "ArcticHistoricalStore",
    "CorporateAction",
    "CorporateActionKind",
    "HistoricalStoreError",
    "Lineage",
    "MembershipAction",
    "MembershipEvent",
    "ReadAuditRecord",
    "StoreLocation",
    "WriteAuditRecord",
    "canonicalise",
    "cumulative_factor",
    "emit_read_audit",
    "emit_write_audit",
    "filter_knowable",
    "knowable_actions",
    "reconstruct_universe",
    "validate_observation",
    "validate_schema",
]
