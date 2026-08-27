"""What the architecture forbids, enumerated from the architecture.

M-AUDIT.1 inverted the ``|`` delimiter on ``strategies|portfolio|risk`` in both
layers contracts and **all 26 mutation cases passed**. Two contracts silently
stopped enforcing and the gate built for exactly that defect did not notice.

The cause was not a bug in the gate. Nine of twenty-eight cases named a layers
contract, and every sibling-independence case joined a group *other* than the one
`roadmap.md` P0 M0.1 actually got wrong. `CLAUDE.md` states the rule as *"adding
a contract without a mutation case leaves it unverified"*, and that is the wrong
granularity: **the unit is the forbidden edge, not the contract.**

Why this module reads the architecture and not the tests
--------------------------------------------------------

A completeness check that derives its expectations from the tests it checks is
circular. It would have reported the delimiter gap as fully covered, because the
tests covered every group the tests knew about.

So the surface comes from two places, both of which are `BOUNDARY_FILES` and are
**read, never written**:

* ``architecture.md`` §3.2 — the ``-. FORBIDDEN .-x`` arrows in the second
  Mermaid graph, parsed mechanically rather than transcribed. Transcribing is how
  the Order FSM lost two edges (defect 20).
* ``.importlinter`` — every contract, and in a ``layers`` contract every sibling
  group, because a sibling group is a **separate enforcement mechanism** within
  one contract. That is precisely what the delimiter inversion defeats and what
  contract-level counting cannot see.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
ARCHITECTURE: Final = REPO_ROOT / "architecture.md"
CONTRACTS: Final = REPO_ROOT / ".importlinter"

#: A `X -. FORBIDDEN .-x Y` arrow in architecture.md 3.2's second Mermaid graph.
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
class LayerPosition:
    """One line of a ``layers`` contract, with its independence.

    A position holds one or more packages. ``independent`` records which
    delimiter joined them, and it is **the** semantic bit: ``|`` makes siblings
    mutually unimportable, ``:`` permits them to import each other. Inverting it
    is the P0 M0.1 defect, and it is invisible in any representation that keeps
    only the member names.

    import-linter refuses a mixed line ("Layer cannot have a mixture of
    independent and non-independent elements"), so one flag per position is
    complete rather than a simplification.

    Attributes:
        members: Packages at this position, **sorted** — order within a line
            carries no meaning either way, so sorting is canonicalisation and
            not information loss.
        independent: True for ``|``. Single-member positions are True
            vacuously and are recorded that way for a stable canonical form.
    """

    members: tuple[str, ...]
    independent: bool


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
        positions: Every layer line in declared order — **order is semantic**
            here, unlike everything else, because it *is* the dependency
            direction.
        containers: ``containers``, for a layers contract.
        exhaustive: Whether an undeclared top-level package fails the build.
        ignore_imports: Declared exemptions. Empty today; an addition is a
            widening, which is exactly what a pin exists to catch.
    """

    contract_id: str
    name: str
    kind: str
    sources: tuple[str, ...]
    targets: tuple[str, ...]
    groups: tuple[SiblingGroup, ...]
    positions: tuple[LayerPosition, ...] = ()
    containers: tuple[str, ...] = ()
    exhaustive: bool = False
    ignore_imports: tuple[str, ...] = ()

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
    """Extract the explicit FORBIDDEN arrows from ``architecture.md`` §3.2.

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
            "architecture.md 3.2 yielded no `-. FORBIDDEN .-x` arrows. Either the "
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
    lines = block.splitlines()
    header = re.compile(rf"^{key}\s*=\s*$")
    start = next((i for i, line in enumerate(lines) if header.match(line)), None)
    if start is None:
        return ()

    # Line-indexed rather than offset-indexed. The original searched with
    # `^key\s*=\s*$` and took `block[match.end():].splitlines()[1:]`, and when
    # M-GATE.5's presentation probe first fired this looked like the culprit --
    # `\s` matches a newline, so a greedy match could plausibly swallow the line
    # break and the next line's indent, leaving `[1:]` to drop a real entry.
    #
    # It does not. Measured against four spacing variants (trailing spaces,
    # padded `=`, tab indent), the two implementations agree exactly: `$` only
    # matches before the newline, so backtracking lands `match.end()` there and
    # the `[1:]` correctly drops an empty first element. The probe's own reflow
    # helper was discarding entries, not the parser.
    #
    # This form is kept because it says what it does without depending on that
    # backtracking argument, not because it fixed a defect. There was none.
    collected: list[str] = []
    for line in lines[start + 1 :]:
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
    positions: tuple[LayerPosition, ...] = ()
    sources: tuple[str, ...] = ()

    if kind == "layers":
        positions = tuple(_position(layer) for layer in _values(block, "layers"))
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
        positions=positions,
        containers=_values(block, "containers"),
        exhaustive=_scalar(block, "exhaustive").lower() in {"true", "yes", "1"},
        ignore_imports=_values(block, "ignore_imports"),
    )


def _position(layer: str) -> LayerPosition:
    """Parse one ``layers`` line into a canonical position.

    Args:
        layer: The line, e.g. ``qrp.strategies | qrp.portfolio | qrp.risk``.

    Returns:
        Its members and whether they are independent.
    """
    independent = "|" in layer or ":" not in layer
    parts = layer.replace("|", ":").split(":")
    return LayerPosition(
        members=tuple(sorted(part.strip() for part in parts if part.strip())),
        independent=independent,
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


def global_settings() -> dict[str, list[str]]:
    """Parse the ``[importlinter]`` block.

    ``root_packages`` decides what is analysed at all. Narrowing it to a
    package that does not exist would leave every contract trivially KEPT while
    the file still reads as nine enforced guarantees, so it belongs in the pin.

    Returns:
        Setting name to its values.
    """
    text = CONTRACTS.read_text(encoding="utf-8")
    head = text.split("[importlinter:contract:", 1)[0]
    settings: dict[str, list[str]] = {}
    for key in ("root_packages", "root_package", "include_external_packages"):
        values = _values(head, key)
        if values:
            settings[key] = sorted(values)
        else:
            scalar = _scalar(head, key)
            if scalar:
                settings[key] = [scalar]
    return settings


def canonical() -> str:
    """Render the contract file's semantics in a presentation-free form.

    **Order- and whitespace-independent by construction.** Contracts are sorted
    by id and every declared list is sorted, so reordering the source file or
    reflowing it produces byte-identical output. The one exception is
    ``positions``: a layers contract's line order *is* the dependency direction,
    so it is preserved.

    That distinction is the whole design. A pin that fires on cosmetic change
    gets updated reflexively, and a reflexively-updated pin protects nothing.

    Returns:
        Canonical JSON, stable across runs and platforms.
    """
    payload = {
        "settings": global_settings(),
        "contracts": [
            {
                "id": contract.contract_id,
                "type": contract.kind,
                "sources": sorted(contract.sources),
                "forbidden": sorted(contract.targets),
                "containers": sorted(contract.containers),
                "exhaustive": contract.exhaustive,
                "ignore_imports": sorted(contract.ignore_imports),
                "positions": [
                    {
                        "members": list(position.members),
                        "independent": position.independent,
                    }
                    for position in contract.positions
                ],
            }
            for contract in sorted(contracts(), key=lambda c: c.contract_id)
        ],
    }
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def canonical_hash() -> str:
    """Return the canonical form's SHA-256.

    Returns:
        Hex digest.
    """
    return hashlib.sha256(canonical().encode("utf-8")).hexdigest()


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
