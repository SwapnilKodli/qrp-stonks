"""The point-in-time gate: what a decision at ``asof`` could actually have read.

`contributing.md` §17 makes leakage a mandatory gate. This file is that gate for
filings, and it exists because the failure mode is invisible: a filing timestamped
with ``filingDate`` instead of derived dissemination time produces an artifact
that is well-formed, correctly typed, and readable hours or a business day before
anyone could actually read it. Every downstream number is then wrong in a
direction that flatters the strategy, and nothing raises.

The fixture is shaped to make the boundary visible. Friday 13 February 2026:
one filing accepted at 17:29:59 ET, one at 17:30:01 ET, a Form 4 at 19:00 ET.
Monday 16 February is Washington's Birthday, so the late filing rolls to
**Tuesday 17 February** — the weekend and holiday rolls compose.
"""

from __future__ import annotations

from datetime import UTC, datetime

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.intelligence.filings import (
    EASTERN,
    DisseminationRule,
    FilingsIngestor,
    parse_submissions,
)
from tests.intelligence.filings.conftest import (
    CLEAN_CIK,
    FIXTURE_CIK,
    INGEST_TX_TS,
    fixture_document,
)


def et(
    year: int, month: int, day: int, hour: int, minute: int = 0, second: int = 0
) -> datetime:
    """Build an instant stated in Eastern Time, returned as UTC.

    Args:
        year: Calendar year.
        month: Month.
        day: Day.
        hour: Eastern-time hour.
        minute: Eastern-time minute.
        second: Eastern-time second.

    Returns:
        The instant in UTC.
    """
    return datetime(year, month, day, hour, minute, second, tzinfo=EASTERN).astimezone(
        UTC
    )


def accessions(frame: pl.DataFrame) -> list[str]:
    """Return the accession numbers a read produced, sorted.

    Args:
        frame: A filings frame.

    Returns:
        The accessions present.
    """
    return sorted(frame["accession"].to_list())


# --- the cutoff, end to end -------------------------------------------------


def test_a_filing_accepted_after_the_cutoff_is_not_knowable_that_evening(
    ingestor: FilingsIngestor,
) -> None:
    """The milestone's central claim, at the storage boundary.

    Both filings were *filed* on 13 February. At 20:00 ET that evening only the
    one accepted before 17:30 is readable. A pipeline keyed on ``filingDate``
    would return both, and the backtest would trade on a 10-Q nobody had.
    """
    ingestor.ingest(FIXTURE_CIK)

    that_evening = ingestor.filings_asof(FIXTURE_CIK, et(2026, 2, 13, 20, 0))

    assert "0000320193-26-000001" in accessions(that_evening)
    assert "0000320193-26-000002" not in accessions(that_evening), (
        "a 10-Q accepted at 17:30:01 ET was disseminated the next business day; "
        "returning it the same evening is look-ahead"
    )


def test_the_late_filing_becomes_knowable_after_the_holiday(
    ingestor: FilingsIngestor,
) -> None:
    """It appears on Tuesday, not Monday: 16 February is a federal holiday."""
    ingestor.ingest(FIXTURE_CIK)

    monday = ingestor.filings_asof(FIXTURE_CIK, et(2026, 2, 16, 12, 0))
    tuesday = ingestor.filings_asof(FIXTURE_CIK, et(2026, 2, 17, 12, 0))

    assert "0000320193-26-000002" not in accessions(monday)
    assert "0000320193-26-000002" in accessions(tuesday)


def test_a_form_4_accepted_at_19_00_is_knowable_that_evening(
    ingestor: FilingsIngestor,
) -> None:
    """The ownership exception, end to end."""
    ingestor.ingest(FIXTURE_CIK)

    that_evening = ingestor.filings_asof(FIXTURE_CIK, et(2026, 2, 13, 20, 0))

    assert "0000320193-26-000003" in accessions(that_evening)


# --- reportDate is never an availability time -------------------------------


