"""Typed placeholders for payloads whose concrete shape a later milestone owns.

Every port method in ``qrp.core.ports`` is fully annotated. Some of those
annotations name data whose structure is genuinely not decided yet — an Arrow
table of intelligence artifacts, a knowledge-graph subgraph, a calibration report.
Writing ``Any`` for those would erase the contract; inventing full dataclasses for
them here would be building P2 through P12 inside P1.1, which YAGNI and the
one-session-one-milestone rule both forbid (CONTRIBUTING.md 8, 13).

The middle path taken here: declare each as an empty :class:`typing.Protocol`
whose docstring names the milestone that will give it structure. Structurally
these are as permissive as ``object``, so they constrain nothing today; what they
do is make each port signature say *what kind of thing* flows through it, and
leave a named, greppable seam for the milestone that fills it in.

These are scaffolding, not domain types. Real domain concepts — ``Money``,
``Instrument``, ``Order``, ``Fill``, ``Bar``, ``Event`` — live in their own
modules and are used directly in port signatures wherever they apply.
"""

from __future__ import annotations

from typing import NewType, Protocol

# --- Identifiers ------------------------------------------------------------

#: Knowledge-graph node identifier (ROADMAP.md P3.3).
NodeId = NewType("NodeId", int)

#: Knowledge-graph edge type, e.g. supplier or competitor (ARCHITECTURE.md 6.4).
EdgeType = NewType("EdgeType", str)

#: Append-only edge-log event identifier (ARCHITECTURE.md 6.4).
EventId = NewType("EventId", int)

#: Identifier of an emitted prediction (ARCHITECTURE.md 6.4, ROADMAP.md P12.1).
PredictionId = NewType("PredictionId", str)

#: Research-queue job identifier (ROADMAP.md P12.6).
JobId = NewType("JobId", str)

#: Idempotency key for research enqueue (ROADMAP.md P12.6 T1).
DedupKey = NewType("DedupKey", str)

#: MLflow model-version alias target, e.g. a version string (ARCHITECTURE.md 18).
ModelVersion = NewType("ModelVersion", str)

#: Research-memory record identifier (ARCHITECTURE.md 6.4).
MemoryId = NewType("MemoryId", int)


# --- Payloads ---------------------------------------------------------------


class Frame(Protocol):
    """A columnar table of rows, Arrow-backed. Concrete type: ROADMAP.md P2.1."""


class ArtifactTable(Protocol):
    """Point-in-time intelligence artifacts. Concrete type: ROADMAP.md P3.1."""


class RawDocument(Protocol):
    """An unparsed source document, e.g. a filing. Concrete type: ROADMAP.md P3.1."""


class ResolvedEntity(Protocol):
    """An entity resolved to CIK, LEI or FIGI. Concrete type: ROADMAP.md P3.2."""


class Unresolved(Protocol):
    """A mention that resolution declined to link. Concrete type: ROADMAP.md P3.2.

    Entity resolution favours precision over recall: a wrong link silently
    corrupts every downstream feature, whereas a missing one is merely absent
    (CONTRIBUTING.md 11).
    """


class Subgraph(Protocol):
    """An as-of neighbourhood projection. Concrete type: ROADMAP.md P3.3."""


class GraphPath(Protocol):
    """An as-of path between two nodes. Concrete type: ROADMAP.md P3.3."""


class GraphSnapshot(Protocol):
    """A graph replayed to an instant. Concrete type: ROADMAP.md P3.3."""


class EdgeAssertion(Protocol):
    """An edge asserted into the log. Concrete type: ROADMAP.md P3.3."""


class EdgeRetraction(Protocol):
    """A logical retraction of an edge; never a delete. Concrete: ROADMAP.md P3.3."""


class DataContract(Protocol):
    """A schema and range contract for validation. Concrete type: ROADMAP.md P2.2."""


class ValidationReport(Protocol):
    """The outcome of validating a frame. Concrete type: ROADMAP.md P2.2."""


class FeatureSpec(Protocol):
    """A point-in-time feature definition. Concrete type: ROADMAP.md P4.1."""


class Signal(Protocol):
    """A strategy's directional intent with conviction. Concrete: ROADMAP.md P5.1."""


class SizedIntent(Protocol):
    """A signal after meta-labelling and sizing. Concrete type: ROADMAP.md P5.1."""


class Weights(Protocol):
    """Target portfolio weights. Concrete type: ROADMAP.md P6.1."""


class CovarianceEstimate(Protocol):
    """A shrunk or factor-model covariance. Concrete type: ROADMAP.md P6.1."""


class PortfolioState(Protocol):
    """Current holdings and exposures. Concrete type: ROADMAP.md P6.1."""


class ModelPrediction(Protocol):
    """A model's probability or expected return. Concrete type: ROADMAP.md P12.4."""


class CrossValidationScheme(Protocol):
    """A purged, embargoed CV scheme. Concrete type: ROADMAP.md P8.2.

    Plain k-fold is structurally unavailable in the platform's API: overlapping
    labels leak across folds (ARCHITECTURE.md 7).
    """


class RealizedOutcome(Protocol):
    """A matured label for a prediction. Concrete type: ROADMAP.md P12.2."""


class LearningRecord(Protocol):
    """A structured record of a resolved prediction. Concrete: ROADMAP.md P12.2."""


class AttributionVector(Protocol):
    """Per-feature attribution of an outcome. Concrete type: ROADMAP.md P12.2."""


class CalibrationReport(Protocol):
    """Brier and Murphy decomposition of a model. Concrete type: ROADMAP.md P12.2."""


class Window(Protocol):
    """A bounded time window for evaluation. Concrete type: ROADMAP.md P12.2."""


class ResearchJob(Protocol):
    """A queued research experiment. Concrete type: ROADMAP.md P12.6."""


class MemoryRecord(Protocol):
    """A research-memory claim with evidence. Concrete type: ROADMAP.md P12.3."""


class EvidenceRef(Protocol):
    """A reference to the evidence behind a claim. Concrete type: ROADMAP.md P12.3."""
