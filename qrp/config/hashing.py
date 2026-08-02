"""Content hashing of a resolved configuration.

``config_hash`` is the configuration leg of the reproducibility tuple — code,
data ``asof``, model, config, and trial count (skill.md 15). It is bound to every
experiment, backtest and order lineage record, so a result can be reproduced from
the exact configuration that produced it (ARCHITECTURE.md 13). An unreproducible
result cannot pass a promotion gate (skill.md 11), which makes this function
load-bearing for the whole validation pipeline.

Two properties matter and both are tested:

**Deterministic.** The same configuration hashes identically across processes,
machines and dict-insertion orders. Keys are sorted, separators are fixed, the
encoding is explicit, and the digest is SHA-256 — never the built-in ``hash``,
whose string seed is randomised per process.

**Total but strict.** Every value is canonicalised through an explicit branch. An
unsupported type raises rather than falling back to ``repr``, because ``repr``
embeds memory addresses for many objects and would make the hash differ between
runs of identical configuration.

**Secrets are hashed by reference, never by value.** The function hashes the
*unresolved* configuration, in which credential fields hold ``vault://`` strings.
Hashing resolved values would put secret material into a digest stored on every
lineage record, and would change the hash on every credential rotation even though
nothing about the configuration had changed.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Final

from qrp.core.exceptions import InvariantViolationError

#: Versioned so the canonical form can change without silently colliding with
#: digests computed under the previous scheme.
CANONICAL_SCHEME: Final = "qrp-config-v1"

_JSON_SEPARATORS: Final = (",", ":")


class UnhashableConfigurationError(InvariantViolationError):
    """A configuration value has no deterministic canonical form."""


@dataclass(frozen=True, slots=True)
class ConfigHashResult:
    """A configuration digest and the exact bytes it was computed from.

    The canonical form is returned alongside the digest so that a mismatch is
    debuggable: comparing two canonical strings shows *what* differed, whereas
    comparing two digests only shows *that* something did.

    Attributes:
        digest: Hexadecimal SHA-256 of the canonical form.
        canonical: The canonical JSON the digest was computed from.
    """

    digest: str
    canonical: str


def canonicalise(value: object) -> object:
    """Convert a configuration value to a JSON-serialisable canonical form.

    Args:
        value: Any configuration value.

    Returns:
        A value composed only of ``dict``, ``list``, ``str``, ``int``, ``float``,
        ``bool`` and ``None``.

    Raises:
        UnhashableConfigurationError: If the value has no deterministic canonical
            form, rather than guessing one.
    """
    # bool before int: bool is an int subclass and must stay a JSON boolean.
    if value is None or isinstance(value, bool | int | str):
        return value
    if isinstance(value, float):
        # repr round-trips exactly in Python 3 and is stable across processes.
        return repr(value)
    if isinstance(value, Enum):
        return canonicalise(value.value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise UnhashableConfigurationError(
                f"configuration contains a non-finite Decimal {value!r}"
            )
        # Normalised so 1.50 and 1.5 — the same quantity — hash identically.
        return format(value.normalize(), "f")
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(key): canonicalise(item) for key, item in sorted(value.items())}
    if isinstance(value, Sequence) and not isinstance(value, str | bytes):
        return [canonicalise(item) for item in value]
    raise UnhashableConfigurationError(
        f"configuration value of type {type(value).__name__} has no deterministic "
        f"canonical form. Add an explicit branch in qrp.config.hashing.canonicalise "
        f"rather than relying on repr(), which embeds memory addresses for many "
        f"objects and would make config_hash differ between identical runs."
    )


def canonical_form(configuration: Mapping[str, object]) -> str:
    """Render a configuration as canonical JSON.

    Args:
        configuration: The resolved, **unresolved-secrets** configuration.

    Returns:
        JSON with sorted keys, fixed separators and no ASCII escaping, prefixed by
        the scheme version.
    """
    body = json.dumps(
        canonicalise(configuration),
        sort_keys=True,
        separators=_JSON_SEPARATORS,
        ensure_ascii=False,
    )
    return f"{CANONICAL_SCHEME}\n{body}"


def hash_configuration(configuration: Mapping[str, object]) -> ConfigHashResult:
    """Compute the content hash of a resolved configuration.

    Args:
        configuration: The resolved configuration, with secrets still held as
            ``vault://`` references rather than resolved values.

    Returns:
        The digest and the canonical form it was computed from.

    Examples:
        >>> hash_configuration({"b": 1, "a": 2}).digest == hash_configuration(
        ...     {"a": 2, "b": 1}
        ... ).digest
        True
    """
    canonical = canonical_form(configuration)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return ConfigHashResult(digest=digest, canonical=canonical)
