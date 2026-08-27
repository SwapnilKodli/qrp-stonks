"""The logging port and its record type. Declaration only, no sink.

Only the Protocol and the value type live here. The OpenTelemetry-backed
implementation, its handlers, and the redaction filter are adapters and live in
``qrp.config`` — ``qrp.core`` imports nothing external and performs no I/O
(architecture.md 3.2 rule 1), and a log sink is I/O by definition.

Every record carries ``run_id``, ``config_hash`` and ``correlation_id`` as
**mandatory** fields. They are not optional extras: they are the join keys that
make a log line traceable back to the exact code, configuration and request that
produced it. A record without them cannot be tied to a lineage record, and
contributing.md 21 requires all three on every line. Making them required at the
type level means a caller cannot forget one.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Protocol

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError


class LogLevel(StrEnum):
    """Severity of a log record, ordered from least to most severe."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True, slots=True, kw_only=True)
class LogRecord:
    """One structured log record.

    Attributes:
        timestamp: When the record was emitted, timezone-aware UTC.
        level: Severity.
        service: Emitting service or plane name.
        event: Stable event name, e.g. ``order.submitted``. Not a prose sentence:
            a stable name is what makes a log queryable rather than grep-able.
        run_id: Identifier of the run that produced this record.
        config_hash: Content hash of the resolved configuration in force
            (architecture.md 13).
        correlation_id: Identifier tying this record to the causal chain it
            belongs to, propagated across service and async boundaries.
        fields: Additional domain keys such as ``instrument`` or ``order_id``.
            Stored as an immutable view so a caller cannot mutate a record after
            it has been handed to a sink.

    Raises:
        InvariantViolationError: If any mandatory field is empty, or the
            timestamp is not timezone-aware UTC.
    """

    timestamp: Timestamp
    level: LogLevel
    service: str
    event: str
    run_id: str
    config_hash: str
    correlation_id: str
    fields: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Validate the mandatory fields and freeze the extra-field mapping."""
        require_utc(self.timestamp, "timestamp")
        for name in ("service", "event", "run_id", "config_hash", "correlation_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise InvariantViolationError(
                    f"LogRecord.{name} is mandatory and must be a non-empty string; "
                    f"got {value!r}. Without it a record cannot be joined to the "
                    f"lineage of the run that produced it (contributing.md 21)."
                )
        object.__setattr__(self, "fields", MappingProxyType(dict(self.fields)))


class LoggerPort(Protocol):
    """Emits structured records to whatever sink an adapter provides.

    Implemented by ``qrp.config.logging_impl`` (roadmap.md P1.2), and later by
    exporter-backed adapters at roadmap.md P13.1.

    Implementations must apply redaction **before** a record reaches any sink. A
    logger that writes first and filters later has already leaked.
    """

    def emit(self, record: LogRecord) -> None:
        """Write one record to the sink.

        Args:
            record: The record to emit. Already carries its lineage fields.
        """
        ...
