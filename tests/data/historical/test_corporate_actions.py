"""Corporate actions applied as-of, never destructively.

`ROADMAP.md` M2.1 names "corporate-action look-ahead" as a failure mode, and
destructive adjustment causes it directly: once raw prices have been rewritten,
every historical read sees a split that had not been announced yet.

Storing actions as versioned facts and applying factors at read time removes the
possibility rather than guarding against it.
"""

from __future__ import annotations

from decimal import Decimal
from typing import cast

import pytest
from hypothesis import given
from hypothesis import strategies as st

from qrp.core.exceptions import FloatPrecisionError, InvariantViolationError
from qrp.core.instrument import Instrument, InstrumentId
from qrp.data.historical import (
    NO_ADJUSTMENT,
    ArcticHistoricalStore,
    CorporateAction,
    CorporateActionKind,
    cumulative_factor,
    knowable_actions,
)
from tests.data.historical.conftest import bar, day, frame

FIGI = InstrumentId("BBG000B9XRY4")


def _split(*, ex_day: int, announced_day: int, factor: str) -> CorporateAction:
    """Build a split with distinct ex-date and announcement date.

    Args:
        ex_day: Day the split takes effect.
        announced_day: Day it became knowable.
        factor: Exact price-adjustment factor.

    Returns:
        The action.
    """
    return CorporateAction(
        instrument_id=FIGI,
        kind=CorporateActionKind.SPLIT,
        factor=Decimal(factor),
        event_ts=day(ex_day),
        available_ts=day(announced_day),
        tx_ts=day(announced_day),
    )


# --- the look-ahead guard ---------------------------------------------------


def test_action_announced_after_asof_is_not_knowable() -> None:
    """An action announced later is invisible to an earlier read."""
    action = _split(ex_day=3, announced_day=8, factor="0.5")

    assert knowable_actions([action], day(5)) == ()
    assert knowable_actions([action], day(8)) == (action,)


def test_unannounced_action_does_not_adjust_a_price(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """The look-ahead test, end to end.

    The split has an ex-date of day 3 but was not announced until day 8. A read
    as-of day 5 must return the unadjusted price: on day 5 nobody knew.
    """
    store.write_prices(
        instrument, frame([bar(event_day=1, available_day=1, close=10.0)])
    )
    store.write_corporate_actions([_split(ex_day=3, announced_day=8, factor="0.5")])

    assert store.read(instrument, day(5), adjusted=True)["close"].to_list() == [10.0]
    assert store.read(instrument, day(10), adjusted=True)["close"].to_list() == [5.0]


def test_raw_prices_are_never_rewritten(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """Adjustment is a read-time transformation; the stored series is untouched.

    This is what lets an old backtest be re-run: the raw series it saw then is
    still the raw series now, however many actions have happened since.
    """
    store.write_prices(
        instrument, frame([bar(event_day=1, available_day=1, close=10.0)])
    )
    store.write_corporate_actions([_split(ex_day=3, announced_day=4, factor="0.5")])

    adjusted = store.read(instrument, day(10), adjusted=True)["close"].to_list()
    unadjusted = store.read(instrument, day(10), adjusted=False)["close"].to_list()

    assert adjusted == [5.0]
    assert unadjusted == [10.0]


def test_an_action_before_the_bar_does_not_adjust_it() -> None:
    """A bar that traded after the ex-date already reflects the split."""
    action = _split(ex_day=1, announced_day=1, factor="0.5")

    assert cumulative_factor([action], day(10), day(5)) == NO_ADJUSTMENT


def test_an_action_after_the_bar_adjusts_it() -> None:
    """A bar that traded before the ex-date is restated onto today's basis."""
    action = _split(ex_day=5, announced_day=5, factor="0.5")

    assert cumulative_factor([action], day(10), day(1)) == Decimal("0.5")


# --- factor arithmetic ------------------------------------------------------


def test_factors_compound_exactly() -> None:
    """Two splits multiply, and the product is exact.

    Exactness matters because a factor multiplies through an entire price history;
    a binary representation error would compound across every bar.
    """
    actions = [
        _split(ex_day=5, announced_day=5, factor="0.5"),
        _split(ex_day=6, announced_day=6, factor="0.1"),
    ]

    assert cumulative_factor(actions, day(10), day(1)) == Decimal("0.05")


@given(
    first=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("10"), places=4),
    second=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("10"), places=4),
)
def test_factor_composition_is_order_independent(
    first: Decimal, second: Decimal
) -> None:
    """Compounding is associative, so ordering cannot change an adjusted price."""
    forward = [
        _split(ex_day=5, announced_day=5, factor=str(first)),
        _split(ex_day=6, announced_day=6, factor=str(second)),
    ]
    reverse = [
        _split(ex_day=5, announced_day=5, factor=str(second)),
        _split(ex_day=6, announced_day=6, factor=str(first)),
    ]

    assert cumulative_factor(forward, day(10), day(1)) == cumulative_factor(
        reverse, day(10), day(1)
    )


