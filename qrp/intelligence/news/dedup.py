"""Near-duplicate detection across syndicated news. Reports; never merges.

Syndication produces the same story at a dozen outlets within minutes, reworded
and re-timestamped. The tempting operation is to collapse the cluster to one
record. **This module does not do that**, following the P2.2 precedent exactly:
detect and annotate, and let the caller decide.

Three reasons collapsing is wrong here, and each is a silent failure:

- **Which copy arrived first is itself information.** A wire beating the
  originating publisher by ninety seconds is a fact about the feed's latency, and
  it is the fact a latency-sensitive strategy is built on. Merging destroys it.
- **The copies are not identical.** Wording, emphasis and accuracy differ; a
  later milestone extracting entities or events (M3.4) will get different answers
  from different members. Choosing one now decides that question early and
  invisibly.
- **A "duplicate" verdict can be wrong.** Two genuinely distinct stories about
  one subject look alike to any similarity measure. Annotating a false cluster
  costs a reviewer a minute; merging one destroys a record.

Clustering is **deterministic and order-independent**: the same set of stories
yields the same clusters regardless of arrival order, which is what makes a
replay reproducible. Cluster identity is derived from the members, not from
whichever arrived first.

What this catches, and what it does not
--------------------------------------

Matching is on the **exact set** of distinguishing tokens. It therefore catches
the dominant syndication case — a wire story republished verbatim under a
different URL, recased, repunctuated, or with the words reordered — and it does
**not** catch a genuine rewording. "Zeta Group to acquire Eta Systems" and "Eta
Systems to be acquired by Zeta Group" are one event and two clusters here.

That is a deliberate direction of error, not an oversight. Catching rewordings
needs stemming or a similarity threshold, and a threshold is precisely where
precision gets traded away quietly — the M3.1 entity-resolution argument applies
unchanged. Under-detection costs a missed annotation on records that are all
still present; over-detection asserts a relationship that does not hold. Since
**nothing is ever merged**, a missed cluster loses no data at all.

A later milestone with a real similarity model (M3.4 territory) may revisit this.
It should not do so by adding a threshold to this module.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from qrp.core.event import Timestamp
from qrp.data.cleaning.annotations import CleaningAnnotation
from qrp.data.validation.result import Severity

#: Rule id recorded on every duplicate-cluster annotation.
DUPLICATE_RULE_ID: Final = "news_duplicate_cluster"

#: Bumped when the clustering logic changes.
RULE_VERSION: Final = 1

#: Words carrying no distinguishing signal in a headline. Deliberately short: an
#: aggressive stop list makes unrelated headlines collide, and a false cluster is
#: a reviewer's problem rather than a silent one only because nothing is merged.
STOP_WORDS: Final = frozenset(
    {"a", "an", "and", "as", "at", "by", "for", "in", "of", "on", "the", "to", "with"}
)

#: Tokens shorter than this carry too little signal to key on.
MIN_TOKEN_LENGTH: Final = 2

#: Characters that are not part of a token.
_NON_WORD: Final = re.compile(r"[^0-9a-z]+")


@dataclass(frozen=True, slots=True, kw_only=True)
class DuplicateCluster:
    """A set of stories judged to be reports of one event.

    Attributes:
        fingerprint: Stable identity derived from the normalised headline, so the
            same cluster gets the same id in any run and any process.
        members: Story identifiers, sorted. **Every** member is retained; this is
            a description of a relationship, not a replacement for the records.
        earliest_id: The member received first. Recorded because syndication
            latency is signal, not noise.
        earliest_received: When that member arrived.
    """

    fingerprint: str
    members: tuple[str, ...]
    earliest_id: str
    earliest_received: Timestamp

    @property
    def size(self) -> int:
        """How many stories the cluster holds."""
        return len(self.members)


@dataclass(frozen=True, slots=True, kw_only=True)
class ClusterCandidate:
    """One story, reduced to what clustering needs.

    Attributes:
        story_id: Stable identifier of the story.
        headline: The headline, used to derive the fingerprint.
        received_ts: Receipt instant, used to find the earliest member.
        source: Feed the story arrived on, for the annotation detail.
    """

    story_id: str
    headline: str
    received_ts: Timestamp
    source: str = ""


def normalise_headline(headline: str) -> str:
    """Reduce a headline to its distinguishing tokens.

    Case, punctuation, stop words and token order are noise; the remaining word
    set is the signal. Sorting the tokens is what makes a reordered headline
    ("Acme, Beta merger" / "Merger: Beta and Acme") land in one cluster.

    It does **not** stem, so "acquire" and "acquired" are different tokens and a
    reworded lead forms its own cluster. See the module docstring for why that
    error direction is the right one.

    Args:
        headline: The raw headline.

    Returns:
        A canonical space-joined token string.
    """
    tokens = _NON_WORD.split(headline.lower())
    kept = sorted(
        token
        for token in tokens
        if len(token) >= MIN_TOKEN_LENGTH and token not in STOP_WORDS
    )
    return " ".join(kept)


def fingerprint(headline: str) -> str:
    """Derive a stable cluster identity from a headline.

    SHA-256 over the normalised form, never the built-in ``hash``: the latter's
    string seed is randomised per process, so cluster ids would differ between
    runs and a golden master would be impossible. The same reasoning as
    ``derive_client_order_id`` at M1.1.

    Args:
        headline: The raw headline.

    Returns:
        A stable hexadecimal identity.
    """
    return hashlib.sha256(normalise_headline(headline).encode("utf-8")).hexdigest()[:16]


def cluster(candidates: Sequence[ClusterCandidate]) -> tuple[DuplicateCluster, ...]:
    """Group stories into near-duplicate clusters.

    Deterministic and order-independent: candidates are grouped by fingerprint
    and every group is sorted, so the result depends on the *set* of stories and
    not on the order they arrived in. A replay therefore reproduces the same
    clusters.

    Args:
        candidates: The stories to cluster.

    Returns:
        Only clusters with more than one member, sorted by fingerprint. A story
        with no duplicate is not a cluster and produces no annotation — an
        annotation on every story would be noise nobody reads.
    """
    grouped: dict[str, list[ClusterCandidate]] = {}
    for candidate in candidates:
        grouped.setdefault(fingerprint(candidate.headline), []).append(candidate)

    clusters = []
    for key in sorted(grouped):
        members = sorted(grouped[key], key=lambda c: (c.received_ts, c.story_id))
        if len(members) < 2:
            continue
        clusters.append(
            DuplicateCluster(
                fingerprint=key,
                members=tuple(sorted(member.story_id for member in members)),
                earliest_id=members[0].story_id,
                earliest_received=members[0].received_ts,
            )
        )
    return tuple(clusters)


def annotate_clusters(
    clusters: Sequence[DuplicateCluster], *, tx_ts: Timestamp
) -> tuple[CleaningAnnotation, ...]:
    """Render clusters as P2.2 annotations, one per member.

    One annotation **per member**, not one per cluster: a reader holding a single
    story must be able to discover that it is part of a cluster without scanning
    every annotation in the run.

    Severity is ``REVIEW``. A cluster is evidence for a human; nothing is merged
    and nothing is dropped.

    Args:
        clusters: The clusters to report.
        tx_ts: Recording instant, from the injected ``Clock``.

    Returns:
        One annotation per cluster member.
    """
    return tuple(
        CleaningAnnotation(
            rule_id=DUPLICATE_RULE_ID,
            rule_version=RULE_VERSION,
            parameters=f'{{"fingerprint":"{group.fingerprint}"}}',
            symbol=member,
            target_event_ts=group.earliest_received,
            severity=Severity.REVIEW,
            detail=(
                f"one of {group.size} near-duplicate reports "
                f"(cluster {group.fingerprint}); earliest received was "
                f"{group.earliest_id} at {group.earliest_received.isoformat()}. "
                f"Reported only — every member is retained, nothing merged"
            ),
            event_ts=group.earliest_received,
            available_ts=group.earliest_received,
            tx_ts=tx_ts,
        )
        for group in clusters
        for member in group.members
    )
