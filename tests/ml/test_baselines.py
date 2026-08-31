"""The parsimonious baselines: fitted to win, selected without leaking, uncounted.

`skill.md` §6 warns that in low signal-to-noise settings a regularized linear
model frequently *is* the best model rather than a strawman, so the recovery
tests below are not decoration — a baseline that cannot recover a coefficient it
was shown proves nothing about the model that beats it.
"""

from __future__ import annotations

import ast
import dataclasses
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.baselines import (
    COORDINATE_SELECTION,
    RIDGE_SOLVER,
    BaselineFamily,
    FittedBaseline,
    RegularisationGrid,
    Selection,
    UncountedSearch,
    fit,
    select,
)
from qrp.ml.validation.splitters import Embargo, LabelHorizon, PurgedKFold

REPO_ROOT: Final = Path(__file__).resolve().parents[2]

NAMES: Final = ("momentum", "value", "noise")

#: True coefficients the fits below must recover. Chosen so one feature is
#: irrelevant: a baseline that cannot drive a useless weight toward zero is not
#: parsimonious, whatever its score.
TRUE_MOMENTUM: Final = Decimal("0.4")
TRUE_VALUE: Final = Decimal("-0.2")


def sample(rows: int = 160) -> tuple[list[list[Decimal]], list[Decimal]]:
    """Build a deterministic linear sample with one irrelevant feature.

    Args:
        rows: How many observations.

    Returns:
        The feature matrix and the labels.
    """
    features = [
        [Decimal(index % 7), Decimal((index * 3) % 5), Decimal((index * 11) % 3)]
        for index in range(rows)
    ]
    labels = [row[0] * TRUE_MOMENTUM + row[1] * TRUE_VALUE for row in features]
    return features, labels


def splitter() -> PurgedKFold:
    """Build a purged, embargoed splitter.

    Returns:
        The splitter.
    """
    return PurgedKFold(
        folds=3, horizon=LabelHorizon(4), embargo=Embargo(Decimal("0.01"))
    )


# --- U1.1: the three families fit ---------------------------------------------


@pytest.mark.parametrize("family", list(BaselineFamily))
def test_every_family_recovers_the_signal_it_was_shown(family: BaselineFamily) -> None:
    """Built to win. A baseline handicapped to lose proves nothing."""
    features, labels = sample()

    fitted = fit(family, features, labels, NAMES, Decimal("0.001"), Decimal("0.5"))

    coefficients = dict(fitted.coefficients)
    assert abs(coefficients["momentum"] - TRUE_MOMENTUM) < Decimal("0.05"), fitted
    assert abs(coefficients["value"] - TRUE_VALUE) < Decimal("0.05"), fitted
    assert abs(coefficients["noise"]) < Decimal("0.05"), fitted


def test_the_family_fixes_the_l1_ratio_rather_than_recording_a_supplied_one() -> None:
    """Ridge and Lasso have no mixture to choose.

    Recording a supplied ratio for them would put a number in the record that
    the fit never used.
    """
    features, labels = sample()

    ridge = fit(
        BaselineFamily.RIDGE, features, labels, NAMES, Decimal(1), Decimal("0.7")
    )
    lasso = fit(
        BaselineFamily.LASSO, features, labels, NAMES, Decimal(1), Decimal("0.7")
    )
    net = fit(
        BaselineFamily.ELASTIC_NET, features, labels, NAMES, Decimal(1), Decimal("0.7")
    )

    assert ridge.l1_ratio == Decimal(0)
    assert lasso.l1_ratio == Decimal(1)
    assert net.l1_ratio == Decimal("0.7")


# --- U1.4: determinism ---------------------------------------------------------


@pytest.mark.parametrize("family", list(BaselineFamily))
def test_the_same_data_fits_to_a_byte_identical_model(family: BaselineFamily) -> None:
    """Proved by hashed coefficients rather than assumed.

    The solver and the selection order are pinned in the module, so two fits of
    the same sample must agree to the last digit — not merely to a tolerance.
    """
    features, labels = sample()

    first = fit(family, features, labels, NAMES, Decimal("0.1"), Decimal("0.5"))
    second = fit(family, features, labels, NAMES, Decimal("0.1"), Decimal("0.5"))

    assert first.digest == second.digest
    assert first.canonical == second.canonical


def test_a_different_strength_is_a_different_model() -> None:
    """The control for the test above: the digest is not constant."""
    features, labels = sample()

    weak = fit(BaselineFamily.RIDGE, features, labels, NAMES, Decimal("0.001"))
    strong = fit(BaselineFamily.RIDGE, features, labels, NAMES, Decimal(500))

    assert weak.digest != strong.digest


def test_the_solver_and_selection_order_are_pinned() -> None:
    """A library default is not a decision this repository made."""
    assert RIDGE_SOLVER == "svd"
    assert COORDINATE_SELECTION == "cyclic"


# --- U1.5: uniqueness weights --------------------------------------------------


