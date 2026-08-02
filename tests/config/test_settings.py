"""Tests for settings validation and the ARCHITECTURE.md 13 layering order.

The layering order determines which value wins. It is asserted here because a
silent re-ordering changes behaviour without changing any file a reviewer would
think to open — and it already happened once during this milestone: ``_self_``
placed last in the ``defaults`` list made ``env=live`` resolve to the dev values.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from omegaconf import OmegaConf
from pydantic import ValidationError

from qrp.config.composition import (
    DEFAULT_CONFIG_DIR,
    EXPECTED_LAYER_ORDER,
    PRIMARY_CONFIG_NAME,
    compose_configuration,
)
from qrp.config.settings import (
    DataStoreSettings,
    Environment,
    LoggingSettings,
    Plane,
    QRPSettings,
    is_secret_reference,
)
from qrp.core.logging import LogLevel

ENVIRONMENTS = [Environment.DEV, Environment.PAPER, Environment.LIVE]


def _defaults_document() -> dict[str, object]:
    """Read the primary Hydra config without composing it.

    Read raw so the assertion is about what the file declares, not about what
    Hydra resolved it to — the point is to catch a re-ordered ``defaults`` list.

    Returns:
        The parsed document.
    """
    path = DEFAULT_CONFIG_DIR / f"{PRIMARY_CONFIG_NAME}.yaml"
    loaded = OmegaConf.to_container(OmegaConf.load(path), resolve=False)
    assert isinstance(loaded, dict)
    return {str(key): value for key, value in loaded.items()}


# --- The layering order -----------------------------------------------------


def test_layer_order_matches_the_architecture() -> None:
    """``defaults`` list order is exactly ARCHITECTURE.md 13's layer order."""
    defaults = _defaults_document()["defaults"]
    assert isinstance(defaults, list)

    groups = [next(iter(entry)) for entry in defaults if isinstance(entry, dict)]
    assert tuple(groups) == EXPECTED_LAYER_ORDER


def test_self_is_the_first_layer_not_the_last() -> None:
    """``_self_`` must come first, or the base layer overrides every group.

    With ``_self_`` last, selecting ``env=live`` silently resolves to whatever the
    base file happens to say — a configuration bug that looks like a deployment
    bug.
    """
    defaults = _defaults_document()["defaults"]
    assert isinstance(defaults, list)
    assert defaults[0] == "_self_"


@pytest.mark.parametrize("environment", ENVIRONMENTS)
def test_each_environment_composes_and_validates(environment: Environment) -> None:
    """Every shipped profile produces a valid, hashable configuration."""
    resolved = compose_configuration(overrides=[f"env={environment.value}"])

    assert resolved.settings.environment is environment
    assert resolved.config_hash
    assert resolved.hash_result.canonical


def test_environment_layer_overrides_the_base_layer() -> None:
    """The env profile beats the defaults it is composed over."""
    resolved = compose_configuration(overrides=["env=live"])
    assert resolved.settings.logging.service_name == "qrp-live"
    assert resolved.settings.plane is Plane.INFERENCE


def test_runtime_override_beats_every_file_layer() -> None:
    """Runtime overrides are the last layer and win outright."""
    resolved = compose_configuration(overrides=["env=live", "logging.level=DEBUG"])
    assert resolved.settings.logging.level is LogLevel.DEBUG


def test_each_environment_produces_a_distinct_hash() -> None:
    """Different environments are different configurations."""
    digests = {
        env.value: compose_configuration(overrides=[f"env={env.value}"]).config_hash
        for env in ENVIRONMENTS
    }
    assert len(set(digests.values())) == len(ENVIRONMENTS)


def test_composition_is_repeatable_within_a_process() -> None:
    """Composing twice yields the same hash.

    Hydra keeps state in a process-global singleton; if it were not cleared, the
    second composition would silently reuse the first one's config directory.
    """
    first = compose_configuration(overrides=["env=paper"]).config_hash
    second = compose_configuration(overrides=["env=paper"]).config_hash
    assert first == second


# --- Fail-fast validation ---------------------------------------------------


def test_unknown_key_is_rejected() -> None:
    """A typo'd key is an error, never a silent no-op.

    Ignoring it would leave the platform running on a default nobody chose, and
    the failure would surface as unexpected behaviour rather than a load error.
    """
    # Validated from a mapping rather than keyword arguments: a typo'd key comes
    # from a YAML file at runtime, not from typed Python, so this is the path the
    # rejection actually has to hold on.
    with pytest.raises(ValidationError, match="notaservice"):
        LoggingSettings.model_validate({"service_name": "qrp", "notaservice": "oops"})


def test_missing_required_setting_is_rejected() -> None:
    """A required setting has no default that could mask its absence."""
    with pytest.raises(ValidationError, match="service_name"):
        LoggingSettings.model_validate({})


def test_settings_are_frozen() -> None:
    """A configuration mutated after resolution no longer matches its hash."""
    settings = LoggingSettings(service_name="qrp")
    with pytest.raises(ValidationError):
        settings.service_name = "changed"


def test_inline_credential_is_rejected_where_a_reference_is_required() -> None:
    """A credential-bearing field accepts references only."""
    with pytest.raises(ValidationError):
        DataStoreSettings(
            postgres_dsn="postgresql://user:hunter2@host/db",
            clickhouse_url="http://localhost:8123",
            valkey_url="redis://localhost:6379/0",
            object_store_endpoint="http://localhost:9010",
            object_store_credentials="vault://qrp/dev/minio#credentials",
        )


def test_shipped_profiles_carry_no_inline_credentials() -> None:
    """Every credential-bearing value in every profile is a reference.

    A committed inline credential is the failure this whole scheme exists to
    prevent, so it is asserted against the files themselves rather than trusted
    to review.
    """
    for environment in ENVIRONMENTS:
        settings = compose_configuration(
            overrides=[f"env={environment.value}"]
        ).settings
        assert is_secret_reference(settings.datastores.postgres_dsn)
        assert is_secret_reference(settings.datastores.object_store_credentials)


def test_unknown_key_in_a_composed_configuration_names_the_path() -> None:
    """A stray key introduced by an override fails and names itself."""
    with pytest.raises(ValidationError, match="typo_key"):
        compose_configuration(overrides=["env=dev", "+typo_key=1"])


def test_settings_reject_unknown_top_level_key() -> None:
    """``extra='forbid'`` applies to the root model too."""
    with pytest.raises(ValidationError, match="stray"):
        QRPSettings.model_validate(
            {
                "environment": "dev",
                "plane": "research",
                "logging": {"service_name": "qrp"},
                "datastores": {
                    "postgres_dsn": "vault://a/b#c",
                    "clickhouse_url": "http://x",
                    "valkey_url": "redis://x",
                    "object_store_endpoint": "http://x",
                    "object_store_credentials": "vault://a/b#d",
                },
                "strategy": {"name": "none"},
                "risk_profile": {"name": "baseline"},
                "stray": 1,
            }
        )


def test_config_directory_is_data_not_a_python_package() -> None:
    """Root ``config/`` holds YAML data and must not be importable.

    Configuration data is not code. An ``__init__.py`` here would make it a
    package and invite imports of settings values, bypassing composition and the
    hash that binds a run to them.
    """
    assert not (DEFAULT_CONFIG_DIR / "__init__.py").exists()
    assert isinstance(DEFAULT_CONFIG_DIR, Path)
