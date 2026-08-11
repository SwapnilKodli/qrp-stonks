"""The contract semantics are pinned, and the pin is validated against §3.2.

M-GATE.4 left 144 of 172 ordered pairs as *Gap, expensive*: each is one entry in
a ``forbidden_modules`` list, and deleting an entry is a silent weakening no
mutation case sees. 144 more subprocesses was the wrong fix. This is the cheap
one, and it gives a **different guarantee**.

Two guarantees, not one
-----------------------

* A **mutation case** proves a gate *fires*: inject the edge, watch the named
  contract break (`governance.md` §8.1). 28 of 172 pairs have this.
* A **semantic pin** proves the contract file has not *changed*: parse it to
  canonical form and compare against a committed expectation. All 172 pairs have
  this, at zero subprocess cost, and it catches what no case can — a deleted
  ``forbidden_modules`` entry, a widened ``ignore_imports``, a package dropped
  from a layer.

**Neither replaces the other**, and they are reported in separate columns. A pin
presented as a firing proof would be the naming-stands-for-the-thing failure a
third time.

Why the pin is validated rather than snapshotted
------------------------------------------------

A snapshot freezes whatever is there **including anything already wrong**. Taken
in P0 it would have frozen the inverted ``|``/``:`` delimiter as correct and
reported green for the life of the project.

So every mechanically parseable ``-. FORBIDDEN .-x`` arrow in `ARCHITECTURE.md`
§3.2 is checked against the canonical form before the pin is trusted. §3.2's
prose rules (1)-(9) are broad — *"domain layers import only core"* — and are
**not** resolved into edges. Inventing an interpretation is the resolve-by-
assumption failure `governance.md` §8.6 forbids. They are counted as unvalidated
and reported as such.

What this adds over the tier gate — measured, not assumed
---------------------------------------------------------

``.importlinter`` is in ``check_tier_gating.py``'s ``BOUNDARY_FILES``, so that
gate already demands a ratified Tier 3+ ADR for an edit. Three probes in a
disposable clone established what it actually catches:

* a bare weakening with no ADR -> **exit 1**. Caught.
* the same weakening beside a ratified Tier 3 ADR **about object-store
  geography** -> ``boundary change to ['.importlinter'] is carried by
  ['docs/adr/0028-...']``, exit 0. The gate does not check the record is *about*
  the boundary file.
* the same weakening one commit later -> ``no boundary path touched``, exit 0,
  with the contracts silently permissive at HEAD.

The tier gate guards the **transition** and only against the base ref. This
guards the **state**, on every run, forever.

Usage:
    uv run python scripts/check_contract_pin.py
    uv run python scripts/check_contract_pin.py --update   # deliberate re-pin

Exit status:
    0  semantics match the pin and the architecture.
    1  a semantic difference, or an architecture arrow nothing expresses.
    2  the pin or the contract file could not be read.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Final

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.architecture.claim_surface import (
    SurfaceError,
    architecture_forbidden_edges,
    canonical,
    declared_pairs,
)

REPO_ROOT: Final = Path(__file__).resolve().parents[1]
PIN: Final = REPO_ROOT / "tests" / "architecture" / "importlinter_pin.json"

#: §3.2 states nine numbered rules. Five are drawn as `-. FORBIDDEN .-x` arrows
#: and are mechanically parseable; the rest are prose quantified over sets
#: ("domain layers import only core"). Cross-validation covers the five and
#: counts the four, rather than resolving prose into edges.
PROSE_RULES_UNVALIDATED: Final = 4
PROSE_RULE_REASON: Final = (
    "quantified prose, not a drawn edge: resolving it into pairs would mean "
    "inventing an interpretation of the architecture (GOVERNANCE.md 8.6)"
)


def _load_pin() -> dict[str, Any]:
    """Read the committed canonical form.

    Returns:
        The pinned structure.

    Raises:
        FileNotFoundError: If the pin is absent. A missing pin must never read
            as "nothing to compare"; that is the vacuous pass.
    """
    if not PIN.exists():
        # `relative_to` RAISES for a path outside the repository. This is the
        # FOURTH time that has bitten this project, and the third time inside
        # the branch that REPORTS a finding -- where it replaces the finding
        # with a traceback. Same fallback as check_doc_integrity._named.
        try:
            named = PIN.relative_to(REPO_ROOT).as_posix()
        except ValueError:
            named = PIN.as_posix()
        raise FileNotFoundError(
            f"{named} is missing. A pin check with no pin compares nothing and "
            f"would report OK."
        )
    parsed: dict[str, Any] = json.loads(PIN.read_text(encoding="utf-8"))
    return parsed


def _by_id(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Index a canonical payload's contracts.

    Args:
        payload: A canonical structure.

    Returns:
        Contract id to contract.
    """
    contracts: list[dict[str, Any]] = payload.get("contracts", [])
    return {contract["id"]: contract for contract in contracts}


