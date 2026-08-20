"""The golden master's DSR/PBO half: deterministic, and layered where it must be."""

from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Final

import pytest

from qrp.backtesting.golden import ReferenceRun, canonical, digest
from qrp.core.exceptions import InvariantViolationError
from qrp.optimization.reference import (
    STATISTICS_VERSION,
    canonical_statistics,
    extended_canonical,
    extended_digest,
    reference_distributions,
    reference_statistics,
    reference_study,
)

FIXTURE: Final = Path("tests/backtesting/fixtures/reference_stream.json")
COMMITTED: Final = Path("tests/backtesting/fixtures/golden_master.json")
COMMITTED_FORM: Final = Path("tests/backtesting/fixtures/golden_master_canonical.txt")


def test_the_extended_form_opens_with_the_unchanged_run(run: ReferenceRun) -> None:
    """A cost drift and a statistics drift must be distinguishable in the diff.

    Args:
        run: The event-driven run.
    """
    form = extended_canonical(FIXTURE)

    assert form.startswith(canonical(run))


def test_the_statistics_block_carries_the_base_digest(run: ReferenceRun) -> None:
    """So a cost-model drift is attributable at a glance.

    Args:
        run: The event-driven run.
    """
    statistics = reference_statistics(run)

    assert statistics.base_digest == digest(run)
    assert f"base_digest\x1f{digest(run)}" in canonical_statistics(statistics)


def test_the_reference_covers_dsr_and_pbo(run: ReferenceRun) -> None:
    """`architecture.md` §12.2 names net EV **and** DSR **and** PBO.

    Args:
        run: The event-driven run.
    """
    form = extended_canonical(FIXTURE)

    assert "deflated_sharpe\x1f" in form
    assert "backtest_overfitting\x1f" in form
    assert f"statistics_version\x1f{STATISTICS_VERSION}" in form


def test_the_committed_reference_matches_what_this_run_produces() -> None:
    """The gate itself, in-process. The cross-process half is the harness's."""
    committed = json.loads(COMMITTED.read_text(encoding="utf-8"))

    assert committed["digest"] == extended_digest(FIXTURE)
    assert COMMITTED_FORM.read_text(encoding="utf-8") == extended_canonical(FIXTURE)


def test_the_committed_reference_records_why_it_was_regenerated() -> None:
    """`--update` demands a reason, and the reason is what a reader inherits."""
    committed = json.loads(COMMITTED.read_text(encoding="utf-8"))

    assert committed["reason"].strip()
    assert committed["seeds_verified"] == ["0", "1", "524287"]


def test_the_statistics_are_stable_across_repeated_computation(
    run: ReferenceRun,
) -> None:
    """No RNG, no seed, no clock — within a process, at minimum.

    Args:
        run: The event-driven run.
    """
    assert reference_statistics(run) == reference_statistics(run)
    assert extended_digest(FIXTURE) == extended_digest(FIXTURE)


def test_the_reference_study_runs_three_configurations(run: ReferenceRun) -> None:
    """Two would satisfy PBO; three makes the selection non-trivial.

    Args:
        run: The event-driven run.
    """
    universe = reference_study(run)

    assert universe.count == 3
    assert universe.best.configuration == "reference-a"
    universe.verify()


def test_the_reference_pbo_consumes_six_paths_and_twenty_splits(
    run: ReferenceRun,
) -> None:
    """Reported so the figure is never read at more precision than it has.

    Args:
        run: The event-driven run.
    """
    statistics = reference_statistics(run)

    assert statistics.pbo_paths == 6
    assert statistics.pbo_splits == 20
    assert len(reference_distributions()) == 3


def test_an_inexact_run_cannot_be_pinned(run: ReferenceRun) -> None:
    """P8.1b's guard reaches the extended form too, through the base digest.

    Args:
        run: The event-driven run.
    """
    import dataclasses

    inexact = dataclasses.replace(run, golden_master_safe=False)

    with pytest.raises(InvariantViolationError, match="golden-master-safe"):
        reference_statistics(inexact)


def test_the_statistics_module_lives_above_backtesting_by_necessity() -> None:
    """The layering claim, checked rather than asserted in prose.

    ``qrp/backtesting/golden.py`` must not import :mod:`qrp.optimization`; if it
    ever did, contract 2 would break and this module's reason for existing would
    have quietly evaporated.
    """
    tree = ast.parse(Path("qrp/backtesting/golden.py").read_text(encoding="utf-8"))
    imported = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module
    }

    assert not any(name.startswith("qrp.optimization") for name in imported)


def test_the_harness_computes_the_extended_form_not_the_base_one() -> None:
    """The gate must hash what §12.2 asks for, not what P8.1d happened to pin.

    A harness still pointed at ``qrp.backtesting.golden`` would pass every check
    while covering two thirds of the requirement — the shape of defect this
    repository tracks most closely.
    """
    source = Path("scripts/check_golden_master.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    workers = [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    joined = " ".join(workers)

    assert "extended_digest" in joined
    assert "extended_canonical" in joined
