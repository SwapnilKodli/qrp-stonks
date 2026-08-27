"""The resolved-prediction record every evaluation reads — `architecture.md` §21.1.

§21.1 makes the Outcome Evaluation Engine the thing that *"tracks every
prediction to resolution"*, and §3.1 puts the record assembler here. Calibration
(:mod:`qrp.evaluation.calibration`) and decay detection
(:mod:`qrp.evaluation.decay`) both read this shape, so it is declared once.

**Nothing here is persisted.** §21.1's ``prediction_history`` and
``prediction_outcomes`` are stored-data schemas, and no such schema exists: the
records are supplied by a caller and returned as values. See the ADRs the
M12.B U3 batch filed.

A prediction and its outcome are two instants, not one
--------------------------------------------------------

A prediction is made at ``asof``. Its outcome becomes knowable later — often
much later, because `skill.md` §19.1's **delayed-label problem** is structural in
finance: labels mature over days to weeks.

:class:`ResolvedPrediction` therefore carries **both**, and refuses an outcome
claiming to have been knowable before the prediction that anticipated it. That is
the ``asof ≡ decision_ts`` rule (`architecture.md` §5.2) applied to the one place
it is easiest to lose: a resolution written back against the prediction's own
timestamp reads perfectly and is look-ahead.

:func:`resolved_at` is the read that respects it — the same
``qrp/knowability``-backed shape :func:`qrp.evaluation.retirement.observed_at`
uses, and for the same reason. Measuring calibration as of 1 June on outcomes
that surfaced on the 15th flatters every figure computed from them.

No LLM. `skill.md` Axiom 6.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

import polars as pl

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.knowability import (
    AVAILABLE_TS_COLUMN,
    filter_to_knowable,
    require_knowable_at_write,
)

#: The columns a resolved-prediction frame carries, besides ``available_ts``.
RECORD_COLUMNS: Final = (
    "prediction_key",
    "strategy_key",
    "probability",
    "realised",
    "asof",
)


@dataclass(frozen=True, slots=True)
class ResolvedPrediction:
    """One prediction, its realised outcome, and the two instants involved.

    Attributes:
        prediction_key: Identifies the prediction. Unique within a study.
        strategy_key: Which strategy emitted it.
        probability: The predicted probability of the positive outcome, in
            ``[0, 1]``. **A probability, not a score** — `skill.md` §19.4:
            position sizing consumes probabilities, so an uncalibrated score
            fed to Kelly is a sizing error rather than a reporting one.
        realised: What actually happened.
        asof: When the prediction was made — its decision instant.
        available_ts: When the **outcome** could first have been known. Never
            earlier than :attr:`asof`.

    Raises:
        InvariantViolationError: If a key is blank, the probability is outside
            ``[0, 1]``, a timestamp is not UTC, or the outcome claims to have
            been knowable before the prediction.
    """

    prediction_key: str
    strategy_key: str
    probability: Decimal
    realised: bool
    asof: Timestamp
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate the record.

        Raises:
            InvariantViolationError: If the record is unusable.
        """
        require_utc(self.asof, "asof")
        require_utc(self.available_ts, "available_ts")
        for name, value in (
            ("prediction_key", self.prediction_key),
            ("strategy_key", self.strategy_key),
        ):
            if not value.strip():
                raise InvariantViolationError(
                    f"a resolved prediction needs a {name}. A record nobody can "
                    f"attribute cannot be grouped, deduplicated or disbelieved."
                )
        if not Decimal(0) <= self.probability <= Decimal(1):
            raise InvariantViolationError(
                f"a predicted probability must lie in [0, 1]; got "
                f"{self.probability}. skill.md 19.4 makes this a PROBABILITY "
                f"rather than a score precisely because Kelly consumes it, and a "
                f"value outside the interval is a sizing error waiting to happen."
            )
        if self.available_ts < self.asof:
            raise InvariantViolationError(
                f"this outcome claims to have been knowable at "
                f"{self.available_ts.isoformat()}, before the prediction that "
                f"anticipated it was made at {self.asof.isoformat()}. A "
                f"resolution written back against the prediction's own timestamp "
                f"reads perfectly and is look-ahead (architecture.md 5.2)."
            )

    @property
    def outcome(self) -> Decimal:
        """Return the realised outcome as ``1`` or ``0``.

        Returns:
            The indicator the Brier score is computed against.
        """
        return Decimal(1) if self.realised else Decimal(0)


