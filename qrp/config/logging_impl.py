"""The structured-logging adapter: JSON lines, redacted, OTel-aware.

Implements :class:`~qrp.core.logging.LoggerPort`. Every record is passed through
the redactor **before** it reaches the stream — a logger that writes first and
filters afterwards has already leaked.

Correlation IDs propagate through a :class:`contextvars.ContextVar`. That is the
mechanism rather than a thread-local because ``contextvars`` is the only one that
survives an ``await``: a task started under one correlation scope keeps it, and a
sibling task started under another does not inherit it by accident.

Where OpenTelemetry fits. When a span is active, its trace and span ids are
attached to the record so logs join to traces in the backend. No exporter is wired
and no network egress happens here; exporters are roadmap.md P13.1. This module is
the seam they will plug into.

Nothing is configured at import time. :func:`bootstrap_logging` is an explicit
call, so importing a module never mutates global logging state.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final, TextIO

from opentelemetry import trace

from qrp.config.secrets import Redactor
from qrp.config.settings import LoggingSettings, LogSink
from qrp.core.logging import LoggerPort, LogLevel, LogRecord

#: Correlation id for the current logical operation. Empty until a scope is
#: entered, at which point every record emitted downstream carries it.
_CORRELATION_ID: ContextVar[str] = ContextVar("qrp_correlation_id", default="")

#: Written when no correlation scope is active, so the mandatory field is never
#: empty and a record is never rejected for want of one.
UNCORRELATED: Final = "uncorrelated"

_LEVEL_ORDER: Final[dict[LogLevel, int]] = {
    LogLevel.DEBUG: 10,
    LogLevel.INFO: 20,
    LogLevel.WARNING: 30,
    LogLevel.ERROR: 40,
    LogLevel.CRITICAL: 50,
}

#: OpenTelemetry uses an all-zero trace id to mean "no span recording".
_INVALID_TRACE_ID: Final = 0


def current_correlation_id() -> str:
    """Return the correlation id in force, or :data:`UNCORRELATED`.

    Returns:
        The current correlation id.
    """
    return _CORRELATION_ID.get() or UNCORRELATED


@contextmanager
def correlation_scope(correlation_id: str) -> Iterator[str]:
    """Bind a correlation id for the duration of a block.

    The previous value is restored on exit, including when the block raises, so a
    failed operation cannot leak its correlation id into whatever runs next.

    Args:
        correlation_id: Identifier to bind.

    Yields:
        The bound identifier.
    """
    token = _CORRELATION_ID.set(correlation_id)
    try:
        yield correlation_id
    finally:
        _CORRELATION_ID.reset(token)


def _trace_fields() -> dict[str, object]:
    """Collect trace and span ids from the active OpenTelemetry span, if any.

    Returns:
        Trace correlation fields, or an empty mapping when no span is recording.
    """
    context = trace.get_current_span().get_span_context()
    if context.trace_id == _INVALID_TRACE_ID:
        return {}
    return {
        "trace_id": format(context.trace_id, "032x"),
        "span_id": format(context.span_id, "016x"),
    }


@dataclass(eq=False)
class StructuredLogger:
    """A :class:`~qrp.core.logging.LoggerPort` writing redacted JSON lines.

    Attributes:
        service: Service name stamped on every record.
        run_id: Identifier of the current run.
        config_hash: Content hash of the configuration in force.
        redactor: Applied to every record before it reaches the stream.
        stream: Destination stream.
        min_level: Records below this severity are dropped.
    """

    service: str
    run_id: str
    config_hash: str
    redactor: Redactor
    stream: TextIO
    min_level: LogLevel = LogLevel.INFO

    def emit(self, record: LogRecord) -> None:
        """Redact a record and write it as one JSON line.

        Args:
            record: The record to emit.
        """
        if _LEVEL_ORDER[record.level] < _LEVEL_ORDER[self.min_level]:
            return
        safe = self.redactor.redact_record(record)
        payload: dict[str, object] = {
            "timestamp": safe.timestamp.isoformat(),
            "level": safe.level.value,
            "service": safe.service,
            "event": safe.event,
            "run_id": safe.run_id,
            "config_hash": safe.config_hash,
            "correlation_id": safe.correlation_id,
            **_trace_fields(),
            **dict(safe.fields),
        }
        self.stream.write(json.dumps(payload, sort_keys=True, default=str) + "\n")
        self.stream.flush()

    def log(
        self, level: LogLevel, event: str, fields: dict[str, object] | None = None
    ) -> None:
        """Build a record from ambient lineage and emit it.

        The convenience path: the caller supplies severity, event name and domain
        keys, while ``run_id``, ``config_hash`` and the correlation id are taken
        from the logger and the current context so they cannot be forgotten.

        Args:
            level: Severity.
            event: Stable event name, e.g. ``order.submitted``.
            fields: Additional domain keys.
        """
        self.emit(
            LogRecord(
                timestamp=datetime.now(UTC),
                level=level,
                service=self.service,
                event=event,
                run_id=self.run_id,
                config_hash=self.config_hash,
                correlation_id=current_correlation_id(),
                fields=fields or {},
            )
        )


def bootstrap_logging(
    settings: LoggingSettings,
    run_id: str,
    config_hash: str,
    redactor: Redactor,
) -> LoggerPort:
    """Build the platform logger. Explicit; never runs at import time.

    Args:
        settings: Logging configuration.
        run_id: Identifier of the current run.
        config_hash: Content hash of the configuration in force.
        redactor: Redactor to apply before every write.

    Returns:
        The configured logger.
    """
    stream: TextIO = sys.stdout if settings.sink is LogSink.STDOUT else sys.stderr
    return StructuredLogger(
        service=settings.service_name,
        run_id=run_id,
        config_hash=config_hash,
        redactor=redactor,
        stream=stream,
        min_level=settings.level,
    )
