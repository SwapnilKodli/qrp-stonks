"""The ALFRED client: vintage retrieval over the shared rate-limited source.

Reuses :class:`~qrp.intelligence.sources.SourceClient`, and through it M3.1's
token bucket — **no second rate limiter**.

The API key is a **resolved** credential handed in by the composition root, never
a reference this module resolves and never a literal. It reaches the wire as a
query parameter, which is why
:func:`~qrp.intelligence.sources.redact_url` strips it before any URL is logged
or used as a cache path: a log line is the easiest place in the platform to leak
a credential permanently.

**Vintage-capable requests only.** This client asks ALFRED for observations
*with* their vintage dates. A response carrying no vintage information means the
series has no vintage history, and the series is then reported and skipped — not
silently downgraded to the revised series.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from qrp.core.event import Timestamp
from qrp.core.exceptions import InvariantViolationError
from qrp.intelligence.macro.vintages import (
    Vintage,
    VintageParseResult,
    annotate_unsupported,
    parse_period,
    parse_value,
    parse_vintage_date,
)
from qrp.intelligence.sources import SourceClient

#: Key under which ALFRED returns observations.
OBSERVATIONS_KEY: Final = "observations"

#: Per-observation key carrying the vintage date. Its **absence is the signal**
#: that a series has no vintage history.
VINTAGE_KEY: Final = "realtime_start"

#: Fixed query parameters for a vintage-capable observations request.
VINTAGE_QUERY: Final = {
    "file_type": "json",
    "output_type": "4",
}


@dataclass(frozen=True, slots=True, kw_only=True)
class MacroClient:
    """Fetches vintage observations for one series at a time.

    Attributes:
        source: The shared rate-limited client.
        path: Endpoint path relative to the source origin.
    """

    source: SourceClient
    path: str = "fred/series/observations"

    def fetch_series(self, series_id: str, *, tx_ts: Timestamp) -> VintageParseResult:
        """Fetch and parse one series' vintage history.

        Args:
            series_id: ALFRED series identifier.
            tx_ts: When this platform is recording, from the injected ``Clock``.

        Returns:
            The parsed vintages, or an empty set plus an annotation when the
            series has no vintage history.
        """
        document = self.source.fetch_json(
            self.path, {**VINTAGE_QUERY, "series_id": series_id}
        )
        return parse_observations(document, series_id=series_id, tx_ts=tx_ts)


def parse_observations(
    document: Mapping[str, object], *, series_id: str, tx_ts: Timestamp
) -> VintageParseResult:
    """Parse an ALFRED observations document into vintages.

    Args:
        document: The decoded response.
        series_id: The series requested.
        tx_ts: Recording instant.

    Returns:
        The parsed vintages and any annotations. A series whose observations
        carry no vintage date yields **no vintages at all** plus one annotation:
        partial ingestion of a series that cannot be timestamped would be worse
        than none, because the rows that did parse would look authoritative.
    """
    observations = _observations(document)
    if not observations:
        return VintageParseResult(
            vintages=(),
            annotations=(
                annotate_unsupported(
                    series_id,
                    reason="the response carried no observations",
                    tx_ts=tx_ts,
                ),
            ),
        )
    if not all(VINTAGE_KEY in observation for observation in observations):
        return VintageParseResult(
            vintages=(),
            annotations=(
                annotate_unsupported(
                    series_id,
                    reason=(
                        f"at least one observation carries no {VINTAGE_KEY!r}, so "
                        f"the series has no usable vintage history"
                    ),
                    tx_ts=tx_ts,
                ),
            ),
        )

    vintages: list[Vintage] = []
    annotations = []
    for observation in observations:
        try:
            vintages.append(_build(observation, series_id=series_id, tx_ts=tx_ts))
        except InvariantViolationError as exc:
            annotations.append(
                annotate_unsupported(series_id, reason=str(exc), tx_ts=tx_ts)
            )
    return VintageParseResult(vintages=tuple(vintages), annotations=tuple(annotations))


def _build(
    observation: Mapping[str, object], *, series_id: str, tx_ts: Timestamp
) -> Vintage:
    """Build one vintage from an ALFRED observation.

    Args:
        observation: The raw observation.
        series_id: The series it belongs to.
        tx_ts: Recording instant.

    Returns:
        The parsed vintage.

    Raises:
        InvariantViolationError: If a required field is missing or unparseable.
    """
    period = str(observation.get("date", "")).strip()
    return Vintage(
        series_id=series_id,
        event_ts=parse_period(period),
        available_ts=parse_vintage_date(str(observation.get(VINTAGE_KEY, ""))),
        tx_ts=tx_ts,
        value=parse_value(str(observation.get("value", ""))),
        period=period,
    )


def _observations(
    document: Mapping[str, object],
) -> Sequence[Mapping[str, object]]:
    """Extract the observation list from a response.

    Args:
        document: The decoded response.

    Returns:
        The observations, or an empty sequence when absent or malformed.
    """
    observations = document.get(OBSERVATIONS_KEY)
    if not isinstance(observations, list):
        return ()
    return [item for item in observations if isinstance(item, dict)]