@dataclass(frozen=True, slots=True)
class EvaluationWindow:
    """The period a measurement was taken over.

    `skill.md` §13's standards line applied to a calibration curve: a curve from
    40 observations over a week and one from 40,000 over three years are
    different claims, and a figure quoted without its window is not comparable to
    another one.

    Attributes:
        start: The earliest prediction instant in the sample.
        end: The latest.

    Raises:
        InvariantViolationError: If a timestamp is not UTC or the window runs
            backwards.
    """

    start: Timestamp
    end: Timestamp

    def __post_init__(self) -> None:
        """Validate the window.

        Raises:
            InvariantViolationError: If it runs backwards or is not UTC.
        """
        require_utc(self.start, "start")
        require_utc(self.end, "end")
        if self.end < self.start:
            raise InvariantViolationError(
                f"an evaluation window cannot end ({self.end.isoformat()}) "
                f"before it starts ({self.start.isoformat()})."
            )

    def rendered(self) -> str:
        """Return the window as text, for a report.

        Returns:
            The ISO-8601 span.
        """
        return f"{self.start.isoformat()}/{self.end.isoformat()}"


def window_over(records: tuple[ResolvedPrediction, ...]) -> EvaluationWindow:
    """Return the period a set of records covers.

    **Derived, never supplied.** A window a caller could state independently of
    its records is one that can be wrong, and it is the field a reader uses to
    decide how much the figure is worth.

    Args:
        records: The resolved predictions.

    Returns:
        The span from the earliest prediction instant to the latest.

    Raises:
        InvariantViolationError: If there are no records.
    """
    if not records:
        raise InvariantViolationError(
            "no records, so there is no period to report. A measurement over an "
            "empty sample is not a well-calibrated one; it is an absent one."
        )
    instants = sorted(record.asof for record in records)
    return EvaluationWindow(start=instants[0], end=instants[-1])


def resolved_at(frame: pl.DataFrame, asof: Timestamp) -> tuple[ResolvedPrediction, ...]:
    """Read the resolved predictions whose outcomes were knowable at an instant.

    The same ``qrp/knowability``-backed shape
    :func:`qrp.evaluation.retirement.observed_at` uses, and for the same reason:
    contract 9 cuts this plane off from ``qrp.data``, and ADR-0013 Option B put
    the guard where every layer can reach it.

    **Both modes are load-bearing.**
    :func:`~qrp.knowability.require_knowable_at_write` is fail-closed — a row
    whose knowability cannot be established can never be filtered correctly
    afterwards. :func:`~qrp.knowability.filter_to_knowable` drops outcomes that
    surfaced *after* the evaluation instant, which is what stops a calibration
    figure being computed from resolutions nobody had.

    Args:
        frame: The records, carrying :data:`RECORD_COLUMNS` and ``available_ts``.
        asof: The evaluation instant. Mandatory; there is no default on this
            path, as there is none anywhere the guard is used.

    Returns:
        One record per knowable row, sorted by prediction key so two reads over
        the same state produce the identical order.

    Raises:
        InvariantViolationError: If a column is missing, if the guard refuses
            the frame, or if nothing in it was knowable at ``asof``.
    """
    require_utc(asof, "asof")
    missing = sorted(set(RECORD_COLUMNS) - set(frame.columns))
    if missing:
        raise InvariantViolationError(
            f"the record frame is missing {missing}. A prediction cannot be "
            f"scored against an outcome the frame does not carry."
        )
    require_knowable_at_write(frame)
    knowable = filter_to_knowable(frame, asof)
    if not knowable.height:
        raise InvariantViolationError(
            f"no outcome in this frame was knowable at {asof.isoformat()}, so "
            f"every measurement over it would rest on nothing -- which reads "
            f"exactly like a measurement over a well-behaved sample. A pass with "
            f"nothing to read should say so."
        )
    return tuple(
        ResolvedPrediction(
            prediction_key=str(row["prediction_key"]),
            strategy_key=str(row["strategy_key"]),
            probability=Decimal(str(row["probability"])),
            realised=bool(row["realised"]),
            asof=row["asof"],
            available_ts=row[AVAILABLE_TS_COLUMN],
        )
        for row in knowable.sort("prediction_key").iter_rows(named=True)
    )
