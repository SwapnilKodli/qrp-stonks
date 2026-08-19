"""The trial counter: derived, chained, and impossible to pass as an integer."""

from __future__ import annotations

import dataclasses
from decimal import Decimal

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp.backtesting.golden import ReferenceRun
from qrp.core.exceptions import InvariantViolationError
from qrp.optimization import (
    GENESIS_DIGEST,
    MIN_TRIALS_FOR_VARIANCE,
    NetReturnSeries,
    TrialLedger,
    TrialRecord,
    TrialUniverse,
    net_of_cost,
    sharpe_ratio,
    trial_digest,
)
from tests.optimization.conftest import CAPITAL, wave


def test_the_universe_has_no_count_field_to_supply() -> None:
    """The structural claim: there is no integer to pass a flattering value in."""
    fields = {field.name for field in dataclasses.fields(TrialUniverse)}

    assert fields == {"trials"}
    assert "count" not in fields
    assert isinstance(TrialUniverse.count, property)


def test_the_ledger_offers_no_way_to_seal_a_subset() -> None:
    """``seal`` takes no arguments, and nothing removes a recorded trial."""
    import inspect

    assert list(inspect.signature(TrialLedger.seal).parameters) == ["self"]
    for name in ("amend", "delete", "truncate", "drop", "reset", "set_count"):
        assert not hasattr(TrialLedger, name)


def test_evaluate_computes_the_sharpe_rather_than_accepting_one(
    ledger: TrialLedger, run: ReferenceRun
) -> None:
    """A caller supplying the ratio could supply a flattering one.

    Args:
        ledger: A ledger with three trials.
        run: The event-driven run.
    """
    import inspect

    parameters = inspect.signature(TrialLedger.evaluate).parameters
    assert list(parameters) == ["self", "configuration", "series"]
    assert parameters["series"].annotation == "NetReturnSeries"

    series = net_of_cost(
        wave(len(run.rows), Decimal("0.004"), Decimal("0.0009"), 0), run, CAPITAL
    )
    record = ledger.evaluate("checked", series)

    assert record.sharpe == sharpe_ratio(series).value


def test_the_count_is_the_number_of_evaluations(ledger: TrialLedger) -> None:
    """Three configurations evaluated, three trials counted.

    Args:
        ledger: A ledger with three trials.
    """
    assert len(ledger) == 3
    assert ledger.seal().count == 3


def test_a_repeated_configuration_is_counted_again(
    ledger: TrialLedger, run: ReferenceRun
) -> None:
    """`skill.md` §18: the second look at a point is not free.

    Args:
        ledger: A ledger with three trials.
        run: The event-driven run.
    """
    series = net_of_cost(
        wave(len(run.rows), Decimal("0.004"), Decimal("0.0009"), 0), run, CAPITAL
    )
    ledger.evaluate("config-0", series)
    ledger.evaluate("config-0", series)

    assert ledger.seal().count == 5


def test_an_empty_study_has_no_universe() -> None:
    """A universe of zero would deflate by nothing, which is the inflation."""
    with pytest.raises(InvariantViolationError, match="at least 1 trial"):
        TrialLedger().seal()


def test_an_unnamed_trial_is_refused(series: NetReturnSeries) -> None:
    """An anonymous trial cannot be reproduced.

    Args:
        series: A net return series.
    """
    with pytest.raises(InvariantViolationError, match="configuration name"):
        TrialLedger().evaluate("   ", series)


def test_the_first_record_chains_onto_the_genesis_digest(
    series: NetReturnSeries,
) -> None:
    """An empty chain is distinguishable from one whose first entry was removed.

    Args:
        series: A net return series.
    """
    book = TrialLedger()

    assert book.head_digest == GENESIS_DIGEST
    record = book.evaluate("first", series)
    assert record.digest != GENESIS_DIGEST
    assert book.head_digest == record.digest


def test_the_digest_is_content_derived_not_process_derived(
    series: NetReturnSeries,
) -> None:
    """Not the built-in ``hash``, whose string seed is randomised per process.

    Args:
        series: A net return series.
    """
    one = TrialLedger()
    two = TrialLedger()
    one.evaluate("same", series)
    two.evaluate("same", series)

    assert one.records[0].digest == two.records[0].digest
    assert one.records[0].digest == trial_digest(
        sequence=0,
        configuration="same",
        sharpe=sharpe_ratio(series).value,
        observations=series.observations,
        events_delivered=series.events_delivered,
        previous_digest=GENESIS_DIGEST,
    )


def test_amending_a_recorded_trial_breaks_the_chain(universe: TrialUniverse) -> None:
    """The detective half: an edited Sharpe no longer hashes to its digest.

    Args:
        universe: A sealed universe of three trials.
    """
    tampered = dataclasses.replace(universe.trials[1], sharpe=Decimal("99"))

    with pytest.raises(InvariantViolationError, match="chain breaks at position 1"):
        TrialUniverse(trials=(universe.trials[0], tampered, universe.trials[2]))


