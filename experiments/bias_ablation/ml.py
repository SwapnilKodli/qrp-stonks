"""The ML configuration, validated two ways: shuffled k-fold and purged k-fold.

A random forest predicts each currency's **four-week** forward return from its
trailing 1-, 4-, 13- and 52-week returns. The label spans four weekly periods, so
neighbouring weeks' labels overlap by three, and the trailing features change
little from one week to the next. A shuffled k-fold therefore trains on rows that
are near-copies of the test rows *and* already contain most of the test label.
That is the leak `skill.md` §11 forbids and QRP makes inexpressible: plain k-fold
does not exist in ``qrp.ml.validation``, so the shuffled arm imports scikit-learn's
``KFold`` here, outside the platform, and the guarded arm uses QRP's
:class:`~qrp.ml.validation.splitters.PurgedKFold`.

Each scheme yields one **out-of-fold** prediction per (week, currency). The
position at a week is the sign of that prediction, equal-weighted across
currencies, held for one week.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

import numpy as np
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import KFold

from experiments.bias_ablation.data import BoolArray, FloatArray, WeeklyPanel
from experiments.bias_ablation.strategies import normalise, trailing_return
from qrp.ml.validation.splitters import Embargo, LabelHorizon, PurgedKFold

#: The label horizon, in weekly periods.
HORIZON: Final = 4
#: Folds in both schemes, so the only difference is shuffling versus purging.
FOLDS: Final = 5
#: Feature lookbacks, in weeks.
LOOKBACKS: Final = (1, 4, 13, 52)
#: Fixed so a rerun reproduces the same forest.
SEED: Final = 7


def features_and_labels(
    panel: WeeklyPanel, mask: BoolArray, returns: FloatArray
) -> tuple[FloatArray, FloatArray, np.ndarray, np.ndarray]:
    """Stack every usable (week, currency) sample in chronological order.

    Args:
        panel: The weekly panel.
        mask: Tradable currencies per week.
        returns: The per-period returns the label is built from (the timing
            convention under test).

    Returns:
        Features, labels, and each row's week and currency index.
    """
    trailing = np.stack([trailing_return(panel, lag) for lag in LOOKBACKS], axis=-1)
    label = np.full(returns.shape, np.nan)
    for t in range(returns.shape[0] - HORIZON + 1):
        label[t] = np.prod(1.0 + returns[t : t + HORIZON], axis=0) - 1.0
    usable = mask & ~np.isnan(label) & ~np.isnan(trailing).any(axis=-1)
    weeks, currencies = np.nonzero(usable)
    return trailing[weeks, currencies], label[weeks, currencies], weeks, currencies


def _forest() -> RandomForestRegressor:
    """Return the fixed model specification.

    Returns:
        An unfitted forest.
    """
    return RandomForestRegressor(
        n_estimators=150,
        min_samples_leaf=5,
        max_features=2,
        n_jobs=-1,
        random_state=SEED,
    )


def out_of_fold(
    panel: WeeklyPanel, mask: BoolArray, returns: FloatArray, *, purged: bool
) -> FloatArray:
    """Return out-of-fold predictions as a ``(weeks, currencies)`` matrix.

    Args:
        panel: The weekly panel.
        mask: Tradable currencies per week.
        returns: Per-period returns the label is built from.
        purged: ``True`` for QRP's purged, embargoed k-fold over weeks; ``False``
            for scikit-learn's shuffled k-fold over rows.

    Returns:
        Predictions, ``nan`` where no fold predicted.
    """
    x, y, weeks, currencies = features_and_labels(panel, mask, returns)
    prediction = np.full(returns.shape, np.nan)
    if purged:
        splitter = PurgedKFold(
            folds=FOLDS,
            horizon=LabelHorizon(HORIZON),
            embargo=Embargo(Decimal("0.01")),
        )
        for split in splitter.split(panel.weeks):
            train = np.isin(weeks, np.asarray(split.train))
            test = np.isin(weeks, np.asarray(split.test))
            if not train.any() or not test.any():
                continue
            model = _forest().fit(x[train], y[train])
            prediction[weeks[test], currencies[test]] = model.predict(x[test])
    else:
        shuffled = KFold(n_splits=FOLDS, shuffle=True, random_state=SEED)
        for train_rows, test_rows in shuffled.split(x):
            model = _forest().fit(x[train_rows], y[train_rows])
            prediction[weeks[test_rows], currencies[test_rows]] = model.predict(
                x[test_rows]
            )
    return prediction


def ml_weights(prediction: FloatArray, mask: BoolArray) -> FloatArray:
    """Turn out-of-fold predictions into equal-weight long/short positions.

    Args:
        prediction: ``(weeks, currencies)`` predictions.
        mask: Tradable currencies.

    Returns:
        Normalised weights.
    """
    return normalise(np.sign(prediction), mask)
