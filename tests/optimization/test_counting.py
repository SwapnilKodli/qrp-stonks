"""Counting every fit a baseline search performed, through the one ledger.

The thing the converter unblocked. `qrp/ml/baselines.py` shipped every selection
with an :class:`~qrp.ml.baselines.UncountedSearch` mark and the mark was honest:
nothing turned predictions into an event-driven run, so no fit could reach
`TrialLedger.evaluate`. These tests assert the chain now closes, and that it
closes at the **number of fits** rather than the number of selected models —
`skill.md` §18's anti-pattern is counting the final experiment and ignoring the
search that found it.
"""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Final

import pytest

from qrp.backtesting.conversion import BarWindow, Prediction
from qrp.core.exceptions import InvariantViolationError
from qrp.core.money import Currency, Money
from qrp.ml.baselines import (
    BaselineFamily,
    FoldScore,
    Selection,
    UncountedSearch,
    fit,
)
from qrp.optimization.counting import (
    CountedSearch,
    configuration_name,
    count_baseline_search,
)
from qrp.optimization.trials import GENESIS_DIGEST, TrialLedger

CAPITAL: Final = Money.of("1000000", Currency("USD"))
BAR: Final = BarWindow(open_ts=1_000, close_ts=2_000, available_ts=2_000)
NAMES: Final = ("momentum", "value")


def predictions_for(configuration: str) -> tuple[Prediction, ...]:
    """Build a distinct, knowable prediction set for one configuration.

    The instrument carries the configuration's own hash so two configurations
    never produce the same events — which would otherwise trip the converter's
    collapse refusal and mask a real counting bug as a conversion one.

    Args:
        configuration: The configuration name.

    Returns:
        Three predictions.
    """
    # A CONTENT DIGEST, not `hash()`. Python randomises string hashing per
    # process unless PYTHONHASHSEED is pinned, which would make this fixture a
    # per-process variable in a milestone whose whole point is that conversion
    # is deterministic. It would not have failed; it would have varied silently.
    tag = hashlib.sha256(configuration.encode("utf-8")).hexdigest()[:8]
    return tuple(
        Prediction(
            bar=BAR,
            feature_available_ts=2_000,
            available_ts=2_100 + index,
            instrument=f"C{tag}_{index}",
            side="BUY",
            quantity="100",
            price=f"{50 + index}.00",
            depth="1000",
            queue_ahead="0",
            volatility="0.02",
            market_volume="100000",
            financed_days="1",
            realised_return="0.0100",
        )
        for index in range(3)
    )


def a_selection(candidates: int = 2, folds: int = 3) -> Selection:
    """Build a selection with a known number of fold scores.

    Args:
        candidates: Distinct (strength, ratio) pairs.
        folds: Folds each candidate was scored on.

    Returns:
        The selection.
    """
    scores = tuple(
        FoldScore(
            fold=fold,
            strength=Decimal(str(candidate + 1)),
            l1_ratio=Decimal("0.5"),
            score=Decimal("0.01"),
            test_observations=10,
        )
        for candidate in range(candidates)
        for fold in range(folds)
    )
    chosen = fit(
        family=BaselineFamily.RIDGE,
        features=[[Decimal("1"), Decimal("2")], [Decimal("2"), Decimal("1")]],
        labels=[Decimal("1"), Decimal("2")],
        feature_names=NAMES,
        strength=Decimal("1"),
        l1_ratio=Decimal("0"),
    )
    return Selection(
        chosen=chosen,
        scores=scores,
        splitter="PurgedKFold",
        folds=folds,
        search=UncountedSearch(
            fits=len(scores) + 1,
            candidates=candidates,
            reason="not yet passed through qrp.optimization.counting",
        ),
    )


# --- SV-4: the count equals the fits, not the selections --------------------


def test_every_configuration_is_counted_not_only_the_selected_one() -> None:
    """`skill.md` §18. A grid of C candidates over F folds is C x F looks.

    Counting one entry for the chosen model would understate the exposure by a
    factor of C x F, in the direction that makes a result look better.
    """
    ledger = TrialLedger()
    selection = a_selection(candidates=2, folds=3)

    assert ledger.head_digest == GENESIS_DIGEST
    before = len(ledger.records)

    counted = count_baseline_search(
        ledger, selection, BaselineFamily.RIDGE, predictions_for, CAPITAL
    )

    after = len(ledger.records)
    assert before == 0
    assert after == 7, "2 candidates x 3 folds + 1 refit"
    assert counted.fits == after
    assert counted.fits == len(selection.scores) + 1
    assert counted.fits != 1, "counting only the selected model is the anti-pattern"


