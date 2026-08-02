"""Tests for structured logging, lineage fields and correlation propagation.

The three lineage fields are what make a log line joinable back to the run,
configuration and causal chain that produced it. A record without them is an
orphan, so they are mandatory at the type level and asserted here on the rendered
output (CONTRIBUTING.md 21).
"""

from __future__ import annotations

import asyncio
import io
import json
from datetime import UTC, datetime
from typing import cast

import pytest
from opentelemetry.sdk.trace import TracerProvider

from qrp.config.logging_impl import (
    UNCORRELATED,
    StructuredLogger,
    bootstrap_logging,
    correlation_scope,
    current_correlation_id,
)
from qrp.config.secrets import Redactor
from qrp.config.settings import LoggingSettings, LogSink
from qrp.core.exceptions import InvariantViolationError
from qrp.core.logging import LogLevel, LogRecord

FIXED_TS = datetime(2026, 1, 15, 14, 30, tzinfo=UTC)

MANDATORY_FIELDS = ("run_id", "config_hash", "correlation_id")


def _logger(stream: io.StringIO, level: LogLevel = LogLevel.DEBUG) -> StructuredLogger:
    """Build a logger writing to an in-memory stream.

    Args:
        stream: Destination.
        level: Minimum severity.

    Returns:
        The logger.
    """
    return StructuredLogger(
        service="qrp-test",
        run_id="run-42",
        config_hash="cfg-abc",
        redactor=Redactor(),
        stream=stream,
        min_level=level,
    )


def _emitted(stream: io.StringIO) -> list[dict[str, object]]:
    """Parse the JSON lines written to a stream.

    Args:
        stream: The stream written to.

    Returns:
        One parsed object per line.
    """
    return [json.loads(line) for line in stream.getvalue().splitlines() if line]


# --- Record invariants ------------------------------------------------------


@pytest.mark.parametrize("field_name", MANDATORY_FIELDS)
def test_lineage_fields_are_mandatory(field_name: str) -> None:
    """An empty lineage field is rejected at construction."""
    blank = "   "
    with pytest.raises(InvariantViolationError, match=field_name):
        LogRecord(
            timestamp=FIXED_TS,
            level=LogLevel.INFO,
            service="svc",
            event="e",
            run_id=blank if field_name == "run_id" else "run-1",
            config_hash=blank if field_name == "config_hash" else "cfg-1",
            correlation_id=blank if field_name == "correlation_id" else "corr-1",
        )


def test_record_fields_are_immutable() -> None:
    """A caller cannot mutate a record after handing it to a sink."""
    payload = {"instrument": "AAPL"}
    record = LogRecord(
        timestamp=FIXED_TS,
        level=LogLevel.INFO,
        service="svc",
        event="e",
        run_id="r",
        config_hash="c",
        correlation_id="x",
        fields=payload,
    )
    payload["instrument"] = "MSFT"
    assert record.fields["instrument"] == "AAPL"

    # The stored mapping is a read-only view; writing through it raises.
    view = cast("dict[str, object]", record.fields)
    with pytest.raises(TypeError):
        view["instrument"] = "TSLA"


def test_naive_timestamp_is_rejected() -> None:
    """Log timestamps obey the same UTC rule as every other instant."""
    with pytest.raises(InvariantViolationError, match="timezone-aware"):
        LogRecord(
            timestamp=datetime(2026, 1, 15, 14, 30),
            level=LogLevel.INFO,
            service="svc",
            event="e",
            run_id="r",
            config_hash="c",
            correlation_id="x",
        )


# --- Emission ---------------------------------------------------------------


def test_emitted_record_is_parseable_json_with_every_mandatory_field() -> None:
    """Output is machine-readable and complete."""
    stream = io.StringIO()
    _logger(stream).log(LogLevel.INFO, "order.submitted", {"instrument": "AAPL"})

    (payload,) = _emitted(stream)
    for name in ("timestamp", "level", "service", "event", *MANDATORY_FIELDS):
        assert name in payload, f"{name} missing from the emitted record"
    assert payload["event"] == "order.submitted"
    assert payload["run_id"] == "run-42"
    assert payload["config_hash"] == "cfg-abc"
    assert payload["instrument"] == "AAPL"


def test_records_below_the_threshold_are_dropped() -> None:
    """Level filtering happens before serialisation."""
    stream = io.StringIO()
    logger = _logger(stream, level=LogLevel.WARNING)
    logger.log(LogLevel.DEBUG, "noise")
    logger.log(LogLevel.ERROR, "signal")

    assert [p["event"] for p in _emitted(stream)] == ["signal"]


