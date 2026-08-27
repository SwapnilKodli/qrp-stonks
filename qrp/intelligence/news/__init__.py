"""News ingestion with a defensible knowability model (`roadmap.md` P3.2).

EDGAR gave M3.1 one authoritative dissemination anchor. **News gives none.**
Publisher timestamps are rounded, sometimes backdated on edit, occasionally
wrong; syndicated copies can predate the original; an edited story often keeps its
first timestamp.

So ``available_ts`` is **receipt time from the injected Clock** — not the earliest
candidate, but the only one the platform can defend — and every other candidate is
**preserved as provenance** rather than collapsed. ``event_ts`` is the publisher's
assertion, recorded as-is and never corrected.

``available_ts >= event_ts`` does **not** hold here, so persistence uses
``validate_schema``. Where receipt precedes asserted publication the inversion is
annotated and both timestamps are kept.

Near-duplicates across syndication are **clustered and annotated, never merged**:
which copy arrived first is itself information, the copies differ in wording, and
a duplicate verdict can be wrong.

This is a weaker guarantee than EDGAR's. See
[`docs/news_macro_ingestion.md`](../../../docs/news_macro_ingestion.md), which
states the difference rather than implying parity.
"""

from __future__ import annotations

from qrp.intelligence.news.client import RECORDS_KEY, NewsClient
from qrp.intelligence.news.dedup import (
    DUPLICATE_RULE_ID,
    MIN_TOKEN_LENGTH,
    STOP_WORDS,
    ClusterCandidate,
    DuplicateCluster,
    annotate_clusters,
    cluster,
    fingerprint,
    normalise_headline,
)
from qrp.intelligence.news.ingest import (
    NEWS_ANNOTATIONS_LIBRARY,
    NEWS_LIBRARY,
    STORY_COLUMNS,
    NewsIngestor,
    canonicalise_stories,
    stories_to_frame,
)
from qrp.intelligence.news.knowability import (
    KNOWABILITY_RULE_ID,
    Knowability,
    KnowabilityFlag,
    NewsProvenance,
    TimestampKind,
    annotate,
    resolve_knowability,
)
from qrp.intelligence.news.parsing import (
    PARSE_RULE_ID,
    NewsParseResult,
    Story,
    parse_feed,
    parse_timestamp,
    story_identity,
)

__all__ = [
    "DUPLICATE_RULE_ID",
    "KNOWABILITY_RULE_ID",
    "MIN_TOKEN_LENGTH",
    "NEWS_ANNOTATIONS_LIBRARY",
    "NEWS_LIBRARY",
    "PARSE_RULE_ID",
    "RECORDS_KEY",
    "STOP_WORDS",
    "STORY_COLUMNS",
    "ClusterCandidate",
    "DuplicateCluster",
    "Knowability",
    "KnowabilityFlag",
    "NewsClient",
    "NewsIngestor",
    "NewsParseResult",
    "NewsProvenance",
    "Story",
    "TimestampKind",
    "annotate",
    "annotate_clusters",
    "canonicalise_stories",
    "cluster",
    "fingerprint",
    "normalise_headline",
    "parse_feed",
    "parse_timestamp",
    "resolve_knowability",
    "stories_to_frame",
    "story_identity",
]
