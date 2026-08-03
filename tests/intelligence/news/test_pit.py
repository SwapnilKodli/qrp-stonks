"""The news knowability gate: what a decision at ``asof`` could actually read.

News has no authoritative dissemination anchor, so the guarantee here is weaker
than EDGAR's — and the tests are written to make the weakness explicit rather than
to paper over it. ``available_ts`` is receipt, which is the only instant the
platform can defend; the publisher's assertion is recorded as ``event_ts`` and
never corrected; every other candidate survives as provenance.

The fixture page is received at **09:05Z** on 2026-04-15, deliberately between the
ordinary story's asserted publication (09:00Z) and the backdated one's (10:30Z),
so one page exercises both directions of the inversion.
"""

from __future__ import annotations

from datetime import UTC, datetime

import polars as pl
import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.intelligence.news import KnowabilityFlag, NewsIngestor
from tests.intelligence.news.conftest import FEED, RECEIVED_TS


def at(hour: int, minute: int = 0, day: int = 15) -> datetime:
    """Build a UTC decision instant on the fixture's day.

    Args:
        hour: UTC hour.
        minute: UTC minute.
        day: Day of April 2026.

    Returns:
        The instant.
    """
    return datetime(2026, 4, day, hour, minute, tzinfo=UTC)


def headlines(frame: pl.DataFrame) -> list[str]:
    """Return the headlines a read produced, sorted.

    Args:
        frame: A story frame.

    Returns:
        The headlines present.
    """
    return sorted(frame["headline"].to_list())


def row_for(frame: pl.DataFrame, fragment: str) -> pl.DataFrame:
    """Select the one story whose headline contains a fragment.

    Args:
        frame: A story frame.
        fragment: A distinctive substring.

    Returns:
        The single matching row.
    """
    return frame.filter(pl.col("headline").str.contains(fragment))


# --- receipt is the knowability boundary ------------------------------------


def test_a_story_received_after_asof_is_absent(
    news_ingestor: NewsIngestor,
) -> None:
    """Nothing is readable before we received it.

    The page arrived at 09:05Z. A decision at 09:00Z had none of it, including
    the story the publisher claims to have published at 09:00Z — because we did
    not have it yet, whatever the publisher asserts.
    """
    news_ingestor.ingest(FEED)

    before = news_ingestor.stories_asof(FEED, at(9, 0))
    after = news_ingestor.stories_asof(FEED, at(9, 10))

    assert before.height == 0
    assert after.height > 0


def test_every_story_shares_the_page_receipt_instant(
    news_ingestor: NewsIngestor,
) -> None:
    """The page arrived at once, so its stories share an ``available_ts``.

    That is a real property of the model, not an artifact: knowability is when
    *we* got the page, and we got all of it together.
    """
    news_ingestor.ingest(FEED)

    frame = news_ingestor.stories_asof(FEED, at(12, 0))

    assert set(frame["available_ts"].to_list()) == {RECEIVED_TS}


def test_publisher_asserted_time_is_never_used_as_available_ts(
    news_ingestor: NewsIngestor,
) -> None:
    """The core rule. An assertion by a third party is not knowability.

    The edited story asserts publication at 08:00Z. If that were ``available_ts``
    it would be readable an hour before the page carrying it existed — an hour of
    look-ahead granted by a publisher with no obligation to us.
    """
    news_ingestor.ingest(FEED)

    at_eight_thirty = news_ingestor.stories_asof(FEED, at(8, 30))

    assert at_eight_thirty.height == 0


# --- the backdated story ----------------------------------------------------


def test_a_backdated_story_is_flagged_and_both_timestamps_kept(
    news_ingestor: NewsIngestor,
) -> None:
    """Asserted publication **after** receipt is the inversion case.

    The publisher claims 10:30Z; we received it at 09:05Z. Neither timestamp is
    corrected — correcting the publisher's assertion would be inventing a fact,
    and correcting our receipt would destroy the one thing we know.
    """
    news_ingestor.ingest(FEED)

    frame = news_ingestor.stories_asof(FEED, at(12, 0))
    backdated = row_for(frame, "Beta Corporation")

    assert backdated["available_ts"].item() == RECEIVED_TS
    assert backdated["published_ts"].item() == at(10, 30)
    assert backdated["available_ts"].item() < backdated["published_ts"].item()
    assert (
        KnowabilityFlag.RECEIVED_BEFORE_PUBLISHED.value
        in backdated["knowability_flags"].item()
    )


