"""Strategy definitions and the registry that refuses the ones without an edge.

**A strategy that cannot articulate its edge cannot be registered.** Not a
warning, not a lint rule — a registration failure.

`skill.md` Axiom 2 requires every strategy to state why an inefficiency exists
*before* any backtest is trusted, and `architecture.md` §6 already makes
``edge_rationale`` a mandatory field. Making it mandatory at *registration* is
what turns that from a field somebody may leave empty into a constraint.

The failure mode this prevents is specific: a strategy that backtests
beautifully, ships, and decays on schedule because nobody ever asked which
inefficiency it was harvesting. `skill.md` §1 puts the null hypothesis at "no
edge" and the burden of proof on the strategy; an unstated rationale means the
burden was never taken up.

**What this can and cannot check, said plainly rather than overclaimed.** It
cannot check that a rationale is *true* — no mechanism can. It checks that a
claim was **made**: non-empty, not whitespace, not a placeholder, and long enough
to be a sentence rather than a word. That is the enforceable part, exactly as
`governance.md` §8.8 enforces the *form* of a reversal cost without being able to
verify the number.

The same argument governs retirement criteria (:mod:`qrp.strategies.lifecycle`):
required at registration, because `skill.md` §14 fixes them **before**
deployment, and a drawdown is precisely when a human wants to move them.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from importlib.metadata import EntryPoint, entry_points
from typing import Final

from qrp.core.exceptions import InvariantViolationError
from qrp.strategies.lifecycle import RetirementCriteria

#: Entry-point group strategies are published under (`tech_stack.md` §3.26).
ENTRY_POINT_GROUP: Final = "qrp.strategies"

#: Minimum length of an economic rationale. Long enough to exclude a word or a
#: ticker, short enough not to encourage padding. `skill.md` §1 asks for a
#: *reason an inefficiency persists*, which does not fit in twenty characters.
MIN_RATIONALE_LENGTH: Final = 60

#: Rationales that are a placeholder wearing a sentence's clothes. Matched
#: case-insensitively against the whole stripped value, so a rationale that
#: merely *mentions* "TBD" in passing is not rejected — only one that IS a
#: placeholder.
PLACEHOLDER_RATIONALES: Final = frozenset(
    {
        "todo",
        "tbd",
        "n/a",
        "na",
        "none",
        "-",
        "?",
        "xxx",
        "fixme",
        "placeholder",
        "tk",
        "wip",
        "coming soon",
        "to be determined",
        "to do",
        "see docs",
        "ask me",
        "it works",
        "makes money",
        "backtest is good",
    }
)


@dataclass(frozen=True, slots=True)
class StrategyDefinition:
    """One strategy: what it claims, what would retire it, and what it reads.

    Attributes:
        name: Strategy name, unique within a version.
        version: Monotonic version. A changed definition is a new version.
        edge_rationale: **Why this inefficiency exists and persists.** Required,
            validated at construction. `skill.md` Axiom 2.
        retirement_criteria: What would end this strategy, fixed **now**, before
            any capital is at risk (`skill.md` §14).
        features: Feature keys this strategy reads, as ``name@version``. Declared
            rather than inferred, so a signal's ``available_ts`` is the maximum
            over exactly these.
    """

    name: str
    version: int
    edge_rationale: str
    retirement_criteria: RetirementCriteria
    features: tuple[str, ...] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        """Validate the definition.

        Raises:
            InvariantViolationError: If any required field is missing or unusable.
        """
        if not self.name.strip():
            raise InvariantViolationError("a strategy definition needs a name")
        if self.version < 1:
            raise InvariantViolationError(
                f"{self.name}: version must be >= 1, got {self.version}"
            )
        validate_edge_rationale(self.name, self.edge_rationale)
        if not isinstance(self.retirement_criteria, RetirementCriteria):
            raise InvariantViolationError(
                f"{self.name}: retirement_criteria must be a RetirementCriteria; "
                f"got {type(self.retirement_criteria).__name__}. skill.md 14 fixes "
                f"retirement criteria BEFORE deployment, because a drawdown is "
                f"exactly when a human wants to move them."
            )

    @property
    def key(self) -> str:
        """Return the registry key, ``name@version``."""
        return f"{self.name}@{self.version}"

    @property
    def fingerprint(self) -> str:
        """Return a content hash over the definition's semantics.

        Covers the rationale and the retirement criteria, so silently rewording
        the claim or moving the criteria under the same key is detectable.

        Returns:
            A hex digest.
        """
        digest = hashlib.sha256()
        digest.update(self.name.encode("utf-8"))
        digest.update(str(self.version).encode("utf-8"))
        digest.update(" ".join(self.edge_rationale.split()).encode("utf-8"))
        digest.update(self.retirement_criteria.fingerprint_part().encode("utf-8"))
        digest.update("\x00".join(self.features).encode("utf-8"))
        return digest.hexdigest()


def validate_edge_rationale(name: str, rationale: str) -> str:
    """Validate that an economic rationale was actually stated.

    Args:
        name: Strategy name, for the error message.
        rationale: The claimed rationale.

    Returns:
        The stripped rationale.

    Raises:
        InvariantViolationError: If it is empty, whitespace, a placeholder, or
            too short to be a sentence.
    """
    stripped = rationale.strip()

    if not stripped:
        raise InvariantViolationError(
            f"{name}: edge_rationale is empty. skill.md Axiom 2 requires a "
            f"strategy to state WHY an inefficiency exists before any backtest "
            f"is trusted, and skill.md 1 puts the null hypothesis at 'no edge' "
            f"with the burden of proof on the strategy. A strategy that cannot "
            f"say what it is harvesting is curve-fitting, and it will decay on "
            f"schedule with nobody able to say why."
        )

    if stripped.lower().rstrip(".!") in PLACEHOLDER_RATIONALES:
        raise InvariantViolationError(
            f"{name}: edge_rationale is a placeholder ({stripped!r}), not a "
            f"rationale. State the inefficiency: who is on the other side of "
            f"this trade, why they accept the loss, and what stops the edge "
            f"being arbitraged away (skill.md 1, Axiom 2). 'It backtests well' "
            f"is the claim this field exists to refuse."
        )

    if len(stripped) < MIN_RATIONALE_LENGTH:
        raise InvariantViolationError(
            f"{name}: edge_rationale is {len(stripped)} characters, below the "
            f"{MIN_RATIONALE_LENGTH} needed to be a reason rather than a label "
            f"({stripped!r}). Note what is NOT being checked: nothing here can "
            f"verify the rationale is TRUE. It checks a claim was made, which "
            f"is the enforceable part — the same limit governance.md 8.8 states "
            f"for measured reversal cost."
        )

    return stripped


class StrategyRegistry:
    """The set of registered strategy definitions, keyed by ``name@version``.

    Registration is the enforcement point for both constitutional constraints:
    no rationale, no registration; no retirement criteria, no registration.
    """

    def __init__(self) -> None:
        """Create an empty registry."""
        self._definitions: dict[str, StrategyDefinition] = {}
        self._fingerprints: dict[str, str] = {}

    def register(self, definition: StrategyDefinition) -> StrategyDefinition:
        """Register a strategy definition.

        Re-registering byte-identical content is a no-op. Re-registering the same
        key with different content is refused: a strategy's recorded results are
        labelled by key, and silently changing what the key means makes those
        results ambiguous.

        Args:
            definition: The definition to register.

        Returns:
            The registered definition.

        Raises:
            InvariantViolationError: If the key is registered with different
                content.
        """
        key = definition.key
        fingerprint = definition.fingerprint

        existing = self._fingerprints.get(key)
        if existing is not None and existing != fingerprint:
            raise InvariantViolationError(
                f"{key} is already registered with different content "
                f"(registered {existing[:12]}…, offered {fingerprint[:12]}…). A "
                f"changed rationale or changed retirement criteria is a NEW "
                f"VERSION, never a silent mutation — results recorded under this "
                f"key were produced by the old definition, and redefining it "
                f"makes them mean two things. Register "
                f"{definition.name}@{definition.version + 1} instead."
            )

        self._definitions[key] = definition
        self._fingerprints[key] = fingerprint
        return definition

    def get(self, name: str, version: int) -> StrategyDefinition:
        """Return a registered definition.

        Args:
            name: Strategy name.
            version: Strategy version.

        Returns:
            The definition.

        Raises:
            KeyError: If it is not registered.
        """
        key = f"{name}@{version}"
        try:
            return self._definitions[key]
        except KeyError:
            raise KeyError(
                f"{key} is not registered. Registered: {sorted(self._definitions)}"
            ) from None

    def fingerprints(self) -> Mapping[str, str]:
        """Return each registered key's content fingerprint."""
        return dict(self._fingerprints)

    def keys(self) -> Sequence[str]:
        """Return the registered keys, sorted."""
        return sorted(self._definitions)

    def __contains__(self, key: object) -> bool:
        """Report whether a ``name@version`` key is registered."""
        return key in self._definitions

    def __len__(self) -> int:
        """Return the number of registered definitions."""
        return len(self._definitions)

    def __iter__(self) -> Iterator[StrategyDefinition]:
        """Iterate definitions in registration order."""
        return iter(self._definitions.values())


