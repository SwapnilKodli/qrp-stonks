"""Pure signal-generating strategies; no I/O, no risk, no execution.

Implements ``qrp.core.ports.research.StrategyPort`` (`roadmap.md` P5.1).

Four invariants, each made structural where that was possible:

**No registration without an economic rationale.** `skill.md` Axiom 2 requires a
strategy to say *why* an inefficiency exists before any backtest is trusted, so
:class:`~qrp.strategies.registry.StrategyDefinition` validates ``edge_rationale``
at construction — empty, whitespace and placeholder values are refused. What
cannot be checked is whether the rationale is *true*; that limit is stated rather
than papered over.

**No registration without retirement criteria**, and **no path that relaxes
them.** `skill.md` §14 fixes them before deployment;
:class:`~qrp.strategies.lifecycle.RetirementCriteria` is frozen and its only
mutator is ``tighten``, which refuses every loosening move. There is no
``relax``, no setter, and no ``with_``.

**Signal generation is a pure, causal function of features at a mandatory
``asof``.** A signal's ``available_ts`` is the maximum over its input features' —
the M4.1 propagation rule, one layer up.

**Strategies emit intent, never size or orders.** ``qrp.strategies`` imports
neither ``qrp.risk`` nor ``qrp.execution``, enforced by import-linter contract 3.
"""

from qrp.strategies.lifecycle import (
    LEGAL_TRANSITIONS,
    TERMINAL_STATES,
    RetirementCriteria,
    StrategyState,
    is_terminal,
    transition,
)
from qrp.strategies.registry import (
    ENTRY_POINT_GROUP,
    MIN_RATIONALE_LENGTH,
    PLACEHOLDER_RATIONALES,
    StrategyDeclaration,
    StrategyDefinition,
    StrategyRegistry,
    discover,
    validate_edge_rationale,
)
from qrp.strategies.signals import (
    FEATURE_COLUMN,
    VALUE_COLUMN,
    Signal,
    SignalDirection,
    feature_values,
    require_declared_features,
    signal_available_ts,
)

__all__ = [
    "ENTRY_POINT_GROUP",
    "FEATURE_COLUMN",
    "LEGAL_TRANSITIONS",
    "MIN_RATIONALE_LENGTH",
    "PLACEHOLDER_RATIONALES",
    "TERMINAL_STATES",
    "VALUE_COLUMN",
    "RetirementCriteria",
    "Signal",
    "SignalDirection",
    "StrategyDeclaration",
    "StrategyDefinition",
    "StrategyRegistry",
    "StrategyState",
    "discover",
    "feature_values",
    "is_terminal",
    "require_declared_features",
    "signal_available_ts",
    "transition",
    "validate_edge_rationale",
]
