"""Composition layer: settings, hashing, DI container, logging, secrets.

This package implements the ports declared in ``qrp.core`` and is the only place
the platform reads configuration, assembles its object graph, or writes a log
line. It may import ``qrp.core``; ``qrp.core`` may never import it, which
import-linter contract 1 enforces.

The domain never imports this package either: the container is used at composition
roots only (``live``, ``paper``, ``backtesting``), and contract 4 makes the
alternative unreachable.

Root ``config/`` holds Hydra YAML **data** and is deliberately not a Python
package. This package holds the **code** that reads it.
"""

from __future__ import annotations

from qrp.config.composition import (
    DEFAULT_CONFIG_DIR,
    ResolvedConfiguration,
    compose_configuration,
)
from qrp.config.container import PLUGIN_GROUP, Container, discover_plugins
from qrp.config.hashing import (
    ConfigHashResult,
    UnhashableConfigurationError,
    canonical_form,
    hash_configuration,
)
from qrp.config.logging_impl import (
    UNCORRELATED,
    StructuredLogger,
    bootstrap_logging,
    correlation_scope,
    current_correlation_id,
)
from qrp.config.secrets import (
    REDACTED,
    EnvironmentSecretResolver,
    Redactor,
    SecretReference,
    SecretResolutionError,
    SecretResolverPort,
)
from qrp.config.settings import (
    DataQualitySettings,
    DataStoreSettings,
    Environment,
    HistoricalStoreSettings,
    LoggingSettings,
    LogSink,
    Plane,
    QRPSettings,
    RealTimeSettings,
    RiskProfileSettings,
    SecretRef,
    StrategySettings,
    StreamOverflowPolicy,
    is_secret_reference,
)

__all__ = [
    "DEFAULT_CONFIG_DIR",
    "PLUGIN_GROUP",
    "REDACTED",
    "UNCORRELATED",
    "ConfigHashResult",
    "Container",
    "DataQualitySettings",
    "DataStoreSettings",
    "Environment",
    "EnvironmentSecretResolver",
    "HistoricalStoreSettings",
    "LogSink",
    "LoggingSettings",
    "Plane",
    "QRPSettings",
    "RealTimeSettings",
    "Redactor",
    "ResolvedConfiguration",
    "RiskProfileSettings",
    "SecretRef",
    "SecretReference",
    "SecretResolutionError",
    "SecretResolverPort",
    "StrategySettings",
    "StreamOverflowPolicy",
    "StructuredLogger",
    "UnhashableConfigurationError",
    "bootstrap_logging",
    "canonical_form",
    "compose_configuration",
    "correlation_scope",
    "current_correlation_id",
    "discover_plugins",
    "hash_configuration",
    "is_secret_reference",
]