def test_the_inversion_raises_an_annotation(news_ingestor: NewsIngestor) -> None:
    """Reported through P2.2's model, not silently absorbed."""
    result = news_ingestor.ingest(FEED)

    inversions = [
        annotation
        for annotation in result.annotations
        if KnowabilityFlag.RECEIVED_BEFORE_PUBLISHED.value in annotation.parameters
    ]

    assert len(inversions) == 1
    assert "neither corrected" in inversions[0].detail


def test_a_backdated_story_is_still_knowable_from_receipt(
    news_ingestor: NewsIngestor,
) -> None:
    """The inversion does not make it unreadable — it makes it readable earlier.

    The story is knowable from 09:05Z, when we got it, even though the publisher
    claims it was published at 10:30Z. Deferring to the assertion would hide a
    story we demonstrably held.
    """
    news_ingestor.ingest(FEED)

    frame = news_ingestor.stories_asof(FEED, at(9, 10))

    assert "Beta Corporation names new chief executive" in headlines(frame)


# --- the edited story -------------------------------------------------------


def test_an_edited_story_does_not_alter_an_earlier_read(
    news_ingestor: NewsIngestor,
) -> None:
    """A revision timestamp does not move the story's knowability.

    The edited story was revised at 09:02Z while keeping its 08:00Z publication
    stamp. It is knowable from receipt, like everything else on the page — the
    edit changes the text, not when we had it.
    """
    news_ingestor.ingest(FEED)

    frame = news_ingestor.stories_asof(FEED, at(12, 0))
    edited = row_for(frame, "Gamma Holdings")

    assert edited["available_ts"].item() == RECEIVED_TS
    assert edited["revised_ts"].item() == at(9, 2)
    assert (
        KnowabilityFlag.REVISED_AFTER_PUBLICATION.value
        in edited["knowability_flags"].item()
    )


def test_a_syndicated_copy_predating_publication_is_flagged(
    news_ingestor: NewsIngestor,
) -> None:
    """A wire copy timestamped before the original's own assertion."""
    news_ingestor.ingest(FEED)

    frame = news_ingestor.stories_asof(FEED, at(12, 0))
    syndicated = row_for(frame, "Delta Shipping")

    assert syndicated["syndicated_ts"].item() == at(8, 15)
    assert (
        KnowabilityFlag.SYNDICATED_BEFORE_PUBLISHED.value
        in syndicated["knowability_flags"].item()
    )


def test_a_story_with_no_publication_time_falls_back_to_receipt(
    news_ingestor: NewsIngestor,
) -> None:
    """Knowable exactly when we got it, and no earlier."""
    news_ingestor.ingest(FEED)

    frame = news_ingestor.stories_asof(FEED, at(12, 0))
    untimed = row_for(frame, "Epsilon Mining")

    assert untimed["event_ts"].item() == RECEIVED_TS
    assert untimed["published_ts"].item() is None
    assert (
        KnowabilityFlag.NO_PUBLICATION_TIME.value in untimed["knowability_flags"].item()
    )


# --- provenance is preserved ------------------------------------------------


def test_every_candidate_timestamp_survives_into_storage(
    news_ingestor: NewsIngestor,
) -> None:
    """Provenance that only exists in memory is lost on the first restart.

    Discarding a candidate is irreversible, and a later milestone will want the
    syndication lag and the revision history.
    """
    news_ingestor.ingest(FEED)

    frame = news_ingestor.stories_asof(FEED, at(12, 0))

    assert {"published_ts", "syndicated_ts", "revised_ts"} <= set(frame.columns)
    assert row_for(frame, "Delta Shipping")["syndicated_ts"].item() is not None
    assert row_for(frame, "Gamma Holdings")["revised_ts"].item() is not None


def test_the_ordinary_story_carries_no_flags(news_ingestor: NewsIngestor) -> None:
    """No false positives, or the flags become noise nobody reads."""
    news_ingestor.ingest(FEED)

    frame = news_ingestor.stories_asof(FEED, at(12, 0))

    assert row_for(frame, "Acme Industries")["knowability_flags"].item() == ""


# --- duplicates are annotated, never merged ---------------------------------


