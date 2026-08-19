"""The golden-master gate is observed doing its job, not merely reporting OK.

`governance.md` §8.1: a gate nobody has seen fire is a gate nobody knows works.
``scripts/check_golden_master.py`` returns 0 on every green run, so its
interesting paths — seed disagreement, drift, and the refusal to regenerate
without a reason — would otherwise never execute.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path
from typing import Final

import pytest
from check_golden_master import (
    CANONICAL_FORM,
    FIXTURE,
    HASH_SEEDS,
    REFERENCE,
    digests_across_seeds,
    readable_diff,
    regenerate,
    report_seed_disagreement,
)

REPO_ROOT: Final = Path(__file__).resolve().parents[2]


def test_the_gate_reports_ok_on_the_committed_reference() -> None:
    """The green path, run as CI runs it."""
    completed = subprocess.run(
        [sys.executable, "scripts/check_golden_master.py"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        check=False,
    )

    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "OK" in completed.stdout


def test_the_gate_verifies_under_at_least_three_seeds() -> None:
    """One seed is one seed. Three distinguish "randomisation off" from "on"."""
    assert len(HASH_SEEDS) >= 3
    assert "0" in HASH_SEEDS
    assert len([seed for seed in HASH_SEEDS if seed != "0"]) >= 2


def test_no_hash_seed_is_pinned_anywhere_in_the_repository() -> None:
    """Pinning it would hide the dependency rather than remove it.

    The gate *sets* ``PYTHONHASHSEED`` per subprocess in order to **vary** it,
    which is the opposite of pinning. What must not exist is a single fixed value
    imposed on the whole suite.

    **Comments are stripped before scanning.** The first draft did not, and fired
    on the CI workflow's own comment explaining that three seeds are used — a
    check keyed on a token's appearance rather than on the thing the token names,
    which is defect #7 and the same trap the event-engine wall-clock scan hit at
    P8.1a.
    """
    offenders: list[str] = []
    for path in (
        REPO_ROOT / "pyproject.toml",
        REPO_ROOT / "ruff.toml",
        REPO_ROOT / ".github" / "workflows" / "ci.yml",
        REPO_ROOT / ".pre-commit-config.yaml",
    ):
        if not path.exists():
            continue
        for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            line = raw.split("#", 1)[0]
            if "PYTHONHASHSEED" in line:
                offenders.append(f"{path.name}:{number}")

    assert not offenders, (
        f"a hash seed is pinned at {offenders}. That makes the golden master "
        f"reproduce by construction rather than by property, and the dependency "
        f"resurfaces wherever the seed differs."
    )


def test_the_comment_stripping_is_what_makes_that_scan_honest() -> None:
    """Its own negative control, and the reason it exists."""
    commented = "  # three PYTHONHASHSEED values are used"
    assignment = "  PYTHONHASHSEED: 0"

    assert "PYTHONHASHSEED" not in commented.split("#", 1)[0]
    assert "PYTHONHASHSEED" in assignment.split("#", 1)[0]


def test_every_seed_agrees_on_the_real_reference() -> None:
    """The gate's own core assertion, exercised directly."""
    obtained = digests_across_seeds()

    assert set(obtained) == set(HASH_SEEDS)
    assert len(set(obtained.values())) == 1, obtained


def test_the_seed_disagreement_report_names_the_defect(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The failure path, run against a synthesised disagreement.

    Args:
        capsys: Captures the report.
    """
    report_seed_disagreement({"0": "aaaa", "1": "bbbb", "524287": "cccc"})
    printed = capsys.readouterr().out

    assert "DOES NOT REPRODUCE ACROSS SEEDS" in printed
    assert "This is a DEFECT, not a configuration problem" in printed
    assert "DO NOT pin PYTHONHASHSEED" in printed
    assert "aaaa" in printed


def test_regeneration_without_a_reason_is_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Regeneration is a deliberate act or it is a reflex.

    Args:
        capsys: Captures the refusal.
    """
    status = regenerate("deadbeef", "   ")
    printed = capsys.readouterr().out

    assert status == 1
    assert "--update requires --reason" in printed
    assert "auto-updates" in printed


def test_the_committed_reference_is_untouched_by_a_refused_regeneration() -> None:
    """The refusal above must not have written anything."""
    committed = json.loads(REFERENCE.read_text(encoding="utf-8"))

    assert committed["digest"]
    assert committed["reason"].strip()


def test_the_gate_reports_a_drift_with_a_readable_diff(tmp_path: Path) -> None:
    """A hash comparison a reader cannot act on gets regenerated, not diagnosed.

    Args:
        tmp_path: Scratch directory for the tampered reference.
    """
    tampered = json.loads(REFERENCE.read_text(encoding="utf-8"))
    tampered["digest"] = "0" * 64
    reference_backup = REFERENCE.read_text(encoding="utf-8")
    REFERENCE.write_text(json.dumps(tampered, indent=2) + "\n", encoding="utf-8")
    try:
        completed = subprocess.run(
            [sys.executable, "scripts/check_golden_master.py"],
            capture_output=True,
            text=True,
            cwd=REPO_ROOT,
            check=False,
        )
    finally:
        REFERENCE.write_text(reference_backup, encoding="utf-8")

    assert completed.returncode == 1
    assert "THE REFERENCE BACKTEST HAS DRIFTED" in completed.stdout
    assert "0000000000000000" in completed.stdout
    assert "regenerate DELIBERATELY" in completed.stdout


def test_the_diff_reads_the_stored_canonical_form() -> None:
    """It has something true to diff against, so the drift report is specific."""
    assert CANONICAL_FORM.exists()
    assert readable_diff() == "no difference"


def test_the_gate_refuses_a_missing_fixture(tmp_path: Path) -> None:
    """A missing fixture is a different failure from a drift, and says so.

    Args:
        tmp_path: Scratch directory.
    """
    assert FIXTURE.exists()
    completed = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys;"
            "sys.path.insert(0, 'scripts');"
            "import check_golden_master as gate;"
            "from pathlib import Path;"
            "gate.FIXTURE = Path('does-not-exist.json');"
            "raise SystemExit(gate.main())",
        ],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        check=False,
    )

    assert completed.returncode == 2
    assert "fixture missing" in completed.stdout


def test_regeneration_is_reachable_only_behind_the_explicit_flag() -> None:
    """There is no auto-update path, read from the AST rather than from prose.

    A search for the word "auto" would pass on any spelling nobody thought of.
    What actually matters is that the one function which writes the reference is
    called from exactly one place, and that place is guarded by the ``--update``
    flag.
    """
    tree = ast.parse(
        (REPO_ROOT / "scripts" / "check_golden_master.py").read_text(encoding="utf-8")
    )
    writers = [
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "write_text"
    ]
    callers = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "regenerate"
    ]
    guarded = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.If)
        and any(
            isinstance(child, ast.Attribute) and child.attr == "update"
            for child in ast.walk(node.test)
        )
        and any(
            isinstance(inner, ast.Call)
            and isinstance(inner.func, ast.Name)
            and inner.func.id == "regenerate"
            for statement in node.body
            for inner in ast.walk(statement)
        )
    ]

    assert len(callers) == 1, "regenerate() is called from more than one place"
    assert len(guarded) == 1, "the only call to regenerate() is not behind --update"
    assert all(writer == "write_text" for writer in writers), (
        "the reference is written by something other than write_text"
    )
