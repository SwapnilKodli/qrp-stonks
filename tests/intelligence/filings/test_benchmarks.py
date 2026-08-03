"""Baselines for dissemination derivation and a full ingestion pass.

Recorded, **not budgeted**. `CONTRIBUTING.md` §19 requires optimisation to follow
a profile, and a budget guessed before any hot path exists is a number pulled
from the air. These establish what P3.3's knowledge graph and P4's feature
pipeline will regress against, when there is something real to regress.

The derivation baseline matters more than it looks: it runs once per filing, and
a full EDGAR universe is millions of filings. The holiday calendar is cached per
year, so the interesting number is the steady-state cost after that cache warms.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from pytest_benchmark.fixture import BenchmarkFixture

from qrp.intelligence.filings import (
    FilingsIngestor,
    derive_available_ts,
    filings_to_frame,
    link_amendments,
    parse_submissions,
)
from tests.intelligence.filings.conftest import (
    FIXTURE_CIK,
    INGEST_TX_TS,
    fixture_document,
)

#: Roughly a busy filer's decade of submissions.
DERIVATIONS = 5_000


def test_dissemination_derivation_baseline(benchmark: BenchmarkFixture) -> None:
    """Baseline for the per-filing derivation, across a spread of instants.

    Spread over four years and stepped by an odd number of hours so weekends,
    holidays, both DST transitions and both sides of the cutoff are all
    exercised rather than one hot branch being measured repeatedly.
    """
    base = datetime(2024, 1, 1, 9, 0, tzinfo=UTC)
    instants = [base + timedelta(hours=7 * n) for n in range(DERIVATIONS)]

    def derive() -> int:
        return sum(
            1
            for index, moment in enumerate(instants)
            if derive_available_ts(moment, "4" if index % 5 == 0 else "10-K") >= moment
        )

    assert benchmark(derive) == DERIVATIONS


def test_submissions_parse_baseline(benchmark: BenchmarkFixture) -> None:
    """Baseline for parsing one filer's submissions document."""
    document = fixture_document()

    result = benchmark(
        lambda: parse_submissions(document, tx_ts=INGEST_TX_TS, cik=FIXTURE_CIK)
    )

    assert len(result.filings) == 6


def test_frame_materialisation_baseline(benchmark: BenchmarkFixture) -> None:
    """Baseline for rendering filings through P2.2's write-time guard."""
    parsed = parse_submissions(fixture_document(), tx_ts=INGEST_TX_TS, cik=FIXTURE_CIK)
    linked = link_amendments(parsed.filings)

    result = benchmark(lambda: filings_to_frame(linked))

    assert result.height == 6


def test_end_to_end_ingestion_baseline(
    benchmark: BenchmarkFixture, ingestor: FilingsIngestor
) -> None:
    """Baseline for fetch-to-store, served from a cached fixture.

    Measures the platform's own work — parse, derive, link, validate, persist —
    rather than EDGAR's network latency, which is not ours to optimise and would
    swamp everything else if it were included.
    """
    result = benchmark(lambda: ingestor.ingest(FIXTURE_CIK))

    assert len(result.filings) == 6
