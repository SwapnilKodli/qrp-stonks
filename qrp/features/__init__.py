"""Causal feature engineering with offline/online parity from one path.

Implements ``qrp.core.ports.research.FeaturePort`` (`ROADMAP.md` P4.1).

Three invariants, each made structural rather than merely tested:

**One transformation definition, two execution contexts.**
:class:`~qrp.features.registry.FeatureDefinition` has a single ``transform``
field and :func:`~qrp.features.parity.execute` is the package's only transform
call site, so a feature cannot be computed one way for training and another for
serving. Train/serve skew has no place to enter.

**Every computation takes a mandatory ``asof``; a feature's ``available_ts`` is
the maximum of its inputs'.** There is no "latest" read here any more than
anywhere else in the platform, and a feature is knowable only once its last
contributing input is — propagated centrally in
:func:`~qrp.features.parity.propagate_available_ts` rather than trusted to each
transform.

**Every transform is causal.** No window extends past the row it transforms, and
each definition carries a written causality argument as a required field.
"""

from qrp.features.cache import (
    CacheKey,
    FeatureCache,
    InProcessFeatureCache,
    NullFeatureCache,
)
from qrp.features.parity import (
    FEATURE_COLUMN,
    VALUE_COLUMN,
    ExecutionContext,
    execute,
    propagate_available_ts,
)
from qrp.features.redundancy import (
    RedundancyPair,
    correlation_report,
    notable_pairs,
)
from qrp.features.registry import FeatureDefinition, FeatureRegistry, Transform
from qrp.features.store import (
    FEATURE_FRAME_COLUMNS,
    INSTRUMENT_COLUMN,
    FeatureRequest,
    FeatureStore,
    HistorySource,
)

__all__ = [
    "FEATURE_COLUMN",
    "FEATURE_FRAME_COLUMNS",
    "INSTRUMENT_COLUMN",
    "VALUE_COLUMN",
    "CacheKey",
    "ExecutionContext",
    "FeatureCache",
    "FeatureDefinition",
    "FeatureRegistry",
    "FeatureRequest",
    "FeatureStore",
    "HistorySource",
    "InProcessFeatureCache",
    "NullFeatureCache",
    "RedundancyPair",
    "Transform",
    "correlation_report",
    "execute",
    "notable_pairs",
    "propagate_available_ts",
]
