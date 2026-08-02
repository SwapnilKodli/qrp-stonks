"""Ports for the Market Intelligence Layer and the Knowledge Graph.

Both substrates are read **as-of only**. :class:`KnowledgeGraphPort` deliberately
exposes no "latest" method and no overload without ``asof``: a supply-chain edge
disclosed in a 10-K becomes knowable at the filing's dissemination time, not at
its period of report, so a "current neighbours" call would silently import the
future into a backtest (ARCHITECTURE.md 6.4, 20).

The edge log is the bitemporal source of truth; the graph is a projection of it.
Edges are asserted and retracted, never deleted, so history stays replayable
(CONTRIBUTING.md 11).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from qrp.core.event import Timestamp
from qrp.core.instrument import InstrumentId
from qrp.core.ports._payloads import (
    ArtifactTable,
    EdgeAssertion,
    EdgeRetraction,
    EdgeType,
    EventId,
    GraphPath,
    GraphSnapshot,
    NodeId,
    RawDocument,
    ResolvedEntity,
    Subgraph,
    Unresolved,
)


class IntelligencePort(Protocol):
    """Point-in-time access to intelligence artifacts.

    Implemented by ``qrp.intelligence`` at ROADMAP.md P3.1 and P3.2
    (ARCHITECTURE.md 19).
    """

    def artifacts_asof(
        self, universe: Sequence[InstrumentId], asof: Timestamp, kinds: frozenset[str]
    ) -> ArtifactTable:
        """Read intelligence artifacts knowable at a decision instant.

        Implementations must reject any artifact whose ``available_ts`` exceeds
        ``asof``; this is the leakage guard, not an optional filter.

        Args:
            universe: Instruments of interest.
            asof: Decision instant. Mandatory and without a default.
            kinds: Artifact kinds to include, e.g. filings or news.

        Returns:
            The artifacts that were available at ``asof``.

        Raises:
            LeakageError: If an artifact violates the as-of constraint.
        """
        ...


class EventExtractionPort(Protocol):
    """Named-entity, relation and event extraction from documents.

    Implemented by ``qrp.intelligence.events`` at ROADMAP.md P3.2
    (ARCHITECTURE.md 19).
    """

    def extract(self, document: RawDocument) -> tuple[object, ...]:
        """Extract typed events from an unstructured document.

        Args:
            document: The source document.

        Returns:
            The extracted events, each carrying its own ``available_ts`` derived
            from the document's dissemination time.
        """
        ...


class EntityResolverPort(Protocol):
    """Resolution of a textual mention to a canonical entity.

    Precision is preferred to recall: a wrong link silently corrupts every
    downstream feature, whereas a missing link is merely absent
    (CONTRIBUTING.md 11). Resolution is as-of because identifiers are reassigned
    and issuers restructure.

    Implemented by ``qrp.intelligence.entities`` at ROADMAP.md P3.2.
    """

    def resolve(self, mention: str, asof: Timestamp) -> ResolvedEntity | Unresolved:
        """Resolve a mention to CIK, LEI or FIGI as of a decision instant.

        Args:
            mention: The surface form to resolve.
            asof: Decision instant. Mandatory and without a default.

        Returns:
            The resolved entity, or an explicit unresolved marker. Never a guess.
        """
        ...


class KnowledgeGraphPort(Protocol):
    """As-of traversal of the bitemporal knowledge graph.

    **There is no "latest" method on this port and none may be added.** Every
    traversal resolves against ``available_ts <= asof`` (ARCHITECTURE.md 20).

    Implemented by ``qrp.knowledge.graph`` over Apache AGE at ROADMAP.md P3.3.
    """

    def neighbors_asof(
        self,
        node: NodeId,
        edge_types: frozenset[EdgeType],
        asof: Timestamp,
        max_hops: int,
    ) -> Subgraph:
        """Return a node's neighbourhood as it stood at a decision instant.

        Args:
            node: The node to traverse from.
            edge_types: Edge types to follow.
            asof: Decision instant. Mandatory and without a default.
            max_hops: Traversal depth. Explicit rather than defaulted, so the
                cost of a traversal is always visible at the call site.

        Returns:
            The as-of neighbourhood.
        """
        ...

    def paths_asof(
        self, source: NodeId, target: NodeId, asof: Timestamp
    ) -> tuple[GraphPath, ...]:
        """Return paths between two nodes as they stood at a decision instant.

        Args:
            source: Start node.
            target: End node.
            asof: Decision instant. Mandatory and without a default.

        Returns:
            The as-of paths.
        """
        ...


class EdgeLogPort(Protocol):
    """The append-only, event-sourced edge log: the graph's source of truth.

    Implemented by ``qrp.knowledge.edgelog`` at ROADMAP.md P3.3
    (ARCHITECTURE.md 6.4).
    """

    def assert_edge(self, assertion: EdgeAssertion) -> EventId:
        """Append an edge assertion.

        Args:
            assertion: The edge to assert, carrying ``event_ts``,
                ``available_ts`` and ``tx_ts``.

        Returns:
            The identifier of the appended event.
        """
        ...

    def retract_edge(self, retraction: EdgeRetraction) -> EventId:
        """Append a logical retraction. Never a physical delete.

        A relationship that ceases to hold is retracted with a new event so that
        an as-of read before the retraction still sees it.

        Args:
            retraction: The retraction to append.

        Returns:
            The identifier of the appended event.
        """
        ...

    def replay_asof(self, asof: Timestamp, tx_asof: Timestamp | None) -> GraphSnapshot:
        """Rebuild the graph as it stood at a decision instant.

        Deterministic: the same ``asof`` must always yield the same projection.

        Args:
            asof: Valid-time decision instant. Mandatory and without a default.
            tx_asof: Optional transaction-time bound, answering "what did we
                believe on date X" as distinct from "what was true".

        Returns:
            The replayed snapshot.
        """
        ...