def test_weights_change_the_fit() -> None:
    """skill.md 6: overlapping triple-barrier labels are not IID.

    A weight vector the fit ignored would leave this passing while the
    discipline was not applied, so the assertion is that the weighted fit
    *differs* — not merely that weights were accepted.
    """
    features, labels = sample()
    weights = [
        Decimal(1) if index < 80 else Decimal("0.01") for index in range(len(labels))
    ]

    unweighted = fit(BaselineFamily.RIDGE, features, labels, NAMES, Decimal(1))
    weighted = fit(
        BaselineFamily.RIDGE, features, labels, NAMES, Decimal(1), weights=weights
    )

    assert weighted.weighted is True
    assert unweighted.weighted is False
    assert weighted.digest != unweighted.digest


def test_misaligned_weights_are_refused() -> None:
    """A weight vector that does not align reweights the wrong rows."""
    features, labels = sample()

    with pytest.raises(InvariantViolationError, match="does not align"):
        fit(
            BaselineFamily.RIDGE,
            features,
            labels,
            NAMES,
            Decimal(1),
            weights=[Decimal(1)] * 3,
        )


# --- U1.6: coefficients are inspectable ----------------------------------------


def test_coefficients_are_named_in_feature_order() -> None:
    """Parsimony is the point; an unreadable baseline gives up its advantage."""
    features, labels = sample()

    fitted = fit(BaselineFamily.RIDGE, features, labels, NAMES, Decimal(1))

    assert tuple(name for name, _ in fitted.coefficients) == NAMES
    assert all(isinstance(value, Decimal) for _, value in fitted.coefficients)


def test_an_unnamed_coefficient_is_refused() -> None:
    """A coefficient nobody can read is a coefficient nobody can check."""
    features, labels = sample()

    with pytest.raises(InvariantViolationError, match="names"):
        fit(BaselineFamily.RIDGE, features, labels, ("only-one",), Decimal(1))


# --- U1.2: selection cannot leak -----------------------------------------------


def test_selection_uses_the_purged_splitter_it_was_given() -> None:
    """The splitter is recorded so a reader can see which scheme selected."""
    features, labels = sample()
    grid = RegularisationGrid(
        strengths=(Decimal("0.01"), Decimal(1)), l1_ratios=(Decimal("0.5"),)
    )

    chosen = select(BaselineFamily.RIDGE, features, labels, NAMES, grid, splitter())

    assert chosen.splitter == "PurgedKFold"
    assert chosen.folds == 3
    assert len(chosen.scores) == grid.candidates * chosen.folds


#: Every domain type ``qrp/ml/baselines.py`` constructs, exhaustively.
#:
#: A split type is absent from this set BY NOT BEING IN IT. That is the whole
#: point of stating it positively: the check this replaced read
#: ``assert "Split" not in constructed``, which holds just as well when
#: ``constructed`` is empty — a renamed module, a moved file or a walk that
#: stopped matching would all have kept it green while it measured nothing.
#: Ninth instance of that failure mode in this repository, and the reason the
#: assertion is an equality rather than a membership test.
CONSTRUCTED_TYPES: Final = frozenset(
    {
        "Decimal",
        "ElasticNet",
        "FittedBaseline",
        "FoldScore",
        "InvariantViolationError",
        "Lasso",
        "Ridge",
        "Selection",
        "UncountedSearch",
    }
)