def test_deleting_a_trial_from_the_middle_breaks_the_chain(
    universe: TrialUniverse,
) -> None:
    """Which is the shape an under-count would take if it were not a truncation.

    Args:
        universe: A sealed universe of three trials.
    """
    with pytest.raises(InvariantViolationError, match="chain breaks at position 1"):
        TrialUniverse(trials=(universe.trials[0], universe.trials[2]))


def test_reordering_the_trials_breaks_the_chain(universe: TrialUniverse) -> None:
    """Order is part of the preimage, so it is part of the claim.

    Args:
        universe: A sealed universe of three trials.
    """
    with pytest.raises(InvariantViolationError, match="chain breaks"):
        TrialUniverse(
            trials=(universe.trials[1], universe.trials[0], universe.trials[2])
        )


def test_splicing_two_studies_together_breaks_the_chain(
    universe: TrialUniverse, series: NetReturnSeries
) -> None:
    """A second study's first record does not chain onto the first study's last.

    Args:
        universe: A sealed universe of three trials.
        series: A net return series.
    """
    other = TrialLedger()
    other.evaluate("elsewhere", series)

    with pytest.raises(InvariantViolationError, match="chain breaks at position 3"):
        TrialUniverse(trials=(*universe.trials, other.records[0]))


def test_tail_truncation_is_not_detected_and_that_is_stated(
    universe: TrialUniverse,
) -> None:
    """The stated limit, asserted so it cannot be quietly acquired later.

    A prefix of a valid chain is itself a valid chain. This is written as a test
    rather than left in prose because a future change that appeared to fix it —
    a length field, a terminal digest — would break here and force the claim in
    ``qrp/optimization/trials.py`` to be re-read rather than silently outgrown.

    Args:
        universe: A sealed universe of three trials.
    """
    prefix = TrialUniverse(trials=universe.trials[:2])

    assert prefix.count == 2
    prefix.verify()


def test_a_single_trial_has_no_sharpe_variance(series: NetReturnSeries) -> None:
    """Zero would read as "the search found identical results".

    Args:
        series: A net return series.
    """
    book = TrialLedger()
    book.evaluate("only", series)

    with pytest.raises(
        InvariantViolationError, match=f"at least {MIN_TRIALS_FOR_VARIANCE} trials"
    ):
        _ = book.seal().sharpe_variance


def test_the_sharpe_variance_is_the_dispersion_of_the_search(
    universe: TrialUniverse,
) -> None:
    """It is what makes the deflation depend on how wide the search was.

    Args:
        universe: A sealed universe of three trials.
    """
    values = universe.sharpes
    mean = sum(values, Decimal(0)) / Decimal(len(values))
    expected = sum(((value - mean) ** 2 for value in values), Decimal(0)) / Decimal(
        len(values) - 1
    )

    assert universe.sharpe_variance == expected
    assert universe.sharpe_variance > 0


def test_the_best_trial_is_selected_by_content_not_by_position(
    universe: TrialUniverse,
) -> None:
    """P8.1d's lesson: insertion order is stable in a process, not across them.

    Args:
        universe: A sealed universe of three trials.
    """
    assert universe.best.sharpe == max(universe.sharpes)
    assert universe.best.configuration == "config-0"


def test_the_records_view_cannot_be_written_through(ledger: TrialLedger) -> None:
    """A caller holding the view cannot append, replace or delete.

    Args:
        ledger: A ledger with three trials.
    """
    view = ledger.records

    assert isinstance(view, tuple)
    assert len(view) == len(ledger)


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(count=st.integers(min_value=1, max_value=40))
def test_the_count_always_equals_the_number_of_evaluations(count: int) -> None:
    """Over arbitrary study sizes.

    Args:
        count: How many configurations to evaluate.
    """
    book = TrialLedger()
    for index in range(count):
        book.evaluate(
            f"c{index}",
            NetReturnSeries(
                values=wave(12, Decimal("0.004"), Decimal("0.0009"), index % 5),
                cost_drag=Decimal(0),
                events_delivered=12,
            ),
        )

    sealed = book.seal()

    assert sealed.count == count
    assert len(sealed.trials) == count
    sealed.verify()


def test_a_hand_built_record_with_a_wrong_sequence_is_refused() -> None:
    """Position and recorded sequence must agree, or the chain is not the study."""
    record = TrialRecord(
        sequence=7,
        configuration="fabricated",
        sharpe=Decimal("2"),
        observations=10,
        events_delivered=10,
        digest=trial_digest(
            sequence=7,
            configuration="fabricated",
            sharpe=Decimal("2"),
            observations=10,
            events_delivered=10,
            previous_digest=GENESIS_DIGEST,
        ),
    )

    with pytest.raises(InvariantViolationError, match="chain breaks at position 0"):
        TrialUniverse(trials=(record,))


def test_the_ledger_iterates_in_evaluation_order(ledger: TrialLedger) -> None:
    """Oldest first, which is the order the chain is verified in.

    Args:
        ledger: A ledger with three trials.
    """
    sequences = [record.sequence for record in ledger]

    assert sequences == [0, 1, 2]
    assert list(ledger) == list(ledger.records)
