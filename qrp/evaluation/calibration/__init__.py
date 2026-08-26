"""Brier/Murphy, reliability diagrams, Platt/isotonic.

`architecture.md` §3.1 and §21.1; `skill.md` §19.4. M12.B U1 implements the
**measurement** half — reliability diagrams and the Brier score's Murphy
decomposition. The repairs (Platt scaling, isotonic regression) are models,
belong to ``qrp.ml``, and §19.4 requires they be fitted under purged CV.

Why it is a first-class gate metric and not a reporting nicety
----------------------------------------------------------------

`skill.md` §9's case for fractional Kelly is that full Kelly assumes **known**
probabilities and over-bets catastrophically under estimation error. Half-Kelly
is the standing hedge against an error nobody had ever measured here. This is
that measurement — and it changes no sizing rule, because ``qrp.risk`` cannot
import this plane and the fractional-Kelly ceiling is structural in
``qrp.core.sizing``.

The decomposition is what makes the number readable: a single Brier score
cannot separate a well-calibrated useless forecaster from a poorly-calibrated
informative one, and the two call for opposite responses.

**The binning is configured with no default.** It moves every figure here, so
edges that arrived without anyone choosing them would be an unstated analytical
decision.
"""

from __future__ import annotations

from qrp.evaluation.calibration.reliability import (
    MIN_BINS,
    SPARSE_BIN_OBSERVATIONS,
    BinEdges,
    BrierDecomposition,
    ReliabilityBin,
    ReliabilityCurve,
    brier_decomposition,
    reliability_curve,
)

__all__ = [
    "MIN_BINS",
    "SPARSE_BIN_OBSERVATIONS",
    "BinEdges",
    "BrierDecomposition",
    "ReliabilityBin",
    "ReliabilityCurve",
    "brier_decomposition",
    "reliability_curve",
]