def test_the_baseline_module_never_builds_its_own_split() -> None:
    """M8.2's splitters are reused, not reimplemented.

    A selection loop that cut its own folds would be a second splitter with the
    same job and different bugs — and the one that skipped purging would be
    indistinguishable from the one that did not.

    Asserted in two positive halves: the module constructs exactly
    :data:`CONSTRUCTED_TYPES` and nothing else, and it calls ``.split`` on
    something it was handed. Adding a hand-built split breaks the first; losing
    the injected splitter breaks the second. Neither can be satisfied by a walk
    that found nothing.
    """
    source = REPO_ROOT / "qrp" / "ml" / "baselines.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))

    constructed = {
        node.func.id
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    invoked = {
        node.func.attr
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    }

    assert {name for name in constructed if name[:1].isupper()} == CONSTRUCTED_TYPES, (
        "the set of types qrp/ml/baselines.py constructs has changed. If a split "
        "type is now among them, the module is cutting its own folds: M8.2's "
        "splitters purge and embargo as constructor invariants, and a hand-built "
        "split can declare a horizon it never applied. If the change is benign, "
        "add the name to CONSTRUCTED_TYPES deliberately."
    )
    assert "split" in invoked, (
        "qrp/ml/baselines.py no longer calls .split on anything, so its folds "
        "are not arriving from the injected PurgedSplitter. This is the half "
        "that keeps the assertion above from passing on an empty walk."
    )


def test_the_baseline_module_imports_no_sklearn_splitter() -> None:
    """``KFold`` and ``train_test_split`` shuffle and do not purge."""
    source = REPO_ROOT / "qrp" / "ml" / "baselines.py"
    tree = ast.parse(source.read_text(encoding="utf-8"), filename=str(source))

    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith(
            "sklearn"
        ):
            imported |= {alias.name for alias in node.names}

    assert imported == {"ElasticNet", "Lasso", "Ridge"}, (
        f"qrp/ml/baselines.py imports {sorted(imported)} from scikit-learn. Only "
        f"the three estimators may come from there: sklearn's splitters shuffle "
        f"and do not purge, which is the leak M8.2 exists to prevent."
    )


def test_a_splitter_yielding_nothing_is_refused() -> None:
    """Every candidate would tie at no evidence and the first would 'win'."""
    features, labels = sample()
    grid = RegularisationGrid(strengths=(Decimal(1),), l1_ratios=(Decimal("0.5"),))

    class Empty:
        def split(self, sample_size: int) -> tuple[()]:
            return ()

    with pytest.raises(InvariantViolationError, match="no splits"):
        select(BaselineFamily.RIDGE, features, labels, NAMES, grid, Empty())


# --- the grid -------------------------------------------------------------------


def test_an_empty_grid_is_refused() -> None:
    """A search over nothing reports the only thing it saw as chosen."""
    with pytest.raises(InvariantViolationError, match="no strengths"):
        RegularisationGrid(strengths=(), l1_ratios=(Decimal("0.5"),))


def test_a_zero_strength_is_refused() -> None:
    """At zero the penalty vanishes and the fit is ordinary least squares."""
    with pytest.raises(InvariantViolationError, match="strictly positive"):
        RegularisationGrid(strengths=(Decimal(0),), l1_ratios=(Decimal("0.5"),))


def test_an_l1_ratio_outside_the_unit_interval_is_refused() -> None:
    """It is a fraction of the penalty, so outside [0, 1] describes no mixture."""
    with pytest.raises(InvariantViolationError, match=r"\[0, 1\]"):
        RegularisationGrid(strengths=(Decimal(1),), l1_ratios=(Decimal(2),))


# --- U1.7: the uncounted mark ----------------------------------------------------


def test_a_selection_declares_its_uncounted_search() -> None:
    """The exposure travels with the result rather than sitting in a docstring."""
    features, labels = sample()
    grid = RegularisationGrid(
        strengths=(Decimal("0.01"), Decimal(1)), l1_ratios=(Decimal("0.5"),)
    )

    chosen = select(BaselineFamily.RIDGE, features, labels, NAMES, grid, splitter())

    assert chosen.search.fits == grid.candidates * chosen.folds + 1
    assert chosen.search.candidates == grid.candidates
    # M-CONV.1 changed what this mark MEANS, so the assertion changed with it.
    # It used to assert the reason named `net_of_cost`, because the reason was
    # "no NetReturnSeries can be built from a model". That is no longer true --
    # qrp.backtesting.conversion builds one. The mark now means NOT YET COUNTED,
    # and what it must name is the route that CAN count, so a reader who holds a
    # marked selection knows what to do about it rather than only that they are
    # stuck.
    assert "count_baseline_search" in chosen.search.reason
    assert "NOT YET COUNTED" in chosen.search.reason


def test_a_selection_cannot_be_built_without_the_mark() -> None:
    """No default, so omitting it is a construction error rather than a silence.

    Read from the dataclass's own field metadata rather than by calling the
    constructor with an argument missing — that call would need a
    ``type: ignore`` to get past ``mypy --strict``, which ``CLAUDE.md`` forbids,
    and this asserts the same property at its source.
    """
    marks = {field.name: field for field in dataclasses.fields(Selection)}

    assert "search" in marks, (
        "Selection no longer carries the uncounted-search mark. The exposure "
        "would then be invisible to everything holding a selection, which is "
        "the silence architecture.md 4.15 names."
    )
    assert marks["search"].default is dataclasses.MISSING
    assert marks["search"].default_factory is dataclasses.MISSING


def test_an_uncounted_mark_with_no_reason_is_refused() -> None:
    """A mark that does not say why is the silence it exists to break."""
    with pytest.raises(InvariantViolationError, match="no reason"):
        UncountedSearch(fits=10, candidates=3, reason="   ")


def test_an_uncounted_mark_over_no_fits_is_refused() -> None:
    """A mark declaring no exposure reads as reassurance."""
    with pytest.raises(InvariantViolationError, match="has no exposure"):
        UncountedSearch(fits=0, candidates=0, reason="because")


def test_the_fitted_baseline_alone_carries_no_mark() -> None:
    """A single fit at a stated strength is not a search.

    The mark belongs to :func:`select`, not to :func:`fit`. Putting it on every
    fitted model would declare a multiple-testing exposure that a single fit
    does not have, and a mark that cries wolf is one readers learn to skip.
    """
    features, labels = sample()

    fitted = fit(BaselineFamily.RIDGE, features, labels, NAMES, Decimal(1))

    assert isinstance(fitted, FittedBaseline)
    assert not hasattr(fitted, "search")
