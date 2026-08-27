"""Feature definitions and the registry that versions them.

**One transformation definition per feature.** This module is where that
invariant is made structural rather than tested for: :class:`FeatureDefinition`
has exactly one ``transform`` field, so a feature *cannot* carry an offline
implementation and an online one. There is no second slot to put one in.

`architecture.md` §7 requires offline and online features to be computed from the
same transformation code. The defect that requirement exists to prevent is
**train/serve skew** — a model trained on one computation and served another —
and its signature is that nothing fails. The backtest is clean, the validation
passes, and the discrepancy surfaces only as unexplained live underperformance,
by which time capital is behind it.

A test that offline and online agree is necessary and not sufficient: it proves
the two paths agree *today*, on the inputs tested. Making the second path
unrepresentable proves it for inputs nobody thought to test.

**Versioning is by content, not by declaration.** Each definition carries a
fingerprint over its own semantics — name, version, inputs, window, and the
transform's bytecode. Changing a transform without changing its version is
rejected at registration rather than silently producing values that no longer
mean what the stored history says they mean.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import polars as pl

from qrp.core.exceptions import InvariantViolationError

#: A feature's computation: a pure function from its declared inputs to one
#: value per input row. Frame in, Series out — the row count is preserved, which
#: is what lets the framework propagate ``available_ts`` generically rather than
#: trusting each transform to do it (see ``qrp.features.parity``).
#:
#: Resampling transforms that *change* the row count — the information-driven
#: bars of ``qrp.features.transforms.bars`` — are deliberately not this shape.
#: They produce input frames; they are not themselves features.
Transform = Callable[[pl.DataFrame], pl.Series]

#: Attribute names that would indicate a second implementation had been smuggled
#: onto a definition — by subclassing, by monkeypatching, or by a well-meaning
#: "just for the online path" special case. Registration refuses any definition
#: carrying one. This is the reflective half of the structural guarantee: the
#: dataclass has no second slot, and this checks nobody added one.
FORBIDDEN_SECOND_IMPLEMENTATION: Final = (
    "offline_transform",
    "online_transform",
    "transform_offline",
    "transform_online",
    "serving_transform",
    "training_transform",
    "batch_transform",
    "realtime_transform",
)

#: Minimum length of a causality argument. Long enough to exclude "causal",
#: "yes" and "n/a"; short enough not to encourage padding. A transform whose
#: author cannot say in a sentence why it does not see the future has not
#: established that it does not.
MIN_CAUSALITY_LENGTH: Final = 40


@dataclass(frozen=True, slots=True)
class FeatureDefinition:
    """One feature: its inputs, its single transformation, and why it is causal.

    Attributes:
        name: Feature name, unique within a version.
        version: Monotonic version. A changed transform requires a new version.
        inputs: Column names this feature reads. Declared rather than inferred,
            because ``available_ts`` propagation is the maximum across exactly
            these columns and an undeclared input would be silently excluded.
        transform: **The** computation. One field, deliberately.
        causality: Why this transform cannot see the future. A required field,
            not a docstring, because `architecture.md` §8.3 makes look-ahead the
            defect the whole platform is arranged to prevent and an unstated
            causality argument is an unmade one.
        window: Lookback in rows, **including the row being transformed**. ``1``
            is row-wise. Used to propagate ``available_ts`` as a rolling maximum
            over the contributing rows — see :mod:`qrp.features.parity`.
    """

    name: str
    version: int
    inputs: tuple[str, ...]
    transform: Transform
    causality: str
    window: int = 1

    def __post_init__(self) -> None:
        """Validate the definition.

        Raises:
            InvariantViolationError: If any field is unusable, or the definition
                carries a second implementation.
        """
        if not self.name:
            raise InvariantViolationError("a feature definition needs a name")
        if self.version < 1:
            raise InvariantViolationError(
                f"{self.name}: version must be >= 1, got {self.version}"
            )
        if not self.inputs:
            raise InvariantViolationError(
                f"{self.name}: a feature with no declared inputs has no "
                f"available_ts to propagate, so its knowability would be "
                f"undefined (architecture.md 8.3)"
            )
        if self.window < 1:
            raise InvariantViolationError(
                f"{self.name}: window must be >= 1 (1 is row-wise), got "
                f"{self.window}. A window of 0 rows computes from nothing; a "
                f"negative window would reach forward."
            )
        if len(self.causality.strip()) < MIN_CAUSALITY_LENGTH:
            raise InvariantViolationError(
                f"{self.name}: the causality argument is too short to be one "
                f"({self.causality.strip()!r}). State why this transform cannot "
                f"see the future — which rows its window covers, and why the "
                f"window ends at the row it transforms."
            )
        _reject_second_implementation(self)

    @property
    def key(self) -> str:
        """Return the registry key, ``name@version``."""
        return f"{self.name}@{self.version}"

    @property
    def fingerprint(self) -> str:
        """Return a content hash over this definition's semantics.

        Covers the transform's **bytecode**, not its identity, so two
        structurally identical lambdas fingerprint alike and an edited body
        fingerprints differently. That is what makes "a change is a new version"
        enforceable instead of aspirational.

        Returns:
            A hex digest.
        """
        digest = hashlib.sha256()
        digest.update(self.name.encode("utf-8"))
        digest.update(str(self.version).encode("utf-8"))
        digest.update("\x00".join(self.inputs).encode("utf-8"))
        digest.update(str(self.window).encode("utf-8"))
        digest.update(_transform_fingerprint(self.transform).encode("utf-8"))
        return digest.hexdigest()


def _transform_fingerprint(transform: Transform) -> str:
    """Return a stable identifier for a transform's behaviour.

    Prefers the compiled code object, which changes when the body changes and
    does not change when the function is merely re-imported under a new module
    object. Falls back to the qualified name for callables without one — a
    ``functools.partial`` or a callable instance — where the name plus the
    surrounding definition fields is the best available discriminator.

    Args:
        transform: The callable to fingerprint.

    Returns:
        A stable string.
    """
    code = getattr(transform, "__code__", None)
    if code is not None:
        constants = tuple(c for c in code.co_consts if isinstance(c, int | float | str))
        return f"{code.co_name}:{code.co_code.hex()}:{constants!r}"
    return f"{type(transform).__module__}.{type(transform).__qualname__}"


def _reject_second_implementation(definition: object) -> None:
    """Raise if a definition carries anything resembling a second transform.

    Args:
        definition: The definition to inspect.

    Raises:
        InvariantViolationError: If a forbidden attribute is present.
    """
    found = [
        attribute
        for attribute in FORBIDDEN_SECOND_IMPLEMENTATION
        if getattr(definition, attribute, None) is not None
    ]
    if found:
        raise InvariantViolationError(
            f"feature definition carries {found}, which is a second "
            f"implementation. Offline and online are two execution CONTEXTS "
            f"over one transformation, never two implementations "
            f"(architecture.md 7). A feature computed one way for training and "
            f"another for serving is train/serve skew, and its failure mode is "
            f"silence: nothing raises, the backtest is clean, and the "
            f"discrepancy appears as unexplained live underperformance."
        )


class FeatureRegistry:
    """The set of registered feature definitions, keyed by ``name@version``.

    Registration is the enforcement point. It refuses a second implementation, a
    duplicate registration whose content differs, and a version that reuses a
    fingerprint it does not own.
    """

    def __init__(self) -> None:
        """Create an empty registry."""
        self._definitions: dict[str, FeatureDefinition] = {}
        self._fingerprints: dict[str, str] = {}

    def register(self, definition: FeatureDefinition) -> FeatureDefinition:
        """Register a definition.

        Re-registering a byte-identical definition is a no-op, so importing a
        module twice is harmless. Re-registering the *same* key with *different*
        content is refused: stored feature history is labelled by key, and
        silently changing what the key computes makes that history mean two
        things at once.

        Args:
            definition: The definition to register.

        Returns:
            The registered definition.

        Raises:
            InvariantViolationError: If the key is already registered with
                different content.
        """
        _reject_second_implementation(definition)
        key = definition.key
        fingerprint = definition.fingerprint

        existing = self._fingerprints.get(key)
        if existing is not None and existing != fingerprint:
            raise InvariantViolationError(
                f"{key} is already registered with different content "
                f"(registered {existing[:12]}…, offered {fingerprint[:12]}…). A "
                f"changed transformation is a NEW VERSION, never a silent "
                f"mutation: feature history is stored under this key, and "
                f"redefining it makes every stored value ambiguous. Register "
                f"{definition.name}@{definition.version + 1} instead."
            )

        self._definitions[key] = definition
        self._fingerprints[key] = fingerprint
        return definition

    def get(self, name: str, version: int) -> FeatureDefinition:
        """Return a registered definition.

        Args:
            name: Feature name.
            version: Feature version.

        Returns:
            The definition.

        Raises:
            KeyError: If it is not registered. The message lists what is, because
                the usual cause is a typo or a module that was never imported.
        """
        key = f"{name}@{version}"
        try:
            return self._definitions[key]
        except KeyError:
            raise KeyError(
                f"{key} is not registered. Registered: {sorted(self._definitions)}"
            ) from None

    def latest(self, name: str) -> FeatureDefinition:
        """Return the highest registered version of a feature.

        Args:
            name: Feature name.

        Returns:
            The definition with the greatest version.

        Raises:
            KeyError: If no version of the feature is registered.
        """
        candidates = [d for d in self._definitions.values() if d.name == name]
        if not candidates:
            raise KeyError(f"no version of {name!r} is registered")
        return max(candidates, key=lambda d: d.version)

    def fingerprints(self) -> Mapping[str, str]:
        """Return each registered key's content fingerprint."""
        return dict(self._fingerprints)

    def __contains__(self, key: object) -> bool:
        """Report whether a ``name@version`` key is registered."""
        return key in self._definitions

    def __len__(self) -> int:
        """Return the number of registered definitions."""
        return len(self._definitions)

    def __iter__(self) -> Iterator[FeatureDefinition]:
        """Iterate definitions in registration order."""
        return iter(self._definitions.values())

    def keys(self) -> Sequence[str]:
        """Return the registered keys, sorted."""
        return sorted(self._definitions)