def test_the_ledger_count_matches_the_uncounted_mark_it_replaces() -> None:
    """The mark reported what WOULD have been counted. Now it is."""
    ledger = TrialLedger()
    selection = a_selection(candidates=3, folds=4)

    counted = count_baseline_search(
        ledger, selection, BaselineFamily.LASSO, predictions_for, CAPITAL
    )

    assert counted.fits == selection.search.fits
    assert len(ledger.records) == selection.search.fits


def test_each_fit_is_recorded_under_a_reproducible_name() -> None:
    """A trial nobody can identify cannot be reproduced."""
    ledger = TrialLedger()
    selection = a_selection(candidates=2, folds=2)

    count_baseline_search(
        ledger, selection, BaselineFamily.RIDGE, predictions_for, CAPITAL
    )

    names = [record.configuration for record in ledger.records]
    assert len(set(names)) == len(names), "two fits share a name"
    assert all("strength=" in name and "l1=" in name for name in names)
    assert sum(1 for name in names if name.endswith("stage=refit")) == 1


def test_a_selection_that_evaluated_nothing_is_refused() -> None:
    """A strength selected without evaluating a candidate was chosen, not selected."""
    ledger = TrialLedger()
    empty = a_selection()
    empty = Selection(
        chosen=empty.chosen,
        scores=(),
        splitter=empty.splitter,
        folds=0,
        search=empty.search,
    )

    with pytest.raises(InvariantViolationError, match="nothing to count"):
        count_baseline_search(
            ledger, empty, BaselineFamily.RIDGE, predictions_for, CAPITAL
        )


# --- U2.4: chain integrity --------------------------------------------------


def test_the_ledger_chain_links_every_counted_fit() -> None:
    """Each record's digest chains onto the one before it."""
    ledger = TrialLedger()
    count_baseline_search(
        ledger, a_selection(2, 2), BaselineFamily.RIDGE, predictions_for, CAPITAL
    )

    records = ledger.records
    assert records[0].sequence == 0
    assert [r.sequence for r in records] == list(range(len(records)))
    assert ledger.head_digest == records[-1].digest


def test_counting_twice_appends_rather_than_replaces() -> None:
    """Re-evaluating a point is searching twice, and the ledger says so."""
    ledger = TrialLedger()
    first = count_baseline_search(
        ledger, a_selection(1, 2), BaselineFamily.RIDGE, predictions_for, CAPITAL
    )
    second = count_baseline_search(
        ledger, a_selection(1, 2), BaselineFamily.LASSO, predictions_for, CAPITAL
    )

    assert len(ledger.records) == first.fits + second.fits
    assert second.head_digest != first.head_digest


# --- CountedSearch cannot lie ----------------------------------------------


def test_a_counted_search_holding_no_records_is_refused() -> None:
    """An empty counted search is an uncounted one wearing the other type."""
    with pytest.raises(InvariantViolationError, match="no ledger records"):
        CountedSearch(fits=0, candidates=1, records=(), head_digest=GENESIS_DIGEST)


def test_a_counted_search_whose_count_disagrees_with_its_records_is_refused() -> None:
    """The ledger is what makes the count true, so the two cannot diverge."""
    ledger = TrialLedger()
    counted = count_baseline_search(
        ledger, a_selection(1, 2), BaselineFamily.RIDGE, predictions_for, CAPITAL
    )

    with pytest.raises(InvariantViolationError, match="but holds"):
        CountedSearch(
            fits=counted.fits + 1,
            candidates=counted.candidates,
            records=counted.records,
            head_digest=counted.head_digest,
        )


def test_the_configuration_name_carries_every_distinguishing_field() -> None:
    """Reproducible from the name alone, or the row is not a record of anything."""
    name = configuration_name(BaselineFamily.RIDGE, "1.5", "0.25", "2")

    assert "strength=1.5" in name
    assert "l1=0.25" in name
    assert "stage=2" in name


def test_counting_goes_through_the_provenance_seam() -> None:
    """Every record's events_delivered came from an event-driven run.

    The ledger stamps it from the NetReturnSeries, which only `net_of_cost`
    constructs and which only admits a ReferenceRun. A non-zero value on every
    record is the seam having been traversed.
    """
    ledger = TrialLedger()
    count_baseline_search(
        ledger, a_selection(2, 2), BaselineFamily.RIDGE, predictions_for, CAPITAL
    )

    assert all(record.events_delivered > 0 for record in ledger.records)
