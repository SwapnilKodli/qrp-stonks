"""Immutable append-only audit of every store write.

Corrections are **new versions, never overwrites** (architecture.md 6.3). The
audit record says what was written, how many rows, over what event-time span, and
under which run and configuration — so a stored version can always be traced back
to the code and config that produced it (`skill.md` §15).

Every record carries the three mandatory lineage fields from Milestone 1.2's
logging contract, because an audit line that cannot be joined to its run is not an
audit line.
"""

from __future__ import annotations

from dataclasses import dataclass

from qrp.core.event import Timestamp
from qrp.core.logging import LoggerPort, LogLevel, LogRecord


@dataclass(frozen=True, slots=True, kw_only=True)
class Lineage:
    """The run identity stamped on every audit record and log line.

    Passed as one object rather than three loose arguments, so a caller cannot
    supply two of the three (contributing.md 7.2).

    Attributes:
        run_id: Identifier of the run performing the write.
        config_hash: Content hash of the resolved configuration in force.
        correlation_id: Identifier tying this write to its causal chain.
    """

    run_id: str
    config_hash: str
    correlation_id: str


@dataclass(frozen=True, slots=True, kw_only=True)
class WriteAuditRecord:
    """One append-only record of a write to the store.

    Attributes:
        symbol: The store symbol written.
        library: The ArcticDB library it lives in.
        version: The version number the store assigned. Monotone per symbol; a
            correction produces a new version rather than mutating an old one.
        row_count: Rows in the written frame.
        earliest_event_ts: Earliest valid time in the frame.
        latest_event_ts: Latest valid time in the frame.
        written_at: When the write happened, taken from the injected Clock.
        lineage: Run identity.
    """

    symbol: str
    library: str
    version: int
    row_count: int
    earliest_event_ts: Timestamp
    latest_event_ts: Timestamp
    written_at: Timestamp
    lineage: Lineage

    def as_fields(self) -> dict[str, object]:
        """Render the record as structured log fields.

        Returns:
            Domain keys for a :class:`~qrp.core.logging.LogRecord`.
        """
        return {
            "symbol": self.symbol,
            "library": self.library,
            "version": self.version,
            "row_count": self.row_count,
            "earliest_event_ts": self.earliest_event_ts.isoformat(),
            "latest_event_ts": self.latest_event_ts.isoformat(),
            "written_at": self.written_at.isoformat(),
        }


def emit_write_audit(logger: LoggerPort, record: WriteAuditRecord) -> None:
    """Emit an audit record to the structured log.

    Args:
        logger: The sink.
        record: The record to emit.
    """
    logger.emit(
        LogRecord(
            timestamp=record.written_at,
            level=LogLevel.INFO,
            service="qrp.data.historical",
            event="historical.write",
            run_id=record.lineage.run_id,
            config_hash=record.lineage.config_hash,
            correlation_id=record.lineage.correlation_id,
            fields=record.as_fields(),
        )
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class ReadAuditRecord:
    """One record of a point-in-time read.

    Reads are audited as well as writes. ``asof`` is the single most consequential
    parameter in the platform, and a recorded read makes it provable after the
    fact which decision instant a result was computed against.

    Attributes:
        symbol: The store symbol read.
        asof: The decision instant the read was made against.
        row_count: Rows returned after both temporal legs were applied.
        adjusted: Whether corporate-action factors were applied.
        read_at: When the read happened, taken from the injected Clock.
        lineage: Run identity.
    """

    symbol: str
    asof: Timestamp
    row_count: int
    adjusted: bool
    read_at: Timestamp
    lineage: Lineage

    def as_fields(self) -> dict[str, object]:
        """Render the record as structured log fields.

        Returns:
            Domain keys for a :class:`~qrp.core.logging.LogRecord`.
        """
        return {
            "symbol": self.symbol,
            "asof": self.asof.isoformat(),
            "row_count": self.row_count,
            "adjusted": self.adjusted,
        }


def emit_read_audit(logger: LoggerPort, record: ReadAuditRecord) -> None:
    """Emit an audit line for a point-in-time read.

    Args:
        logger: The sink.
        record: The record to emit.
    """
    logger.emit(
        LogRecord(
            timestamp=record.read_at,
            level=LogLevel.DEBUG,
            service="qrp.data.historical",
            event="historical.read",
            run_id=record.lineage.run_id,
            config_hash=record.lineage.config_hash,
            correlation_id=record.lineage.correlation_id,
            fields=record.as_fields(),
        )
    )