def semantic_diff(pinned: dict[str, Any], current: dict[str, Any]) -> list[str]:
    """Describe every semantic difference in domain terms.

    A textual diff of JSON would say ``line 412 changed``. This says which
    contract stopped forbidding which import — the thing a reviewer has to
    decide about.

    Args:
        pinned: The committed structure.
        current: The structure parsed from disk now.

    Returns:
        One message per difference.
    """
    findings: list[str] = []

    if pinned.get("settings") != current.get("settings"):
        findings.append(
            f"[importlinter] settings changed: pinned "
            f"{pinned.get('settings')}, now {current.get('settings')}. "
            f"root_packages decides what is analysed at all — narrowing it "
            f"leaves every contract trivially KEPT."
        )

    was, now = _by_id(pinned), _by_id(current)
    for missing in sorted(set(was) - set(now)):
        findings.append(f"contract {missing} has been REMOVED entirely.")
    for added in sorted(set(now) - set(was)):
        findings.append(f"contract {added} is new and is not in the pin.")

    for contract_id in sorted(set(was) & set(now)):
        findings.extend(_contract_diff(contract_id, was[contract_id], now[contract_id]))
    return findings


def _contract_diff(
    contract_id: str, was: dict[str, Any], now: dict[str, Any]
) -> list[str]:
    """Describe one contract's semantic differences.

    Args:
        contract_id: Which contract.
        was: Pinned form.
        now: Current form.

    Returns:
        One message per difference.
    """
    findings: list[str] = []

    if was["type"] != now["type"]:
        findings.append(
            f"contract {contract_id} changed type: {was['type']} -> {now['type']}"
        )

    for field, verb in (("sources", "apply to"), ("forbidden", "forbid")):
        lost = sorted(set(was.get(field, [])) - set(now.get(field, [])))
        gained = sorted(set(now.get(field, [])) - set(was.get(field, [])))
        for entry in lost:
            findings.append(
                f"contract {contract_id} no longer {verb}s {entry} "
                f"(dropped from `{field}`) — a silent weakening"
            )
        for entry in gained:
            findings.append(f"contract {contract_id} now {verb}s {entry} (new)")

    lost_ignores = sorted(
        set(now.get("ignore_imports", [])) - set(was.get("ignore_imports", []))
    )
    for entry in lost_ignores:
        findings.append(
            f"contract {contract_id} gained the exemption `{entry}` in "
            f"`ignore_imports` — an exemption is a hole in the contract"
        )

    if was.get("exhaustive") != now.get("exhaustive"):
        findings.append(
            f"contract {contract_id} exhaustive: {was.get('exhaustive')} -> "
            f"{now.get('exhaustive')}. With it off, a new top-level package "
            f"needs no declared layer and drifts in unnoticed."
        )
    if sorted(was.get("containers", [])) != sorted(now.get("containers", [])):
        findings.append(
            f"contract {contract_id} containers: {was.get('containers')} -> "
            f"{now.get('containers')}"
        )

    findings.extend(_position_diff(contract_id, was, now))
    return findings


def _position_diff(
    contract_id: str, was: dict[str, Any], now: dict[str, Any]
) -> list[str]:
    """Describe layer-position differences, including delimiter inversion.

    Args:
        contract_id: Which contract.
        was: Pinned form.
        now: Current form.

    Returns:
        One message per difference.
    """
    old_positions: list[dict[str, Any]] = was.get("positions", [])
    new_positions: list[dict[str, Any]] = now.get("positions", [])

    if len(old_positions) != len(new_positions):
        return [
            f"contract {contract_id} has {len(new_positions)} layer positions; "
            f"the pin records {len(old_positions)}. A layer added or removed "
            f"changes the whole dependency order below it."
        ]

    findings: list[str] = []
    for index, (old, new) in enumerate(zip(old_positions, new_positions, strict=True)):
        if old["members"] != new["members"]:
            findings.append(
                f"contract {contract_id} layer {index} membership: "
                f"{old['members']} -> {new['members']}. A package dropped from "
                f"a layer stops being constrained by this contract."
            )
        elif old["independent"] != new["independent"]:
            findings.append(
                f"contract {contract_id} layer {index} "
                f"[{' | '.join(old['members'])}] is no longer INDEPENDENT "
                f"(`|` became `:`). Its members may now import each other and "
                f"the contract still reports KEPT — the ROADMAP P0 M0.1 defect."
            )
    return findings


