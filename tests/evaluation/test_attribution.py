"""Outcomes read against predictions — and a vertical close is not an error.

This file sits where both planes are visible. ``qrp.evaluation`` cannot import
``qrp.ml`` (contract 9) and ``qrp.ml`` cannot import ``qrp.evaluation``
(contract 5's layering), so the proof that M12.A's real
:class:`~qrp.ml.labelling.TripleBarrierLabel` satisfies
:class:`~qrp.evaluation.attribution.BarrierOutcomeLike` has to be made from
outside both — the seam M12.A U2 used for ``RetirementCriteria``.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Final

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.evaluation.attribution import (
    ABSENT_EVENT_LABEL,
    NO_VIEW,
    BarrierOutcomeLike,
    DirectionVerdict,
    OutcomeAttribution,
    OutcomeSummary,
    attribute,
)
from qrp.evaluation.records import ResolvedPrediction, window_over
from qrp.ml.labelling import BarrierTouched, LabelSpan, TripleBarrierLabel

MADE_AT: Final = datetime(2026, 1, 1, tzinfo=UTC)


def label(
    touched: BarrierTouched,
    *,
    realised_return: str = "0.06",
    bars: int = 3,
) -> TripleBarrierLabel:
    """Return a real M12.A triple-barrier label.

    Args:
        touched: Which barrier closed it.
        realised_return: The move to the touch.
        bars: How many bars until the touch.

    Returns:
        The label.
    """
    signs = {
        BarrierTouched.PROFIT_TAKING: 1,
        BarrierTouched.STOP_LOSS: -1,
        BarrierTouched.VERTICAL: 0,
    }
    touch = MADE_AT + timedelta(days=bars)
    return TripleBarrierLabel(
        span=LabelSpan(start=0, end=bars),
        touched=touched,
        label=signs[touched],
        realised_return=Decimal(realised_return),
        touch_ts=touch,
        available_ts=touch,
    )


def record(
    key: str, probability: str, *, realised: bool = True, strategy: str = "momentum-1"
) -> ResolvedPrediction:
    """Return one resolved prediction.

    Args:
        key: The prediction key.
        probability: The forecast.
        realised: The binary outcome.
        strategy: Which strategy emitted it.

    Returns:
        The record.
    """
    return ResolvedPrediction(
        prediction_key=key,
        strategy_key=strategy,
        probability=Decimal(probability),
        realised=realised,
        asof=MADE_AT,
        available_ts=MADE_AT + timedelta(days=3),
    )


# --------------------------------------------------------------------------
# The label arrives structurally
# --------------------------------------------------------------------------


def test_m12_as_label_satisfies_the_protocol() -> None:
    """The seam, proved from outside both planes.

    ``mypy --strict`` checks it statically because the annotation below is the
    Protocol; the runtime check catches a field renamed without the annotation
    following.
    """
    outcome: BarrierOutcomeLike = label(BarrierTouched.PROFIT_TAKING)

    assert isinstance(outcome, BarrierOutcomeLike)
    assert outcome.touched == "PROFIT_TAKING"
    assert outcome.label == 1
    assert outcome.bars_to_touch == 3
    assert outcome.realised_return == Decimal("0.06")


def test_the_vertical_barrier_is_the_only_one_that_maps_to_the_absent_label() -> None:
    """What keeps the two readings of one fact together.

    Attribution keys off ``label == 0`` because the number is the meaning and
    the barrier's name is the spelling — and contract 9 puts the enum out of
    reach anyway. This asserts, from outside both planes, that the two agree.
    """
    signs = {member: label(member).label for member in BarrierTouched}

    assert [
        member for member, value in signs.items() if value == ABSENT_EVENT_LABEL
    ] == [BarrierTouched.VERTICAL]


def test_the_attribution_package_cannot_import_the_labelling_one() -> None:
    """Contract 9, restated where a reader asks why a Protocol was used."""
    import ast
    from pathlib import Path

    package = Path(__file__).resolve().parents[2] / "qrp" / "evaluation"
    for path in sorted(package.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module is not None:
                assert not node.module.startswith("qrp.ml"), path.name


# --------------------------------------------------------------------------
# Direction
# --------------------------------------------------------------------------


def test_a_leaning_forecast_that_was_right_is_correct() -> None:
    """Both ways round: a right long and a right short are both CORRECT."""
    summary = attribute(
        (record("up", "0.8"), record("down", "0.2", realised=False)),
        {
            "up": label(BarrierTouched.PROFIT_TAKING),
            "down": label(BarrierTouched.STOP_LOSS, realised_return="-0.05"),
        },
    )
    verdicts = {item.prediction_key: item.verdict for item in summary.attributions}

    assert verdicts["up"] is DirectionVerdict.CORRECT
    assert verdicts["down"] is DirectionVerdict.CORRECT


def test_a_leaning_forecast_that_was_wrong_is_incorrect() -> None:
    """Sorted by prediction key, so the order above is alphabetical not semantic."""
    summary = attribute(
        (record("a", "0.2"),), {"a": label(BarrierTouched.PROFIT_TAKING)}
    )

    assert summary.attributions[0].verdict is DirectionVerdict.INCORRECT


def test_a_vertical_close_is_an_absent_event_not_an_error() -> None:
    """The load-bearing distinction, and M12.A U1's reason for existing.

    Scoring a vertical close as wrong grades a forecaster on noise, which is the
    same mistake as labelling one by its sign.
    """
    summary = attribute(
        (record("a", "0.9"),),
        {"a": label(BarrierTouched.VERTICAL, realised_return="0.004")},
    )

    assert summary.attributions[0].verdict is DirectionVerdict.NO_EVENT
    assert not summary.attributions[0].decided
    assert summary.absent_events == 1


def test_a_forecast_of_exactly_one_half_claims_no_direction() -> None:
    """An abstention is not a weak long, and grading it credits a view nobody took."""
    summary = attribute(
        (record("a", "0.5"),), {"a": label(BarrierTouched.PROFIT_TAKING)}
    )

    assert summary.attributions[0].verdict is DirectionVerdict.NO_VIEW
    assert summary.attributions[0].conviction == Decimal(0)
    assert summary.abstentions == 1


def test_an_absent_event_outranks_an_abstention() -> None:
    """Doubly untested, and the absence is the more informative of the two."""
    summary = attribute(
        (record("a", "0.5"),),
        {"a": label(BarrierTouched.VERTICAL, realised_return="0")},
    )

    assert summary.attributions[0].verdict is DirectionVerdict.NO_EVENT


def test_conviction_scales_the_distance_from_an_abstention() -> None:
    """A wrong call at 0.51 and one at 0.99 are different failures."""
    summary = attribute(
        (record("weak", "0.51"), record("strong", "0.99")),
        {
            "weak": label(BarrierTouched.PROFIT_TAKING),
            "strong": label(BarrierTouched.PROFIT_TAKING),
        },
    )
    convictions = {
        item.prediction_key: item.conviction for item in summary.attributions
    }

    assert convictions["weak"] == Decimal("0.02")
    assert convictions["strong"] == Decimal("0.98")


def test_the_no_view_constant_is_the_midpoint() -> None:
    """Stated once, so a comparison and a scaling cannot drift apart."""
    assert Decimal(1) / 2 == NO_VIEW


# --------------------------------------------------------------------------
# The summary, and what does not travel alone
# --------------------------------------------------------------------------


def summary_of(
    pairs: tuple[tuple[str, str, BarrierTouched, str], ...],
) -> OutcomeSummary:
    """Build a summary from ``(key, probability, barrier, return)`` tuples.

    Args:
        pairs: The predictions and their outcomes.

    Returns:
        The summary.
    """
    signs = {
        BarrierTouched.PROFIT_TAKING: True,
        BarrierTouched.STOP_LOSS: False,
        BarrierTouched.VERTICAL: True,
    }
    records = tuple(
        record(key, probability, realised=signs[barrier])
        for key, probability, barrier, _ in pairs
    )
    outcomes = {
        key: label(barrier, realised_return=value) for key, _, barrier, value in pairs
    }
    return attribute(records, outcomes)


def test_the_hit_rate_is_computed_over_decided_events_only() -> None:
    """Three correct, one wrong, and two that were never decided."""
    summary = summary_of(
        (
            ("a", "0.9", BarrierTouched.PROFIT_TAKING, "0.06"),
            ("b", "0.9", BarrierTouched.PROFIT_TAKING, "0.06"),
            ("c", "0.9", BarrierTouched.PROFIT_TAKING, "0.06"),
            ("d", "0.1", BarrierTouched.PROFIT_TAKING, "0.06"),
            ("e", "0.9", BarrierTouched.VERTICAL, "0.001"),
            ("f", "0.5", BarrierTouched.PROFIT_TAKING, "0.06"),
        )
    )

    assert summary.observations == 6
    assert len(summary.decided) == 4
    assert summary.hit_rate == Decimal(3) / 4
    assert summary.absent_events == 1
    assert summary.abstentions == 1


def test_an_absent_event_is_neither_numerator_nor_denominator() -> None:
    """Measured: adding one leaves the hit rate untouched."""
    without = summary_of(
        (
            ("a", "0.9", BarrierTouched.PROFIT_TAKING, "0.06"),
            ("b", "0.1", BarrierTouched.PROFIT_TAKING, "0.06"),
        )
    )
    with_absence = summary_of(
        (
            ("a", "0.9", BarrierTouched.PROFIT_TAKING, "0.06"),
            ("b", "0.1", BarrierTouched.PROFIT_TAKING, "0.06"),
            ("c", "0.9", BarrierTouched.VERTICAL, "0.001"),
        )
    )

    assert without.hit_rate == with_absence.hit_rate == Decimal(1) / 2
    assert with_absence.absent_events == 1


def test_a_hit_rate_over_nothing_decided_is_zero_and_says_so() -> None:
    """Zero means no call was tested, and ``decided`` is what distinguishes it."""
    summary = summary_of((("a", "0.9", BarrierTouched.VERTICAL, "0.001"),))

    assert summary.hit_rate == Decimal(0)
    assert summary.decided == ()
    assert summary.absent_events == 1


def test_the_mean_realised_return_travels_beside_the_hit_rate() -> None:
    """`skill.md` §13: a win rate is meaningless without a payoff ratio.

    Right three times for a penny and wrong once for a pound: an excellent hit
    rate over a losing book, and the mean return is what says so.
    """
    summary = summary_of(
        (
            ("a", "0.9", BarrierTouched.PROFIT_TAKING, "0.01"),
            ("b", "0.9", BarrierTouched.PROFIT_TAKING, "0.01"),
            ("c", "0.9", BarrierTouched.PROFIT_TAKING, "0.01"),
            ("d", "0.1", BarrierTouched.PROFIT_TAKING, "-0.30"),
        )
    )

    assert summary.hit_rate == Decimal(3) / 4
    assert summary.mean_realised_return < Decimal(0)


def test_the_mean_return_includes_absent_events() -> None:
    """A position held to a vertical barrier still made or lost something."""
    summary = summary_of(
        (
            ("a", "0.9", BarrierTouched.PROFIT_TAKING, "0.10"),
            ("b", "0.9", BarrierTouched.VERTICAL, "-0.02"),
        )
    )

    assert summary.mean_realised_return == Decimal("0.04")


def test_the_mean_time_to_resolution_is_reported() -> None:
    """§21.1's timing question, in bars."""
    records = (record("a", "0.9"), record("b", "0.9"))
    outcomes = {
        "a": label(BarrierTouched.PROFIT_TAKING, bars=2),
        "b": label(BarrierTouched.PROFIT_TAKING, bars=8),
    }

    assert attribute(records, outcomes).mean_bars_to_touch == Decimal(5)


