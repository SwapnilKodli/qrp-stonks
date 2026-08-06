"""Portfolio allocation: covariance, HRP, and Black-Litterman posteriors.

Implements the allocation half of `roadmap.md` P6.1 (M6.1a).

**What this package produces is a relative risk allocation, not a position
size.** Weights sum to one and carry no claim on capital — no notional, no
leverage, no exposure. The conversion from a weight to capital at risk needs a
Kelly fraction and a volatility target, and **which module owns that conversion
is unresolved**: `architecture.md` §4.9 assigns it to ``portfolio`` while §9.2's
pre-trade row assigns it to ``risk``. Duplicating a safety control in two places
does not raise when the two disagree — it just sizes wrong, with every
downstream number still looking plausible. ADR-0024 records the conflict;
`governance.md` §9 makes it the Founder's to settle. Nothing here anticipates
either answer.

Three structural guarantees, each made by removing an affordance rather than by
testing for its absence (`PROJECT_HANDOFF.md` §7.3):

**Mean-variance optimization is unrepresentable.** MVO needs expected returns and
a covariance together to produce weights. No function in this package accepts
both, so the operation has no signature to be written against.
:class:`~qrp.portfolio.black_litterman.PosteriorExpectedReturns` has no consumer
here that returns :class:`~qrp.portfolio.weights.Weights`, and an AST walk over
the package asserts none is added later.

**An unshrunk covariance cannot be obtained.**
:class:`~qrp.portfolio.covariance.Covariance` refuses direct construction; its
only public paths apply Ledoit-Wolf shrinkage or a factor model, and
:class:`~qrp.portfolio.covariance.CovarianceEstimator` has no member naming a
raw sample estimate.

**Knowability propagates as a maximum.**
:class:`~qrp.portfolio.weights.TargetWeights` takes its ``available_ts`` as the
maximum over its constituent signals', as a constructor invariant.

``qrp.portfolio`` imports only ``qrp.core`` and third-party numerics. It cannot
import ``qrp.strategies`` or ``qrp.risk`` — import-linter contract 6 makes the
three mutually independent — so signals arrive through the structural
:class:`~qrp.portfolio.weights.KnowableSignal` Protocol rather than by import.
"""

from qrp.portfolio.black_litterman import (
    PosteriorExpectedReturns,
    ViewSpecificationError,
    posterior_expected_returns,
)
from qrp.portfolio.covariance import Covariance, CovarianceEstimator
from qrp.portfolio.errors import (
    AllocationError,
    CovarianceConstructionError,
    PortfolioError,
)
from qrp.portfolio.hrp import (
    allocate,
    quasi_diagonalise,
    recursive_bisection,
    tree_clustering,
)
from qrp.portfolio.weights import (
    WEIGHT_SUM_TOLERANCE,
    KnowableSignal,
    TargetWeights,
    Weights,
)

__all__ = [
    "WEIGHT_SUM_TOLERANCE",
    "AllocationError",
    "Covariance",
    "CovarianceConstructionError",
    "CovarianceEstimator",
    "KnowableSignal",
    "PortfolioError",
    "PosteriorExpectedReturns",
    "TargetWeights",
    "ViewSpecificationError",
    "Weights",
    "allocate",
    "posterior_expected_returns",
    "quasi_diagonalise",
    "recursive_bisection",
    "tree_clustering",
]
