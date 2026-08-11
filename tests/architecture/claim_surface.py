"""What the architecture forbids, enumerated from the architecture.

M-AUDIT.1 inverted the ``|`` delimiter on ``strategies|portfolio|risk`` in both
layers contracts and **all 26 mutation cases passed**. Two contracts silently
stopped enforcing and the gate built for exactly that defect did not notice.

The cause was not a bug in the gate. Nine of twenty-eight cases named a layers
contract, and every sibling-independence case joined a group *other* than the one
`ROADMAP.md` P0 M0.1 actually got wrong. `CLAUDE.md` states the rule as *"adding
a contract without a mutation case leaves it unverified"*, and that is the wrong
granularity: **the unit is the forbidden edge, not the contract.**

Why this module reads the architecture and not the tests
--------------------------------------------------------

A completeness check that derives its expectations from the tests it checks is
circular. It would have reported the delimiter gap as fully covered, because the
tests covered every group the tests knew about.

So the surface comes from two places, both of which are `BOUNDARY_FILES` and are
**read, never written**:

* ``ARCHITECTURE.md`` §3.2 — the ``-. FORBIDDEN .-x`` arrows in the second
  Mermaid graph, parsed mechanically rather than transcribed. Transcribing is how
  the Order FSM lost two edges (defect 20).
* ``.importlinter`` — every contract, and in a ``layers`` contract every sibling
  group, because a sibling group is a **separate enforcement mechanism** within
  one contract. That is precisely what the delimiter inversion defeats and what
  contract-level counting cannot see.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
ARCHITECTURE: Final = REPO_ROOT / "ARCHITECTURE.md"
CONTRACTS: Final = REPO_ROOT / ".importlinter"

#: A `X -. FORBIDDEN .-x Y` arrow in ARCHITECTURE.md 3.2's second Mermaid graph.
_FORBIDDEN_ARROW: Final = re.compile(
    r"^\s*(\w+)\s*-\.\s*FORBIDDEN\s*\.-x\s*(\w+)\s*$", re.MULTILINE
)

#: `NODE[label]` in a Mermaid graph, used to resolve an arrow's node ids.
_MERMAID_NODE: Final = re.compile(r"^\s*(\w+)\[(\w+)\]\s*$", re.MULTILINE)

#: `[importlinter:contract:<id>]`.
_CONTRACT_HEADER: Final = re.compile(r"^\[importlinter:contract:([^\]]+)\]\s*$")


class SurfaceError(RuntimeError):
    """The claim surface could not be enumerated.

    Raised rather than returning an empty surface. A completeness check over
    nothing reports complete coverage of nothing, which is the vacuous pass this
    repository has now fixed four times.
    """


@dataclass(frozen=True, slots=True)
class SiblingGroup:
    """One ``|``-delimited group inside a ``layers`` contract.

    A group is its own enforcement mechanism. Contract 5 declares four of them and
    a case proving one fires says nothing about the other three — which is the
    whole finding.

    Attributes:
        contract_id: The layers contract declaring it.
        members: Package names in the group, in declared order.
    """

    contract_id: str
    members: tuple[str, ...]

    @property
    def key(self) -> str:
        """Return a stable identity for the matrix.

        Returns:
            ``contract_id`` and the members, joined.
        """
        return f"{self.contract_id}::{'|'.join(self.members)}"

    def ordered_pairs(self) -> tuple[tuple[str, str], ...]:
        """Return every ordered import this group forbids.

        Returns:
            ``(importer, imported)`` for every distinct pair.
        """
        return tuple(
            (left, right)
            for left in self.members
            for right in self.members
            if left != right
        )


@dataclass(frozen=True, slots=True)
class Contract:
    """One import-linter contract, as declared.

    Attributes:
        contract_id: The bracketed id.
        name: The human-readable ``name =``.
        kind: ``forbidden``, ``layers`` or ``independence``.
        sources: ``source_modules`` (forbidden) or ``modules`` (independence).
        targets: ``forbidden_modules``; empty for the other kinds.
        groups: Sibling groups, for a layers contract.
    """

    contract_id: str
    name: str
    kind: str
    sources: tuple[str, ...]
    targets: tuple[str, ...]
    groups: tuple[SiblingGroup, ...]

    def forbidden_pairs(self) -> tuple[tuple[str, str], ...]:
        """Return every ordered import this contract forbids outright.

        Layers contracts are excluded: their vertical prohibitions are derived
        from position rather than declared as pairs, and their sibling groups are
        enumerated separately.

        Returns:
            ``(importer, imported)`` pairs.
        """
        if self.kind == "forbidden":
            return tuple(
                (source, target) for source in self.sources for target in self.targets
            )
        if self.kind == "independence":
            return tuple(
                (left, right)
                for left in self.sources
                for right in self.sources
                if left != right
            )
        return ()


def architecture_forbidden_edges() -> tuple[tuple[str, str], ...]:
    """Extract the explicit FORBIDDEN arrows from ``ARCHITECTURE.md`` §3.2.

    Returns:
        ``(importer, imported)`` as lower-cased package names.

    Raises:
        SurfaceError: If the graph yields no arrows. §3.2 declares five; zero
            means the format moved and the surface silently shrank.
    """
    text = ARCHITECTURE.read_text(encoding="utf-8")
    labels = {node: label.lower() for node, label in _MERMAID_NODE.findall(text)}

    edges = tuple(
        (labels.get(left, left.lower()), labels.get(right, right.lower()))
        for left, right in _FORBIDDEN_ARROW.findall(text)
    )
    if not edges:
        raise SurfaceError(
            "ARCHITECTURE.md 3.2 yielded no `-. FORBIDDEN .-x` arrows. Either the "
            "graph moved or its syntax changed; a claim surface derived from "
            "nothing reports complete coverage of nothing."
        )
    return edges


def _values(block: str, key: str) -> tuple[str, ...]:
    """Read a multi-line ``key =`` list from one contract block.

    Args:
        block: The contract's text.
        key: The setting name.

    Returns:
        One entry per line, in declared order.
    """
    match = re.search(rf"^{key}\s*=\s*$", block, re.MULTILINE)
    if match is None:
        return ()

    collected: list[str] = []
    for line in block[match.end() :].splitlines()[1:]:
        if not line.startswith((" ", "\t")) or not line.strip():
            break
        collected.append(line.strip())
    return tuple(collected)


def _scalar(block: str, key: str) -> str:
    """Read a single-line ``key = value``.

    Args:
        block: The contract's text.
        key: The setting name.

    Returns:
        The value, or an empty string.
    """
    match = re.search(rf"^{key}\s*=\s*(.+)$", block, re.MULTILINE)
    return match.group(1).strip() if match else ""


def contracts() -> tuple[Contract, ...]:
    """Parse every contract from ``.importlinter``.

    Returns:
        Contracts in declared order.

    Raises:
        SurfaceError: If fewer than the nine declared contracts are found.
    """
    text = CONTRACTS.read_text(encoding="utf-8")
    blocks: list[tuple[str, str]] = []
    current_id: str | None = None
    current: list[str] = []

    for line in text.splitlines():
        header = _CONTRACT_HEADER.match(line)
        if header:
            if current_id is not None:
                blocks.append((current_id, "\n".join(current)))
            current_id, current = header.group(1), []
        elif current_id is not None:
            current.append(line)
    if current_id is not None:
        blocks.append((current_id, "\n".join(current)))

    parsed = tuple(_contract(contract_id, block) for contract_id, block in blocks)
    if len(parsed) < 9:
        raise SurfaceError(
            f".importlinter yielded {len(parsed)} contracts; nine are declared. "
            f"A surface parsed from a truncated read understates what must be "
            f"covered, and would report the shortfall as full coverage."
        )
    return parsed


def _contract(contract_id: str, block: str) -> Contract:
    """Build one contract from its block.

    Args:
        contract_id: The bracketed id.
        block: Its text.

    Returns:
        The parsed contract.
    """
    kind = _scalar(block, "type")
    groups: tuple[SiblingGroup, ...] = ()
    sources: tuple[str, ...] = ()

    if kind == "layers":
        groups = tuple(
            SiblingGroup(contract_id, tuple(part.strip() for part in layer.split("|")))
            for layer in _values(block, "layers")
            if "|" in layer
        )
    elif kind == "independence":
        sources = _values(block, "modules")
    else:
        sources = _values(block, "source_modules")

    return Contract(
        contract_id=contract_id,
        name=_scalar(block, "name"),
        kind=kind,
        sources=sources,
        targets=_values(block, "forbidden_modules"),
        groups=groups,
    )


def sibling_groups() -> tuple[SiblingGroup, ...]:
    """Return every sibling group across every layers contract.

    Returns:
        Groups in declared order.

    Raises:
        SurfaceError: If none are found. The delimiter defect lives here; a
            surface with no groups cannot express the thing it exists to check.
    """
    groups = tuple(group for contract in contracts() for group in contract.groups)
    if not groups:
        raise SurfaceError(
            "no `|` sibling group found in any layers contract. The P0 M0.1 "
            "delimiter defect is invisible to a surface that has none, which is "
            "the exact shape M-AUDIT.1 found in the mutation suite."
        )
    return groups


def declared_pairs() -> dict[tuple[str, str], tuple[str, ...]]:
    """Map every forbidden ordered import to the contracts expressing it.

    Layers contracts contribute their sibling groups; the vertical ordering is
    covered by the same contracts' position rules and is not expanded here.

    Returns:
        ``(importer, imported)`` mapped to the contract ids that forbid it.
    """
    found: dict[tuple[str, str], list[str]] = {}
    for contract in contracts():
        pairs = list(contract.forbidden_pairs())
        for group in contract.groups:
            pairs.extend(group.ordered_pairs())
        for pair in pairs:
            found.setdefault(_short(pair), []).append(contract.contract_id)
    return {pair: tuple(ids) for pair, ids in found.items()}


def _short(pair: tuple[str, str]) -> tuple[str, str]:
    """Strip the ``qrp.`` prefix so both files' spellings compare equal.

    Contract 2 writes ``qrp.strategies`` and contract 5 writes ``strategies``
    under a ``containers`` setting. They are the same package.

    Args:
        pair: An ordered import.

    Returns:
        The pair, without the root package prefix.
    """
    importer, imported = pair
    return (importer.removeprefix("qrp."), imported.removeprefix("qrp."))