def test_attributions_are_sorted_by_prediction_key() -> None:
    """Two reads over the same state produce the identical order — P8.1d."""
    records = tuple(record(key, "0.9") for key in ("zulu", "alpha", "mike"))
    outcomes = {
        item.prediction_key: label(BarrierTouched.PROFIT_TAKING) for item in records
    }

    summary = attribute(records, outcomes)

    assert [item.prediction_key for item in summary.attributions] == [
        "alpha",
        "mike",
        "zulu",
    ]


def test_the_summary_carries_its_window() -> None:
    """A figure without its period is not comparable to another one."""
    records = (record("a", "0.9"),)

    summary = attribute(records, {"a": label(BarrierTouched.PROFIT_TAKING)})

    assert summary.window == window_over(records)


# --------------------------------------------------------------------------
# Refusals
# --------------------------------------------------------------------------


def test_a_prediction_with_no_outcome_is_refused() -> None:
    """Attributing the resolved ones reports on a self-selected subsample."""
    with pytest.raises(InvariantViolationError, match="no labelled outcome"):
        attribute(
            (record("a", "0.9"), record("b", "0.9")),
            {"a": label(BarrierTouched.PROFIT_TAKING)},
        )


def test_a_contradicting_binary_outcome_is_refused() -> None:
    """Two accounts of one event, and the join is where they have to agree.

    A calibration figure computed from the first would disagree with an
    attribution computed from the second, with nothing anywhere saying so.
    """
    with pytest.raises(InvariantViolationError, match="one fact written twice"):
        attribute(
            (record("a", "0.9", realised=False),),
            {"a": label(BarrierTouched.PROFIT_TAKING)},
        )


