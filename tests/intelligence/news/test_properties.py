"""Properties the news knowability model and dedup must satisfy for every input.

The example tests check the arrival sequences an author imagined. These are
universally quantified, and the first is the guarantee the model exists to make:
**no read ever returns a story received after the decision instant.**

Hypothesis is pinned ``derandomize`` in `tests/conftest.py`, so a counterexample
reproduces from the same inputs and can be bisected.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from qrp.core.exceptions import InvariantViolationError
from qrp.intelligence.news import (
    ClusterCandidate,
    KnowabilityFlag,
    NewsProvenance,
    cluster,
    fingerprint,
    normalise_headline,
    resolve_knowability,
)

#: Candidate instants span a day, so every ordering of published, received,
#: syndicated and revised is reachable.
EPOCH = datetime(2026, 4, 15, tzinfo=UTC)

MINUTES = st.integers(min_value=0, max_value=1_440)

#: Headlines drawn from a small vocabulary so collisions — the case dedup is for
#: — occur naturally rather than needing to be arranged.
WORDS = st.sampled_from(
    ["acme", "beta", "gamma", "merger", "profit", "warning", "the", "of", "a"]
)

HEADLINES = st.lists(WORDS, min_size=1, max_size=6).map(" ".join)


@st.composite
def provenances(draw: st.DrawFn) -> NewsProvenance:
    """Draw a provenance record with independent candidate timestamps.

    Args:
        draw: Hypothesis draw function.

    Returns:
        A provenance whose candidates may fall in any order — including the
        inversions the model must handle rather than reject.
    """
    return NewsProvenance(
        published_ts=draw(
            st.one_of(st.none(), MINUTES.map(lambda m: EPOCH + timedelta(minutes=m)))
        ),
        received_ts=EPOCH + timedelta(minutes=draw(MINUTES)),
        syndicated_ts=draw(
            st.one_of(st.none(), MINUTES.map(lambda m: EPOCH + timedelta(minutes=m)))
        ),
        revised_ts=draw(
            st.one_of(st.none(), MINUTES.map(lambda m: EPOCH + timedelta(minutes=m)))
        ),
        source="wire.invalid",
        url="https://news.invalid/story",
    )


@st.composite
def arrivals(draw: st.DrawFn) -> list[ClusterCandidate]:
    """Draw a set of stories with distinct identifiers.

    Args:
        draw: Hypothesis draw function.

    Returns:
        Between zero and twelve candidates.
    """
    count = draw(st.integers(min_value=0, max_value=12))
    return [
        ClusterCandidate(
            story_id=f"story-{index:02d}",
            headline=draw(HEADLINES),
            received_ts=EPOCH + timedelta(minutes=draw(MINUTES)),
            source="wire.invalid",
        )
        for index in range(count)
    ]


# --- knowability ------------------------------------------------------------


@given(provenance=provenances())
def test_available_ts_is_always_receipt(provenance: NewsProvenance) -> None:
    """The rule, universally quantified.

    Whatever the publisher asserts and whatever the wire says, knowability is
    what the platform can defend: the instant it received the story.
    """
    assert resolve_knowability(provenance).available_ts == provenance.received_ts


@given(provenance=provenances(), offset=st.integers(min_value=-2000, max_value=2000))
def test_no_read_returns_a_story_received_after_asof(
    provenance: NewsProvenance, offset: int
) -> None:
    """The leakage guarantee, over arbitrary arrivals and decision instants."""
    resolved = resolve_knowability(provenance)
    asof = EPOCH + timedelta(minutes=offset)

    knowable = resolved.available_ts <= asof

    assert knowable == (provenance.received_ts <= asof)


@given(provenance=provenances())
def test_resolution_is_total(provenance: NewsProvenance) -> None:
    """Defined for every combination of present and absent candidates."""
    resolved = resolve_knowability(provenance)

    assert resolved.event_ts.tzinfo is not None
    assert all(flag in set(KnowabilityFlag) for flag in resolved.flags)


@given(provenance=provenances())
def test_resolution_is_deterministic(provenance: NewsProvenance) -> None:
    """Same candidates, same answer. No clock, no randomness, no state."""
    assert resolve_knowability(provenance) == resolve_knowability(provenance)


@given(provenance=provenances())
def test_the_inversion_flag_matches_the_arithmetic(
    provenance: NewsProvenance,
) -> None:
    """The flag and the timestamps cannot disagree.

    A flag that drifted from the values it describes would be worse than no flag:
    a reviewer would trust it.
    """
    resolved = resolve_knowability(provenance)
    published = provenance.published_ts

    expected = published is not None and provenance.received_ts < published
    assert resolved.is_inverted == expected


@given(provenance=provenances())
def test_every_candidate_survives_resolution(provenance: NewsProvenance) -> None:
    """Provenance is preserved, never collapsed.

    Discarding a candidate is irreversible, and a later milestone may want the
    syndication lag or the revision history.
    """
    assert resolve_knowability(provenance).provenance == provenance


@given(provenance=provenances())
def test_event_ts_is_the_assertion_or_receipt_and_nothing_else(
    provenance: NewsProvenance,
) -> None:
    """It is never invented, clamped, or averaged."""
    resolved = resolve_knowability(provenance)

    assert resolved.event_ts in (provenance.published_ts, provenance.received_ts)


# --- dedup ------------------------------------------------------------------


@given(candidates=arrivals(), seed=st.integers(min_value=0, max_value=2**16))
def test_clustering_is_order_independent(
    candidates: list[ClusterCandidate], seed: int
) -> None:
    """Arrival order is plumbing, not a fact about the world.

    A clustering that depended on it would make two replays of one feed
    disagree, and the disagreement would surface as an unstable annotation set
    rather than as an error.
    """
    # A rotation rather than a shuffle: it permutes the arrival order without
    # needing a PRNG, which keeps the test free of a randomness source the
    # standards forbid in non-cryptographic use and free of a second seed to
    # reason about alongside Hypothesis's own.
    offset = seed % (len(candidates) or 1)
    rotated = candidates[offset:] + candidates[:offset]

    assert cluster(rotated) == cluster(candidates)


@given(candidates=arrivals())
def test_clustering_never_loses_or_invents_a_story(
    candidates: list[ClusterCandidate],
) -> None:
    """Every clustered member is one of the inputs, and none is duplicated."""
    clustered = [member for group in cluster(candidates) for member in group.members]
    identifiers = {candidate.story_id for candidate in candidates}

    assert set(clustered) <= identifiers
    assert len(clustered) == len(set(clustered))


@given(candidates=arrivals())
def test_every_cluster_has_at_least_two_members(
    candidates: list[ClusterCandidate],
) -> None:
    """A story with no duplicate is not a cluster.

    Annotating every story would be noise nobody reads, which is how a real
    signal gets ignored.
    """
    assert all(group.size >= 2 for group in cluster(candidates))


@given(candidates=arrivals())
def test_the_earliest_member_is_genuinely_the_earliest(
    candidates: list[ClusterCandidate],
) -> None:
    """Which copy arrived first is signal, so it must be recorded correctly."""
    by_id = {candidate.story_id: candidate for candidate in candidates}

    for group in cluster(candidates):
        received = [by_id[member].received_ts for member in group.members]
        assert group.earliest_received == min(received)


@given(headline=HEADLINES)
def test_the_fingerprint_is_stable_under_case_and_punctuation(
    headline: str,
) -> None:
    """A verbatim wire copy recased or repunctuated is the same story."""
    noisy = f"  {headline.upper()}.  "

    assert fingerprint(noisy) == fingerprint(headline)


@given(headline=HEADLINES)
def test_normalisation_is_idempotent(headline: str) -> None:
    """Normalising twice is normalising once, so the key cannot drift."""
    once = normalise_headline(headline)

    assert normalise_headline(once) == once


# --- the remaining units ----------------------------------------------------


def test_a_resolution_without_provenance_renders_absent_candidates() -> None:
    """The explanation is total even when provenance was not carried.

    ``Knowability`` allows a ``None`` provenance so a caller can construct one
    directly. The message rendering must not assume otherwise.
    """
    from qrp.intelligence.news.knowability import Knowability, annotate

    bare = Knowability(
        available_ts=EPOCH,
        event_ts=EPOCH,
        flags=(KnowabilityFlag.NO_PUBLICATION_TIME,),
        provenance=None,
    )

    (annotation,) = annotate(bare, story_id="s", tx_ts=EPOCH)

    assert "no asserted publication time" in annotation.detail


def test_an_optional_timestamp_helper_validates_or_passes_through() -> None:
    """``None`` is absence and is allowed; a naive instant never is."""
    from qrp.intelligence.news.knowability import require_utc_or_none

    assert require_utc_or_none(None, "published_ts") is None
    assert require_utc_or_none(EPOCH, "published_ts") == EPOCH

    with pytest.raises(InvariantViolationError):
        require_utc_or_none(datetime(2026, 4, 15), "published_ts")