def test_no_actions_means_no_adjustment() -> None:
    """The identity case returns exactly one."""
    assert cumulative_factor([], day(10), day(1)) == NO_ADJUSTMENT


# --- invariants -------------------------------------------------------------


def test_float_factor_is_rejected() -> None:
    """Factors are exact decimals; a float would compound representation error."""
    with pytest.raises(FloatPrecisionError):
        CorporateAction(
            instrument_id=FIGI,
            kind=CorporateActionKind.SPLIT,
            factor=cast("Decimal", 0.5),
            event_ts=day(1),
            available_ts=day(1),
            tx_ts=day(1),
        )


@pytest.mark.parametrize("factor", [Decimal(0), Decimal(-1)])
def test_non_positive_factor_is_rejected(factor: Decimal) -> None:
    """A zero or negative factor has no meaning as a price multiplier."""
    with pytest.raises(InvariantViolationError):
        CorporateAction(
            instrument_id=FIGI,
            kind=CorporateActionKind.SPLIT,
            factor=factor,
            event_ts=day(1),
            available_ts=day(1),
            tx_ts=day(1),
        )


def test_an_action_announced_before_its_ex_date_is_valid() -> None:
    """Announcement precedes the ex-date, and that is the normal case.

    A split is published weeks ahead. Applying the observation invariant
    (``available_ts >= event_ts``) here would refuse every correctly-announced
    corporate action — the price path keeps that check; announcements do not.

    Knowability is unaffected: the action becomes usable on its announcement day,
    not its ex-date.
    """
    announced_ahead = _split(ex_day=10, announced_day=1, factor="0.5")

    assert announced_ahead.available_ts < announced_ahead.event_ts
    assert knowable_actions([announced_ahead], day(5)) == (announced_ahead,)
    assert knowable_actions([announced_ahead], day(0)) == ()


def test_actions_for_one_instrument_only(
    store: ArcticHistoricalStore,
) -> None:
    """Actions are stored per instrument; a mixed batch is a caller error."""
    with pytest.raises(InvariantViolationError, match="per instrument"):
        store.write_corporate_actions(
            [
                _split(ex_day=1, announced_day=1, factor="0.5"),
                CorporateAction(
                    instrument_id=InstrumentId("BBG000OTHER0"),
                    kind=CorporateActionKind.SPLIT,
                    factor=Decimal("0.5"),
                    event_ts=day(1),
                    available_ts=day(1),
                    tx_ts=day(1),
                ),
            ]
        )


def test_store_returns_only_knowable_actions(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """The port's action read applies the knowability predicate too."""
    store.write_corporate_actions(
        [
            _split(ex_day=3, announced_day=2, factor="0.5"),
            _split(ex_day=9, announced_day=8, factor="0.25"),
        ]
    )

    assert len(store.corporate_actions_asof(instrument, day(5))) == 1
    assert len(store.corporate_actions_asof(instrument, day(10))) == 2


def test_volume_is_not_scaled_by_a_price_factor(
    store: ArcticHistoricalStore, instrument: Instrument
) -> None:
    """A split multiplies share count, so volume does not scale like a price."""
    rows = frame([bar(event_day=1, available_day=1, close=10.0)]).with_columns(
        volume=100.0
    )
    store.write_prices(instrument, rows)
    store.write_corporate_actions([_split(ex_day=3, announced_day=3, factor="0.5")])

    adjusted = store.read(instrument, day(10), adjusted=True)

    assert adjusted["close"].to_list() == [5.0]
    assert adjusted["volume"].to_list() == [100.0]