def test_the_agreement_check_does_not_fire_on_an_absent_event() -> None:
    """The binary outcome carries no information when nothing happened.

    Without this the check would refuse every vertical close, which is the
    over-strict twin of not checking at all.
    """
    summary = attribute(
        (record("a", "0.9", realised=False),),
        {"a": label(BarrierTouched.VERTICAL, realised_return="0.001")},
    )

    assert summary.attributions[0].verdict is DirectionVerdict.NO_EVENT


def test_an_empty_sample_is_refused() -> None:
    """No misses reads exactly like a forecaster that never missed."""
    with pytest.raises(InvariantViolationError, match="no resolved predictions"):
        attribute((), {})


def test_a_summary_over_no_attributions_is_refused() -> None:
    """The guard is on the type too."""
    with pytest.raises(InvariantViolationError, match="no misses"):
        OutcomeSummary(attributions=(), window=window_over((record("a", "0.9"),)))


def test_an_impossible_conviction_is_refused() -> None:
    """The guard is on the type, so no other producer can bypass it."""
    with pytest.raises(InvariantViolationError, match=r"lie in \[0, 1\]"):
        OutcomeAttribution(
            prediction_key="a",
            strategy_key="s",
            probability=Decimal("0.9"),
            conviction=Decimal("1.4"),
            touched="PROFIT_TAKING",
            label=1,
            realised_return=Decimal("0.06"),
            bars_to_touch=3,
            verdict=DirectionVerdict.CORRECT,
        )


def test_the_attribution_is_deterministic() -> None:
    """Same inputs, same summary, twice."""
    records = (record("a", "0.9"), record("b", "0.2", realised=False))
    outcomes = {
        "a": label(BarrierTouched.PROFIT_TAKING),
        "b": label(BarrierTouched.STOP_LOSS, realised_return="-0.05"),
    }

    assert attribute(records, outcomes) == attribute(records, outcomes)
