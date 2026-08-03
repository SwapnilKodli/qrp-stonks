"""The news feed client, over the shared rate-limited source layer.

Reuses :class:`~qrp.intelligence.sources.SourceClient`, which in turn reuses
M3.1's token bucket and HTTP seam. **No second rate limiter**: two limiters over
one process is two ways to exceed a source's terms, and they diverge the first
time one is tuned.

Scope is deliberately narrow. GDELT and committed synthetic fixtures only.
Commercial vendors — RavenPack/Bigdata, LSEG, Benzinga, Dow Jones — are out of
scope: their licensing is unresolved, and `TECH_STACK.md` §3.23 isolates them
behind adapters for a later milestone. This client shapes the seam they will slot
into; it does not anticipate their payloads.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from qrp.core.event import Timestamp
from qrp.intelligence.news.parsing import NewsParseResult, parse_feed
from qrp.intelligence.sources import SourceClient

#: Key under which a feed page carries its records. GDELT names it ``articles``;
#: the fixtures follow suit so the shape is one thing rather than two.
RECORDS_KEY: Final = "articles"


@dataclass(frozen=True, slots=True, kw_only=True)
class NewsClient:
    """Fetches and parses one news feed.

    Attributes:
        source: The shared rate-limited client.
        path: Endpoint path relative to the source origin.
        query: Fixed query parameters for this feed.
    """

    source: SourceClient
    path: str = "api/v2/doc/doc"
    query: Mapping[str, str] = field(default_factory=dict)

    def fetch(
        self, feed: str, *, received_ts: Timestamp, tx_ts: Timestamp
    ) -> NewsParseResult:
        """Fetch one feed page and parse it.

        Args:
            feed: Feed identifier, passed through as a query parameter so a
                fixture and a live endpoint take the same shape.
            received_ts: When the page was received, from the injected ``Clock``.
                Becomes every story's ``available_ts``.
            tx_ts: When this platform is recording.

        Returns:
            The parsed stories and any parse-quality annotations.
        """
        document = self.source.fetch_json(self.path, {**self.query, "feed": feed})
        return parse_feed(_records(document), received_ts=received_ts, tx_ts=tx_ts)


def _records(document: Mapping[str, object]) -> Sequence[Mapping[str, object]]:
    """Extract the record list from a feed page.

    Args:
        document: The decoded feed page.

    Returns:
        The records, or an empty sequence when the page carries none. An empty
        feed is a legitimate answer — a quiet hour is not a defect — so it is not
        reported as one.
    """
    records = document.get(RECORDS_KEY)
    if not isinstance(records, list):
        return ()
    return [record for record in records if isinstance(record, dict)]
