"""Turning a news feed record into a typed story with full provenance.

Two rules carried from earlier milestones.

**A ``Story`` is not a ``qrp.core.Event``.** ``Event`` enforces
``available_ts >= event_ts`` at construction, and that ordering does not hold for
news: a backdated or edited story asserts a publication time on either side of
when we received it. The M3.1 reasoning, for a source with worse metadata.

**Malformed records become annotations, never silent drops.** A feed record with
an unparseable timestamp is reported through P2.2's model and excluded from the
frame. Dropping it quietly makes a gap in coverage indistinguishable from a quiet
news day.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.data.cleaning.annotations import CleaningAnnotation
from qrp.data.validation.result import Severity
from qrp.intelligence.news.knowability import (
    Knowability,
    NewsProvenance,
    resolve_knowability,
)

#: Rule id recorded on every parse-quality annotation.
PARSE_RULE_ID: Final = "news_record_parse"

#: Bumped when parsing logic changes.
RULE_VERSION: Final = 1

#: Timestamp spellings observed across news feeds. GDELT uses the compact form;
#: most others emit ISO 8601. All are interpreted as **UTC** — unlike EDGAR,
#: whose trailing ``Z`` means Eastern, these sources mean what they say.
_TIMESTAMP_FORMATS: Final = (
    "%Y%m%d%H%M%S",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%dT%H:%M:%S.%fZ",
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%d %H:%M:%S",
)


@dataclass(frozen=True, slots=True, kw_only=True)
class Story:
    """One news story, timestamped by knowability.

    Attributes:
        story_id: Stable identifier, derived from the canonical URL.
        headline: The headline as published.
        source: Feed the story arrived on.
        url: Canonical URL.
        event_ts: Publisher-asserted publication time, or receipt where none was
            asserted. Recorded as-is; never corrected.
        available_ts: Receipt time from the injected ``Clock`` — the instant the
            platform can defend.
        tx_ts: When this platform recorded the story.
        knowability: The full resolution, including provenance and any flags.

    Raises:
        InvariantViolationError: If identity is missing or a timestamp is naive.
    """

    story_id: str
    headline: str
    source: str
    url: str
    event_ts: Timestamp
    available_ts: Timestamp
    tx_ts: Timestamp
    knowability: Knowability

    def __post_init__(self) -> None:
        """Validate identity and every timestamp.

        The ``available_ts >= event_ts`` guard :class:`~qrp.core.event.Event`
        applies is deliberately **absent**: see the module docstring.

        Raises:
            InvariantViolationError: If the identifier or headline is empty, or a
                timestamp is not timezone-aware UTC.
        """
        if not self.story_id.strip():
            raise InvariantViolationError(
                "a story must carry an identifier: without one it cannot join to "
                "a duplicate cluster or to an entity resolution"
            )
        if not self.headline.strip():
            raise InvariantViolationError(
                "a story must carry a headline; an empty one cannot be clustered"
            )
        for name in ("event_ts", "available_ts", "tx_ts"):
            require_utc(getattr(self, name), name)


@dataclass(frozen=True, slots=True, kw_only=True)
class NewsParseResult:
    """Everything one parse pass produced.

    Attributes:
        stories: Successfully parsed stories, in feed order.
        annotations: Parse-quality problems and knowability observations.
    """

    stories: tuple[Story, ...]
    annotations: tuple[CleaningAnnotation, ...]


def parse_timestamp(raw: str, field_name: str) -> Timestamp:
    """Parse a feed timestamp as UTC.

    Args:
        raw: The raw timestamp string.
        field_name: Field name, used in the error message.

    Returns:
        The instant in UTC.

    Raises:
        InvariantViolationError: If the string matches no known format. Raised
            rather than defaulted: a guessed publication time becomes a guessed
            ``event_ts``, and a guessed timestamp is indistinguishable downstream
            from a real one.
    """
    text = raw.strip()
    for pattern in _TIMESTAMP_FORMATS:
        try:
            parsed = datetime.strptime(text, pattern)
        except ValueError:
            continue
        return parsed.astimezone(UTC) if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    raise InvariantViolationError(
        f"unparseable {field_name} {raw!r}; tried {list(_TIMESTAMP_FORMATS)}"
    )


def story_identity(url: str, source: str) -> str:
    """Derive a stable story identifier.

    Keyed on the canonical URL, which is the only thing a feed reliably provides
    that identifies a story rather than describing it. The source is folded in so
    that two outlets carrying the same wire URL stay distinct records — they are
    separate receipts, and which arrived first is signal.

    Args:
        url: Canonical URL.
        source: Feed identifier.

    Returns:
        A stable identifier.

    Raises:
        InvariantViolationError: If the URL is empty.
    """
    if not url.strip():
        raise InvariantViolationError(
            "a story record carries no URL, so it cannot be identified or "
            "de-duplicated against later arrivals"
        )
    digest = hashlib.sha256(f"{source}\x1f{url.strip()}".encode()).hexdigest()
    return digest[:16]


def parse_feed(
    records: Sequence[Mapping[str, object]], *, received_ts: Timestamp, tx_ts: Timestamp
) -> NewsParseResult:
    """Parse a feed page into stories.

    Args:
        records: Raw feed records.
        received_ts: When this platform received the page, from the injected
            ``Clock``. Becomes every story's ``available_ts`` — the whole page
            arrived at once, so they share a receipt instant.
        tx_ts: When this platform is recording.

    Returns:
        The parsed stories and any annotations — parse failures and knowability
        observations both.
    """
    stories: list[Story] = []
    annotations: list[CleaningAnnotation] = []

    for record in records:
        try:
            story = _build(record, received_ts=received_ts, tx_ts=tx_ts)
        except InvariantViolationError as exc:
            annotations.append(
                _annotation(
                    story_id=str(record.get("url", "")) or "<no url>",
                    detail=str(exc),
                    tx_ts=tx_ts,
                )
            )
            continue
        stories.append(story)

    return NewsParseResult(stories=tuple(stories), annotations=tuple(annotations))


def _build(
    record: Mapping[str, object], *, received_ts: Timestamp, tx_ts: Timestamp
) -> Story:
    """Build one story from a feed record.

    Args:
        record: The raw record.
        received_ts: Receipt instant.
        tx_ts: Recording instant.

    Returns:
        The parsed story.

    Raises:
        InvariantViolationError: If a required field is missing or unparseable.
    """
    url = _text(record.get("url"))
    source = _text(record.get("source"))
    provenance = NewsProvenance(
        published_ts=_optional_timestamp(record, "published", "published_ts"),
        received_ts=received_ts,
        syndicated_ts=_optional_timestamp(record, "syndicated", "syndicated_ts"),
        revised_ts=_optional_timestamp(record, "revised", "revised_ts"),
        source=source,
        url=url,
    )
    knowability = resolve_knowability(provenance)
    return Story(
        story_id=story_identity(url, source),
        headline=_text(record.get("headline")),
        source=source,
        url=url,
        event_ts=knowability.event_ts,
        available_ts=knowability.available_ts,
        tx_ts=tx_ts,
        knowability=knowability,
    )


def _optional_timestamp(
    record: Mapping[str, object], key: str, field_name: str
) -> Timestamp | None:
    """Parse an optional timestamp field.

    Args:
        record: The raw record.
        key: Field to read.
        field_name: Name used in an error message.

    Returns:
        The parsed instant, or ``None`` when the field is absent or empty.

    Raises:
        InvariantViolationError: If the field is present but unparseable. Absent
            and malformed are different facts and are treated differently.
    """
    raw = _text(record.get(key))
    return parse_timestamp(raw, field_name) if raw else None


def _text(value: object) -> str:
    """Render a JSON scalar as text.

    Args:
        value: The raw value.

    Returns:
        Its string form; ``None`` becomes empty.
    """
    return "" if value is None else str(value)


def _annotation(*, story_id: str, detail: str, tx_ts: Timestamp) -> CleaningAnnotation:
    """Build a parse-quality annotation using P2.2's model.

    Args:
        story_id: The offending record, where identifiable.
        detail: What went wrong.
        tx_ts: Recording instant.

    Returns:
        The annotation.
    """
    return CleaningAnnotation(
        rule_id=PARSE_RULE_ID,
        rule_version=RULE_VERSION,
        parameters="{}",
        symbol=story_id,
        target_event_ts=tx_ts,
        severity=Severity.REVIEW,
        detail=f"news record not parsed: {detail}",
        event_ts=tx_ts,
        available_ts=tx_ts,
        tx_ts=tx_ts,
    )
