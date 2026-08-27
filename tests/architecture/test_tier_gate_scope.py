"""Standing gate: a carrying ADR must declare the boundary path it carries.

The defect
----------

Phase 2 of `scripts/check_tier_gating.py` accepted **any** ratified Tier 3+ ADR
present in the diff. M-CI.2's citation sweep touched 22 of them, and the gate
reported a boundary change to five constitutions as *"carried by"* records that
say nothing about it.

That is green-while-measuring-nothing — this project's most-repeated defect, and
its **eighth** recorded instance — sitting in the gate that guards the
constitutions. The gate was not broken by the sweep; the sweep revealed that its
rule had never required the record to be *about* the change.

Why prose cannot be the test
----------------------------

Every ADR cites a constitution. ADR-0021 amends `architecture.md` and names it;
ADR-0030 forbids spending and names `tech_stack.md` just as often. A rule keyed
on *"the record mentions the path"* would be satisfied by almost the whole
register — which is the situation it exists to fix.

So the record must **declare** its scope, in its header, in a field:

    - **Boundary:** architecture.md, qrp/core/

It cannot be satisfied incidentally because a header field is typed
deliberately, names an exact path, survives no mechanical sweep, and belongs to
a record that must also be **ratified** — so declaring a boundary is a
Founder-visible act rather than an author's.

Every test below runs against a real temporary git repository, so the diff, the
base resolution and the header parsing are the ones the gate uses in anger.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Final

import check_tier_gating
import pytest
from _g1_claims import ClaimError

#: A ratified Tier 4 header with a well-formed reversal cost — everything the
#: gate demanded before M-GATE.12, and nothing more.
_RATIFIED: Final = """# ADR-0099: a record

- **Status:** Accepted — ratified 2026-08-12 by Founder (S. Kodli)
- **Tier:** 4
- **Reversal-Cost:** files=1, lines=1 — a fixture record for the scope gate.
{scope}
## Context

