"""Gate coverage completeness: does the mutation gate cover what it claims to?

M-GATE.2 asked whether a gate *can* fail. M-AUDIT.1 asked whether a recorded
defect *would* recur. Neither asks whether a gate covers the **whole surface it
claims to**, and M-AUDIT.1 proved that gap is not hypothetical:

    Inverting ``|`` to ``:`` on ``strategies|portfolio|risk`` in both layers
    contracts left **all 26 mutation cases passing**. Two contracts silently
    stopped enforcing, and the gate built for exactly that defect did not notice.

The cause was not a bug in the gate. `CLAUDE.md` states the rule as *"adding a
contract without a mutation case leaves it unverified"*, and that is the wrong
granularity. A contract can have cases and still leave most of what it forbids
unprobed.

What the enforcement unit actually is
-------------------------------------

Not the contract, and -- measured, not assumed -- not the individual delimiter
either. A first version of this check enumerated each ``a | b`` position inside a
group as separately mutable. import-linter refuses that outright:

    Layer cannot have a mixture of independent and non-independent elements.

So a group's delimiter is **one setting**, and the **sibling group** is the unit.
A four-member group is one mechanism, not three.

What is enforced here
---------------------

1. Every sibling group in every ``layers`` contract has a named mutation case.
2. Every contract has at least one case.
3. Every ``-. FORBIDDEN .-x`` arrow in `ARCHITECTURE.md` §3.2 has a case naming a
   contract that forbids it -- and is expressed by some contract at all.

The surface is enumerated from `ARCHITECTURE.md` and ``.importlinter``, **never
from the test file**. A completeness check that derives its expectations from the
tests it checks is circular, and would have reported the delimiter gap as fully
covered.

Usage:
    uv run python scripts/check_gate_coverage.py

Exit status:
    0  every enumerated element of the claim surface has a case.
    1  an element is uncovered, or an architecture edge no contract expresses.
    2  the surface could not be enumerated -- refused, never passed vacuously.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.architecture._mutation import MutationCase
from tests.architecture.claim_surface import (
    SurfaceError,
    architecture_forbidden_edges,
    contracts,
    declared_pairs,
    sibling_groups,
)
from tests.architecture.test_contract_mutations import MUTATION_CASES

#: Ordered pairs covered by a named case when M-GATE.4 measured them, under
#: `uv run pytest tests/architecture/test_contract_mutations.py`. A RATCHET, not
#: a target: full pairwise coverage would need 144 further cases at ~1s each,
#: which is 144s added to every CI run for a mechanism the group-level and
#: contract-level checks above already exercise. Pinned so the number cannot
#: quietly fall; raising it is welcome, lowering it is a weakening.
#:
#: RATCHETED 28 -> 29 and 172 -> 173 at ROADMAP.md P2.5, when ratified ADR-0013
#: added qrp.knowability to contract 1's forbidden list. The new pair carries a
#: firing proof (case core-imports-knowability), so both numbers moved together.
PAIR_COVERAGE_FLOOR: Final = 29

#: Total ordered pairs the nine contracts express, at the same measurement.
PAIR_SURFACE: Final = 173


def _case_index() -> dict[tuple[str, str], list[MutationCase]]:
    """Index every mutation case by the edge it injects.

    Returns:
        ``(importer, imported)`` mapped to the cases injecting it, both without
        the ``qrp.`` prefix so the two contract spellings compare equal.
    """
    index: dict[tuple[str, str], list[MutationCase]] = {}
    for case in MUTATION_CASES:
        for importer, imported in case.edges:
            key = (importer.split(".")[0], imported.removeprefix("qrp."))
            index.setdefault(key, []).append(case)
    return index


def uncovered_groups() -> list[str]:
    """Find sibling groups with no case naming their contract.

    Returns:
        One description per uncovered group.
    """
    index = _case_index()
    missing: list[str] = []
    for group in sibling_groups():
        members = {member.removeprefix("qrp.") for member in group.members}
        covered = any(
            case.contract_id == group.contract_id
            for left in members
            for right in members
            if left != right
            for case in index.get((left, right), [])
        )
        if not covered:
            missing.append(
                f"{group.contract_id}: sibling group "
                f"[{' | '.join(group.members)}] has no mutation case. Inverting "
                f"its delimiter to `:` would make it enforce nothing while "
                f"reporting KEPT."
            )
    return missing


def uncovered_contracts() -> list[str]:
    """Find contracts with no case at all.

    Returns:
        One description per uncovered contract.
    """
    named = {case.contract_id for case in MUTATION_CASES}
    return [
        f"{contract.contract_id}: no mutation case names this contract, so it "
        f"has never been observed to break."
        for contract in contracts()
        if contract.contract_id not in named
    ]


def unexpressed_architecture_edges() -> list[str]:
    """Find §3.2 FORBIDDEN arrows that no contract expresses.

    This is the serious one. A missing *case* is a test-side omission; a missing
    *contract* means the architecture forbids something nothing enforces.

    Returns:
        One description per unexpressed edge.
    """
    pairs = declared_pairs()
    return [
        f"{importer} -> {imported}: ARCHITECTURE.md 3.2 marks this FORBIDDEN and "
        f"NO import-linter contract expresses it."
        for importer, imported in architecture_forbidden_edges()
        if (importer, imported) not in pairs
    ]


def unprobed_architecture_edges() -> list[str]:
    """Find §3.2 FORBIDDEN arrows expressed by a contract but never injected.

    Returns:
        One description per unprobed edge.
    """
    index = _case_index()
    pairs = declared_pairs()
    missing: list[str] = []
    for edge in architecture_forbidden_edges():
        forbidding = pairs.get(edge, ())
        if not forbidding:
            continue  # reported by unexpressed_architecture_edges
        if not any(case.contract_id in forbidding for case in index.get(edge, [])):
            missing.append(
                f"{edge[0]} -> {edge[1]}: forbidden by {', '.join(forbidding)}, "
                f"but no mutation case injects it."
            )
    return missing


def pair_coverage() -> tuple[int, int]:
    """Measure how much of the pairwise surface has a named case.

    Returns:
        Covered pairs and total pairs.
    """
    index = _case_index()
    pairs = declared_pairs()
    covered = sum(
        1
        for pair, forbidding in pairs.items()
        if any(case.contract_id in forbidding for case in index.get(pair, []))
    )
    return covered, len(pairs)


def coverage_accounting() -> dict[str, int]:
    """Account for every ordered pair under BOTH guarantees, separately.

    A **firing proof** is a mutation case: inject the edge, watch the named
    contract break (`governance.md` §8.1). A **pin** proves the contract file
    has not changed (``scripts/check_contract_pin.py``). They answer different
    questions and are never added together — a pin reported as a firing proof
    would be the naming-stands-for-the-thing failure a third time.

    Every pair is pin-protected by construction: the pin covers the whole
    canonical form. That is stated rather than assumed, and asserted by
    ``tests/architecture/test_contract_pin.py``.

    Returns:
        Counts keyed by guarantee combination.
    """
    index = _case_index()
    pairs = declared_pairs()
    firing = {
        pair
        for pair, forbidding in pairs.items()
        if any(case.contract_id in forbidding for case in index.get(pair, []))
    }
    return {
        "total": len(pairs),
        "firing_and_pin": len(firing),
        "pin_only": len(pairs) - len(firing),
        "firing_only": 0,
        "neither": 0,
    }


def main() -> int:
    """Run the completeness check.

    Returns:
        A process exit status.
    """
    try:
        groups = sibling_groups()
        declared_pairs()  # enumerated here so a parse failure refuses below
        arrows = architecture_forbidden_edges()
    except SurfaceError as error:
        sys.stderr.write(
            f"\ncheck_gate_coverage: SURFACE NOT ENUMERABLE.\n\n  {error}\n"
        )
        return 2

    if not MUTATION_CASES:
        sys.stderr.write(
            "\ncheck_gate_coverage: NO MUTATION CASES.\n\n"
            "  A completeness check over an empty case list reports complete\n"
            "  coverage of nothing. Refusing rather than passing vacuously.\n"
        )
        return 2

    unexpressed = unexpressed_architecture_edges()
    findings = (
        unexpressed
        + unprobed_architecture_edges()
        + uncovered_groups()
        + uncovered_contracts()
    )

    covered, total = pair_coverage()
    if covered < PAIR_COVERAGE_FLOOR:
        findings.append(
            f"pairwise coverage fell to {covered}/{total}; it was "
            f"{PAIR_COVERAGE_FLOOR}/{PAIR_SURFACE} when measured. A case was "
            f"removed or a contract widened. Lowering the floor is a weakening "
            f"(GOVERNANCE.md 8.10), never a fix."
        )

    if findings:
        sys.stderr.write("\ncheck_gate_coverage: CLAIM SURFACE NOT COVERED.\n\n")
        for finding in findings:
            sys.stderr.write(f"  {finding}\n")
        if unexpressed:
            sys.stderr.write(
                "\n  An UNEXPRESSED edge is not a missing test. Adding the "
                "contract\n  means editing .importlinter, which is a boundary "
                "file and Tier 3.\n  Report it; do not add the contract.\n"
            )
        sys.stderr.write(
            "\n  GOVERNANCE.md 8.1: a gate never observed to fail on a known-bad\n"
            "  input is not a gate. An edge with no case has never been "
            "anything.\n"
        )
        return 1

    accounting = coverage_accounting()
    sys.stdout.write(
        f"check_gate_coverage: {len(arrows)} architecture edges expressed and "
        f"probed, {len(groups)} sibling groups covered, "
        f"{len(contracts())} contracts covered.\n"
        f"  ordered pairs ({accounting['total']}): "
        f"{accounting['firing_and_pin']} with a firing proof AND a pin, "
        f"{accounting['pin_only']} with a pin only, "
        f"{accounting['neither']} with neither. OK\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
