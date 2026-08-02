"""The Hexagonal ports: every interface the platform implements, and no bodies.

All ports are :class:`typing.Protocol` declarations with zero implementation, zero
I/O, and no import of anything outside ``qrp.core`` and the standard library.
Adapters implement them from the outside; the domain depends on the port and never
on the adapter (ARCHITECTURE.md 3.2 rule 4).

Grouped by concern rather than kept in one module, because a single file would
exceed the 500-line limit of CONTRIBUTING.md 7.2:

``data``
    Market data, historical point-in-time reads, streaming, cleaning, validation.
``research``
    Features, strategies, signals, portfolio construction, models.
``trading``
    The risk veto, the single execution abstraction, broker adapters.
``intelligence``
    Market intelligence artifacts, entity resolution, the knowledge graph.
``learning``
    Outcome evaluation, attribution, calibration, drift, research memory.

Two rules hold across every port here and are load-bearing:

1. **Every as-of read takes a mandatory ``asof`` with no default**, and no
   overload omits it (ARCHITECTURE.md 6.3).
2. **No "latest" method exists anywhere**, most pointedly on
   :class:`~qrp.core.ports.intelligence.KnowledgeGraphPort`
   (ARCHITECTURE.md 20).
"""

from __future__ import annotations

from qrp.core.ports.data import (
    DataCleaningPort,
    DataValidationPort,
    HistoricalDataPort,
    MarketDataPort,
    RealTimeDataPort,
)
from qrp.core.ports.intelligence import (
    EdgeLogPort,
    EntityResolverPort,
    EventExtractionPort,
    IntelligencePort,
    KnowledgeGraphPort,
)
from qrp.core.ports.learning import (
    AttributionPort,
    CalibrationPort,
    DriftDetectorPort,
    DriftSignal,
    EvidenceStorePort,
    OutcomeEvaluationPort,
    ResearchMemoryPort,
    ResearchSchedulerPort,
)
from qrp.core.ports.research import (
    FeaturePort,
    ModelPort,
    PortfolioConstructorPort,
    SignalPort,
    StrategyPort,
)
from qrp.core.ports.trading import (
    BrokerPort,
    ExecutionPort,
    OrderAck,
    RiskDecision,
    RiskPort,
    RiskVerdict,
)

__all__ = [
    "AttributionPort",
    "BrokerPort",
    "CalibrationPort",
    "DataCleaningPort",
    "DataValidationPort",
    "DriftDetectorPort",
    "DriftSignal",
    "EdgeLogPort",
    "EntityResolverPort",
    "EventExtractionPort",
    "EvidenceStorePort",
    "ExecutionPort",
    "FeaturePort",
    "HistoricalDataPort",
    "IntelligencePort",
    "KnowledgeGraphPort",
    "MarketDataPort",
    "ModelPort",
    "OrderAck",
    "OutcomeEvaluationPort",
    "PortfolioConstructorPort",
    "RealTimeDataPort",
    "ResearchMemoryPort",
    "ResearchSchedulerPort",
    "RiskDecision",
    "RiskPort",
    "RiskVerdict",
    "SignalPort",
    "StrategyPort",
]
