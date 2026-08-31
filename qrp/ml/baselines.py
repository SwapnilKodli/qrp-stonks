"""Parsimonious regularized linear baselines — `roadmap.md` P12.4 T3.

`skill.md` §6 makes complex ML **conditional on beating a parsimonious
baseline**. Until this module existed that condition was unenforceable: a
sentence in a constitution with nothing behind it, which is the *conventional
versus mechanical* distinction `governance.md` §8.0 is built on. `grep` for
``Ridge|Lasso|ElasticNet|LinearRegression`` across the tree returned nothing.

**Built to win, not to lose.** `skill.md` §6 warns that in low signal-to-noise
settings a regularized linear model frequently *is* the best model rather than a
strawman. So the fits here get the same sample weighting, the same purged
splitting and the same determinism discipline any candidate would get — a
baseline handicapped to lose proves nothing about the model that beats it.

What is deliberately absent
---------------------------

**Nothing here reaches a verdict.** The fold score is a *predictive* metric —
weighted mean squared error — used only to select a regularization strength. It
is not a performance claim, it has no threshold, and no callable in this module
returns anything a go/no-go gate consumes. `skill.md` §11's rule that a raw
Sharpe cannot decide is upheld by there being no Sharpe here at all.

**Nothing here counts a trial.** See ``docs/baselines.md``: `roadmap.md` P12.4
U1.3 requires every fit to increment P8.3a's trial ledger, and that is **not
achievable today** — `TrialLedger.evaluate` accepts only a ``NetReturnSeries``,
which only ``net_of_cost`` may construct, which requires an event-driven
``ReferenceRun`` that nothing turns a model's predictions into. Counting them
anywhere else would be the second counting path U1.3 forbids, and
``tests/architecture/test_raw_sharpe_cannot_decide.py`` would refuse the
construction regardless. **The searches this module runs are therefore
UNCOUNTED, and that is a recorded gap rather than an oversight.**

The float boundary, stated rather than hidden
---------------------------------------------

``CLAUDE.md`` makes ``Decimal`` the house arithmetic. A least-squares fit is
float64 and no amount of wrapping changes that, so the boundary is explicit:
inputs are ``Decimal``, converted once on the way in, and coefficients are
converted back with :func:`decimal.Decimal` over the float's exact ``repr``.
What that buys is a coefficient that compares equal to itself across a
round-trip; what it does not buy is exactness in the fit, and claiming otherwise
would be worse than saying so.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final, Protocol, runtime_checkable

import numpy as np
from numpy.typing import NDArray
from sklearn.linear_model import ElasticNet, Lasso, Ridge

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.validation.splitters import Split

#: Ridge's ``auto`` solver *chooses* between algorithms by inspecting the data,
#: so two runs over slightly different samples can take different numerical
#: paths. ``svd`` is one algorithm, direct, with no iteration and no random
#: state — which is what makes U1.4's byte-identical claim checkable rather than
#: hopeful.
RIDGE_SOLVER: Final = "svd"

#: Coordinate descent visits features in order. ``random`` shuffles that order
#: and is seeded; ``cyclic`` removes the question. Pinned rather than left at
#: the library default, because a library default is not a decision this
#: repository made.
COORDINATE_SELECTION: Final = "cyclic"

#: Fixed so that any code path which consults it is reproducible. With
#: ``cyclic`` selection and the ``svd`` solver nothing should read it; pinning
#: it means a future scikit-learn that does read it cannot introduce drift.
RANDOM_STATE: Final = 0

#: Pinned so a convergence difference is a data difference, never a default
#: that moved underneath the repository.
MAX_ITERATIONS: Final = 10_000
TOLERANCE: Final = 1e-7

#: A fit needs more observations than features to be worth calling a fit, and
#: at least two to have any residual variance at all.
MIN_OBSERVATIONS: Final = 2


class BaselineFamily(StrEnum):
    """The three parsimonious families `skill.md` §6 asks for."""

    RIDGE = "ridge"
    LASSO = "lasso"
    ELASTIC_NET = "elastic_net"


@runtime_checkable
class PurgedSplitter(Protocol):
    """Anything that cuts a sample into purged, embargoed splits.

    Typed as a Protocol so :class:`~qrp.ml.validation.splitters.PurgedKFold` and
    :class:`~qrp.ml.validation.splitters.WalkForward` are both accepted without
    this module choosing between them.

    **A plain split cannot arrive through here.**
    :class:`~qrp.ml.validation.splitters.Split` makes ``horizon`` and ``embargo``
    mandatory fields, and ``LabelHorizon`` refuses zero — *"a splitter given one
    would purge nothing while reporting that it had purged"*. So the guarantee
    is the returned type's, not this signature's.
    """

    def split(self, sample_size: int) -> tuple[Split, ...]:
        """Return the purged splits for a sample of the given size."""


@dataclass(frozen=True, slots=True)
class RegularisationGrid:
    """The candidate strengths a search will evaluate.

    **No default.** A grid nobody chose is a search nobody bounded, and the size
    of the grid is the multiple-testing exposure `skill.md` §18 asks to be
    counted. Supplying it explicitly is what makes that number a decision.

    Attributes:
        strengths: Candidate regularization strengths, strictly positive.
        l1_ratios: Candidate L1 fractions for Elastic Net, in ``[0, 1]``.
            Ignored by Ridge and Lasso, whose ratio is fixed by definition.
    """

    strengths: tuple[Decimal, ...]
    l1_ratios: tuple[Decimal, ...]

    def __post_init__(self) -> None:
        """Refuse an empty or malformed grid.

        Raises:
            InvariantViolationError: If either axis is empty, a strength is not
                strictly positive, or an L1 ratio falls outside ``[0, 1]``.
        """
        if not self.strengths:
            raise InvariantViolationError(
                "a regularisation grid has no strengths. A search over nothing "
                "selects the only thing it saw and reports it as chosen, which "
                "is indistinguishable from having searched."
            )
        if not self.l1_ratios:
            raise InvariantViolationError(
                "a regularisation grid has no L1 ratios. Ridge and Lasso ignore "
                "them, but the axis must still be stated so the candidate count "
                "is the same arithmetic for every family."
            )
        for strength in self.strengths:
            if strength <= 0:
                raise InvariantViolationError(
                    f"a regularisation strength must be strictly positive; got "
                    f"{strength}. At zero the penalty vanishes and the fit is "
                    f"ordinary least squares, which is not the parsimonious "
                    f"baseline skill.md 6 asks for."
                )
        for ratio in self.l1_ratios:
            if not 0 <= ratio <= 1:
                raise InvariantViolationError(
                    f"an L1 ratio must lie in [0, 1]; got {ratio}. It is the "
                    f"fraction of the penalty that is L1, so a value outside "
                    f"that range describes no mixture."
                )

    @property
    def candidates(self) -> int:
        """Return how many configurations a full search would evaluate.

        Returns:
            The product of the two axes.
        """
        return len(self.strengths) * len(self.l1_ratios)


@dataclass(frozen=True, slots=True)
class FittedBaseline:
    """One fitted model, with the coefficients that make it inspectable.

    `roadmap.md` P12.4 U1.6: parsimony is the point, and a baseline whose
    coefficients nobody can read has given up the one advantage it has over the
    complex model.

    Attributes:
        family: Which of the three families.
        strength: The regularization strength it was fitted at.
        l1_ratio: The L1 fraction. One for Lasso, zero for Ridge, as supplied
            for Elastic Net.
        coefficients: Feature name and weight, in the feature order supplied.
        intercept: The fitted intercept.
        observations: How many rows the fit saw.
        weighted: Whether uniqueness weights were applied.
    """

    family: BaselineFamily
    strength: Decimal
    l1_ratio: Decimal
    coefficients: tuple[tuple[str, Decimal], ...]
    intercept: Decimal
    observations: int
    weighted: bool

    @property
    def canonical(self) -> str:
        """Return the fit as ordered text, stable across processes.

        Returns:
            One field per line, coefficients in feature order.
        """
        lines = [
            f"family={self.family}",
            f"strength={self.strength}",
            f"l1_ratio={self.l1_ratio}",
            f"intercept={self.intercept}",
            f"observations={self.observations}",
            f"weighted={self.weighted}",
        ]
        lines.extend(f"coef.{name}={value}" for name, value in self.coefficients)
        return "\n".join(lines)

    @property
    def digest(self) -> str:
        """Return a content hash over the whole fit.

        This is what U1.4's determinism claim is checked against: two fits of
        the same data compare by digest rather than by eyeballing coefficients.

        Returns:
            A SHA-256 hexdigest.
        """
        return hashlib.sha256(self.canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class UncountedSearch:
    """The mark every baseline selection carries: this search was not counted.

    `roadmap.md` P12.4 U1.3 requires every fit to increment P8.3a's trial ledger.

    **M-CONV.1 changed what this mark means, and it is worth stating precisely.**
    It used to mean *uncountable*: ``TrialLedger.evaluate`` takes a
    ``NetReturnSeries``, only ``net_of_cost`` may construct one, that requires an
    event-driven ``ReferenceRun``, and nothing turned a model's predictions into
    one. `qrp.backtesting.conversion` now does, so the chain closes.

    It now means **not yet counted**, which is a real signal rather than a
    permanent state. ``select()`` still cannot count its own fits, and not from
    oversight: `architecture.md` §3.2 contract 5 places ``optimization``
    **outside** ``ml``, so this module may not import the ledger. Counting is
    performed one layer out by
    :func:`~qrp.optimization.counting.count_baseline_search`, which returns a
    :class:`~qrp.optimization.counting.CountedSearch`.

    So a selection carrying this mark has not been through that step. The mark
    was **not removed to make a milestone look finished** — it is still true of
    every selection at the moment ``select()`` returns one.

    **Why this is a type and not a docstring.** `architecture.md` §4.15 calls an
    uncounted hyperparameter search *silent multiple testing*, and the word doing
    the work is *silent*. A note in a docstring is silent to every consumer; a
    mandatory field is not. There is deliberately **no counted variant** — this
    type has one meaning, so it cannot be set to say the search was counted, and
    a boolean here would be exactly the consumer-set flag `roadmap.md`
    M-BASELINE.1 forbids.

    What it costs, stated rather than implied: a selection carrying this mark
    has an unquantified multiple-testing exposure. Until M-CONV.1 that was
    tolerable because nothing downstream could consume it as a validated
    finding — no ``NetReturnSeries``, no ledger entry, no ``GoNoGo``. **That is
    no longer the reason it is tolerable**, because the path now exists. It is
    tolerable only for as long as the selection has not been counted, and any
    consumer treating a marked selection as validated is reading a search that
    was never entered in the ledger.

    Attributes:
        fits: How many model fits the search performed — the number that would
            have been added to the ledger. Reported so the exposure is at least
            visible.
        candidates: How many configurations were evaluated.
        reason: Why it is uncounted, in the author's words. Non-blank.
    """

    fits: int
    candidates: int
    reason: str

    def __post_init__(self) -> None:
        """Refuse a mark that explains nothing.

        Raises:
            InvariantViolationError: If the counts are not positive or the
                reason is blank. An unexplained mark trains a reader to skip it,
                and a mark readers skip is a docstring with extra steps.
        """
        if self.fits < 1 or self.candidates < 1:
            raise InvariantViolationError(
                f"an uncounted search reports {self.fits} fit(s) over "
                f"{self.candidates} candidate(s). A search that evaluated "
                f"nothing has no exposure to declare, and a mark declaring none "
                f"reads as reassurance."
            )
        if not self.reason.strip():
            raise InvariantViolationError(
                "an uncounted search carries no reason. architecture.md 4.15 "
                "calls this silent multiple testing, and a mark that does not "
                "say why is the silence it exists to break."
            )


@dataclass(frozen=True, slots=True)
class FoldScore:
    """One candidate's out-of-sample score on one purged fold.

    Attributes:
        fold: Which split, in chronological order.
        strength: The candidate strength.
        l1_ratio: The candidate L1 ratio.
        score: Weighted mean squared error on the held-out block. **Lower is
            better**, and this is a predictive metric, not a performance claim.
        test_observations: How many rows it was scored on.
    """

    fold: int
    strength: Decimal
    l1_ratio: Decimal
    score: Decimal
    test_observations: int


@dataclass(frozen=True, slots=True)
class Selection:
    """A selected regularization strength and the evidence that selected it.

    Attributes:
        chosen: The model refitted on the whole sample at the selected setting.
        scores: Every fold score, for every candidate, in evaluation order.
        splitter: The splitter's class name, recorded so a reader can see which
            purged scheme produced the selection.
        folds: How many splits the selection averaged over.
        search: The uncounted-search mark. **Mandatory and undroppable** — see
            :class:`UncountedSearch`.
    """

    chosen: FittedBaseline
    scores: tuple[FoldScore, ...]
    splitter: str
    folds: int
    search: UncountedSearch


def _as_matrix(rows: Sequence[Sequence[Decimal]]) -> NDArray[np.float64]:
    """Convert Decimal rows to the float64 matrix a solver needs.

    Args:
        rows: One sequence per observation.

    Returns:
        The matrix.

    Raises:
        InvariantViolationError: If the rows are empty or ragged.
    """
    if not rows:
        raise InvariantViolationError(
            "the feature matrix is empty. A fit over no observations returns "
            "the intercept and reports itself as fitted."
        )
    widths = {len(row) for row in rows}
    if len(widths) != 1:
        raise InvariantViolationError(
            f"the feature matrix is ragged: row widths {sorted(widths)}. A "
            f"solver given one would align a feature against a different "
            f"feature in another row."
        )
    return np.asarray(
        [[float(value) for value in row] for row in rows], dtype=np.float64
    )


def _as_decimal(value: float) -> Decimal:
    """Convert a fitted float to a Decimal without inventing precision.

    ``Decimal(repr(value))`` takes the shortest string that round-trips the
    float, so the result compares equal to itself across a serialisation and
    does not claim digits the fit never produced.

    Args:
        value: The fitted value.

    Returns:
        The decimal.
    """
    return Decimal(repr(float(value)))


def _estimator(
    family: BaselineFamily, strength: Decimal, l1_ratio: Decimal
) -> Ridge | Lasso | ElasticNet:
    """Build the pinned estimator for a family.

    Every knob that could make two fits of the same data differ is set here
    rather than left at a library default.

    Args:
        family: Which family.
        strength: The regularization strength.
        l1_ratio: The L1 fraction, used by Elastic Net only.

    Returns:
        The estimator.
    """
    alpha = float(strength)
    if family is BaselineFamily.RIDGE:
        return Ridge(alpha=alpha, solver=RIDGE_SOLVER, random_state=RANDOM_STATE)
    if family is BaselineFamily.LASSO:
        return Lasso(
            alpha=alpha,
            selection=COORDINATE_SELECTION,
            random_state=RANDOM_STATE,
            max_iter=MAX_ITERATIONS,
            tol=TOLERANCE,
        )
    return ElasticNet(
        alpha=alpha,
        l1_ratio=float(l1_ratio),
        selection=COORDINATE_SELECTION,
        random_state=RANDOM_STATE,
        max_iter=MAX_ITERATIONS,
        tol=TOLERANCE,
    )


def _fixed_ratio(family: BaselineFamily, l1_ratio: Decimal) -> Decimal:
    """Return the L1 ratio a family actually uses.

    Ridge and Lasso have no mixture to choose: their ratio is fixed by
    definition. Recording the supplied value for them would put a number in the
    record that the fit never used.

    Args:
        family: Which family.
        l1_ratio: The supplied ratio.

    Returns:
        Zero for Ridge, one for Lasso, the supplied value for Elastic Net.
    """
    if family is BaselineFamily.RIDGE:
        return Decimal(0)
    if family is BaselineFamily.LASSO:
        return Decimal(1)
    return l1_ratio


def fit(
    family: BaselineFamily,
    features: Sequence[Sequence[Decimal]],
    labels: Sequence[Decimal],
    feature_names: Sequence[str],
    strength: Decimal,
    l1_ratio: Decimal = Decimal(0),
    weights: Sequence[Decimal] | None = None,
) -> FittedBaseline:
    """Fit one regularized linear baseline.

    Args:
        family: Which family.
        features: One row per observation.
        labels: One label per observation.
        feature_names: Names, in column order, so coefficients are readable.
        strength: The regularization strength.
        l1_ratio: The L1 fraction, for Elastic Net.
        weights: Per-observation weights from
            :func:`qrp.ml.validation.uniqueness.sample_weights`. `skill.md` §6:
            overlapping triple-barrier labels are not IID, and a baseline fitted
            as though they were is not the baseline the discipline asks for.

    Returns:
        The fitted baseline.

    Raises:
        InvariantViolationError: If the inputs do not line up, or the sample is
            too small to fit.
    """
    matrix = _as_matrix(features)
    if len(labels) != len(features):
        raise InvariantViolationError(
            f"{len(features)} feature rows and {len(labels)} labels. Fitting "
            f"misaligned series pairs one observation's features with another's "
            f"outcome, which produces a plausible model from an incorrect "
            f"pairing."
        )
    if len(feature_names) != matrix.shape[1]:
        raise InvariantViolationError(
            f"{matrix.shape[1]} feature columns and {len(feature_names)} names. "
            f"An unnamed coefficient cannot be read, and U1.6 makes readability "
            f"the baseline's whole advantage."
        )
    if len(features) < MIN_OBSERVATIONS:
        raise InvariantViolationError(
            f"a fit needs at least {MIN_OBSERVATIONS} observations; got "
            f"{len(features)}. One observation has no residual variance and the "
            f"fit would report a perfect score on nothing."
        )
    if weights is not None and len(weights) != len(labels):
        raise InvariantViolationError(
            f"{len(labels)} labels and {len(weights)} weights. A weight vector "
            f"that does not align with its labels reweights the wrong rows."
        )

    ratio = _fixed_ratio(family, l1_ratio)
    estimator = _estimator(family, strength, ratio)
    target = np.asarray([float(value) for value in labels], dtype=np.float64)
    weighting = (
        None
        if weights is None
        else np.asarray([float(value) for value in weights], dtype=np.float64)
    )
    estimator.fit(matrix, target, sample_weight=weighting)

    return FittedBaseline(
        family=family,
        strength=strength,
        l1_ratio=ratio,
        coefficients=tuple(
            (name, _as_decimal(value))
            for name, value in zip(
                feature_names, np.ravel(estimator.coef_), strict=True
            )
        ),
        intercept=_as_decimal(float(estimator.intercept_)),
        observations=len(features),
        weighted=weights is not None,
    )


def _weighted_mse(
    predicted: NDArray[np.float64],
    actual: NDArray[np.float64],
    weights: NDArray[np.float64] | None,
) -> Decimal:
    """Return the weighted mean squared error.

    A **predictive** metric, used only to choose a regularization strength.
    Nothing in :mod:`qrp.optimization.gates` accepts one, and there is no
    threshold here to compare it against.

    Args:
        predicted: Predictions on the held-out block.
        actual: The held-out labels.
        weights: Per-observation weights, or ``None`` for unweighted.

    Returns:
        The score. Lower is better.
    """
    errors = (predicted - actual) ** 2
    if weights is None:
        return _as_decimal(float(np.mean(errors)))
    total = float(np.sum(weights))
    return _as_decimal(float(np.sum(errors * weights) / total))


def select(
    family: BaselineFamily,
    features: Sequence[Sequence[Decimal]],
    labels: Sequence[Decimal],
    feature_names: Sequence[str],
    grid: RegularisationGrid,
    splitter: PurgedSplitter,
    weights: Sequence[Decimal] | None = None,
) -> Selection:
    """Select a regularization strength by purged, embargoed cross-validation.

    **The strength is selected, not chosen.** `roadmap.md` P12.4 U1.2: a
    hyperparameter tuned on a leaking split is the defect M8.2 exists to
    prevent, arriving through the baseline. The splits come from the M8.2
    splitters and nothing here slices indices by hand.

    Args:
        family: Which family.
        features: One row per observation.
        labels: One label per observation.
        feature_names: Names, in column order.
        grid: The candidates to evaluate.
        splitter: A purged, embargoed splitter.
        weights: Per-observation uniqueness weights.

    Returns:
        The selection, refitted on the whole sample at the winning setting.

    Raises:
        InvariantViolationError: If the splitter yields no splits.
    """
    splits = splitter.split(len(features))
    if not splits:
        raise InvariantViolationError(
            "the splitter produced no splits, so every candidate would tie at "
            "no evidence and the first would be reported as selected."
        )

    scores: list[FoldScore] = []
    for strength in grid.strengths:
        for ratio in grid.l1_ratios:
            for index, split in enumerate(splits):
                scores.append(
                    _score_fold(
                        family=family,
                        features=features,
                        labels=labels,
                        feature_names=feature_names,
                        strength=strength,
                        l1_ratio=ratio,
                        weights=weights,
                        split=split,
                        fold=index,
                    )
                )

    best = _best_candidate(scores)
    chosen = fit(
        family=family,
        features=features,
        labels=labels,
        feature_names=feature_names,
        strength=best[0],
        l1_ratio=best[1],
        weights=weights,
    )
    return Selection(
        chosen=chosen,
        scores=tuple(scores),
        splitter=type(splitter).__name__,
        folds=len(splits),
        search=UncountedSearch(
            fits=len(scores) + 1,
            candidates=grid.candidates,
            reason=(
                "select() cannot count its own fits: architecture.md 3.2 "
                "contract 5 places optimization OUTSIDE ml, so this module may "
                "not import the trial ledger. Counting is available and is "
                "performed by qrp.optimization.counting.count_baseline_search, "
                "which returns a CountedSearch. This mark means NOT YET COUNTED, "
                "not uncountable."
            ),
        ),
    )


def _score_fold(
    *,
    family: BaselineFamily,
    features: Sequence[Sequence[Decimal]],
    labels: Sequence[Decimal],
    feature_names: Sequence[str],
    strength: Decimal,
    l1_ratio: Decimal,
    weights: Sequence[Decimal] | None,
    split: Split,
    fold: int,
) -> FoldScore:
    """Fit on one split's training block and score its held-out block.

    Args:
        family: Which family.
        features: The whole feature matrix.
        labels: The whole label vector.
        feature_names: Names, in column order.
        strength: The candidate strength.
        l1_ratio: The candidate L1 ratio.
        weights: The whole weight vector, or ``None``.
        split: The purged split.
        fold: Its position, for the record.

    Returns:
        The fold score.
    """
    fitted = fit(
        family=family,
        features=[features[index] for index in split.train],
        labels=[labels[index] for index in split.train],
        feature_names=feature_names,
        strength=strength,
        l1_ratio=l1_ratio,
        weights=None if weights is None else [weights[i] for i in split.train],
    )
    estimator = _estimator(family, strength, fitted.l1_ratio)
    estimator.coef_ = np.asarray(
        [float(value) for _, value in fitted.coefficients], dtype=np.float64
    )
    estimator.intercept_ = float(fitted.intercept)

    held_out = _as_matrix([features[index] for index in split.test])
    actual = np.asarray([float(labels[i]) for i in split.test], dtype=np.float64)
    test_weights = (
        None
        if weights is None
        else np.asarray([float(weights[i]) for i in split.test], dtype=np.float64)
    )
    return FoldScore(
        fold=fold,
        strength=strength,
        l1_ratio=fitted.l1_ratio,
        score=_weighted_mse(estimator.predict(held_out), actual, test_weights),
        test_observations=len(split.test),
    )


def _best_candidate(scores: Sequence[FoldScore]) -> tuple[Decimal, Decimal]:
    """Return the candidate with the lowest mean fold score.

    Ties break on the **stronger** penalty, then the higher L1 ratio. That is
    not arbitrary: `skill.md` §6 asks for the parsimonious model, so when two
    settings predict equally well the more regularized one wins.

    Args:
        scores: Every fold score.

    Returns:
        The selected strength and L1 ratio.
    """
    totals: dict[tuple[Decimal, Decimal], list[Decimal]] = {}
    for score in scores:
        totals.setdefault((score.strength, score.l1_ratio), []).append(score.score)
    means = {
        candidate: sum(values, Decimal(0)) / len(values)
        for candidate, values in totals.items()
    }
    return min(
        means, key=lambda candidate: (means[candidate], -candidate[0], -candidate[1])
    )