def test_report_date_is_never_used_as_available_ts(
    ingestor: FilingsIngestor,
) -> None:
    """The 10-K covers 2025-12-31 and was not readable until February 2026.

    A pipeline that used ``reportDate`` would make an annual report readable on
    the last day of the year it describes — six weeks of look-ahead on the single
    most heavily traded disclosure of the year.
    """
    ingestor.ingest(FIXTURE_CIK)

    at_period_end = ingestor.filings_asof(FIXTURE_CIK, et(2025, 12, 31, 23, 59))

    assert at_period_end.height == 0


def test_event_ts_and_available_ts_are_distinct(ingestor: FilingsIngestor) -> None:
    """The two timestamps answer different questions and hold different values."""
    ingestor.ingest(FIXTURE_CIK)

    frame = ingestor.filings_asof(FIXTURE_CIK, et(2026, 3, 1, 12, 0))
    annual = frame.filter(pl.col("accession") == "0000320193-26-000001")

    assert annual["event_ts"].item() == datetime(2025, 12, 31, tzinfo=UTC)
    assert annual["available_ts"].item() == et(2026, 2, 13, 17, 29, 59)


def test_filing_date_is_never_used_as_available_ts(
    ingestor: FilingsIngestor,
) -> None:
    """``filingDate`` is a date; dissemination is an instant.

    The 10-Q's filing date is 13 February. Its dissemination instant is 17
    February. Using the former would make it readable at midnight on the 13th —
    before it was even accepted.
    """
    ingestor.ingest(FIXTURE_CIK)

    at_filing_date_midnight = ingestor.filings_asof(
        FIXTURE_CIK, et(2026, 2, 13, 0, 0, 1)
    )

    assert "0000320193-26-000002" not in accessions(at_filing_date_midnight)


def test_a_filing_describing_the_future_is_representable(
    ingestor: FilingsIngestor,
) -> None:
    """An 8-K can announce something dated after its own dissemination.

    The fixture's final 8-K carries a ``reportDate`` of 2026-06-30. This is why
    persistence uses ``validate_schema`` rather than ``validate_observation``:
    the ``available_ts >= event_ts`` guard would reject it outright, and the
    platform would be unable to store forward-looking disclosures at all.
    """
    result = parse_submissions(fixture_document(), tx_ts=INGEST_TX_TS, cik=FIXTURE_CIK)

    forward = [f for f in result.filings if f.event_ts > f.available_ts]

    assert forward, "the fixture must contain a forward-dated filing"
    assert forward[0].event_ts == datetime(2026, 6, 30, tzinfo=UTC)


# --- amendments are new versions --------------------------------------------


def test_an_amendment_does_not_alter_an_earlier_as_of_read(
    ingestor: FilingsIngestor,
) -> None:
    """A 10-K/A filed on 20 February leaves a 14 February read untouched.

    `architecture.md` §6.3: corrections are new rows, never overwrites. This is
    what lets a backtest validated in February be re-run in June and produce the
    same answer even though the filer has since restated.
    """
    ingestor.ingest(FIXTURE_CIK)

    before = ingestor.filings_asof(FIXTURE_CIK, et(2026, 2, 14, 12, 0))
    after = ingestor.filings_asof(FIXTURE_CIK, et(2026, 3, 1, 12, 0))

    assert "0000320193-26-000004" not in accessions(before)
    assert "0000320193-26-000004" in accessions(after)
    assert "0000320193-26-000001" in accessions(before)
    assert "0000320193-26-000001" in accessions(after), (
        "the original 10-K must survive its own amendment"
    )


def test_an_amendment_links_to_what_it_amends(ingestor: FilingsIngestor) -> None:
    """The relationship is recorded, so a reader can follow the chain."""
    ingestor.ingest(FIXTURE_CIK)

    frame = ingestor.filings_asof(FIXTURE_CIK, et(2026, 3, 1, 12, 0))
    amendment = frame.filter(pl.col("accession") == "0000320193-26-000004")

    assert amendment["amends"].item() == "0000320193-26-000001"


def test_an_original_carries_no_amends_link(ingestor: FilingsIngestor) -> None:
    """Only amendments point backwards."""
    ingestor.ingest(FIXTURE_CIK)

    frame = ingestor.filings_asof(FIXTURE_CIK, et(2026, 3, 1, 12, 0))
    original = frame.filter(pl.col("accession") == "0000320193-26-000001")

    assert original["amends"].item() is None


# --- the guard itself -------------------------------------------------------


