"""Secret references, their resolution, and the redaction filter.

Secrets enter the platform as **references** — ``vault://path#field`` — and are
resolved at runtime. A reference in a config file is safe to commit, safe to hash,
and safe to log; a value is none of those things (ARCHITECTURE.md 14.2).

The redactor is the last line of defence between the platform and a log sink. It
is deliberately **fail-closed**: anything it cannot positively determine to be
non-sensitive is redacted. That trade is made knowingly. An over-redacted log line
costs an engineer a few minutes; a leaked broker credential costs the firm its
capital, and deleting it from a log store does not un-leak it — the credential
must be rotated first, then scrubbed (CONTRIBUTING.md 20).
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final, Protocol

from qrp.core.exceptions import QRPError
from qrp.core.logging import LogRecord

#: Replacement written in place of any redacted value.
REDACTED: Final = "***REDACTED***"

#: Keys whose values are treated as sensitive regardless of content. Substring
#: match, case-insensitive: `db_password`, `X-Api-Key` and `privateKey` all hit.
SENSITIVE_KEY_PATTERN: Final = re.compile(
    r"pass(word|wd)?|secret|token|api[_-]?key|apikey|credential|private[_-]?key"
    r"|authorization|auth[_-]?header|access[_-]?key|session",
    re.IGNORECASE,
)

_REFERENCE_RE: Final = re.compile(
    r"^vault://(?P<path>[A-Za-z0-9_\-./]+)#(?P<field>[A-Za-z0-9_\-.]+)$"
)

#: Any `vault://...` substring appearing anywhere in a message is masked, so a
#: reference embedded in prose does not disclose the secret's location.
_EMBEDDED_REFERENCE_RE: Final = re.compile(
    r"vault://[A-Za-z0-9_\-./]+#[A-Za-z0-9_\-.]+"
)

#: Scalar types the redactor can inspect. Anything else is redacted unseen.
_INSPECTABLE_SCALARS: Final = (str, bool, int, float, Decimal, type(None))


class SecretResolutionError(QRPError):
    """A secret reference could not be resolved.

    Raised rather than returning an empty string, so a missing credential fails at
    startup instead of surfacing as an authentication error mid-session.
    """


@dataclass(frozen=True, slots=True)
class SecretReference:
    """A parsed ``vault://path#field`` reference.

    Attributes:
        path: Path to the secret within the store.
        field_name: Field to read from that secret.
    """

    path: str
    field_name: str

    @classmethod
    def parse(cls, reference: str) -> SecretReference:
        """Parse a reference string.

        Args:
            reference: A ``vault://path#field`` string.

        Returns:
            The parsed reference.

        Raises:
            SecretResolutionError: If the string is not a valid reference.
        """
        match = _REFERENCE_RE.match(reference)
        if match is None:
            raise SecretResolutionError(
                f"{reference!r} is not a valid secret reference. Expected "
                f"'vault://path#field'. Inline secret values are never permitted "
                f"in configuration (ARCHITECTURE.md 14.2)."
            )
        return cls(path=match.group("path"), field_name=match.group("field"))

    def __str__(self) -> str:
        """Render back to the canonical reference form."""
        return f"vault://{self.path}#{self.field_name}"

    def env_var_name(self) -> str:
        """Environment-variable name the development stub reads.

        Returns:
            The path and field upper-cased with separators normalised, prefixed
            by ``QRP_SECRET_``.
        """
        slug = re.sub(r"[^A-Za-z0-9]+", "_", f"{self.path}_{self.field_name}")
        return f"QRP_SECRET_{slug.upper()}"


class SecretResolverPort(Protocol):
    """Resolves a secret reference to its value."""

    def resolve(self, reference: SecretReference) -> str:
        """Return the secret value for a reference.

        Args:
            reference: The parsed reference.

        Returns:
            The resolved secret value.

        Raises:
            SecretResolutionError: If the reference cannot be resolved.
        """
        ...


@dataclass(frozen=True, slots=True)
class EnvironmentSecretResolver:
    """Development stub resolving references from environment variables.

    A stub by design. `ROADMAP.md` M1.2 T5 defers the real HashiCorp Vault client,
    with its leasing, rotation and audit trail, so no Vault dependency is taken
    here (TECH_STACK.md 3.17). This resolver is for local development only and is
    not suitable for the live plane.

    Attributes:
        redactor: Notified of every resolved value so it can never reach a sink.
    """

    redactor: Redactor

    def resolve(self, reference: SecretReference) -> str:
        """Resolve a reference from the process environment.

        Args:
            reference: The parsed reference.

        Returns:
            The resolved secret value, also registered with the redactor.

        Raises:
            SecretResolutionError: If the environment variable is absent or empty.
        """
        name = reference.env_var_name()
        value = os.environ.get(name)
        if not value:
            raise SecretResolutionError(
                f"cannot resolve {reference}: environment variable {name} is unset "
                f"or empty. The development resolver reads secrets from the "
                f"environment; set it, or configure a real secret store."
            )
        self.redactor.register(value)
        return value


@dataclass(eq=False)
class Redactor:
    """Removes secret material from records before they reach a sink.

    Fail-closed. A value the redactor cannot inspect is replaced rather than
    passed through, so a custom object whose ``__str__`` happens to embed a
    credential cannot leak by being logged.

    Attributes:
        _secret_values: Resolved secret values seen so far, matched as substrings
            anywhere in a rendered string.
    """

    _secret_values: set[str] = field(default_factory=set)

    def register(self, value: str) -> None:
        """Record a resolved secret so it is masked wherever it later appears.

        Very short values are ignored: registering a one-character secret would
        mask that character throughout every log line and destroy readability
        without meaningfully protecting anything.

        Args:
            value: The resolved secret value.
        """
        minimum_maskable_length = 4
        if len(value) >= minimum_maskable_length:
            self._secret_values.add(value)

    def redact_text(self, text: str) -> str:
        """Mask known secrets and any embedded reference within a string.

        Args:
            text: The string to scrub.

        Returns:
            The string with secret material replaced.
        """
        scrubbed = text
        for secret in self._secret_values:
            scrubbed = scrubbed.replace(secret, REDACTED)
        return _EMBEDDED_REFERENCE_RE.sub(REDACTED, scrubbed)

    def redact_value(self, value: object, *, key: str | None = None) -> object:
        """Scrub one value, recursing into mappings and sequences.

        Args:
            value: The value to scrub.
            key: The key this value was found under, if any. A sensitive key name
                redacts the value regardless of its content.

        Returns:
            The scrubbed value.
        """
        if key is not None and SENSITIVE_KEY_PATTERN.search(key):
            return REDACTED
        if isinstance(value, Mapping):
            return {
                str(item_key): self.redact_value(item, key=str(item_key))
                for item_key, item in value.items()
            }
        if isinstance(value, Sequence) and not isinstance(value, str | bytes):
            return [self.redact_value(item) for item in value]
        if isinstance(value, str):
            return self.redact_text(value)
        if isinstance(value, _INSPECTABLE_SCALARS):
            return value
        # Fail-closed: an object the redactor cannot inspect may render to
        # anything, including a credential embedded by __str__ or an exception
        # argument. Its type is disclosed; its content is not.
        return f"{REDACTED}<{type(value).__name__}>"

    def redact_record(self, record: LogRecord) -> LogRecord:
        """Return a copy of a record with all secret material removed.

        The lineage fields are scrubbed as text but never dropped: ``run_id``,
        ``config_hash`` and ``correlation_id`` are mandatory, and a record without
        them cannot be joined to its run.

        Args:
            record: The record to scrub.

        Returns:
            A scrubbed copy, safe to hand to a sink.
        """
        scrubbed_fields = {
            key: self.redact_value(value, key=key)
            for key, value in record.fields.items()
        }
        return LogRecord(
            timestamp=record.timestamp,
            level=record.level,
            service=record.service,
            event=self.redact_text(record.event),
            run_id=record.run_id,
            config_hash=record.config_hash,
            correlation_id=record.correlation_id,
            fields=scrubbed_fields,
        )
