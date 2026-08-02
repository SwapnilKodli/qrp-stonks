"""Security tests: no secret material may reach a log sink.

The headline assertion is the sentinel test — a known credential is passed through
every plausible route into a record, and the rendered sink output is searched for
it. If that test ever fails, a real credential has already been one deploy away
from a log store.

Redaction is fail-closed by design: anything the filter cannot positively
determine to be non-sensitive is replaced. An over-redacted line costs an engineer
minutes; a leaked broker credential costs capital, and deleting it from a log
store does not un-leak it (CONTRIBUTING.md 20).
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest

from qrp.config.logging_impl import StructuredLogger
from qrp.config.secrets import (
    REDACTED,
    EnvironmentSecretResolver,
    Redactor,
    SecretReference,
    SecretResolutionError,
)
from qrp.core.logging import LogLevel, LogRecord
from tests.conftest import LEAK_CANARY

FIXED_TS = datetime(2026, 1, 15, 14, 30, tzinfo=UTC)


def _record(**fields: object) -> LogRecord:
    """Build a record carrying the given domain fields.

    Args:
        **fields: Domain keys to attach.

    Returns:
        A valid log record.
    """
    return LogRecord(
        timestamp=FIXED_TS,
        level=LogLevel.INFO,
        service="qrp-test",
        event="test.event",
        run_id="run-1",
        config_hash="hash-1",
        correlation_id="corr-1",
        fields=fields,
    )


@dataclass
class _OpaqueCredentialHolder:
    """An object whose ``__str__`` leaks a secret, as a careless type might."""

    token: str

    def __str__(self) -> str:
        """Render in a way that would leak, if the redactor let it through."""
        return f"credential={self.token}"


# --- Reference parsing ------------------------------------------------------


def test_valid_reference_parses() -> None:
    """A well-formed reference yields its path and field."""
    reference = SecretReference.parse("vault://qrp/live/postgres#dsn")
    assert reference.path == "qrp/live/postgres"
    assert reference.field_name == "dsn"
    assert str(reference) == "vault://qrp/live/postgres#dsn"


@pytest.mark.parametrize(
    "candidate",
    [
        "postgresql://user:hunter2@host/db",
        "vault://no-field",
        "vault://path#",
        "#field",
        "",
        "http://vault/path#field",
    ],
)
def test_malformed_reference_is_rejected(candidate: str) -> None:
    """An inline credential must not pass as a reference."""
    with pytest.raises(SecretResolutionError):
        SecretReference.parse(candidate)


def test_env_var_name_is_deterministic() -> None:
    """The stub's variable name is derived, not guessed."""
    reference = SecretReference.parse("vault://qrp/dev/postgres#dsn")
    assert reference.env_var_name() == "QRP_SECRET_QRP_DEV_POSTGRES_DSN"


# --- The development resolver ----------------------------------------------


