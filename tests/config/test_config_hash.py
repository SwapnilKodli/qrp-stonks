"""Property and unit tests for ``config_hash`` determinism.

``config_hash`` is the configuration leg of the reproducibility tuple (skill.md
15). If it is not deterministic, a validated result cannot be reproduced from the
configuration that produced it, and per skill.md 11 an unreproducible result
cannot pass a promotion gate. That makes these tests load-bearing for the whole
validation pipeline, not merely for this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum, IntEnum, StrEnum
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from qrp.config.composition import compose_configuration
from qrp.config.hashing import (
    CANONICAL_SCHEME,
    UnhashableConfigurationError,
    canonical_form,
    canonicalise,
    hash_configuration,
)
from qrp.config.settings import Environment

#: Committed golden digest. Recomputed in a separate process by
#: `test_hash_matches_the_cross_process_golden_digest`, following the
#: `client_order_id` precedent from Milestone 1.1.
GOLDEN_CONFIG = {
    "environment": "live",
    "plane": "inference",
    "logging": {"service_name": "qrp-live", "level": "INFO", "sink": "stdout"},
    "datastores": {"postgres_dsn": "vault://qrp/live/postgres#dsn"},
}
GOLDEN_DIGEST = "5766b29b1e855a2eb98fa49db822426c2266bbaee731e5375202fe9a206892c8"

JSON_SCALARS = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-(10**9), max_value=10**9),
    st.text(max_size=32),
)

CONFIG_MAPPINGS = st.dictionaries(
    keys=st.text(min_size=1, max_size=12),
    values=st.one_of(
        JSON_SCALARS,
        st.lists(JSON_SCALARS, max_size=4),
        st.dictionaries(st.text(min_size=1, max_size=8), JSON_SCALARS, max_size=4),
    ),
    max_size=6,
)


# --- Determinism ------------------------------------------------------------


@given(configuration=CONFIG_MAPPINGS)
def test_hash_is_stable_under_key_reordering(configuration: dict[str, Any]) -> None:
    """Insertion order must not affect the digest.

    Python preserves dict insertion order, so two loaders producing the same
    settings in different orders would otherwise hash differently and invalidate
    every cached validation result for no reason.
    """
    reversed_order = dict(reversed(list(configuration.items())))
    assert (
        hash_configuration(configuration).digest
        == hash_configuration(reversed_order).digest
    )


@given(configuration=CONFIG_MAPPINGS)
def test_hash_is_idempotent(configuration: dict[str, Any]) -> None:
    """Hashing twice yields the same digest."""
    assert (
        hash_configuration(configuration).digest
        == hash_configuration(configuration).digest
    )


@given(configuration=CONFIG_MAPPINGS, key=st.text(min_size=1, max_size=8))
def test_hash_is_sensitive_to_any_semantic_change(
    configuration: dict[str, Any], key: str
) -> None:
    """Adding a key changes the digest.

    A hash insensitive to a real change is worse than none: it would certify two
    different configurations as the same run.
    """
    baseline = hash_configuration(configuration).digest
    changed = dict(configuration)
    changed[key] = "a-value-not-otherwise-present"
    if changed == configuration:
        pytest.skip("generated key collided with an identical existing entry")
    assert hash_configuration(changed).digest != baseline


def test_canonical_form_is_returned_for_debugging() -> None:
    """The canonical form accompanies the digest so a mismatch is diagnosable.

    Two digests tell you *that* something differed; two canonical forms tell you
    *what*.
    """
    result = hash_configuration({"a": 1})
    assert result.canonical.startswith(CANONICAL_SCHEME)
    assert '"a":1' in result.canonical


def test_canonical_form_sorts_keys_and_fixes_separators() -> None:
    """Serialisation is canonical, not merely conventional."""
    assert canonical_form({"b": 1, "a": 2}).endswith('{"a":2,"b":1}')


def test_scheme_is_versioned() -> None:
    """A future canonical-form change cannot silently collide with old digests."""
    assert canonical_form({}).startswith("qrp-config-v1")


# --- Canonicalisation coverage ----------------------------------------------


class _Colour(StrEnum):
    """A string enum, as configuration groups use.

    Note that a ``StrEnum`` member *is* a ``str``, so it canonicalises through the
    string branch rather than the enum branch — which is why :class:`_Priority`
    below exists to exercise the latter.
    """

    RED = "red"


class _Priority(Enum):
    """A plain enum, whose members are not strings."""

    HIGH = "high"


class _Rank(IntEnum):
    """An integer enum, to prove the enum branch unwraps to the member value."""

    FIRST = 1


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, None),
        (True, True),
        (False, False),
        (7, 7),
        ("text", "text"),
        (_Colour.RED, "red"),
        (_Priority.HIGH, "high"),
        (_Rank.FIRST, 1),
        (Environment.LIVE, "live"),
        (Decimal("1.50"), "1.5"),
        (Decimal("100"), "100"),
        ([1, 2], [1, 2]),
        ((1, 2), [1, 2]),
        ({"b": 1, "a": 2}, {"a": 2, "b": 1}),
    ],
)
def test_canonicalise_handles_supported_types(value: object, expected: object) -> None:
    """Every supported type has an explicit, deterministic canonical form."""
    assert canonicalise(value) == expected


def test_decimal_trailing_zeros_do_not_change_the_hash() -> None:
    """``1.50`` and ``1.5`` are the same quantity and must hash identically."""
    assert (
        hash_configuration({"size": Decimal("1.50")}).digest
        == hash_configuration({"size": Decimal("1.5")}).digest
    )


def test_datetime_canonicalises_to_isoformat() -> None:
    """Timestamps serialise unambiguously."""
    moment = datetime(2026, 1, 15, 14, 30, tzinfo=UTC)
    assert canonicalise(moment) == "2026-01-15T14:30:00+00:00"


def test_float_canonicalises_via_repr() -> None:
    """``repr`` round-trips exactly and is stable across processes."""
    assert canonicalise(0.1) == "0.1"


def test_unsupported_type_raises_rather_than_guessing() -> None:
    """An unknown type raises instead of falling back to ``repr``.

    Default ``repr`` embeds memory addresses for many objects, which would make
    the digest differ between runs of identical configuration — the exact failure
    this hash exists to prevent.
    """
    with pytest.raises(UnhashableConfigurationError, match="no deterministic"):
        canonicalise(object())


def test_non_finite_decimal_raises() -> None:
    """Infinity has no meaningful canonical form in a configuration."""
    with pytest.raises(UnhashableConfigurationError, match="non-finite"):
        canonicalise(Decimal("Infinity"))


def test_empty_configuration_hashes() -> None:
    """The degenerate case is total, not a special case."""
    assert hash_configuration({}).digest


def test_deeply_nested_configuration_hashes() -> None:
    """Nesting is handled by recursion, not by a depth limit."""
    nested: dict[str, Any] = {"a": {"b": {"c": {"d": {"e": [1, {"f": "g"}]}}}}}
    assert hash_configuration(nested).digest


# --- Secrets are hashed by reference ----------------------------------------


def test_secret_reference_is_hashed_not_its_value() -> None:
    """Rotating a credential must not change ``config_hash``.

    The hash is computed over the unresolved configuration, in which credential
    fields hold ``vault://`` references. Hashing resolved values would put secret
    material into a digest stored on every lineage record, and would invalidate
    every cached validation result on each rotation even though the configuration
    had not changed.
    """
    with_reference = {"datastores": {"postgres_dsn": "vault://qrp/live/postgres#dsn"}}
    result = hash_configuration(with_reference)

    assert "vault://qrp/live/postgres#dsn" in result.canonical
    resolved = {"datastores": {"postgres_dsn": "postgresql://user:hunter2@host/db"}}
    assert hash_configuration(resolved).digest != result.digest


# --- Cross-process determinism ----------------------------------------------


def test_hash_matches_the_cross_process_golden_digest() -> None:
    """The digest matches one computed in a separate process.

    Guards the property that matters operationally: two machines composing the
    same configuration must agree on its identity. A hash that used the built-in
    ``hash`` would pass every in-process test and fail this one.
    """
    assert hash_configuration(GOLDEN_CONFIG).digest == GOLDEN_DIGEST


# --- The milestone acceptance criterion -------------------------------------


@dataclass(frozen=True, slots=True)
class _LineageRecord:
    """A synthetic stand-in for an experiment, backtest or order lineage row.

    The real tables arrive later — ``experiments`` and ``backtests`` at
    architecture.md 6.2, ``validation_history`` at 6.4 — but each carries a
    ``config_hash`` column, and this is the shape they bind.
    """

    kind: str
    code_commit: str
    config_hash: str


def test_a_lineage_record_can_bind_its_config_hash() -> None:
    """roadmap.md M1.2 acceptance criterion.

    "Every experiment/backtest/order will be able to record its ``config_hash``."

    That binding is what makes reproducibility mechanical rather than
    aspirational: given the row, the exact configuration that produced the result
    is recoverable, and skill.md 11 refuses promotion to anything that cannot be
    reproduced.
    """
    resolved = compose_configuration(overrides=["env=paper"])

    records = [
        _LineageRecord(
            kind=kind, code_commit="a" * 40, config_hash=resolved.config_hash
        )
        for kind in ("experiment", "backtest", "order")
    ]

    assert {record.config_hash for record in records} == {resolved.config_hash}
    # Recomposing the same configuration reproduces the identity on the record.
    assert compose_configuration(overrides=["env=paper"]).config_hash == (
        records[0].config_hash
    )
