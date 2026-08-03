"""CIK resolution: precision over recall, asserted rather than intended.

`ARCHITECTURE.md` §19 states the preference and the reason. A mention resolved to
the wrong issuer produces a feature that computes, a backtest that runs, and a
number that looks reasonable — attached to the wrong company. A mention left
unresolved is merely absent, and absence is visible.

So the interesting tests here are the ones asserting the resolver **declines**.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.intelligence.filings import (
    CikResolver,
    CompanyRecord,
    ResolvedCik,
    UnresolvedMention,
    UnresolvedReason,
    normalise,
    pad_cik,
)

EARLY = datetime(2020, 1, 1, tzinfo=UTC)
LATE = datetime(2026, 1, 1, tzinfo=UTC)
ASOF = datetime(2023, 1, 1, tzinfo=UTC)


def resolver(*records: CompanyRecord) -> CikResolver:
    """Build a resolver over the given records.

    Args:
        records: Registry entries.

    Returns:
        A ready resolver.
    """
    return CikResolver.from_records(records)


def record(cik: str, name: str, available: datetime = EARLY) -> CompanyRecord:
    """Build a registry entry.

    Args:
        cik: Ten-digit zero-padded CIK.
        name: Registry name.
        available: When the entry became knowable.

    Returns:
        The record.
    """
    return CompanyRecord(cik=cik, name=name, available_ts=available)


# --- resolution -------------------------------------------------------------


def test_an_exact_match_resolves() -> None:
    """The uncontroversial case."""
    result = resolver(record("0000320193", "Fixture Industries Inc")).resolve(
        "Fixture Industries Inc", ASOF
    )

    assert isinstance(result, ResolvedCik)
    assert result.cik == "0000320193"


@pytest.mark.parametrize(
    "mention",
    [
        "FIXTURE INDUSTRIES INC",
        "  fixture industries inc  ",
        "Fixture   Industries   Inc",
        "Fixture Industries Inc.",
    ],
)
def test_surface_noise_does_not_prevent_a_match(mention: str) -> None:
    """Case, spacing and a trailing period are noise.

    Args:
        mention: A spelling that should still match.
    """
    result = resolver(record("0000320193", "Fixture Industries Inc")).resolve(
        mention, ASOF
    )

    assert isinstance(result, ResolvedCik)


def test_the_matched_form_is_reported() -> None:
    """A reviewer can see *why* it matched, not only that it did."""
    result = resolver(record("0000320193", "Fixture Industries Inc")).resolve(
        "fixture industries inc", ASOF
    )

    assert isinstance(result, ResolvedCik)
    assert result.matched_on == "FIXTURE INDUSTRIES INC"


# --- declining --------------------------------------------------------------


def test_an_unknown_mention_is_unresolved_not_guessed() -> None:
    """No nearest-neighbour, no edit distance, no threshold."""
    result = resolver(record("0000320193", "Fixture Industries Inc")).resolve(
        "Fixture Industrial Inc", ASOF
    )

    assert isinstance(result, UnresolvedMention)
    assert result.reason == UnresolvedReason.NO_MATCH


def test_an_ambiguous_mention_is_unresolved() -> None:
    """Two issuers under one name must produce an ambiguity, not a coin flip.

    This is the case a confidence threshold would quietly resolve in favour of
    whichever record happened to be indexed first.
    """
    result = resolver(
        record("0000000001", "Delta Corp"), record("0000000002", "Delta Corp")
    ).resolve("Delta Corp", ASOF)

    assert isinstance(result, UnresolvedMention)
    assert result.reason == UnresolvedReason.AMBIGUOUS
    assert result.candidates == ("0000000001", "0000000002")


def test_an_entry_not_yet_knowable_does_not_resolve() -> None:
    """A registry loaded today cannot resolve a mention as of last year.

    Otherwise the future enters the backtest through the entity layer rather
    than through the data, where no leakage guard is looking for it.
    """
    result = resolver(record("0000320193", "Fixture Industries Inc", LATE)).resolve(
        "Fixture Industries Inc", ASOF
    )

    assert isinstance(result, UnresolvedMention)
    assert result.reason == UnresolvedReason.NOT_YET_KNOWN


def test_the_same_mention_resolves_once_the_entry_is_knowable() -> None:
    """The complement: as-of resolution is not simply always-unresolved."""
    result = resolver(record("0000320193", "Fixture Industries Inc", LATE)).resolve(
        "Fixture Industries Inc", LATE
    )

    assert isinstance(result, ResolvedCik)


def test_an_empty_mention_is_unresolved() -> None:
    """Nothing to resolve is reported as such."""
    result = resolver(record("0000320193", "Fixture")).resolve("   ", ASOF)

    assert isinstance(result, UnresolvedMention)
    assert result.reason == UnresolvedReason.EMPTY


def test_duplicate_entries_for_one_cik_are_not_ambiguous() -> None:
    """The same issuer recorded twice is one issuer.

    Ambiguity means *different* CIKs, not repeated rows — otherwise a registry
    with a duplicated line would stop resolving a name it knows perfectly well.
    """
    result = resolver(
        record("0000320193", "Fixture Industries Inc"),
        record("0000320193", "Fixture Industries Inc"),
    ).resolve("Fixture Industries Inc", ASOF)

    assert isinstance(result, ResolvedCik)


def test_resolution_requires_an_asof() -> None:
    """Identifiers are reassigned, so the question needs an instant."""
    with pytest.raises(InvariantViolationError):
        resolver(record("0000320193", "Fixture")).resolve(
            "Fixture", datetime(2023, 1, 1)
        )


# --- CIK shape --------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "padded"),
    [
        ("320193", "0000320193"),
        (320193, "0000320193"),
        ("0000320193", "0000320193"),
        ("CIK0000320193", "0000320193"),
    ],
)
def test_cik_padding(raw: str | int, padded: str) -> None:
    """EDGAR uses ten zero-padded digits everywhere in its APIs.

    Args:
        raw: The CIK in one of its observed forms.
        padded: The canonical form.
    """
    assert pad_cik(raw) == padded


@pytest.mark.parametrize("raw", ["", "abc", "12345678901", "-1"])
def test_an_unusable_cik_is_refused(raw: str) -> None:
    """A malformed key would silently join to nothing.

    Args:
        raw: A value that is not a CIK.
    """
    with pytest.raises(InvariantViolationError, match="not a usable CIK"):
        pad_cik(raw)


def test_a_resolved_cik_must_be_ten_digits() -> None:
    """The value object refuses a shape that cannot join."""
    with pytest.raises(InvariantViolationError, match="zero-padded digits"):
        ResolvedCik(cik="320193", name="Fixture", matched_on="FIXTURE")


def test_normalisation_does_not_strip_corporate_suffixes() -> None:
    """A normaliser aggressive enough to be useful is aggressive enough to collide.

    "Delta Air Lines" and "Delta Apparel" are different companies. Stripping
    suffixes and matching on a stem is how a resolver starts linking them.
    """
    assert normalise("Delta Air Lines Inc") != normalise("Delta Apparel Inc")
    assert normalise("Delta Air Lines Inc") == "DELTA AIR LINES INC"