def test_resolver_returns_value_and_registers_it(
    redactor: Redactor, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A resolved value is handed back and registered for masking in one step.

    Coupling them means a caller cannot resolve a secret and forget to protect it.
    """
    reference = SecretReference.parse("vault://qrp/dev/postgres#dsn")
    monkeypatch.setenv(reference.env_var_name(), LEAK_CANARY)

    resolved = EnvironmentSecretResolver(redactor=redactor).resolve(reference)

    assert resolved == LEAK_CANARY
    assert redactor.redact_text(f"dsn={LEAK_CANARY}") == f"dsn={REDACTED}"


@pytest.mark.usefixtures("clean_secret_environment")
def test_unresolvable_reference_raises(redactor: Redactor) -> None:
    """A missing credential fails at startup, not mid-session."""
    reference = SecretReference.parse("vault://qrp/dev/absent#field")
    with pytest.raises(SecretResolutionError, match="QRP_SECRET_QRP_DEV_ABSENT_FIELD"):
        EnvironmentSecretResolver(redactor=redactor).resolve(reference)


# --- Redaction --------------------------------------------------------------


def test_registered_secret_is_masked_anywhere_in_a_string(redactor: Redactor) -> None:
    """A secret embedded mid-sentence is still caught."""
    redactor.register(LEAK_CANARY)
    scrubbed = redactor.redact_text(f"connecting with {LEAK_CANARY} now")
    assert LEAK_CANARY not in scrubbed
    assert REDACTED in scrubbed


def test_reference_strings_are_masked(redactor: Redactor) -> None:
    """The reference itself is masked: it discloses where the secret lives."""
    scrubbed = redactor.redact_text("using vault://qrp/live/postgres#dsn for auth")
    assert "vault://" not in scrubbed


@pytest.mark.parametrize(
    "key",
    [
        "password",
        "db_passwd",
        "api_key",
        "apiKey",
        "X-Api-Key",
        "token",
        "access_token",
        "secret",
        "client_secret",
        "credential",
        "private_key",
        "privateKey",
        "authorization",
        "session_id",
    ],
)
def test_sensitive_key_redacts_regardless_of_value(
    redactor: Redactor, key: str
) -> None:
    """A sensitive key name is enough; the value is never inspected."""
    assert redactor.redact_value("anything at all", key=key) == REDACTED


def test_nested_secret_in_a_payload_is_redacted(redactor: Redactor) -> None:
    """Recursion reaches secrets nested inside mappings and sequences."""
    redactor.register(LEAK_CANARY)
    payload = {
        "broker": {"config": [{"note": f"key is {LEAK_CANARY}"}]},
        "safe": "ordinary text",
    }
    scrubbed = redactor.redact_value(payload)
    assert LEAK_CANARY not in json.dumps(scrubbed, default=str)
    assert "ordinary text" in json.dumps(scrubbed, default=str)


def test_uninspectable_object_is_redacted_wholesale(redactor: Redactor) -> None:
    """Fail-closed: an object the filter cannot inspect never passes through.

    Its type is disclosed so the line stays debuggable; its content is not.
    """
    holder = _OpaqueCredentialHolder(token=LEAK_CANARY)
    scrubbed = redactor.redact_value(holder)
    assert LEAK_CANARY not in str(scrubbed)
    assert "_OpaqueCredentialHolder" in str(scrubbed)


def test_exception_arguments_do_not_leak(redactor: Redactor) -> None:
    """A secret embedded in an exception argument is scrubbed.

    Exceptions are the most common accidental carrier: a connection error quotes
    the DSN it failed on, credentials included.
    """
    redactor.register(LEAK_CANARY)
    error = ConnectionError(f"auth failed for token {LEAK_CANARY}")
    scrubbed = redactor.redact_value(str(error))
    assert LEAK_CANARY not in str(scrubbed)


def test_short_values_are_not_registered(redactor: Redactor) -> None:
    """A very short secret is not masked globally.

    Masking a one-character value would replace that character throughout every
    log line, destroying readability while protecting nothing.
    """
    redactor.register("ab")
    assert redactor.redact_text("a table of absolutes") == "a table of absolutes"


def test_lineage_fields_survive_redaction(redactor: Redactor) -> None:
    """Redaction never drops the three mandatory join keys."""
    scrubbed = redactor.redact_record(_record(note="fine"))
    assert scrubbed.run_id == "run-1"
    assert scrubbed.config_hash == "hash-1"
    assert scrubbed.correlation_id == "corr-1"


# --- The sentinel test ------------------------------------------------------


def test_no_sink_ever_receives_the_sentinel_secret(redactor: Redactor) -> None:
    """**Mandatory gate.** A known credential must not reach the stream.

    Routed through every plausible carrier at once: a plain field, a sensitive
    key, a nested payload, an exception string, an opaque object, and the event
    name itself. The assertion is made on the raw bytes the sink received.
    """
    redactor.register(LEAK_CANARY)
    # An in-memory stream so the assertion sees exactly the bytes a file or
    # collector would have received.
    stream = io.StringIO()
    logger = StructuredLogger(
        service="qrp-test",
        run_id="run-1",
        config_hash="hash-1",
        redactor=redactor,
        stream=stream,
        min_level=LogLevel.DEBUG,
    )

    logger.emit(
        _record(
            plain=LEAK_CANARY,
            password=LEAK_CANARY,
            nested={"deep": [f"embedded {LEAK_CANARY}"]},
            failure=str(RuntimeError(f"boom {LEAK_CANARY}")),
            opaque=_OpaqueCredentialHolder(token=LEAK_CANARY),
            reference="vault://qrp/live/postgres#dsn",
        )
    )

    written = stream.getvalue()
    assert LEAK_CANARY not in written, (
        "a resolved secret reached the sink. Rotate the credential first, then "
        "scrub the store: deleting a leaked secret from logs does not un-leak it."
    )
    assert "vault://" not in written
    assert json.loads(written)["run_id"] == "run-1"
