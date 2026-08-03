"""Determinism of the ingestion pipeline, in this process and a fresh one.

`skill.md` §15 requires a result to be reproducible from (code, data, config,
model, trial count), and §11 makes an unreproducible result unpromotable.
Dissemination time sits upstream of every filings feature, so if it drifts —
because a timezone database moved, or a dict iterated differently — nothing built
on it reproduces either.

The dissemination model has no clock, no randomness and no state, so this holds
by construction. These tests are what keep it holding.

Re-record deliberately with ``QRP_UPDATE_GOLDEN=1`` and review the diff.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from qrp.intelligence.filings import FilingsIngestor, canonicalise_filings
from tests.conftest import REPO_ROOT, GoldenMaster
from tests.intelligence.filings.conftest import FIXTURE_CIK, FIXTURE_DIR
from tests.intelligence.filings.test_pit import et

#: Committed golden content lives beside the suite so it is reviewable in a diff.
GOLDEN_DIR = FIXTURE_DIR


def test_an_asof_read_matches_the_golden_master(ingestor: FilingsIngestor) -> None:
    """The full path — fetch, parse, derive, link, store, read — is byte-stable."""
    ingestor.ingest(FIXTURE_CIK)

    actual = canonicalise_filings(
        ingestor.filings_asof(FIXTURE_CIK, et(2026, 3, 1, 12, 0))
    )

    GoldenMaster(path=GOLDEN_DIR / "filings_asof_2026_03_01.golden").compare(actual)


def test_the_cutoff_evening_read_matches_the_golden_master(
    ingestor: FilingsIngestor,
) -> None:
    """The boundary read is pinned too.

    This is the golden file a reviewer should look at hardest: it is the one that
    changes if the 17:30 rule, the holiday calendar or the ownership exception
    ever moves.
    """
    ingestor.ingest(FIXTURE_CIK)

    actual = canonicalise_filings(
        ingestor.filings_asof(FIXTURE_CIK, et(2026, 2, 13, 20, 0))
    )

    GoldenMaster(path=GOLDEN_DIR / "filings_asof_cutoff_evening.golden").compare(actual)


def test_two_reads_are_byte_identical(ingestor: FilingsIngestor) -> None:
    """Repeating a read produces the same bytes."""
    ingestor.ingest(FIXTURE_CIK)
    asof = et(2026, 3, 1, 12, 0)

    first = canonicalise_filings(ingestor.filings_asof(FIXTURE_CIK, asof))
    second = canonicalise_filings(ingestor.filings_asof(FIXTURE_CIK, asof))

    assert first == second


def test_re_ingesting_does_not_change_an_as_of_read(
    ingestor: FilingsIngestor,
) -> None:
    """Ingesting the same submissions twice is idempotent in effect.

    EDGAR is re-fetched routinely. A second pass over unchanged data must not
    alter what a past decision instant sees, or every backtest would drift each
    time the ingestion job ran.
    """
    ingestor.ingest(FIXTURE_CIK)
    asof = et(2026, 3, 1, 12, 0)
    before = canonicalise_filings(ingestor.filings_asof(FIXTURE_CIK, asof))

    ingestor.ingest(FIXTURE_CIK)

    assert canonicalise_filings(ingestor.filings_asof(FIXTURE_CIK, asof)) == before


def test_derivation_is_identical_in_a_separate_process(tmp_path: Path) -> None:
    """The dissemination model produces the same instants in a fresh interpreter.

    Cross-process because in-process repetition cannot detect state that survives
    only within one interpreter — an ``lru_cache`` primed in a particular order,
    an import-order dependency, a hash seed. Two machines deriving the same
    filing's availability must agree, or a validated backtest is not portable.
    """
    from qrp.intelligence.filings import derive_available_ts

    cases = [
        ("2026-02-13T17:29:59Z", "10-K"),
        ("2026-02-13T17:30:01Z", "10-K"),
        ("2026-02-13T19:00:00Z", "4"),
        ("2026-11-25T18:00:00Z", "8-K"),
        ("2026-03-08T02:30:00Z", "10-Q"),
    ]
    from qrp.intelligence.filings import parse_acceptance

    in_process = "\n".join(
        derive_available_ts(parse_acceptance(raw), form).isoformat()
        for raw, form in cases
    )

    script = f"""
import sys
sys.path.insert(0, {str(REPO_ROOT)!r})
from qrp.intelligence.filings import derive_available_ts, parse_acceptance
cases = {cases!r}
sys.stdout.write("\\n".join(
    derive_available_ts(parse_acceptance(raw), form).isoformat()
    for raw, form in cases))
"""
    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )

    assert completed.stdout == in_process