It cites architecture.md and governance.md, as every record does.
"""


def repository(tmp_path: Path, scope: str) -> Path:
    """Build a git repository with a boundary change and one ratified ADR.

    Args:
        tmp_path: Pytest's temporary directory.
        scope: The ``Boundary:`` line to place in the header, or ``""`` for a
            record that declares none.

    Returns:
        The repository root.
    """
    (tmp_path / "docs" / "adr").mkdir(parents=True)
    (tmp_path / "architecture.md").write_text("# architecture\n\noriginal\n", "utf-8")
    (tmp_path / "docs" / "adr" / "0099-a-record.md").write_text(
        _RATIFIED.format(scope=""), "utf-8"
    )
    for command in (
        ["git", "init", "-q", "-b", "main"],
        ["git", "config", "user.email", "gate@example.invalid"],
        ["git", "config", "user.name", "gate"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "base"],
    ):
        subprocess.run(command, cwd=tmp_path, check=True)

    # The boundary change, and the ADR edited alongside it. The record's BODY is
    # touched as well, which is the whole point: a mechanical sweep edits records
    # that say nothing about the change, and before M-GATE.12 being present in
    # the diff was accepted as authorisation.
    (tmp_path / "architecture.md").write_text("# architecture\n\namended\n", "utf-8")
    (tmp_path / "docs" / "adr" / "0099-a-record.md").write_text(
        _RATIFIED.format(scope=scope) + "\nA sweep reflowed this line.\n", "utf-8"
    )
    return tmp_path


def run(root: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[int, str, str]:
    """Run the gate against a repository.

    Args:
        root: The repository.
        monkeypatch: Pytest's patcher.

    Returns:
        Exit status, stdout and stderr.
    """
    monkeypatch.setattr(check_tier_gating, "REPO_ROOT", root)
    monkeypatch.setattr("sys.argv", ["check_tier_gating.py", "--base", "HEAD"])
    out: list[str] = []
    err: list[str] = []
    monkeypatch.setattr("sys.stdout.write", out.append)
    monkeypatch.setattr("sys.stderr.write", err.append)
    status = check_tier_gating.main()
    return status, "".join(out), "".join(err)


# --- the declared scope, read and matched ------------------------------------


def test_a_record_without_the_field_declares_nothing() -> None:
    """Every record written before M-GATE.12 is in this state, deliberately."""
    assert check_tier_gating.parse_boundary(_RATIFIED.format(scope="")) == frozenset()


def test_the_field_is_read_from_the_header_only() -> None:
    """Prose is a citation; the header is a claim of scope.

    A record discussing boundaries in its argument has not declared one, which
    is the whole distinction the field exists to draw.
    """
    prose = _RATIFIED.format(scope="") + "\n- **Boundary:** architecture.md\n"

    assert check_tier_gating.parse_boundary(prose) == frozenset()


def test_a_declared_path_is_matched_exactly() -> None:
    """Naming one constitution does not authorise another."""
    declared = check_tier_gating.parse_boundary(
        _RATIFIED.format(scope="- **Boundary:** architecture.md\n")
    )

    assert check_tier_gating.authorises(declared, "architecture.md")
    assert not check_tier_gating.authorises(declared, "governance.md")


def test_a_trailing_slash_declares_a_directory() -> None:
    """``BOUNDARY_PREFIXES`` names directories, so a scope must be able to."""
    declared = check_tier_gating.parse_boundary(
        _RATIFIED.format(scope="- **Boundary:** qrp/core/\n")
    )

    assert check_tier_gating.authorises(declared, "qrp/core/ports/trading.py")
    assert not check_tier_gating.authorises(declared, "qrp/ml/registry/client.py")


def test_a_path_without_a_slash_does_not_reach_into_a_package() -> None:
    """The control for the rule above: exact means exact."""
    declared = check_tier_gating.parse_boundary(
        _RATIFIED.format(scope="- **Boundary:** qrp/core\n")
    )

    assert not check_tier_gating.authorises(declared, "qrp/core/ports/trading.py")


# --- end to end, both directions ---------------------------------------------


def test_an_incidentally_edited_ratified_adr_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SV-1a. The exact shape M-CI.2's sweep produced, now refused.

    The ADR is Tier 4, ``Accepted``, carries a well-formed reversal cost, and is
    edited in the same commit as the boundary change. Before M-GATE.12 that was
    sufficient. It declares no scope, so it no longer is.
    """
    status, _, err = run(repository(tmp_path, scope=""), monkeypatch)

    assert status == 1
    assert "DECLARES NO SCOPE FOR THIS CHANGE" in err
    assert "architecture.md" in err
    assert "Being edited in the same commit is not authorisation" in err


def test_a_record_declaring_the_path_carries_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SV-1b. The negative control, and it is what keeps the gate usable.

    Without this the rule would refuse every boundary change including the
    legitimate ones, which is a different failure and no better.
    """
    root = repository(tmp_path, scope="- **Boundary:** architecture.md\n")

    status, out, _ = run(root, monkeypatch)

    assert status == 0
    assert "declared-scope ADR(s)" in out
    assert "0099-a-record.md" in out


def test_a_record_declaring_a_different_path_does_not_carry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Declaring *a* boundary is not declaring *this* one."""
    root = repository(tmp_path, scope="- **Boundary:** governance.md\n")

    status, _, err = run(root, monkeypatch)

    assert status == 1
    assert "DECLARES NO SCOPE" in err


def test_no_boundary_change_needs_no_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The gate engages on boundary paths and stays out of the way otherwise."""
    root = repository(tmp_path, scope="")
    (root / "architecture.md").write_text("# architecture\n\noriginal\n", "utf-8")

    status, out, _ = run(root, monkeypatch)

    assert status == 0
    assert "no boundary path touched" in out


def test_no_existing_record_declares_a_scope() -> None:
    """The strengthening takes effect immediately, and this measures that.

    If a record ever gains the field, this fails and tells the next author to
    read it rather than assume the register is untouched. That is the point: a
    declared scope is a deliberate, reviewable act, and the count of them should
    never move by accident.
    """
    declaring = sorted(
        path.name
        for path in check_tier_gating.adr_files()
        if check_tier_gating.parse_boundary(path.read_text(encoding="utf-8"))
    )

    assert declaring == [], (
        f"these records now declare a boundary scope: {declaring}. That is not a "
        f"failure -- it is how a boundary change is authorised -- but it is a "
        f"deliberate act, so update this test and say which change it carried."
    )


# --- U2: a claim may name a directory ----------------------------------------

_CLAIM: Final = """# G1-0099: a docstring citation in the kernel

