"""The vintage gate: what a decision at ``asof`` would actually have read.

**This file holds the sharpest test in the milestone.** Q1 2026 GDP is published
on 2026-04-29 at 22610.500 and revised on 2026-05-28 to 22588.300. A read as of
any date in between must return **22610.500** — the number that existed then — and
must keep returning it forever, however many times the series is revised
afterwards.

Getting this wrong is look-ahead in its purest form and it leaves no trace: the
frame is well-formed, the value is a real published number, and every
macro-conditioned backtest built on it is invalid.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.intelligence.macro import MacroIngestor, value_at
from tests.intelligence.macro.conftest import NO_VINTAGE_SERIES, SERIES

#: The period under test: Q1 2026.
Q1 = datetime(2026, 1, 1, tzinfo=UTC)

#: What Q1 was published at on 2026-04-29.
ORIGINAL = Decimal("22610.500")

#: What it was revised to on 2026-05-28.
REVISED = Decimal("22588.300")


def at(year: int, month: int, day: int) -> datetime:
    """Build a UTC decision instant.

    Args:
        year: Calendar year.
        month: Month.
        day: Day.

    Returns:
        UTC midday on that date, so a vintage released at midnight the same day
        is already knowable.
    """
    return datetime(year, month, day, 12, 0, tzinfo=UTC)


# --- the central claim ------------------------------------------------------


def test_a_read_before_the_revision_returns_the_original_value(
    macro_ingestor: MacroIngestor,
) -> None:
    """The milestone's sharpest test.

    A decision made on 15 May 2026 saw 22610.500. It could not have seen
    22588.300, which did not exist until the 28th. Returning the revision here
    would be trading on a number nobody had.
    """
    macro_ingestor.ingest(SERIES)

    mid_may = macro_ingestor.series_asof(SERIES, at(2026, 5, 15))

    assert value_at(mid_may, Q1) == ORIGINAL


def test_a_read_after_the_revision_returns_the_revised_value(
    macro_ingestor: MacroIngestor,
) -> None:
    """The complement: vintages are not simply frozen at the first print."""
    macro_ingestor.ingest(SERIES)

    june = macro_ingestor.series_asof(SERIES, at(2026, 6, 15))

    assert value_at(june, Q1) == REVISED


def test_the_earlier_read_is_unchanged_by_the_later_one(
    macro_ingestor: MacroIngestor,
) -> None:
    """Reading the present must not disturb the past.

    Run the June read first, then the May read. If any caching or collapsing
    leaked between them, May would come back with the revision.
    """
    macro_ingestor.ingest(SERIES)

    june = macro_ingestor.series_asof(SERIES, at(2026, 6, 15))
    may = macro_ingestor.series_asof(SERIES, at(2026, 5, 15))

    assert value_at(june, Q1) == REVISED
    assert value_at(may, Q1) == ORIGINAL


def test_a_read_before_the_first_publication_sees_nothing(
    macro_ingestor: MacroIngestor,
) -> None:
    """Q1 was not published until 29 April. In March it did not exist."""
    macro_ingestor.ingest(SERIES)

    march = macro_ingestor.series_asof(SERIES, at(2026, 3, 15))

    assert value_at(march, Q1) is None


def test_the_revision_does_not_overwrite_the_original(
    macro_ingestor: MacroIngestor,
) -> None:
    """Both vintages are in the store; neither replaced the other.

    `ARCHITECTURE.md` §6.3 — corrections are new rows. The audit view shows the
    revision history a reviewer needs.
    """
    macro_ingestor.ingest(SERIES)

    every = macro_ingestor.all_vintages_asof(SERIES, at(2026, 8, 1))
    q1_rows = every.filter(every["event_ts"] == Q1)

    assert q1_rows.height == 2
    assert sorted(q1_rows["value"].to_list()) == sorted([str(ORIGINAL), str(REVISED)])


def test_re_ingesting_does_not_change_an_earlier_read(
    macro_ingestor: MacroIngestor,
) -> None:
    """ALFRED is re-fetched routinely; a second pass must not move the past."""
    macro_ingestor.ingest(SERIES)
    before = value_at(macro_ingestor.series_asof(SERIES, at(2026, 5, 15)), Q1)

    macro_ingestor.ingest(SERIES)

    assert value_at(macro_ingestor.series_asof(SERIES, at(2026, 5, 15)), Q1) == before
    assert before == ORIGINAL


# --- the leakage guard ------------------------------------------------------


def test_no_read_returns_a_vintage_released_after_asof(
    macro_ingestor: MacroIngestor,
) -> None:
    """The invariant, checked across the whole fixture at many instants."""
    macro_ingestor.ingest(SERIES)

    for month in range(1, 13):
        asof = at(2026, month, 15)
        frame = macro_ingestor.all_vintages_asof(SERIES, asof)
        assert frame.filter(frame["available_ts"] > asof).height == 0


def test_a_naive_asof_is_refused(macro_ingestor: MacroIngestor) -> None:
    """The decision instant is checked as strictly here as everywhere else."""
    macro_ingestor.ingest(SERIES)

    with pytest.raises(InvariantViolationError):
        macro_ingestor.series_asof(SERIES, datetime(2026, 5, 15, 12, 0))


def test_event_ts_and_available_ts_are_distinct(
    macro_ingestor: MacroIngestor,
) -> None:
    """The period covered and the date published are different questions.

    Q1 covers a period beginning 1 January and was published on 29 April. A
    pipeline that used the period as the availability date would make Q1 GDP
    readable on New Year's Day — four months of look-ahead on the single most
    watched macro release.
    """
    macro_ingestor.ingest(SERIES)

    every = macro_ingestor.all_vintages_asof(SERIES, at(2026, 8, 1))
    first = every.filter((every["event_ts"] == Q1) & (every["value"] == str(ORIGINAL)))

    assert first["event_ts"].item() == Q1
    assert first["available_ts"].item() == datetime(2026, 4, 29, tzinfo=UTC)


# --- a series with no vintage support ---------------------------------------


def test_a_series_without_vintages_is_reported_and_skipped(
    macro_ingestor: MacroIngestor,
) -> None:
    """Never substituted with the revised series.

    Substituting would answer a different question silently, and the error would
    be invisible in every downstream number. Reporting it makes the gap a fact
    the operator can see.
    """
    result = macro_ingestor.ingest(NO_VINTAGE_SERIES)

    assert result.vintages == ()
    assert len(result.annotations) == 1
    assert "NOT substituted" in result.annotations[0].detail


def test_an_unsupported_series_stores_no_observations(
    macro_ingestor: MacroIngestor,
) -> None:
    """Partial ingestion would look authoritative, which is worse than none."""
    macro_ingestor.ingest(NO_VINTAGE_SERIES)

    annotations = macro_ingestor.annotations_asof(NO_VINTAGE_SERIES, at(2026, 8, 1))

    assert annotations.height == 1


# --- missing observations ---------------------------------------------------


def test_a_missing_observation_is_none_not_zero(
    macro_ingestor: MacroIngestor,
) -> None:
    """A missing GDP print and a GDP of zero are very different facts."""
    macro_ingestor.ingest(SERIES)

    august = macro_ingestor.series_asof(SERIES, at(2026, 8, 1))

    assert value_at(august, datetime(2026, 7, 1, tzinfo=UTC)) is None


def test_values_survive_the_round_trip_exactly(
    macro_ingestor: MacroIngestor,
) -> None:
    """Stored as strings so an exact decimal is still exact on the way out.

    A float column would reintroduce the binary drift ``Decimal`` was chosen to
    avoid, and a macro series compared against a threshold would flip on it.
    """
    macro_ingestor.ingest(SERIES)

    value = value_at(macro_ingestor.series_asof(SERIES, at(2026, 5, 15)), Q1)

    assert value == ORIGINAL
    assert str(value) == "22610.500"


# --- structured logging -----------------------------------------------------


def test_the_api_key_never_reaches_a_log_line(
    macro_ingestor: MacroIngestor, macro_logger: object
) -> None:
    """End to end: a real ingestion run logs no credential.

    The unit test in ``test_access_compliance.py`` proves redaction works; this
    proves the pipeline actually applies it, which is the part that breaks when
    someone adds a log line in a hurry.

    Args:
        macro_ingestor: The pipeline under test.
        macro_logger: The capturing logger, searched for the credential.
    """
    from tests.conftest import CapturingLogger
    from tests.intelligence.macro.conftest import TEST_API_KEY

    assert isinstance(macro_logger, CapturingLogger)
    macro_ingestor.ingest(SERIES)

    rendered = "\n".join(
        f"{record.event} {dict(record.fields)}" for record in macro_logger.records
    )

    assert macro_logger.records, "the run must have logged something to check"
    assert TEST_API_KEY not in rendered
    assert "REDACTED" in rendered


def test_the_macro_client_records_its_rate_limit_waits(
    macro_ingestor: MacroIngestor,
) -> None:
    """Waits are recorded rather than slept, so a caller can honour them."""
    macro_ingestor.ingest(SERIES)

    assert macro_ingestor.client.source.waits == [timedelta(0)]


def test_the_run_record_states_that_no_revised_series_was_substituted(
    macro_ingestor: MacroIngestor, macro_logger: object
) -> None:
    """An operator can confirm the rule from the record itself.

    Args:
        macro_ingestor: The pipeline under test.
        macro_logger: The capturing logger, inspected for the run record.
    """
    from tests.conftest import CapturingLogger

    assert isinstance(macro_logger, CapturingLogger)
    macro_ingestor.ingest(SERIES)

    record = next(r for r in macro_logger.records if r.event == "macro.ingest")

    assert record.fields["revised_series_substituted"] is False
    assert record.fields["revisions"] == 1
    assert record.run_id == "run-macro"
