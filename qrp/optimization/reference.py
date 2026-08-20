"""The golden master's DSR and PBO half, which cannot live in ``backtesting``.

`architecture.md` §12.2 requires *"a locked reference backtest whose net EV / DSR
/ PBO must reproduce bit-for-bit; any drift fails CI."* P8.1d built the net-EV
half. This is the other two.

Why it is here and not in ``qrp/backtesting/golden.py``
--------------------------------------------------------

`.importlinter` contract 2 places ``optimization`` **above** ``backtesting``, so
``golden.py`` cannot import :mod:`qrp.optimization` — the layer that owns the
Deflated Sharpe and PBO. Putting the statistics in ``ReferenceRun`` would invert
the dependency and break the contract.

So the reference is composed rather than extended: :func:`extended_canonical`
returns P8.1d's canonical form followed by a statistics block whose first line is
the base run's own digest. A drift in the cost model moves the base digest and
therefore the extended one; a drift in the deflation moves only the statistics
lines. The readable diff says which.

Everything below is deterministic
----------------------------------

No RNG, no seed, no clock. The trial ledger's chain digests are content-derived,
:func:`~qrp.optimization.pbo.probability_of_backtest_overfitting` orders by sorted
configuration name, and the Deflated Sharpe's only floating-point step is
``statistics.NormalDist``, which is a pure function of its argument. The result is
byte-identical across processes and across ``PYTHONHASHSEED`` values, which is
what ``scripts/check_golden_master.py`` verifies rather than assumes.

The study below is a **fixture**, not a recommendation. Its levels and path scores
are chosen so the selection is non-trivial — one configuration is genuinely best
in and out of sample — and so the Deflated Sharpe sits away from zero and one,
where a drift would be visible rather than absorbed by saturation.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Final

from qrp.backtesting.golden import (
    ReferenceRun,
    canonical,
    digest,
    load_events,
    run_reference,
)
from qrp.core.money import Currency, Money
from qrp.ml.validation import Embargo, LabelHorizon, PathDistribution
from qrp.optimization.metrics import deflated_sharpe
from qrp.optimization.pbo import probability_of_backtest_overfitting
from qrp.optimization.returns import net_of_cost, sharpe_ratio
from qrp.optimization.trials import TrialLedger, TrialUniverse

#: Field separator, matching P8.1d's canonical form.
_FIELD_SEPARATOR: Final = "\x1f"

#: The statistics block's version. Bumped only when its **shape** changes, so a
#: reader can tell a shape change from a value change — the same discipline
#: ``CANONICAL_VERSION`` applies to the run itself.
STATISTICS_VERSION: Final = 1

#: The capital base the reference nets costs against. A fixture value, chosen so
#: the fixture's costs are a realistic drag rather than the whole return.
REFERENCE_CAPITAL: Final = Money.of(Decimal("1000000"), Currency.USD)

#: A repeating five-offset pattern. Deterministic by construction: the mean and
#: the dispersion are properties of the literals, never of a seed.
_OFFSETS: Final = (Decimal(2), Decimal(-1), Decimal(3), Decimal(-4), Decimal(0))

#: The reference study's configurations and their mean gross returns.
_LEVELS: Final = (
    ("reference-a", Decimal("0.0030")),
    ("reference-b", Decimal("0.0018")),
    ("reference-c", Decimal("0.0024")),
)

#: The dispersion every configuration's gross series carries.
_AMPLITUDE: Final = Decimal("0.0009")

#: Six CPCV paths per configuration, so ``C(6, 3) = 20`` splits. ``reference-a``
#: is uniformly strongest, which makes the PBO a stable zero — a value that moves
#: only if the ranking logic changes, which is what a reference is for.
_PATH_SCORES: Final = (
    ("reference-a", ("1.40", "1.10", "1.60", "1.20", "1.50", "1.30")),
    ("reference-b", ("0.20", "0.40", "0.10", "0.30", "0.20", "0.50")),
    ("reference-c", ("0.70", "0.60", "0.90", "0.80", "0.60", "0.70")),
)

#: The label horizon and embargo the reference distributions declare.
_HORIZON: Final = LabelHorizon(bars=3)
_EMBARGO: Final = Embargo(Decimal("0.02"))


@dataclass(frozen=True, slots=True)
class ReferenceStatistics:
    """The pinned DSR and PBO figures, as exact decimal strings.

    Strings rather than :class:`~decimal.Decimal` for the same reason
    :class:`~qrp.backtesting.golden.ReferenceRow` uses them: the canonical form is
    text, and a value that round-trips through a float on its way there is not
    pinned.

    Attributes:
        base_digest: P8.1d's digest of the underlying run. Carried so a cost-model
            drift is attributable at a glance.
        trial_count: How many configurations the reference study evaluated.
        selected: The configuration the study would have picked.
        observed_sharpe: Its undeflated ratio.
        expected_maximum: ``SR*`` under the null, given the search.
        deflated_sharpe: The probability, in ``[0, 1]``.
        backtest_overfitting: The PBO.
        pbo_paths: How many CPCV paths the PBO consumed.
        pbo_splits: How many CSCV splits — the reciprocal of its resolution.
    """

    base_digest: str
    trial_count: int
    selected: str
    observed_sharpe: str
    expected_maximum: str
    deflated_sharpe: str
    backtest_overfitting: str
    pbo_paths: int
    pbo_splits: int


def reference_study(run: ReferenceRun) -> TrialUniverse:
    """Build the reference study's trial universe from an event-driven run.

    Every series is netted through
    :func:`~qrp.optimization.returns.net_of_cost`, so the provenance seam applies
    to the reference exactly as it applies to a real study: a screen result could
    not reach here either.

    Args:
        run: The event-driven reference run.

    Returns:
        The sealed universe over three configurations.
    """
    ledger = TrialLedger()
    for index, (name, level) in enumerate(_LEVELS):
        gross = tuple(
            level + _AMPLITUDE * _OFFSETS[(position + index) % len(_OFFSETS)]
            for position in range(len(run.rows))
        )
        ledger.evaluate(name, net_of_cost(gross, run, REFERENCE_CAPITAL))
    return ledger.seal()


def reference_distributions() -> dict[str, PathDistribution]:
    """Build the reference study's CPCV path distributions.

    Returns:
        One distribution per configuration, from committed literals.
    """
    return {
        name: PathDistribution(
            scores=tuple(Decimal(score) for score in scores),
            horizon=_HORIZON,
            embargo=_EMBARGO,
        )
        for name, scores in _PATH_SCORES
    }


def reference_statistics(run: ReferenceRun) -> ReferenceStatistics:
    """Compute the pinned statistics for an event-driven run.

    Args:
        run: The event-driven reference run.

    Returns:
        The statistics.

    Raises:
        InvariantViolationError: Via :func:`~qrp.backtesting.golden.digest` if the
            run's cost path is not golden-master-safe. P8.1b's reasoning applies
            unchanged: pinning a number that may be one ulp off means the drift
            gets blamed on whatever changed next.
    """
    universe = reference_study(run)
    best = universe.best
    gross_index = [name for name, _ in _LEVELS].index(best.configuration)
    level = _LEVELS[gross_index][1]
    series = net_of_cost(
        tuple(
            level + _AMPLITUDE * _OFFSETS[(position + gross_index) % len(_OFFSETS)]
            for position in range(len(run.rows))
        ),
        run,
        REFERENCE_CAPITAL,
    )
    deflated = deflated_sharpe(sharpe_ratio(series), universe)
    overfitting = probability_of_backtest_overfitting(
        reference_distributions(), universe
    )
    return ReferenceStatistics(
        base_digest=digest(run),
        trial_count=universe.count,
        selected=best.configuration,
        observed_sharpe=str(deflated.observed_sharpe),
        expected_maximum=str(deflated.expected_maximum),
        deflated_sharpe=str(deflated.value),
        backtest_overfitting=str(overfitting.value),
        pbo_paths=overfitting.path_count,
        pbo_splits=overfitting.combination_count,
    )


def canonical_statistics(statistics: ReferenceStatistics) -> str:
    """Render the statistics block of the canonical form.

    One field per line, in a fixed order written out here rather than derived from
    a mapping: an ordering that came from iteration would be the per-process
    instability the golden master exists to exclude.

    Args:
        statistics: The computed figures.

    Returns:
        The block, newline-terminated.
    """
    fields = (
        ("statistics_version", str(STATISTICS_VERSION)),
        ("base_digest", statistics.base_digest),
        ("trial_count", str(statistics.trial_count)),
        ("selected", statistics.selected),
        ("observed_sharpe", statistics.observed_sharpe),
        ("expected_maximum", statistics.expected_maximum),
        ("deflated_sharpe", statistics.deflated_sharpe),
        ("backtest_overfitting", statistics.backtest_overfitting),
        ("pbo_paths", str(statistics.pbo_paths)),
        ("pbo_splits", str(statistics.pbo_splits)),
    )
    return (
        "\n".join(f"{name}{_FIELD_SEPARATOR}{value}" for name, value in fields) + "\n"
    )


def extended_canonical(fixture: Path) -> str:
    """Return the full reference form: the run, then its statistics.

    Args:
        fixture: The committed event stream.

    Returns:
        P8.1d's canonical form followed by the statistics block.
    """
    run = run_reference(load_events(fixture))
    return canonical(run) + canonical_statistics(reference_statistics(run))


def extended_digest(fixture: Path) -> str:
    """Return the content hash of the full reference form.

    Args:
        fixture: The committed event stream.

    Returns:
        A hexadecimal SHA-256 digest of :func:`extended_canonical`.
    """
    return hashlib.sha256(extended_canonical(fixture).encode("utf-8")).hexdigest()