def test_no_read_ever_returns_an_unknowable_filing(
    ingestor: FilingsIngestor,
) -> None:
    """The invariant, checked across the whole fixture at many instants."""
    ingestor.ingest(FIXTURE_CIK)

    for day in range(1, 29):
        asof = et(2026, 2, day, 12, 0)
        frame = ingestor.filings_asof(FIXTURE_CIK, asof)
        assert frame.filter(pl.col("available_ts") > asof).height == 0


def test_a_naive_asof_is_refused(ingestor: FilingsIngestor) -> None:
    """The decision instant is checked as strictly here as everywhere else."""
    ingestor.ingest(FIXTURE_CIK)

    with pytest.raises(InvariantViolationError):
        ingestor.filings_asof(FIXTURE_CIK, datetime(2026, 2, 14, 12, 0))


def test_the_dissemination_rule_is_recorded_with_each_filing(
    ingestor: FilingsIngestor,
) -> None:
    """A reviewer can see which branch produced each ``available_ts``."""
    ingestor.ingest(FIXTURE_CIK)

    frame = ingestor.filings_asof(FIXTURE_CIK, et(2026, 3, 1, 12, 0))
    rules = dict(
        zip(
            frame["accession"].to_list(),
            frame["dissemination_rule"].to_list(),
            strict=True,
        )
    )

    assert rules["0000320193-26-000001"] == DisseminationRule.SAME_DAY.value
    assert rules["0000320193-26-000002"] == DisseminationRule.NEXT_BUSINESS_DAY.value
    assert rules["0000320193-26-000003"] == DisseminationRule.SAME_DAY_OWNERSHIP.value


def test_the_acceptance_instant_is_retained(ingestor: FilingsIngestor) -> None:
    """The derivation can be re-checked without re-fetching from EDGAR."""
    ingestor.ingest(FIXTURE_CIK)

    frame = ingestor.filings_asof(FIXTURE_CIK, et(2026, 3, 1, 12, 0))
    annual = frame.filter(pl.col("accession") == "0000320193-26-000001")

    assert annual["acceptance_ts"].item() == et(2026, 2, 13, 17, 29, 59)


# --- malformed records ------------------------------------------------------


def test_a_malformed_record_is_annotated_not_dropped(
    ingestor: FilingsIngestor,
) -> None:
    """A gap in coverage must not look like a company that did not file.

    The fixture's final row carries an unparseable ``acceptanceDateTime``. It is
    excluded from the filings frame and reported through P2.2's annotation model.
    """
    result = ingestor.ingest(FIXTURE_CIK)

    assert len(result.annotations) == 1
    assert "not-a-timestamp" in result.annotations[0].detail
    assert result.annotations[0].symbol == FIXTURE_CIK


def test_parse_annotations_are_readable_as_of(ingestor: FilingsIngestor) -> None:
    """Parse-quality problems are stored bitemporally like any other artifact."""
    ingestor.ingest(FIXTURE_CIK)

    annotations = ingestor.annotations_asof(FIXTURE_CIK, INGEST_TX_TS)

    assert annotations.height == 1


def test_a_clean_filer_ingests_without_writing_any_annotation(
    clean_ingestor: FilingsIngestor,
) -> None:
    """A filer with nothing wrong produces no annotations at all.

    The complement of the malformed case, exercised through the full pipeline
    rather than the parser alone: an annotation library that existed for every
    filer would make "has problems" indistinguishable from "was ingested".
    """
    result = clean_ingestor.ingest(CLEAN_CIK)

    assert result.annotations == ()
    assert len(result.filings) == 2
    assert clean_ingestor.filings_asof(CLEAN_CIK, et(2026, 3, 1, 12, 0)).height == 2


def test_an_empty_filing_set_stores_and_reads_cleanly(
    ingestor: FilingsIngestor,
) -> None:
    """A filer with no filings is a fact, not a defect.

    The empty frame must carry the same schema as a populated one, or every
    downstream filter needs a special case for the quiet filer.
    """
    from qrp.intelligence.filings import FILING_COLUMNS, filings_to_frame

    frame = filings_to_frame([])

    assert tuple(frame.columns) == FILING_COLUMNS
    assert frame.height == 0
