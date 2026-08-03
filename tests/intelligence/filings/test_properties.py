"""Properties the dissemination model must satisfy for every input.

The boundary tests check the instants an author thought of. These are universally
quantified, and the first one is the property the whole module exists to
guarantee: **a filing is never knowable before EDGAR accepted it.** A model that
got that wrong for one form type or one hour of the year would produce look-ahead
that no example-based test would find.

Hypothesis is pinned ``derandomize`` in `tests/conftest.py`, so a counterexample
reproduces from the same inputs and can be bisected.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from hypothesis import given
from hypothesis import strategies as st

from qrp.intelligence.filings import (
    EASTERN,
    NEXT_DAY_RELEASE,
    OWNERSHIP_CUTOFF,
    STANDARD_CUTOFF,
    DisseminationRule,
    derive_available_ts,
    derive_dissemination,
    is_business_day,
    is_ownership_form,
    next_business_day,
)

#: Acceptance instants are drawn across a decade, so DST transitions, leap days,
#: every holiday and every weekday are all reachable.
ACCEPTANCES = st.datetimes(
    min_value=datetime(2020, 1, 1),
    max_value=datetime(2030, 12, 31, 23, 59, 59),
).map(lambda naive: naive.replace(tzinfo=UTC))

#: Real EDGAR forms, ownership and otherwise, plus shapes designed to trip a
#: prefix match: 40-F starts with a 4 and is not an ownership form.
FORMS = st.sampled_from(
    [
        "10-K",
        "10-Q",
        "8-K",
        "S-1",
        "3",
        "4",
        "5",
        "3/A",
        "4/A",
        "5/A",
        "10-K/A",
        "40-F",
        "424B2",
        "SC 13D",
        "DEF 14A",
        "",
        "  ",
        "something-nobody-has-issued",
    ]
)


@given(acceptance=ACCEPTANCES, form=FORMS)
def test_dissemination_is_never_earlier_than_acceptance(
    acceptance: datetime, form: str
) -> None:
    """The property the milestone exists to guarantee.

    Whatever the instant and whatever the form, a filing cannot have been
    readable before EDGAR received it. A violation here is look-ahead by
    construction, immune to every downstream check.
    """
    assert derive_available_ts(acceptance, form) >= acceptance


@given(acceptance=ACCEPTANCES, form=FORMS)
def test_derivation_is_total(acceptance: datetime, form: str) -> None:
    """Defined for every instant and every form string, including nonsense.

    A partial function here would fail on exactly the filing nobody anticipated —
    a new form type, or an acceptance on a day EDGAR should not have accepted one.
    """
    result = derive_dissemination(acceptance, form)

    assert result.available_ts.tzinfo is not None
    assert result.rule in set(DisseminationRule)


@given(acceptance=ACCEPTANCES, form=FORMS)
def test_derivation_is_deterministic(acceptance: datetime, form: str) -> None:
    """Same inputs, same answer. No clock, no randomness, no state."""
    assert derive_available_ts(acceptance, form) == derive_available_ts(
        acceptance, form
    )


@given(acceptance=ACCEPTANCES, form=FORMS)
def test_dissemination_always_lands_on_a_business_day(
    acceptance: datetime, form: str
) -> None:
    """Nothing is ever disseminated on a weekend or a federal holiday.

    Same-day results inherit the acceptance date, which the rule already
    established was a business day; rolled results land on the next one.
    """
    result = derive_dissemination(acceptance, form)

    assert is_business_day(result.available_ts.astimezone(EASTERN).date())


@given(acceptance=ACCEPTANCES, form=FORMS)
def test_a_rolled_filing_is_released_at_06_00_eastern(
    acceptance: datetime, form: str
) -> None:
    """Every non-same-day branch releases at the documented hour."""
    result = derive_dissemination(acceptance, form)
    if result.rule in (
        DisseminationRule.SAME_DAY,
        DisseminationRule.SAME_DAY_OWNERSHIP,
    ):
        return

    released = result.available_ts.astimezone(EASTERN)
    assert released.time() == NEXT_DAY_RELEASE
    assert released.date() == next_business_day(result.acceptance_eastern.date())


@given(acceptance=ACCEPTANCES, form=FORMS)
def test_same_day_dissemination_implies_within_the_cutoff(
    acceptance: datetime, form: str
) -> None:
    """The rule and the arithmetic cannot disagree.

    If the model says same-day, the Eastern-time clock must actually be at or
    before the cutoff that applies to that form.
    """
    result = derive_dissemination(acceptance, form)
    if result.rule not in (
        DisseminationRule.SAME_DAY,
        DisseminationRule.SAME_DAY_OWNERSHIP,
    ):
        return

    cutoff = OWNERSHIP_CUTOFF if is_ownership_form(form) else STANDARD_CUTOFF
    assert result.acceptance_eastern.time() <= cutoff
    assert result.available_ts == acceptance


@given(acceptance=ACCEPTANCES, form=FORMS)
def test_the_ownership_exception_is_never_stricter(
    acceptance: datetime, form: str
) -> None:
    """A form 4 is never disseminated later than the same instant as a 10-K.

    The 22:00 cutoff extends the window; it cannot narrow it. An implementation
    that swapped the two constants would fail here across the evening hours.
    """
    ordinary = derive_available_ts(acceptance, "10-K")
    ownership = derive_available_ts(acceptance, "4")

    assert ownership <= ordinary


@given(acceptance=ACCEPTANCES)
def test_a_later_acceptance_never_disseminates_earlier(
    acceptance: datetime,
) -> None:
    """Monotonicity: dissemination is non-decreasing in acceptance.

    Without it, two filings accepted a second apart could be ordered backwards
    in a feature pipeline — and the earlier of the two would appear to have been
    readable after the later one.
    """
    later = acceptance + timedelta(seconds=1)

    assert derive_available_ts(later, "10-K") >= derive_available_ts(acceptance, "10-K")