@dataclass(frozen=True, slots=True)
class StrategyDeclaration:
    """A strategy advertised by an entry point, **not yet loaded**.

    Attributes:
        name: The entry-point name.
        value: The import target, as a string. Not imported.
        distribution: The distribution advertising it, where known.
    """

    name: str
    value: str
    distribution: str | None


def discover(group: str = ENTRY_POINT_GROUP) -> tuple[StrategyDeclaration, ...]:
    """List advertised strategies **without importing or executing any of them**.

    This is the whole point of the function, and it is why it returns
    declarations rather than classes. ``EntryPoint.load()`` imports the target
    module, which runs its top-level code — so a discovery that loaded would
    execute arbitrary third-party code merely to answer "what is available?".
    A plugin that raises on import would then break discovery for every *other*
    plugin, and a malicious one would not need to be selected to run.

    Loading is a separate, deliberate act by the caller, on a declaration it has
    chosen.

    Args:
        group: Entry-point group to scan.

    Returns:
        One declaration per advertised strategy, sorted by name.
    """
    found = entry_points(group=group)
    return tuple(
        sorted(
            (_declare(entry) for entry in found),
            key=lambda declaration: declaration.name,
        )
    )


def _declare(entry: EntryPoint) -> StrategyDeclaration:
    """Convert an entry point to a declaration without loading it.

    Args:
        entry: The advertised entry point.

    Returns:
        Its declaration.
    """
    distribution = getattr(entry, "dist", None)
    return StrategyDeclaration(
        name=entry.name,
        value=entry.value,
        distribution=None if distribution is None else distribution.name,
    )