def cross_validation() -> tuple[list[str], list[str]]:
    """Check every §3.2 arrow against what the contracts express.

    Returns:
        Matched descriptions, and unmatched ones.
    """
    pairs = declared_pairs()
    matched: list[str] = []
    unmatched: list[str] = []
    for importer, imported in architecture_forbidden_edges():
        forbidding = pairs.get((importer, imported), ())
        if forbidding:
            matched.append(f"{importer} -> {imported}  expressed by {forbidding[0]}")
        else:
            unmatched.append(
                f"{importer} -> {imported}: ARCHITECTURE.md 3.2 marks this "
                f"FORBIDDEN and NO contract expresses it."
            )
    return matched, unmatched


def main() -> int:
    """Compare the contract semantics against the validated pin.

    Returns:
        A process exit status.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--update",
        action="store_true",
        help="re-pin after a ratified Tier 3+ contract change",
    )
    arguments = parser.parse_args()

    try:
        current: dict[str, Any] = json.loads(canonical())
        matched, unmatched = cross_validation()
    # UnicodeDecodeError is a subclass of ValueError, NOT of OSError, so a
    # contract file holding a byte utf-8 cannot decode escaped this handler
    # entirely and surfaced as a traceback. Named exactly rather than broadened
    # to Exception: an unexpected failure must still crash loudly, because a
    # handler wide enough to catch everything converts every future defect into
    # a tidy exit 2 (M-GATE.6 §0.3).
    except (SurfaceError, OSError, UnicodeDecodeError) as error:
        sys.stderr.write(
            f"\ncheck_contract_pin: CANNOT READ THE CONTRACTS.\n\n"
            f"  {type(error).__name__}: {error}\n"
        )
        return 2

    # Cross-validation runs BEFORE the comparison, and before --update writes
    # anything. A pin taken over a file that disagrees with the architecture
    # freezes the disagreement and reports green forever.
    if unmatched:
        sys.stderr.write(
            "\ncheck_contract_pin: THE ARCHITECTURE AND THE CONTRACTS DISAGREE.\n\n"
        )
        sys.stderr.writelines(f"  {item}\n" for item in unmatched)
        sys.stderr.write(
            "\n  This is not a pin failure. The architecture declares something "
            "the\n  enforcement does not express, and adding the contract means "
            "editing\n  .importlinter — a boundary file, and Tier 3. Report it; "
            "do not\n  reconcile either side to make this pass.\n"
        )
        return 1

    if arguments.update:
        PIN.write_text(canonical(), encoding="utf-8")
        sys.stdout.write(
            f"check_contract_pin: re-pinned {len(current['contracts'])} contracts "
            f"after cross-validating {len(matched)} architecture edges.\n"
        )
        return 0

    try:
        pinned = _load_pin()
    except (FileNotFoundError, json.JSONDecodeError) as error:
        sys.stderr.write(f"\ncheck_contract_pin: PIN UNREADABLE.\n\n  {error}\n")
        return 2

    findings = semantic_diff(pinned, current)
    if findings:
        sys.stderr.write("\ncheck_contract_pin: CONTRACT SEMANTICS CHANGED.\n\n")
        sys.stderr.writelines(f"  {item}\n" for item in findings)
        sys.stderr.write(
            "\n  Presentation is ignored: reordering contracts or entries, or "
            "reflowing\n  whitespace, does not reach this message. Every line "
            "above is a change in\n  what is ENFORCED.\n\n"
            "  A contract change is Tier 3 (GOVERNANCE.md 4.2). Land the "
            "ratified ADR,\n  then re-pin deliberately:\n\n"
            "      uv run python scripts/check_contract_pin.py --update\n"
        )
        return 1

    sys.stdout.write(
        f"check_contract_pin: {len(current['contracts'])} contracts match the pin; "
        f"{len(matched)} architecture edges cross-validated, "
        f"{PROSE_RULES_UNVALIDATED} prose rules unvalidated. OK\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
