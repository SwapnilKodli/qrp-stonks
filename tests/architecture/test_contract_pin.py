"""The pin fires on every semantic change, and never on presentation.

`governance.md` §8.1: a gate is trusted once observed to fail on known-bad
input. Three mutation classes are observed firing here, and a fourth probe is
just as important — **the reorder must pass**. A pin that fires on cosmetic
change gets updated reflexively, and a reflexively-updated pin protects nothing.

Every mutation is applied to a **copy** of ``.importlinter`` in ``tmp_path``. The
real contract file is a boundary file and is never written.
"""

from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path
from typing import Any, Final

import pytest
from check_contract_pin import PIN, cross_validation, semantic_diff

from tests.architecture import claim_surface

#: Measured by M-GATE.5 against ARCHITECTURE.md 3.2. Five of §3.2's nine rules
#: are drawn as `-. FORBIDDEN .-x` arrows; the other four are prose quantified
#: over sets and are NOT resolved into edges.
EXPECTED_ARROWS: Final = 5


@pytest.fixture
def pinned() -> dict[str, Any]:
    """Load the committed pin.

    Returns:
        The canonical structure.
    """
    parsed: dict[str, Any] = json.loads(PIN.read_text(encoding="utf-8"))
    return parsed


def _diff_against(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    pinned: dict[str, Any],
    mutate: str,
) -> list[str]:
    """Canonicalise a mutated copy and diff it against the pin.

    Args:
        monkeypatch: Redirects the parser at the copy.
        tmp_path: Scratch tree.
        pinned: The committed structure.
        mutate: The mutated contract-file text.

    Returns:
        Semantic findings.
    """
    copy = tmp_path / ".importlinter"
    copy.write_text(mutate, encoding="utf-8")
    monkeypatch.setattr(claim_surface, "CONTRACTS", copy)

    return semantic_diff(pinned, json.loads(claim_surface.canonical()))


def _real() -> str:
    """Read the real contract file.

    Returns:
        Its text.
    """
    return claim_surface.CONTRACTS.read_text(encoding="utf-8")


# --- the pin matches today ---------------------------------------------------


def test_the_pin_matches_the_contract_file(pinned: dict[str, Any]) -> None:
    """The control. A pin that never matches blocks every run.

    Args:
        pinned: The committed structure.
    """
    assert semantic_diff(pinned, json.loads(claim_surface.canonical())) == []


def test_the_pin_is_not_empty(pinned: dict[str, Any]) -> None:
    """Class B. A pin over zero contracts matches anything.

    Args:
        pinned: The committed structure.
    """
    assert len(pinned["contracts"]) == 9
    assert pinned["settings"]["root_packages"] == ["qrp"]


# --- cross-validation, not snapshotting --------------------------------------


def test_the_pin_is_cross_validated_against_the_architecture() -> None:
    """A snapshot freezes whatever is there, including anything already wrong.

    Taken in P0 this pin would have frozen the inverted delimiter as correct.
    """
    matched, unmatched = cross_validation()

    assert unmatched == []
    assert len(matched) == EXPECTED_ARROWS


def test_prose_rules_are_counted_not_resolved() -> None:
    """§3.2's quantified rules stay unvalidated, deliberately.

    Resolving *"domain layers import only core"* into pairs would mean inventing
    an interpretation of the architecture, which `governance.md` §8.6 forbids.
    The count is reported instead.
    """
    from check_contract_pin import PROSE_RULE_REASON, PROSE_RULES_UNVALIDATED

    assert PROSE_RULES_UNVALIDATED == 4
    assert "8.6" in PROSE_RULE_REASON


# --- it fires on each semantic class -----------------------------------------


def test_a_deleted_forbidden_entry_fires(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pinned: dict[str, Any]
) -> None:
    """The 144-pair gap M-GATE.4 left open, closed.

    Args:
        monkeypatch: Redirects the parser.
        tmp_path: Scratch tree.
        pinned: The committed structure.
    """
    mutated = _real().replace(
        "    qrp.risk\n    qrp.execution\n", "    qrp.execution\n", 1
    )
    assert mutated != _real()

    findings = _diff_against(monkeypatch, tmp_path, pinned, mutated)

    assert any("no longer forbids qrp.risk" in finding for finding in findings)


