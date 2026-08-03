"""The dissemination model, tested at every boundary.

This is the milestone's reason for existing. Using `filingDate` or `reportDate`
as `available_ts` produces an artifact that is well-formed, correctly typed, and
silently early — it passes every other test in the repository and quietly leaks
the future into every backtest that reads it.

So the boundaries are tested to the second, and both sides of every branch.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.intelligence.filings import (
    EASTERN,
    DisseminationRule,
    derive_available_ts,
    derive_dissemination,
    is_business_day,
    is_ownership_form,
    next_business_day,
    observed_federal_holidays,
)


def eastern(
    year: int, month: int, day: int, hour: int, minute: int = 0, second: int = 0
) -> datetime:
    """Build an acceptance instant stated in Eastern Time, returned as UTC.

    Acceptance is *expressed* in ET because that is the clock the 17:30 cutoff
    lives on; it is *carried* in UTC because that is the platform's single event
    clock.

    Args:
        year: Calendar year.
        month: Month.
        day: Day.
        hour: Eastern-time hour.
        minute: Eastern-time minute.
        second: Eastern-time second.

    Returns:
        The instant in UTC.
    """
    return datetime(year, month, day, hour, minute, second, tzinfo=EASTERN).astimezone(
        UTC
    )


def in_eastern(moment: datetime) -> datetime:
    """Render a UTC instant in Eastern Time for assertion.

    Args:
        moment: A UTC instant.

    Returns:
        The same instant in ET.
    """
    return moment.astimezone(EASTERN)


# --- the 17:30 cutoff, to the second ----------------------------------------


def test_one_second_before_the_cutoff_is_same_day() -> None:
    """17:29:59 ET on a business day is disseminated that day."""
    acceptance = eastern(2026, 2, 13, 17, 29, 59)

    result = derive_dissemination(acceptance, "10-K")

    assert result.rule is DisseminationRule.SAME_DAY
    assert result.available_ts == acceptance


def test_exactly_at_the_cutoff_is_same_day() -> None:
    """17:30:00 ET is *at or before* the cutoff, so it is still same-day.

    The boundary is inclusive. An exclusive reading would hold back a filing
    accepted on the second, which is a real and testable difference.
    """
    acceptance = eastern(2026, 2, 13, 17, 30, 0)

    result = derive_dissemination(acceptance, "10-K")

    assert result.rule is DisseminationRule.SAME_DAY
    assert result.available_ts == acceptance


def test_one_second_after_the_cutoff_rolls_to_the_next_business_day() -> None:
    """17:30:01 ET is held to the next business day's 06:00 ET release.

    Friday 13 February 2026 rolls to **Tuesday 17 February**, not Monday:
    Monday 16 February is Washington's Birthday. The weekend roll and the holiday
    roll compose, and this asserts they do.
    """
    acceptance = eastern(2026, 2, 13, 17, 30, 1)

    result = derive_dissemination(acceptance, "10-K")

    assert result.rule is DisseminationRule.NEXT_BUSINESS_DAY
    assert in_eastern(result.available_ts) == eastern(2026, 2, 17, 6).astimezone(
        EASTERN
    )
    assert result.available_ts > acceptance


def test_the_cutoff_decision_uses_eastern_not_utc() -> None:
    """A UTC hour that looks late is judged on its Eastern-time value.

    22:00 UTC in February is 17:00 ET — before the cutoff. A model that compared
    the UTC hour against 17:30 would hold this filing back by a business day and
    nothing downstream would notice.
    """
    acceptance = datetime(2026, 2, 13, 22, 0, tzinfo=UTC)

    result = derive_dissemination(acceptance, "10-K")

    assert in_eastern(acceptance).hour == 17
    assert result.rule is DisseminationRule.SAME_DAY


# --- the ownership exception ------------------------------------------------


@pytest.mark.parametrize("form", ["3", "4", "5", "4/A", "3/A", "5/A"])
def test_ownership_forms_disseminate_until_22_00(form: str) -> None:
    """Forms 3, 4 and 5 carry the documented extended cutoff.

    Args:
        form: The ownership form under test.
    """
    acceptance = eastern(2026, 2, 13, 19, 0)

    result = derive_dissemination(acceptance, form)

    assert result.rule is DisseminationRule.SAME_DAY_OWNERSHIP
    assert result.available_ts == acceptance


def test_an_ownership_form_after_22_00_still_rolls() -> None:
    """The exception is an extension, not an exemption."""
    result = derive_dissemination(eastern(2026, 2, 13, 22, 0, 1), "4")

    assert result.rule is DisseminationRule.NEXT_BUSINESS_DAY


def test_an_ownership_form_exactly_at_22_00_is_same_day() -> None:
    """The extended boundary is inclusive too."""
    result = derive_dissemination(eastern(2026, 2, 13, 22, 0, 0), "4")

    assert result.rule is DisseminationRule.SAME_DAY_OWNERSHIP


def test_an_ordinary_form_at_19_00_does_not_get_the_exception() -> None:
    """The extension is specific to ownership forms."""
    result = derive_dissemination(eastern(2026, 2, 13, 19, 0), "10-K")

    assert result.rule is DisseminationRule.NEXT_BUSINESS_DAY


@pytest.mark.parametrize(
    ("form", "ownership"),
    [
        ("4", True),
        ("4/A", True),
        (" 4 ", True),
        ("10-K", False),
        ("8-K", False),
        ("S-1", False),
        ("40-F", False),
        ("", False),
    ],
)
def test_ownership_classification(form: str, ownership: bool) -> None:
    """Form classification is exact, not a prefix match.

    ``40-F`` starts with a 4 and is not an ownership form. A ``startswith``
    implementation would give it a 22:00 cutoff and release it four and a half
    hours early.

    Args:
        form: The form string.
        ownership: Whether it should be classified as ownership.
    """
    assert is_ownership_form(form) is ownership


def test_an_unknown_form_is_treated_as_ordinary() -> None:
    """The conservative reading: the earlier cutoff, so nothing releases early."""
    result = derive_dissemination(eastern(2026, 2, 13, 19, 0), "SOMETHING-NEW")

    assert result.rule is DisseminationRule.NEXT_BUSINESS_DAY


# --- weekends and holidays --------------------------------------------------


def test_a_weekend_acceptance_rolls_to_monday() -> None:
    """EDGAR does not accept on weekends; the function is total anyway."""
    result = derive_dissemination(eastern(2026, 2, 14, 11, 0), "10-K")

    assert result.rule is DisseminationRule.NON_BUSINESS_DAY
    assert in_eastern(result.available_ts).date() == date(2026, 2, 17)


def test_a_holiday_eve_after_the_cutoff_skips_the_holiday() -> None:
    """Thursday before Thanksgiving 2026, after 17:30, lands on the Friday.

    Thanksgiving 2026 is 26 November. A filing accepted Wednesday evening is
    released Friday 27th, not Thursday.
    """
    result = derive_dissemination(eastern(2026, 11, 25, 18, 0), "10-K")

    assert in_eastern(result.available_ts).date() == date(2026, 11, 27)


def test_a_friday_evening_filing_skips_the_weekend() -> None:
    """The ordinary weekend roll, with no holiday involved."""
    result = derive_dissemination(eastern(2026, 3, 6, 18, 0), "10-K")

    assert in_eastern(result.available_ts).date() == date(2026, 3, 9)


def test_new_year_observed_on_the_preceding_friday_is_a_holiday() -> None:
    """1 January 2022 fell on a Saturday, observed Friday 31 December 2021.

    Without the previous-year spill-over, 31 December 2021 would be treated as a
    business day when the government was closed.
    """
    assert date(2021, 12, 31) in observed_federal_holidays(2021)
    assert not is_business_day(date(2021, 12, 31))


def test_juneteenth_is_a_holiday_only_from_2021() -> None:
    """It became federal in 2021; asserting it earlier would be inventing law."""
    assert date(2021, 6, 18) in observed_federal_holidays(2021)  # 19th was a Saturday
    assert date(2019, 6, 19) not in observed_federal_holidays(2019)


def test_a_year_before_the_calendar_window_is_refused() -> None:
    """A plausible-looking answer for 1960 would be fabricated."""
    with pytest.raises(ValueError, match="Monday-holiday act"):
        observed_federal_holidays(1900)


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 1, 1), False),  # New Year's Day, a Thursday
        (date(2026, 1, 19), False),  # MLK Day
        (date(2026, 5, 25), False),  # Memorial Day
        (date(2026, 6, 19), False),  # Juneteenth, a Friday
        (date(2026, 7, 3), False),  # 4 July is a Saturday, observed Friday
        (date(2026, 9, 7), False),  # Labor Day
        (date(2026, 10, 12), False),  # Columbus Day
        (date(2026, 11, 11), False),  # Veterans Day
        (date(2026, 12, 25), False),  # Christmas, a Friday
        (date(2026, 2, 13), True),  # an ordinary Friday
        (date(2026, 2, 14), False),  # a Saturday
    ],
)
def test_business_day_calendar(day: date, expected: bool) -> None:
    """Every federal holiday closes EDGAR; ordinary weekdays do not.

    Args:
        day: The date under test.
        expected: Whether it is a business day.
    """
    assert is_business_day(day) is expected


def test_next_business_day_skips_a_holiday_weekend_run() -> None:
    """Friday before a Monday holiday advances by four days."""
    assert next_business_day(date(2026, 2, 13)) == date(2026, 2, 17)


# --- daylight saving --------------------------------------------------------


def test_the_cutoff_holds_across_the_spring_dst_transition() -> None:
    """8 March 2026 is a Sunday; the following Monday is EDT, not EST.

    A fixed -05:00 offset would be an hour wrong from March to November, which
    straddles the cutoff: a 17:29 EDT filing would be judged as 18:29 and held
    back a day.
    """
    before = derive_dissemination(eastern(2026, 3, 6, 17, 29), "10-K")
    after = derive_dissemination(eastern(2026, 3, 9, 17, 29), "10-K")

    assert before.rule is DisseminationRule.SAME_DAY
    assert after.rule is DisseminationRule.SAME_DAY
    assert in_eastern(after.available_ts).utcoffset() == timedelta(hours=-4)
    assert in_eastern(before.available_ts).utcoffset() == timedelta(hours=-5)


def test_the_next_day_release_is_correct_across_the_autumn_transition() -> None:
    """1 November 2026 ends EDT; a Friday-evening filing releases in EST."""
    result = derive_dissemination(eastern(2026, 10, 30, 18, 0), "10-K")

    released = in_eastern(result.available_ts)

    assert released.date() == date(2026, 11, 2)
    assert released.hour == 6
    assert released.utcoffset() == timedelta(hours=-5)


# --- totality and validation ------------------------------------------------


def test_a_naive_acceptance_is_refused() -> None:
    """A naive instant has no defined position relative to a 17:30 ET cutoff."""
    with pytest.raises(InvariantViolationError):
        derive_dissemination(datetime(2026, 2, 13, 17, 29), "10-K")


def test_derive_available_ts_returns_only_the_instant() -> None:
    """The convenience wrapper agrees with the full result."""
    acceptance = eastern(2026, 2, 13, 12, 0)

    assert derive_available_ts(acceptance, "10-K") == (
        derive_dissemination(acceptance, "10-K").available_ts
    )


def test_the_result_carries_the_eastern_rendering() -> None:
    """A failure message should show the value the rule actually judged."""
    result = derive_dissemination(eastern(2026, 2, 13, 17, 29, 59), "10-K")

    assert result.acceptance_eastern.hour == 17
    assert result.acceptance_eastern.minute == 29


def test_available_ts_is_never_earlier_than_acceptance() -> None:
    """The floor, asserted on the branch most likely to violate it."""
    for hour in range(24):
        acceptance = eastern(2026, 2, 13, hour)
        assert derive_available_ts(acceptance, "10-K") >= acceptance
        assert derive_available_ts(acceptance, "4") >= acceptance
