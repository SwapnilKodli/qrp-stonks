"""Purged, embargoed validation, in which plain k-fold has no expression.

`architecture.md` §3.1 places validation in ``ml/`` — *"training, validation
(CPCV), inference, registry client, drift"* — and §7 says the pipeline is
*"structurally enforced: standard k-fold is not available in the API"*.
`contributing.md` §9 permits **CPCV or purged/embargoed walk-forward only**.

The sklearn boundary
--------------------

scikit-learn is in the lockfile as of ADR-0023, carrying ``KFold``,
``StratifiedKFold``, ``TimeSeriesSplit`` and ``cross_val_score``. The likely leak
was never that someone writes ``KFold`` in a diff — it is a **re-export**, or a
splitter **parameter typed to accept an arbitrary splitter object**. Both look
innocent in review, and the second is worse because it never names the thing it
admits.

So the boundary is proved **two independent ways**, in
``tests/architecture/test_kfold_is_unavailable.py``:

1. An **AST walk** — no public callable here returns unpurged folds, and no
   parameter is annotated to accept an external splitter.
2. An **import-surface enumeration** — the package's actual runtime surface,
   walked as the PyO3 boundary was at P8.1a, showing no sklearn splitter is
   reachable by any name.

One check can be defeated by a shape nobody anticipated; two of different kinds
are harder to defeat at once. Both are run against planted cases.

What this package does not do
-----------------------------

**It splits. It does not fit.** No model, no training, no hyperparameter search.

**Sample weighting by uniqueness arrived at M12.A**, in
:mod:`qrp.ml.validation.uniqueness`. M8.2's task list (T1 to T7) does not
contain it; `roadmap.md` **P12.4 T2** does — *"training (triple-barrier labels,
uniqueness weights, sequential bootstrap)"* — and `architecture.md` §7 places it
in the **Training Pipeline**. It sits beside the splitters because it is the
other half of one correction: purging removes the leak **across** the
train/test boundary, uniqueness removes the double-counting **within** the
training set, and a pipeline with one and not the other is half-corrected.

*(M8.2 and P8.2 both cited this task as P12.1 T2. P12.1 T2 is "write a
prediction record for every signal"; the quoted text is P12.4 T2's. Corrected at
M12.A under `governance.md` §4.2.1 ruling G1 — a correction of fact.)*

**The scores are supplied, not computed.** Contract 2 makes ``ml`` a *lower*
layer than ``backtesting``, so this package cannot import
:class:`~qrp.backtesting.golden.ReferenceRun` and therefore cannot express, at
the type level, that a path's score came from the event-driven engine rather than
the vectorized screen. That is the correct layering and not a gap to paper over:
P8.1d's :func:`~qrp.backtesting.golden.require_event_driven` is the seam, it
lives on the backtesting side where both types are visible, and **P8.3's gates
are what must pass through it**. Recorded here so the next reader does not
mistake the silence for an oversight.

The replication debate is live
------------------------------

`skill.md` Register entry 1: Hou, Xue & Zhang find most published factors fail to
replicate; Jensen, Kelly & Pedersen, under a hierarchical Bayesian treatment,
find most do. **The debate is not settled**, and this package takes the
conservative side of it by construction — purge, embargo, and a distribution
rather than a point estimate — without claiming the question is closed.
"""

from __future__ import annotations

from qrp.ml.validation.cpcv import (
    MIN_PATHS,
    CombinatorialPurgedCV,
    PathDistribution,
)
from qrp.ml.validation.resampling import (
    MIN_BLOCK_LENGTH,
    BlockBootstrap,
    BlockLength,
    autocorrelation,
    block_length_from_autocorrelation,
)
from qrp.ml.validation.splitters import (
    Embargo,
    HoldOut,
    LabelHorizon,
    PurgedKFold,
    Split,
    WalkForward,
    WalkForwardMode,
)
from qrp.ml.validation.uniqueness import (
    MIN_DRAWS,
    NORMALISATION_TOLERANCE,
    SampleWeights,
    SequentialBootstrap,
    average_uniqueness,
    concurrency,
    sample_weights,
)

__all__ = [
    "MIN_BLOCK_LENGTH",
    "MIN_DRAWS",
    "MIN_PATHS",
    "NORMALISATION_TOLERANCE",
    "BlockBootstrap",
    "BlockLength",
    "CombinatorialPurgedCV",
    "Embargo",
    "HoldOut",
    "LabelHorizon",
    "PathDistribution",
    "PurgedKFold",
    "SampleWeights",
    "SequentialBootstrap",
    "Split",
    "WalkForward",
    "WalkForwardMode",
    "autocorrelation",
    "average_uniqueness",
    "block_length_from_autocorrelation",
    "concurrency",
    "sample_weights",
]
