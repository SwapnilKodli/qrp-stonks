"""Performance attribution, transaction-cost analysis, and factor analytics.

`skill.md` §19.3's *performance attribution* half — M-RUNTIME.1 U3. Two
instruments, and they answer different questions:

* :mod:`qrp.analytics.brinson` — **whose decision was it?** Allocation,
  selection and interaction against a stated benchmark.
* :mod:`qrp.analytics.factors` — **was it beta or was it skill?** Realised
  return split into factor exposures x factor returns plus a residual, so a
  drawdown can be read as *factor* (`skill.md` §8, Ilmanen) rather than *alpha
  decay* (§19.5) — or the other way round.

Both refuse rather than approximate
------------------------------------

Brinson's three-way identity holds **only** when both weight vectors sum to
one, which a long/short systematic book does not satisfy; the decomposition
refuses such a book rather than returning three components that quietly fail to
reconstruct the active return. The factor decomposition refuses an exposure
estimated **after** the period it explains, because an in-sample exposure makes
the residual absorb the fit and look like skill.

Both hand back `skill.md` §13 panel metrics
---------------------------------------------

``.panel()`` returns :class:`~qrp.optimization.PanelMetric` — the same type
P8.3b's Monte-Carlo panel produces, so every figure carries a blind spot by
construction and a report renders both through one path. `.importlinter`
contract 5 makes ``reporting`` and ``analytics`` **independent siblings**:
``qrp.reporting`` cannot import this package, and renders an attribution result
handed to it.

**Model attribution is not here.** SHAP, permutation/MDA importance and
ablation are §19.3's *other* three methods; they attribute a model's output to
its features rather than a book's return to its decisions, and
`architecture.md` §18 puts them in the Learning plane's ``qrp.evaluation``,
which is P12's.

No LLM. `skill.md` Axiom 6.
"""

from __future__ import annotations

from qrp.analytics.brinson import (
    MIN_SEGMENTS,
    BrinsonAttribution,
    Segment,
    SegmentContribution,
    SegmentedBook,
    brinson_attribution,
)
from qrp.analytics.factors import (
    MIN_FACTORS,
    FactorAttribution,
    FactorExposure,
    factor_attribution,
)

__all__ = [
    "MIN_FACTORS",
    "MIN_SEGMENTS",
    "BrinsonAttribution",
    "FactorAttribution",
    "FactorExposure",
    "Segment",
    "SegmentContribution",
    "SegmentedBook",
    "brinson_attribution",
    "factor_attribution",
]