def test_an_inverted_delimiter_fires(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pinned: dict[str, Any]
) -> None:
    """Second line of defence behind the mutation cases.

    Args:
        monkeypatch: Redirects the parser.
        tmp_path: Scratch tree.
        pinned: The committed structure.
    """
    mutated = _real().replace(
        "    qrp.strategies | qrp.portfolio | qrp.risk",
        "    qrp.strategies : qrp.portfolio : qrp.risk",
    )
    assert mutated != _real()

    findings = _diff_against(monkeypatch, tmp_path, pinned, mutated)

    assert any("no longer INDEPENDENT" in finding for finding in findings)


def test_an_added_exemption_fires(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pinned: dict[str, Any]
) -> None:
    """An exemption is a hole in the contract, and there are none today.

    Args:
        monkeypatch: Redirects the parser.
        tmp_path: Scratch tree.
        pinned: The committed structure.
    """
    mutated = _real().replace(
        "[importlinter:contract:3-strategies-may-not-import-risk-or-execution]\n",
        "[importlinter:contract:3-strategies-may-not-import-risk-or-execution]\n"
        "ignore_imports =\n    qrp.strategies.momentum -> qrp.risk\n",
        1,
    )
    assert mutated != _real()

    findings = _diff_against(monkeypatch, tmp_path, pinned, mutated)

    assert any("gained the exemption" in finding for finding in findings)


def test_a_removed_contract_fires(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pinned: dict[str, Any]
) -> None:
    """Deleting a contract outright is the loudest weakening of all.

    Args:
        monkeypatch: Redirects the parser.
        tmp_path: Scratch tree.
        pinned: The committed structure.
    """
    text = _real()
    blocks = re.split(r"(?=^\[importlinter:contract:)", text, flags=re.MULTILINE)
    mutated = "".join(b for b in blocks if "contract:6-" not in b[:60])

    # contracts() refuses fewer than nine, which is itself the guard firing.
    with pytest.raises(claim_surface.SurfaceError, match="nine are declared"):
        _diff_against(monkeypatch, tmp_path, pinned, mutated)


# --- and NOT on presentation -------------------------------------------------


def _reordered(text: str) -> str:
    """Reorder and reflow without changing meaning.

    Shuffles contract blocks, shuffles the entries inside every declared list,
    and pads the delimiters. Nothing about what is enforced changes.

    Args:
        text: The contract file.

    Returns:
        A presentation-only variant.
    """
    head, *blocks = re.split(r"(?=^\[importlinter:contract:)", text, flags=re.MULTILINE)
    shuffled = list(blocks)
    random.Random(20260811).shuffle(shuffled)
    header = re.compile(
        r"^(source_modules|forbidden_modules|modules|containers)\s*=\s*$"
    )

    def shuffle_entries(block: str) -> str:
        out: list[str] = []
        buffer: list[str] = []
        collecting = False

        def flush() -> None:
            nonlocal buffer, collecting
            random.Random(7).shuffle(buffer)
            out.extend(buffer)
            buffer, collecting = [], False

        for line in block.splitlines():
            if collecting:
                if line.startswith((" ", "\t")) and line.strip():
                    buffer.append(line)
                    continue
                flush()
            if header.match(line):
                out.append(line)
                collecting = True
                continue
            out.append(line)
        if collecting:
            flush()
        return "\n".join(out) + "\n"

    body = "".join(shuffle_entries(block) for block in shuffled)
    return head + body.replace(" | ", "  |  ").replace(" = ", "   =   ")


def test_reordering_and_reflowing_does_not_fire(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pinned: dict[str, Any]
) -> None:
    """As important as the three above.

    A pin that fires on cosmetic change gets updated reflexively, and a
    reflexively-updated pin protects nothing.

    Args:
        monkeypatch: Redirects the parser.
        tmp_path: Scratch tree.
        pinned: The committed structure.
    """
    mutated = _reordered(_real())

    assert mutated != _real(), "the reorder changed nothing, so this proves nothing"
    assert _diff_against(monkeypatch, tmp_path, pinned, mutated) == []


