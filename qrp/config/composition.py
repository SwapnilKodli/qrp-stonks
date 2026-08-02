"""Hydra composition of the layered configuration.

The layer order is fixed by ARCHITECTURE.md 13 and is not negotiable:

``defaults`` → ``env`` profile → ``strategy`` config → ``risk`` profile →
runtime overrides

Later layers override earlier ones. The order lives in one place — the ``defaults``
list of ``config/defaults.yaml`` — and is asserted by test, because an order that
drifts silently changes which value wins without changing any file a reviewer
would look at.

Composition reads YAML from disk, so it lives here rather than in ``qrp.core``,
which is I/O-free by contract.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, cast

from hydra import compose, initialize_config_dir
from hydra.core.global_hydra import GlobalHydra
from omegaconf import OmegaConf

from qrp.config.hashing import ConfigHashResult, hash_configuration
from qrp.config.settings import QRPSettings

#: The primary Hydra config, whose `defaults` list fixes the layer order.
PRIMARY_CONFIG_NAME: Final = "defaults"

#: Layer order asserted by test against the composed `defaults` list.
EXPECTED_LAYER_ORDER: Final = ("env", "strategy", "risk")

_REPOSITORY_ROOT: Final = Path(__file__).resolve().parents[2]

#: Root `config/` holds YAML data only and is deliberately not a Python package:
#: configuration data is not importable code (see the M1.2 code/data split).
DEFAULT_CONFIG_DIR: Final = _REPOSITORY_ROOT / "config"


@dataclass(frozen=True, slots=True)
class ResolvedConfiguration:
    """A fully composed configuration and its content hash.

    Attributes:
        settings: The validated, frozen settings object.
        raw: The composed configuration as a plain mapping, with secrets still
            held as ``vault://`` references.
        hash_result: Digest and canonical form of ``raw``.
    """

    settings: QRPSettings
    raw: Mapping[str, object]
    hash_result: ConfigHashResult

    @property
    def config_hash(self) -> str:
        """The content hash bound to every lineage record for this run."""
        return self.hash_result.digest


def compose_configuration(
    overrides: Sequence[str] | None = None,
    config_dir: Path | None = None,
) -> ResolvedConfiguration:
    """Compose, validate and hash the configuration.

    Args:
        overrides: Runtime overrides in Hydra's ``group.key=value`` form. This is
            the final layer and wins over every file-based layer.
        config_dir: Directory holding the Hydra config groups. Defaults to the
            repository's root ``config/``.

    Returns:
        The validated settings, the raw composed mapping, and its hash.

    Raises:
        pydantic.ValidationError: If the composed configuration is invalid or
            contains an unknown key. Validation is fail-fast by design: a typo'd
            key must not resolve to a default nobody chose.
    """
    directory = config_dir or DEFAULT_CONFIG_DIR
    raw = _compose_raw(directory, tuple(overrides or ()))
    settings = QRPSettings.model_validate(raw)
    return ResolvedConfiguration(
        settings=settings, raw=raw, hash_result=hash_configuration(raw)
    )


def _compose_raw(config_dir: Path, overrides: tuple[str, ...]) -> dict[str, object]:
    """Run Hydra composition and return a plain mapping.

    Hydra keeps its state in a process-global singleton, so it is cleared before
    and after composing. Leaving it initialised would make a second composition in
    the same process silently reuse the first one's config directory — a
    nondeterminism that would surface only under a full test run.

    Args:
        config_dir: Directory holding the config groups.
        overrides: Hydra override strings.

    Returns:
        The composed configuration as nested plain dictionaries.
    """
    GlobalHydra.instance().clear()
    try:
        with initialize_config_dir(config_dir=str(config_dir), version_base=None):
            composed = compose(
                config_name=PRIMARY_CONFIG_NAME, overrides=list(overrides)
            )
        container = OmegaConf.to_container(composed, resolve=True, enum_to_str=False)
    finally:
        GlobalHydra.instance().clear()
    return cast("dict[str, Any]", container)