- **Ruling:** governance.md 4.2.1 clause 3 — correction of fact
- **File:** {target}
- **Reversion-Test:** tests/architecture/test_tier_gate_scope.py
- **Measurement:** `ls` of the repository root shows the constitutions are
  lower-case on disk, so the upper-case spelling corrected below names no file.
  Measured by the first CI run, which failed four jobs on exactly this.

## Corrections

### 1

- **Was:** `# cites ARCHITECTURE-UPPER for the port contract`
- **Now:** `# cites architecture.md for the port contract`
"""


def kernel_repository(tmp_path: Path, target: str) -> Path:
    """Build a repository whose boundary change is inside ``qrp/core/``.

    Args:
        tmp_path: Pytest's temporary directory.
        target: The claim's ``File:`` value.

    Returns:
        The repository root.
    """
    kernel = tmp_path / "qrp" / "core"
    kernel.mkdir(parents=True)
    (kernel / "order.py").write_text(
        "# cites ARCHITECTURE-UPPER for the port contract\n", "utf-8"
    )
    (tmp_path / "docs" / "g1").mkdir(parents=True)
    (tmp_path / "tests" / "architecture").mkdir(parents=True)
    (tmp_path / "tests" / "architecture" / "test_tier_gate_scope.py").write_text(
        "# the reversion test the claim cites\n", "utf-8"
    )
    for command in (
        ["git", "init", "-q", "-b", "main"],
        ["git", "config", "user.email", "gate@example.invalid"],
        ["git", "config", "user.name", "gate"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "base"],
    ):
        subprocess.run(command, cwd=tmp_path, check=True)

    (kernel / "order.py").write_text(
        "# cites architecture.md for the port contract\n", "utf-8"
    )
    (tmp_path / "docs" / "g1" / "0099-kernel-citation.md").write_text(
        _CLAIM.format(target=target), "utf-8"
    )
    return tmp_path


def test_a_claim_naming_a_directory_carries_a_kernel_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SV-2. The gap M-CI.2 recorded, closed.

    ``BOUNDARY_PREFIXES`` makes every edit under ``qrp/core/`` a boundary change,
    and M-CI.2's citation sweep touched nineteen such modules that no claim could
    name. A ``File:`` ending in a slash now carries them.

    This is **conformance, not a widening**: ruling G1 already makes a correction
    of fact Tier 2 *"regardless of file class"*, and the form implemented only
    the file half. Every bound is untouched — each changed line is still quoted
    and each pair is still normative-invariant.
    """
    root = kernel_repository(tmp_path, target="qrp/core/")
    monkeypatch.setattr(check_tier_gating, "REPO_ROOT", root)

    authorised = check_tier_gating.claims_authorise(
        "HEAD",
        ["qrp/core/order.py"],
        ["qrp/core/order.py", "docs/g1/0099-kernel-citation.md"],
    )

    assert authorised == ["docs/g1/0099-kernel-citation.md"]


def test_a_claim_naming_a_file_does_not_reach_the_rest_of_the_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The bound. Without the slash, a claim carries exactly what it names.

    Otherwise the prefix form would be a way to authorise a package by naming
    one file in it, which is the opposite of what the route is for.
    """
    root = kernel_repository(tmp_path, target="qrp/core/clock.py")
    monkeypatch.setattr(check_tier_gating, "REPO_ROOT", root)

    with pytest.raises(ClaimError, match="carry none"):
        check_tier_gating.claims_authorise(
            "HEAD",
            ["qrp/core/order.py"],
            ["qrp/core/order.py", "docs/g1/0099-kernel-citation.md"],
        )
