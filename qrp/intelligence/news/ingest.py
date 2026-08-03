"""News ingestion: fetch, resolve knowability, cluster, persist, read as-of.

Persistence goes through P2.1's bitemporal store on M3.1's generic artifact path,
validated with ``validate_schema`` rather than ``validate_observation`` — a
backdated story asserts a publication time after its receipt, and the ordering
guard that holds for prices would reject it. Reads go through **P2.2's leakage
guard**, of which this module is another consumer; no second guard is written.

Every candidate timestamp is carried into storage as a column. Provenance that
only exists in memory is provenance that is lost on the first restart.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import polars as pl

from qrp.core.clock import Clock
from qrp.core.event import Timestamp, require_utc
from qrp.core.logging import LoggerPort, LogLevel, LogRecord
from qrp.data.cleaning.annotations import CleaningAnnotation, annotations_to_frame
from qrp.data.historical.arctic_store import ArcticHistoricalStore
from qrp.data.historical.audit import Lineage
from qrp.data.validation.leakage import require_knowable_at_write
from qrp.intelligence.news.client import NewsClient
from qrp.intelligence.news.dedup import ClusterCandidate, annotate_clusters, cluster
from qrp.intelligence.news.knowability import annotate as annotate_knowability
from qrp.intelligence.news.parsing import NewsParseResult, Story

#: Library holding story artifacts in the bitemporal store.
NEWS_LIBRARY: Final = "news"

#: Library holding news annotations — parse failures, knowability observations
#: and duplicate clusters alike.
NEWS_ANNOTATIONS_LIBRARY: Final = "news_annotations"

#: Columns a stored story frame carries. Fixed and ordered, so the canonical
#: rendering never depends on dictionary insertion order.
STORY_COLUMNS: Final = (
    "event_ts",
    "available_ts",
    "tx_ts",
    "story_id",
    "source",
    "headline",
    "url",
    "published_ts",
    "syndicated_ts",
    "revised_ts",
    "knowability_flags",
)


def stories_to_frame(stories: Sequence[Story]) -> pl.DataFrame:
    """Render stories as a storable frame, provenance included.

    Every candidate timestamp gets its own column. Collapsing them into
    ``event_ts`` and ``available_ts`` alone would discard the syndication lag and
    the revision history irreversibly, and a later milestone will want both.

    Args:
        stories: The stories to render. May be empty.

    Returns:
        A frame carrying :data:`STORY_COLUMNS`, having passed P2.2's write-time
        knowability guard.

    Raises:
        InvariantViolationError: If knowability cannot be established.
    """
    if not stories:
        return require_knowable_at_write(_empty_frame())
    frame = pl.DataFrame(
        [
            {
                "event_ts": story.event_ts,
                "available_ts": story.available_ts,
                "tx_ts": story.tx_ts,
                "story_id": story.story_id,
                "source": story.source,
                "headline": story.headline,
                "url": story.url,
                "published_ts": _provenance(story, "published_ts"),
                "syndicated_ts": _provenance(story, "syndicated_ts"),
                "revised_ts": _provenance(story, "revised_ts"),
                "knowability_flags": "|".join(
                    flag.value for flag in story.knowability.flags
                ),
            }
            for story in stories
        ]
    ).select(STORY_COLUMNS)
    return require_knowable_at_write(frame)


def _provenance(story: Story, field_name: str) -> Timestamp | None:
    """Read one provenance timestamp off a story.

    Args:
        story: The story.
        field_name: Provenance field to read.

    Returns:
        The instant, or ``None`` when the feed did not supply it.
    """
    provenance = story.knowability.provenance
    if provenance is None:
        return None
    value: Timestamp | None = getattr(provenance, field_name)
    return value


def _empty_frame() -> pl.DataFrame:
    """Return an empty story frame with the canonical schema.

    Returns:
        An empty frame typed so downstream filters behave identically.
    """
    utc = pl.Datetime(time_unit="us", time_zone="UTC")
    return pl.DataFrame(
        schema={
            "event_ts": utc,
            "available_ts": utc,
            "tx_ts": utc,
            "story_id": pl.String,
            "source": pl.String,
            "headline": pl.String,
            "url": pl.String,
            "published_ts": utc,
            "syndicated_ts": utc,
            "revised_ts": utc,
            "knowability_flags": pl.String,
        }
    )


def canonicalise_stories(frame: pl.DataFrame) -> str:
    """Render a story frame deterministically for comparison.

    Args:
        frame: The frame to render.

    Returns:
        A stable CSV rendering, sorted by every column.
    """
    ordered = list(STORY_COLUMNS)
    return frame.select(ordered).sort(ordered, nulls_last=True).write_csv()


@dataclass(frozen=True, slots=True, kw_only=True)
class NewsIngestor:
    """Ingests a news feed and serves point-in-time reads.

    Attributes:
        client: The rate-limited feed client. Its HTTP types never escape it.
        store: P2.1's bitemporal store.
        clock: The only time source. Supplies receipt and recording instants.
        logger: Sink for structured ingestion records.
        lineage: Run identity stamped on every log line.
    """

    client: NewsClient
    store: ArcticHistoricalStore
    clock: Clock
    logger: LoggerPort
    lineage: Lineage

    def ingest(self, feed: str) -> NewsParseResult:
        """Fetch, resolve, cluster and persist one feed page.

        Args:
            feed: Feed identifier, used as the store key.

        Returns:
            The stories parsed and every annotation raised — parse failures,
            knowability observations and duplicate clusters.
        """
        received_ts = self.clock.now()
        tx_ts = received_ts
        parsed = self.client.fetch(feed, received_ts=received_ts, tx_ts=tx_ts)

        annotations: list[CleaningAnnotation] = list(parsed.annotations)
        for story in parsed.stories:
            annotations.extend(
                annotate_knowability(
                    story.knowability, story_id=story.story_id, tx_ts=tx_ts
                )
            )

        clusters = cluster(
            [
                ClusterCandidate(
                    story_id=story.story_id,
                    headline=story.headline,
                    received_ts=story.available_ts,
                    source=story.source,
                )
                for story in parsed.stories
            ]
        )
        annotations.extend(annotate_clusters(clusters, tx_ts=tx_ts))

        self.store.write_artifacts(NEWS_LIBRARY, feed, stories_to_frame(parsed.stories))
        if annotations:
            self.store.write_artifacts(
                NEWS_ANNOTATIONS_LIBRARY, feed, annotations_to_frame(annotations)
            )
        self._log_run(feed, parsed.stories, annotations, clusters_found=len(clusters))
        return NewsParseResult(stories=parsed.stories, annotations=tuple(annotations))

    def stories_asof(self, feed: str, asof: Timestamp) -> pl.DataFrame:
        """Read the stories knowable at a decision instant.

        Args:
            feed: Feed identifier.
            asof: The decision instant. Mandatory and without a default; there is
                no "latest" method on this path and none may be added.

        Returns:
            Only the stories received at or before ``asof``.

        Raises:
            InvariantViolationError: If ``asof`` is naive or not UTC.
        """
        require_utc(asof, "asof")
        return self.store.artifacts_asof(NEWS_LIBRARY, feed, asof)

    def annotations_asof(self, feed: str, asof: Timestamp) -> pl.DataFrame:
        """Read the news annotations knowable at a decision instant.

        Args:
            feed: Feed identifier.
            asof: The decision instant. Mandatory.

        Returns:
            The knowable annotations, or an empty frame.
        """
        require_utc(asof, "asof")
        return self.store.artifacts_asof(NEWS_ANNOTATIONS_LIBRARY, feed, asof)

    def _log_run(
        self,
        feed: str,
        stories: Sequence[Story],
        annotations: Sequence[CleaningAnnotation],
        *,
        clusters_found: int,
    ) -> None:
        """Emit the structured record for one ingestion run.

        ``merged`` and ``dropped`` are emitted as zero deliberately: an operator
        should be able to confirm from the record itself that nothing was
        collapsed, without reading this source.

        Args:
            feed: The feed ingested.
            stories: What was parsed and stored.
            annotations: Every annotation raised.
            clusters_found: How many duplicate clusters were detected.
        """
        inverted = sum(1 for story in stories if story.knowability.is_inverted)
        self.logger.emit(
            LogRecord(
                timestamp=self.clock.now(),
                level=LogLevel.INFO,
                service="qrp.intelligence.news",
                event="news.ingest",
                run_id=self.lineage.run_id,
                config_hash=self.lineage.config_hash,
                correlation_id=self.lineage.correlation_id,
                fields={
                    "feed": feed,
                    "stories": len(stories),
                    "annotations": len(annotations),
                    "duplicate_clusters": clusters_found,
                    "receipt_before_publication": inverted,
                    "merged": 0,
                    "dropped": 0,
                },
            )
        )
