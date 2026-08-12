"""The guarantee M2.5 exists to establish: the learning plane can call the guard.

`governance.md` §9 and `architecture.md` §18 make the research side a **read-only
observer** of production. Contract 9 enforces that by forbidding
``qrp.evaluation``, ``qrp.learning`` and ``qrp.research_memory`` from importing
``qrp.data``.

**That contract cost the learning plane the point-in-time law.** The knowability
guard lived inside ``qrp.data.validation``, so honouring contract 9 meant a plane
that evaluates strategies could not run the platform's single check for whether a
row was knowable at the decision instant. ADR-0013 recorded the wall and could not
resolve it: the guard cannot move to ``qrp.core`` either, which is stdlib-only by
contract 1 and by an AST purity scan, because it is a Polars frame operation.

Ratified **Option B** moved the guard to :mod:`qrp.knowability`, a shared
foundational package sitting immediately above ``core``.

**Contract 9 did not change.** The learning plane still may not import
``qrp.data``. What changed is that the guard is no longer inside it — which is
the whole of what Option B bought, and the only thing this module proves.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Final

import polars as pl
import pytest

from qrp.core.event import Timestamp
from qrp.knowability import AVAILABLE_TS_COLUMN, filter_to_knowable

from ._mutation import _lint_imports_executable

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

#: The three research-side packages contract 9 isolates from production.
LEARNING_PLANE: Final = ("evaluation", "learning", "research_memory")

#: A module placed inside `qrp.learning` that imports the guard and calls it.
#:
#: Written to `qrp/` only for the duration of the import-linter run and removed
#: in a `finally`, because a fixture that stays would be production code shipped
#: from a test (`CLAUDE.md`: fixtures live under `tests/`, never in `qrp/`).
_LEARNING_CONSUMER: Final = '''"""TEMPORARY M2.5 probe. Removed by its writer."""

from __future__ import annotations

import polars as pl

from qrp.core.event import Timestamp
from qrp.knowability import AVAILABLE_TS_COLUMN, filter_to_knowable


def knowable_rows(frame: pl.DataFrame, asof: Timestamp) -> pl.DataFrame:
    """Filter a frame to what the learning plane could have known."""
    return filter_to_knowable(frame, asof=asof, column=AVAILABLE_TS_COLUMN)
'''


def _frame(stamps: list[str]) -> pl.DataFrame:
    """Build a frame carrying a knowability column.

    Args:
        stamps: ISO-8601 UTC instants.

    Returns:
        A one-column frame of aware datetimes.
    """
    return pl.DataFrame(
        {AVAILABLE_TS_COLUMN: [Timestamp.fromisoformat(s) for s in stamps]}
    ).with_columns(pl.col(AVAILABLE_TS_COLUMN).dt.replace_time_zone("UTC"))


def test_the_learning_plane_can_import_and_call_the_guard() -> None:
    """The whole point, exercised rather than asserted.

    This test module is not itself in the learning plane, so it proves the call
    works; :func:`test_a_module_inside_qrp_learning_satisfies_every_contract`
    proves the *import* is permitted from there.
    """
    frame = _frame(["2026-01-01T00:00:00+00:00", "2026-06-01T00:00:00+00:00"])
    asof = Timestamp.fromisoformat("2026-03-01T00:00:00+00:00")

    knowable = filter_to_knowable(frame, asof=asof)

    assert knowable.height == 1, (
        f"the guard admitted {knowable.height} of 2 rows; only the January row "
        f"was knowable at {asof.isoformat()}"
    )


def test_a_module_inside_qrp_learning_satisfies_every_contract() -> None:
    """SV-1. A real module in `qrp.learning`, checked by `lint-imports` itself.

    Asserting that contract 9 *permits* this by reading the contract would be
    checking the summary rather than the source (§8.7). This writes the module
    and runs the real tool.
    """
    probe = REPO_ROOT / "qrp" / "learning" / "_m25_probe.py"
    probe.write_text(_LEARNING_CONSUMER, encoding="utf-8")
    try:
        finished = subprocess.run(
            [_lint_imports_executable()],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    finally:
        probe.unlink(missing_ok=True)

    output = finished.stdout + finished.stderr

    assert "Contracts: 9 kept, 0 broken." in output, (
        "a module inside qrp.learning that imports qrp.knowability broke a "
        "contract. Option B's entire purpose is that this is legal:\n" + output
    )


def test_contract_nine_still_forbids_the_learning_plane_from_importing_data() -> None:
    """The other half, and the one that must NOT have changed.

    Option B moved the guard out of ``qrp.data``. It did not relax the isolation
    that made the move necessary, and a version of this milestone that widened
    contract 9 instead would pass every other test in this module.
    """
    contracts = (REPO_ROOT / ".importlinter").read_text(encoding="utf-8")
    block = contracts.split(
        "[importlinter:contract:9-learning-plane-imports-only-core-and-itself]"
    )[1]

    for package in LEARNING_PLANE:
        assert f"qrp.{package}" in block, package
    assert "qrp.data" in block, (
        "contract 9 no longer forbids the learning plane from importing "
        "qrp.data. That isolation is why the guard had to move at all; "
        "relaxing it would defeat the milestone rather than deliver it."
    )


def test_the_guard_is_not_reachable_through_the_old_path() -> None:
    """T7.3. The old module is gone, not shimmed.

    Two importable names for one guard is how a second implementation
    eventually appears — the failure ADR-0013 was written about.
    """
    with pytest.raises(ModuleNotFoundError, match="leakage"):
        __import__("qrp.data.validation.leakage")


def test_the_validation_package_does_not_re_export_the_guard() -> None:
    """The subtler version of the same thing.

    ``qrp.data.validation`` re-exported all four names before M2.5. Leaving that
    in place would have kept the old import path working, which is the shim in
    everything but name.
    """
    import qrp.data.validation as validation

    exported = set(validation.__all__)
    guard_names = {
        "AVAILABLE_TS_COLUMN",
        "assert_knowable_at",
        "filter_to_knowable",
        "require_knowable_at_write",
    }

    assert not (exported & guard_names), (
        f"qrp.data.validation still re-exports {sorted(exported & guard_names)}. "
        f"One guard, one import path."
    )
