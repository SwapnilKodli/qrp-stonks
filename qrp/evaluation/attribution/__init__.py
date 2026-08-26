"""SHAP/MDA/ablation, Brinson/factor attribution.

`architecture.md` §3.1 and §21.1. M12.B U2 implements the **outcome** half:
:mod:`qrp.evaluation.attribution.outcomes` reads each prediction against the
labelled outcome that resolved it, answering §21.1's *was direction correct, was
timing correct* over supplied records.

**A vertical-barrier close is not a wrong prediction.** It is an absence, so
:class:`~qrp.evaluation.attribution.outcomes.DirectionVerdict` carries a
``NO_EVENT`` member and the hit rate is computed over decided events only, with
the absence count travelling beside it. Scoring an absence as an error grades a
forecaster on noise.

What is not here
----------------

**SHAP, permutation/MDA and ablation** are §19.3's *model* attribution: they
need a model, and §19.3 requires MDA be computed under purged CV. **Brinson and
factor attribution** are :mod:`qrp.analytics`'s and were built at M-RUNTIME.1 U3
— a second implementation here would be the defect this repository keeps naming.

Nothing is persisted and nothing is fitted.
"""

from __future__ import annotations

from qrp.evaluation.attribution.outcomes import (
    ABSENT_EVENT_LABEL,
    NO_VIEW,
    BarrierOutcomeLike,
    DirectionVerdict,
    OutcomeAttribution,
    OutcomeSummary,
    attribute,
)

__all__ = [
    "ABSENT_EVENT_LABEL",
    "NO_VIEW",
    "BarrierOutcomeLike",
    "DirectionVerdict",
    "OutcomeAttribution",
    "OutcomeSummary",
    "attribute",
]