def test_a_syndicated_cluster_is_annotated_without_changing_the_count(
    news_ingestor: NewsIngestor,
) -> None:
    """Detect and report; never collapse.

    Two outlets carry the same merger under reworded leads. Both records are
    retained: which arrived first is signal, the wording differs, and a duplicate
    verdict can be wrong.
    """
    result = news_ingestor.ingest(FEED)

    frame = news_ingestor.stories_asof(FEED, at(12, 0))
    clusters = [
        annotation
        for annotation in result.annotations
        if annotation.rule_id == "news_duplicate_cluster"
    ]

    assert len(result.stories) == 8
    assert frame.height == 8
    assert len(clusters) == 2, "one annotation per member of the two-member cluster"
    assert "nothing merged" in clusters[0].detail


def test_a_genuine_rewording_is_deliberately_not_clustered(
    news_ingestor: NewsIngestor,
) -> None:
    """The stated limit of exact token matching, asserted rather than assumed.

    Outlet C reports the same merger in different words. It forms its own
    cluster — a missed annotation, not a lost record, because nothing is ever
    merged. Catching it would need a similarity threshold, and a threshold is
    where precision gets traded away quietly (`ARCHITECTURE.md` §19).
    """
    result = news_ingestor.ingest(FEED)

    clustered = {
        annotation.symbol
        for annotation in result.annotations
        if annotation.rule_id == "news_duplicate_cluster"
    }
    reworded = next(
        story for story in result.stories if "in 2 billion deal" in story.headline
    )

    assert reworded.story_id not in clustered
    assert (
        news_ingestor.stories_asof(FEED, at(12, 0))
        .filter(pl.col("headline").str.contains("in 2 billion deal"))
        .height
        == 1
    )


def test_both_cluster_members_remain_readable(
    news_ingestor: NewsIngestor,
) -> None:
    """Neither copy was dropped in favour of the other."""
    news_ingestor.ingest(FEED)

    frame = news_ingestor.stories_asof(FEED, at(12, 0))

    assert row_for(frame, "Zeta Group to acquire").height == 1
    assert row_for(frame, "acquired by Zeta Group").height == 1


# --- malformed records ------------------------------------------------------


def test_a_malformed_record_is_annotated_not_dropped(
    news_ingestor: NewsIngestor,
) -> None:
    """A gap in coverage must not look like a quiet news hour."""
    result = news_ingestor.ingest(FEED)

    parse_failures = [
        annotation
        for annotation in result.annotations
        if annotation.rule_id == "news_record_parse"
    ]

    assert len(parse_failures) == 1
    assert "last Tuesday" in parse_failures[0].detail


# --- the guard --------------------------------------------------------------


def test_no_read_returns_a_story_received_after_asof(
    news_ingestor: NewsIngestor,
) -> None:
    """The invariant, checked across the fixture at many instants."""
    news_ingestor.ingest(FEED)

    for hour in range(24):
        asof = at(hour)
        frame = news_ingestor.stories_asof(FEED, asof)
        assert frame.filter(pl.col("available_ts") > asof).height == 0


def test_a_naive_asof_is_refused(news_ingestor: NewsIngestor) -> None:
    """The decision instant is checked as strictly here as everywhere else."""
    news_ingestor.ingest(FEED)

    with pytest.raises(InvariantViolationError):
        news_ingestor.stories_asof(FEED, datetime(2026, 4, 15, 12, 0))


def test_the_news_client_records_its_rate_limit_waits(
    news_ingestor: NewsIngestor,
) -> None:
    """Waits are recorded rather than slept, so a caller can honour them."""
    from datetime import timedelta

    news_ingestor.ingest(FEED)

    assert news_ingestor.client.source.waits == [timedelta(0)]


def test_the_run_record_states_that_nothing_was_merged(
    news_ingestor: NewsIngestor, news_logger: object
) -> None:
    """An operator can confirm the no-merge rule from the record itself.

    Args:
        news_ingestor: The pipeline under test.
        news_logger: The capturing logger, inspected for the run record.
    """
    from tests.conftest import CapturingLogger

    assert isinstance(news_logger, CapturingLogger)
    news_ingestor.ingest(FEED)

    record = next(r for r in news_logger.records if r.event == "news.ingest")

    assert record.fields["merged"] == 0
    assert record.fields["dropped"] == 0
    assert record.fields["duplicate_clusters"] == 1
    assert record.fields["receipt_before_publication"] == 1