def test_the_canonical_hash_survives_reordering(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Byte-identical, not merely difference-free.

    Args:
        monkeypatch: Redirects the parser.
        tmp_path: Scratch tree.
    """
    before = claim_surface.canonical_hash()

    copy = tmp_path / ".importlinter"
    copy.write_text(_reordered(_real()), encoding="utf-8")
    monkeypatch.setattr(claim_surface, "CONTRACTS", copy)

    assert claim_surface.canonical_hash() == before


# --- the command-line surface ------------------------------------------------


def test_main_passes_on_the_real_tree(monkeypatch: pytest.MonkeyPatch) -> None:
    """The control.

    Args:
        monkeypatch: Sets argv.
    """
    import check_contract_pin

    monkeypatch.setattr(sys, "argv", ["check_contract_pin.py"])

    assert check_contract_pin.main() == 0


def test_main_fails_on_a_semantic_change(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A weakened contract file must exit non-zero, not merely print.

    Args:
        monkeypatch: Redirects the parser and sets argv.
        tmp_path: Scratch tree.
    """
    import check_contract_pin

    copy = tmp_path / ".importlinter"
    copy.write_text(
        _real().replace("    qrp.risk\n    qrp.execution\n", "    qrp.execution\n", 1),
        encoding="utf-8",
    )
    monkeypatch.setattr(claim_surface, "CONTRACTS", copy)
    monkeypatch.setattr(sys, "argv", ["check_contract_pin.py"])

    assert check_contract_pin.main() == 1


def test_a_missing_pin_refuses_rather_than_passing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """No pin must never read as "nothing to compare".

    Args:
        monkeypatch: Redirects the pin path and sets argv.
        tmp_path: Scratch tree.
    """
    import check_contract_pin

    monkeypatch.setattr(check_contract_pin, "PIN", tmp_path / "absent.json")
    monkeypatch.setattr(sys, "argv", ["check_contract_pin.py"])

    assert check_contract_pin.main() == 2


def test_update_rewrites_the_pin_and_then_matches(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``--update`` must produce a pin the very next run accepts.

    Otherwise a legitimate, ratified contract change could never be landed.

    Args:
        monkeypatch: Redirects the pin path and sets argv.
        tmp_path: Scratch tree.
    """
    import check_contract_pin

    target = tmp_path / "pin.json"
    monkeypatch.setattr(check_contract_pin, "PIN", target)

    monkeypatch.setattr(sys, "argv", ["check_contract_pin.py", "--update"])
    assert check_contract_pin.main() == 0

    monkeypatch.setattr(sys, "argv", ["check_contract_pin.py"])
    assert check_contract_pin.main() == 0


def test_update_refuses_when_the_architecture_disagrees(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``--update`` must not be a way to freeze a drifted contract file.

    Cross-validation runs before the write. Without that ordering, re-pinning
    would launder a contract file that no longer expresses what §3.2 declares —
    which is the snapshot trap this pin exists to avoid.

    Args:
        monkeypatch: Redirects the parser and pin path, and sets argv.
        tmp_path: Scratch tree.
    """
    import check_contract_pin

    # Drop qrp.learning from contract 8, which §3.2 draws as FORBIDDEN three
    # times over. The canonical form is now missing an architecture-declared edge.
    # Targeted at contract 8 by splitting on its header. A plain `.replace(..., 1)`
    # on the three-line block hits CONTRACT 1 first, whose all-packages list
    # happens to contain the same three names consecutively — and contract 8
    # still expressed the edge, so the probe passed while testing nothing.
    blocks = re.split(r"(?=^\[importlinter:contract:)", _real(), flags=re.MULTILINE)
    mutated = "".join(
        block.replace("    qrp.learning\n", "")
        if block.startswith("[importlinter:contract:8-")
        else block
        for block in blocks
    )
    assert mutated != _real()

    copy = tmp_path / ".importlinter"
    copy.write_text(mutated, encoding="utf-8")
    target = tmp_path / "pin.json"
    monkeypatch.setattr(claim_surface, "CONTRACTS", copy)
    monkeypatch.setattr(check_contract_pin, "PIN", target)
    monkeypatch.setattr(sys, "argv", ["check_contract_pin.py", "--update"])

    assert check_contract_pin.main() == 1
    assert not target.exists(), "--update wrote a pin over a drifted contract file"


# --- what the pin covers, stated separately from what fires ------------------


def test_every_ordered_pair_is_pin_protected() -> None:
    """The pin covers the canonical form, so it covers every declared pair.

    Stated as an assertion rather than a claim in prose. The firing-proof count
    is a **separate** number and the two are never added.
    """
    from check_gate_coverage import coverage_accounting

    accounting = coverage_accounting()

    assert accounting["total"] == 173
    assert accounting["firing_and_pin"] + accounting["pin_only"] == accounting["total"]
    assert accounting["neither"] == 0
    assert accounting["firing_only"] == 0, (
        "a pair with a firing proof but no pin would mean the pin does not "
        "cover the whole canonical form, which is its entire premise"
    )
