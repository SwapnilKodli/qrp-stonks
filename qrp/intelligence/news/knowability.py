"""When did the platform know this story? News has no authoritative answer.

**This module is the milestone's hard problem.** EDGAR hands over a single
authoritative dissemination anchor: ``acceptanceDateTime``, stamped by the
regulator, to the second. News hands over nothing comparable. Every candidate
timestamp is unreliable, and they are unreliable in *different directions*:

======================  ====================================================
Publication time        Publisher-asserted. Frequently rounded to the minute
                        or hour, sometimes **backdated** when a story is
                        edited, occasionally simply wrong.
Receipt time            When *this platform* received it. Reliable, but
                        includes vendor latency — later than knowability for
                        anyone who subscribed directly.
Syndication time        When a wire redistributed it. A syndicated copy can
                        arrive **before** the originating publisher's own
                        asserted timestamp.
Revision time           A story edited after publication often keeps its
                        original timestamp, so the text changes and the
                        timestamp does not.
======================  ====================================================

The resolution, and its justification
-------------------------------------

``available_ts`` **is receipt time, from the injected Clock.** Not because it is
the earliest — it usually is not — but because it is **the only timestamp the
platform can defend**. Every other candidate is an assertion by a third party
with no obligation to us and, in the backdating case, an incentive to be wrong.
This is the P2.3 streaming precedent applied to a source with worse metadata:
knowability is what *we* can prove we held.

``event_ts`` **is the publisher's asserted publication time, recorded as-is.** It
is what the story claims about itself. It is not corrected, not clamped, and not
substituted — a rounded or backdated assertion is data about the publisher.

**Every other candidate is preserved as provenance.** Discarding a timestamp is
irreversible, and a later milestone may well want the syndication lag or the
revision history. They are carried in :class:`NewsProvenance`, not collapsed.

What this model does *not* guarantee
------------------------------------

``available_ts >= event_ts`` **does not hold.** A backdated story asserts a
publication time before we received it — that is the *normal* case, receipt
lagging publication — and an edited story can assert one after. Both are
representable, and persistence therefore uses
:func:`~qrp.data.historical.bitemporal.validate_schema`, never
``validate_observation``.

Where receipt **precedes** asserted publication, the inversion is flagged through
P2.2's annotation model and **both timestamps are kept**. Neither is corrected:
"correcting" a publisher's assertion is inventing a fact, and correcting our own
receipt time is destroying the one thing we know.

This is a weaker guarantee than EDGAR's, and the documentation says so rather
than implying parity. A conservative consumer should treat news ``available_ts``
as an upper bound on knowability, not an exact instant.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from qrp.core.event import Timestamp, require_utc
from qrp.data.cleaning.annotations import CleaningAnnotation
from qrp.data.validation.result import Severity

#: Rule id recorded on every knowability annotation.
KNOWABILITY_RULE_ID: Final = "news_knowability"

#: Bumped when the resolution changes, so a historical annotation stays
#: attributable to the logic that produced it (the P2.2 convention).
RULE_VERSION: Final = 1


class TimestampKind(StrEnum):
    """Which clock a candidate timestamp came from."""

    #: Publisher-asserted publication time. Becomes ``event_ts``.
    PUBLISHED = "published"

    #: When this platform received the story. Becomes ``available_ts``.
    RECEIVED = "received"

    #: When a wire redistributed it. Provenance only.
    SYNDICATED = "syndicated"

    #: When the story was last edited. Provenance only.
    REVISED = "revised"


class KnowabilityFlag(StrEnum):
    """An observation about the relationship between candidate timestamps."""

    #: Receipt precedes asserted publication. Either the publisher backdated on
    #: edit, or a syndicated copy outran the original. Both timestamps kept.
    RECEIVED_BEFORE_PUBLISHED = "received_before_published"

    #: The story was revised after publication while keeping its original
    #: publication timestamp, so ``event_ts`` describes text that has changed.
    REVISED_AFTER_PUBLICATION = "revised_after_publication"

    #: A syndicated copy is timestamped before the original publication.
    SYNDICATED_BEFORE_PUBLISHED = "syndicated_before_published"

    #: No asserted publication time at all. ``event_ts`` falls back to receipt,
    #: which makes the story knowable exactly when we got it and no earlier.
    NO_PUBLICATION_TIME = "no_publication_time"


@dataclass(frozen=True, slots=True, kw_only=True)
class NewsProvenance:
    """Every candidate timestamp, preserved rather than collapsed.

    Attributes:
        published_ts: Publisher-asserted publication time, or ``None``.
        received_ts: When this platform received the story, from the ``Clock``.
        syndicated_ts: When a wire redistributed it, or ``None``.
        revised_ts: When the story was last edited, or ``None``.
        source: Identifier of the feed the story arrived on.
        url: Canonical URL, for audit.

    Raises:
        InvariantViolationError: If any supplied timestamp is naive or not UTC.
    """

    published_ts: Timestamp | None
    received_ts: Timestamp
    syndicated_ts: Timestamp | None = None
    revised_ts: Timestamp | None = None
    source: str = ""
    url: str = ""

    def __post_init__(self) -> None:
        """Validate every supplied timestamp.

        Raises:
            InvariantViolationError: If a timestamp is naive or not UTC. A naive
                instant has no defined position relative to any other, so no
                knowability claim can be made from it.
        """
        require_utc(self.received_ts, "received_ts")
        for name in ("published_ts", "syndicated_ts", "revised_ts"):
            value = getattr(self, name)
            if value is not None:
                require_utc(value, name)


@dataclass(frozen=True, slots=True, kw_only=True)
class Knowability:
    """The resolved knowability of one story, and what was observed resolving it.

    Attributes:
        available_ts: Receipt time. The instant the platform can defend.
        event_ts: Publisher-asserted publication time, or receipt where none was
            asserted.
        flags: Observations about the candidate timestamps. Reported, never acted
            upon by correcting a value.
        provenance: Every candidate, preserved.
    """

    available_ts: Timestamp
    event_ts: Timestamp
    flags: tuple[KnowabilityFlag, ...] = field(default=())
    provenance: NewsProvenance | None = None

    @property
    def is_inverted(self) -> bool:
        """Whether receipt precedes asserted publication."""
        return KnowabilityFlag.RECEIVED_BEFORE_PUBLISHED in self.flags


def resolve_knowability(provenance: NewsProvenance) -> Knowability:
    """Resolve candidate timestamps into a defensible knowability claim.

    Pure and total: no clock, no I/O, and defined for every combination of
    present and absent candidates. Receipt is always ``available_ts``; the
    function's real work is deciding ``event_ts`` and recording what it observed.

    Args:
        provenance: The candidate timestamps, already validated as UTC.

    Returns:
        The resolution, with every observation flagged and nothing corrected.
    """
    flags: list[KnowabilityFlag] = []
    published = provenance.published_ts
    received = provenance.received_ts

    if published is None:
        flags.append(KnowabilityFlag.NO_PUBLICATION_TIME)
        event_ts = received
    else:
        event_ts = published
        if received < published:
            flags.append(KnowabilityFlag.RECEIVED_BEFORE_PUBLISHED)
        if provenance.revised_ts is not None and provenance.revised_ts > published:
            flags.append(KnowabilityFlag.REVISED_AFTER_PUBLICATION)
        if (
            provenance.syndicated_ts is not None
            and provenance.syndicated_ts < published
        ):
            flags.append(KnowabilityFlag.SYNDICATED_BEFORE_PUBLISHED)

    return Knowability(
        available_ts=received,
        event_ts=event_ts,
        flags=tuple(flags),
        provenance=provenance,
    )


def annotate(
    knowability: Knowability, *, story_id: str, tx_ts: Timestamp
) -> tuple[CleaningAnnotation, ...]:
    """Render a resolution's observations as P2.2 annotations.

    Severity is always ``REVIEW``. A backdated or edited story is evidence for a
    human, not grounds to reject the story — and certainly not grounds to alter
    either timestamp.

    Args:
        knowability: The resolution to report on.
        story_id: Identifier of the story, recorded as the annotation's symbol.
        tx_ts: Recording instant, from the injected ``Clock``.

    Returns:
        One annotation per flag. Empty when nothing was observed.
    """
    return tuple(
        CleaningAnnotation(
            rule_id=KNOWABILITY_RULE_ID,
            rule_version=RULE_VERSION,
            parameters=f'{{"flag":"{flag.value}"}}',
            symbol=story_id,
            target_event_ts=knowability.event_ts,
            severity=Severity.REVIEW,
            detail=_explain(flag, knowability),
            event_ts=knowability.event_ts,
            available_ts=knowability.available_ts,
            tx_ts=tx_ts,
        )
        for flag in knowability.flags
    )


def _explain(flag: KnowabilityFlag, knowability: Knowability) -> str:
    """Render a flag as a sentence a reviewer can act on.

    Args:
        flag: The observation.
        knowability: The resolution it came from.

    Returns:
        A human-readable explanation naming the offending instants.
    """
    published = _render(knowability, "published_ts")
    received = knowability.available_ts.isoformat()

    if flag is KnowabilityFlag.RECEIVED_BEFORE_PUBLISHED:
        return (
            f"received {received} before asserted publication {published}: the "
            f"publisher backdated on edit, or a syndicated copy outran the "
            f"original. Both timestamps kept; neither corrected"
        )
    if flag is KnowabilityFlag.REVISED_AFTER_PUBLICATION:
        return (
            f"revised {_render(knowability, 'revised_ts')} after asserted "
            f"publication {published}, so event_ts describes text that has since "
            f"changed. The revision is a new record, never an overwrite"
        )
    if flag is KnowabilityFlag.SYNDICATED_BEFORE_PUBLISHED:
        return (
            f"syndicated {_render(knowability, 'syndicated_ts')} before asserted "
            f"publication {published}; a wire copy predates the original's own "
            f"timestamp"
        )
    return (
        f"no asserted publication time, so event_ts falls back to receipt "
        f"{received}. The story is knowable exactly when we got it and no earlier"
    )


def _render(knowability: Knowability, field_name: str) -> str:
    """Render one provenance timestamp for a message, or say it is absent.

    Args:
        knowability: The resolution holding the provenance.
        field_name: Provenance field to render.

    Returns:
        The ISO instant, or ``"none"`` when the feed did not supply it.
    """
    provenance = knowability.provenance
    if provenance is None:
        return "none"
    value: Timestamp | None = getattr(provenance, field_name)
    return "none" if value is None else value.isoformat()


def require_utc_or_none(value: Timestamp | None, field_name: str) -> Timestamp | None:
    """Validate an optional timestamp.

    Args:
        value: The timestamp, or ``None``.
        field_name: Field name, used in the error message.

    Returns:
        The validated timestamp, or ``None``.

    Raises:
        InvariantViolationError: If a supplied value is naive or not UTC.
    """
    if value is None:
        return None
    return require_utc(value, field_name)


__all__ = [
    "KNOWABILITY_RULE_ID",
    "RULE_VERSION",
    "Knowability",
    "KnowabilityFlag",
    "NewsProvenance",
    "TimestampKind",
    "annotate",
    "require_utc_or_none",
    "resolve_knowability",
]