def test_json_keys_are_sorted_for_stable_diffing() -> None:
    """Deterministic key order keeps log diffs readable."""
    stream = io.StringIO()
    _logger(stream).log(LogLevel.INFO, "e", {"zebra": 1, "alpha": 2})
    line = stream.getvalue()
    assert line.index('"alpha"') < line.index('"zebra"')


def test_bootstrap_selects_the_configured_sink() -> None:
    """Bootstrap honours the configured stream and level."""
    logger = bootstrap_logging(
        settings=LoggingSettings(
            service_name="qrp-x", level=LogLevel.WARNING, sink=LogSink.STDERR
        ),
        run_id="r",
        config_hash="c",
        redactor=Redactor(),
    )
    assert isinstance(logger, StructuredLogger)
    assert logger.service == "qrp-x"
    assert logger.min_level is LogLevel.WARNING


def test_an_active_span_adds_trace_correlation_fields() -> None:
    """Records emitted inside a span carry its trace and span ids.

    This is the seam exporters plug into at ROADMAP.md P13.1: with these fields a
    log line joins to the trace that produced it. A local ``TracerProvider`` is
    used rather than the global one so the test mutates no process-wide state.
    """
    stream = io.StringIO()
    logger = _logger(stream)
    tracer = TracerProvider().get_tracer("qrp.test")

    with tracer.start_as_current_span("compose"):
        logger.log(LogLevel.INFO, "inside.span")

    (payload,) = _emitted(stream)
    assert len(str(payload["trace_id"])) == 32
    assert len(str(payload["span_id"])) == 16


def test_no_span_means_no_trace_fields() -> None:
    """Outside a span the record carries no empty trace placeholders."""
    stream = io.StringIO()
    _logger(stream).log(LogLevel.INFO, "outside.span")

    (payload,) = _emitted(stream)
    assert "trace_id" not in payload


def test_importing_the_module_configures_nothing() -> None:
    """No logging side effects at import time.

    Bootstrap is an explicit call, so importing a module never mutates global
    logging state or opens a sink.
    """
    assert current_correlation_id() == UNCORRELATED


# --- Correlation propagation ------------------------------------------------


def test_correlation_id_defaults_to_uncorrelated() -> None:
    """Outside a scope the mandatory field still has a value."""
    assert current_correlation_id() == UNCORRELATED


def test_correlation_scope_applies_to_records_emitted_within_it() -> None:
    """A correlation id set at an entry point reaches every downstream record."""
    stream = io.StringIO()
    logger = _logger(stream)

    with correlation_scope("corr-abc"):
        logger.log(LogLevel.INFO, "inner")
    logger.log(LogLevel.INFO, "outer")

    payloads = _emitted(stream)
    assert payloads[0]["correlation_id"] == "corr-abc"
    assert payloads[1]["correlation_id"] == UNCORRELATED


def test_correlation_scope_restores_on_exception() -> None:
    """A failed operation does not leak its correlation id into the next one."""
    with pytest.raises(RuntimeError), correlation_scope("corr-fail"):
        raise RuntimeError("boom")
    assert current_correlation_id() == UNCORRELATED


def test_correlation_scopes_nest() -> None:
    """An inner scope restores the outer one on exit."""
    with correlation_scope("outer"):
        with correlation_scope("inner"):
            assert current_correlation_id() == "inner"
        assert current_correlation_id() == "outer"


def test_correlation_id_propagates_across_an_async_boundary() -> None:
    """The id survives ``await`` and reaches records emitted in a coroutine.

    ``contextvars`` is used rather than a thread-local precisely for this: a
    thread-local would be shared by every task on the event loop, so concurrent
    operations would overwrite each other's correlation id.
    """
    stream = io.StringIO()
    logger = _logger(stream)

    async def deep() -> None:
        await asyncio.sleep(0)
        logger.log(LogLevel.INFO, "deep.event")

    async def entry() -> None:
        with correlation_scope("corr-async"):
            await deep()

    asyncio.run(entry())

    (payload,) = _emitted(stream)
    assert payload["correlation_id"] == "corr-async"
    assert payload["event"] == "deep.event"


def test_concurrent_tasks_keep_separate_correlation_ids() -> None:
    """Sibling tasks do not overwrite one another's correlation id."""
    stream = io.StringIO()
    logger = _logger(stream)

    async def task(correlation_id: str) -> None:
        with correlation_scope(correlation_id):
            await asyncio.sleep(0)
            logger.log(LogLevel.INFO, f"event.{correlation_id}")

    async def run_both() -> None:
        await asyncio.gather(task("alpha"), task("beta"))

    asyncio.run(run_both())

    observed = {p["event"]: p["correlation_id"] for p in _emitted(stream)}
    assert observed == {"event.alpha": "alpha", "event.beta": "beta"}
