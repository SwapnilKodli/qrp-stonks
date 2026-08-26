"""Structured learning-record assembly from resolved predictions.

`architecture.md` §3.1 and §21.1. The record every evaluation reads is declared
once here, because :mod:`qrp.evaluation.calibration` and
:mod:`qrp.evaluation.decay` both consume it.

**A prediction and its outcome are two instants, not one.** `skill.md` §19.1's
delayed-label problem is structural in finance, so
:class:`~qrp.evaluation.records.prediction.ResolvedPrediction` carries both and
refuses an outcome claiming to have been knowable before the prediction that
anticipated it. :func:`~qrp.evaluation.records.prediction.resolved_at` is the
``qrp/knowability``-backed read that respects it.

**Nothing here is persisted.** §21.1's ``prediction_history`` and
``prediction_outcomes`` are stored-data schemas and no such schema exists;
records are supplied and returned as values.
"""

from __future__ import annotations

from qrp.evaluation.records.prediction import (
    RECORD_COLUMNS,
    EvaluationWindow,
    ResolvedPrediction,
    resolved_at,
    window_over,
)

__all__ = [
    "RECORD_COLUMNS",
    "EvaluationWindow",
    "ResolvedPrediction",
    "resolved_at",
    "window_over",
]
