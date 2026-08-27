"""Deriving the instant a filing became publicly knowable.

**This module is the milestone.** EDGAR exposes three timestamps and they are not
interchangeable; using the wrong one is look-ahead that passes every other test in
the repository, because the resulting artifact is well-formed, correctly typed,
and silently early.

======================  ====================================================
``acceptanceDateTime``  When EDGAR accepted the submission, to the second, in
                        Eastern Time. **The input to this module.**
``filingDate``          The legal filing date. A date, not an instant, and not
                        a dissemination time.
``reportDate``/``period``  The fiscal period the filing describes.
                        **Never an availability time** — a 10-K's period ends
                        months before anyone can read it.
======================  ====================================================

``available_ts`` is the earliest **public dissemination** instant, derived here
from ``acceptanceDateTime`` and the form type (`architecture.md` §19):

- accepted **at or before 17:30 ET** on a business day → disseminated same day;
- accepted **after 17:30 ET**, or on a non-business day → next business day,
  ≈06:00 ET;
- **Forms 3, 4 and 5** (ownership) → same-day dissemination until **22:00 ET**,
  the documented exception.

The function is **pure and total**: no clock, no I/O, no network, and defined for
every instant and every form string including ones EDGAR has never issued. A
partial function here would fail on exactly the filing nobody anticipated.

Why the ordering guard does not apply: a filing is frequently an announcement
*about the future* (an 8-K naming a future effective date) or a report *about the
past* (a 10-K's period end). So ``available_ts >= event_ts`` does **not**
universally hold for filings, and persistence uses
:func:`~qrp.data.historical.bitemporal.validate_schema` rather than
``validate_observation`` — the same distinction P2.1 drew for corporate actions
announced ahead of their ex-date.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from functools import lru_cache
from typing import Final
from zoneinfo import ZoneInfo

from qrp.core.event import Timestamp, require_utc

#: EDGAR publishes on Eastern Time and observes US daylight saving. Resolved
#: through ``zoneinfo`` rather than a fixed offset: a fixed -05:00 would be an
#: hour wrong for eight months of the year, which straddles the 17:30 cutoff.
EASTERN: Final = ZoneInfo("America/New_York")

#: Same-day dissemination cutoff for ordinary forms. **Inclusive** — a filing
#: accepted at exactly 17:30:00 is disseminated the same day.
STANDARD_CUTOFF: Final = time(17, 30)

#: Same-day dissemination cutoff for ownership forms 3, 4 and 5.
OWNERSHIP_CUTOFF: Final = time(22, 0)

#: Dissemination time on the next business day for anything past its cutoff.
NEXT_DAY_RELEASE: Final = time(6, 0)

#: The ownership forms carrying the extended cutoff. Amendments (``4/A``) inherit
#: their parent form's schedule.
OWNERSHIP_FORMS: Final = frozenset({"3", "4", "5"})

#: Juneteenth became a federal holiday on 17 June 2021.
JUNETEENTH_FROM: Final = 2021

#: The uniform Monday-holiday act took effect in 1971. Before that the fixed-date
#: holidays were observed on their actual dates and the Monday rules did not
#: exist, so this calendar is not valid earlier. EDGAR itself begins in 1993.
CALENDAR_VALID_FROM: Final = 1971


class DisseminationRule(StrEnum):
    """Which branch of the dissemination model produced an ``available_ts``.

    Returned alongside the instant so a reviewer, a log line and a test can all
    name the rule that fired rather than inferring it from arithmetic.
    """

    #: Ordinary form accepted at or before 17:30 ET on a business day.
    SAME_DAY = "same_day"

    #: Form 3, 4 or 5 accepted at or before 22:00 ET on a business day.
    SAME_DAY_OWNERSHIP = "same_day_ownership"

    #: Past its cutoff, so held to the next business day's 06:00 ET release.
    NEXT_BUSINESS_DAY = "next_business_day"

    #: Accepted on a weekend or federal holiday. EDGAR does not accept filings
    #: then, so this should not occur in real data — but the function is total,
    #: and an out-of-window acceptance must resolve to something defensible
    #: rather than raise.
    NON_BUSINESS_DAY = "non_business_day"


@dataclass(frozen=True, slots=True, kw_only=True)
class Dissemination:
    """The derived dissemination instant and the rule that produced it.

    Attributes:
        available_ts: Earliest instant the filing was publicly knowable, UTC.
        rule: Which branch of the model fired.
        acceptance_eastern: The acceptance instant rendered in Eastern Time, so a
            log line or a test failure shows the value the rule actually judged
            rather than its UTC form, which is an hour or five away from the
            cutoff being discussed.
    """

    available_ts: Timestamp
    rule: DisseminationRule
    acceptance_eastern: datetime


def is_ownership_form(form_type: str) -> bool:
    """Report whether a form carries the extended 22:00 ET cutoff.

    Amendments inherit their parent's schedule: ``4/A`` is an ownership form.

    Args:
        form_type: The EDGAR form string, e.g. ``10-K``, ``4``, ``4/A``.

    Returns:
        ``True`` for forms 3, 4 and 5 and their amendments.
    """
    return _base_form(form_type) in OWNERSHIP_FORMS


def _base_form(form_type: str) -> str:
    """Strip an amendment suffix and normalise a form string.

    Args:
        form_type: The raw form string.

    Returns:
        The parent form in upper case, e.g. ``4/A`` → ``4``.
    """
    return form_type.strip().upper().removesuffix("/A")


def derive_dissemination(acceptance: Timestamp, form_type: str) -> Dissemination:
    """Derive when a filing became publicly knowable.

    Args:
        acceptance: ``acceptanceDateTime``, timezone-aware UTC. **Not**
            ``filingDate`` and never ``reportDate``.
        form_type: The EDGAR form string. Unknown forms are treated as ordinary,
            which is the conservative reading — the 17:30 cutoff is earlier than
            the ownership one, so an unrecognised ownership form is held to the
            next business day rather than released early.

    Returns:
        The dissemination instant and the rule that produced it. The instant is
        **never earlier than ``acceptance``**, unconditionally.

    Raises:
        InvariantViolationError: If ``acceptance`` is naive or not UTC. A naive
            instant has no defined position relative to a 17:30 ET cutoff, so
            there is no safe way to guess.
    """
    require_utc(acceptance, "acceptance")
    eastern = acceptance.astimezone(EASTERN)
    rule = _classify(eastern, form_type)

    if rule in (DisseminationRule.SAME_DAY, DisseminationRule.SAME_DAY_OWNERSHIP):
        available = acceptance
    else:
        available = _next_release(eastern.date())

    return Dissemination(
        # The floor is belt-and-braces: every branch above already satisfies it.
        # It is here so the guarantee holds by construction rather than by three
        # separate arguments, and so a future branch cannot quietly break it.
        available_ts=max(available, acceptance),
        rule=rule,
        acceptance_eastern=eastern,
    )


def derive_available_ts(acceptance: Timestamp, form_type: str) -> Timestamp:
    """Return only the dissemination instant.

    Args:
        acceptance: ``acceptanceDateTime``, timezone-aware UTC.
        form_type: The EDGAR form string.

    Returns:
        The earliest instant the filing was publicly knowable.
    """
    return derive_dissemination(acceptance, form_type).available_ts


def _classify(eastern: datetime, form_type: str) -> DisseminationRule:
    """Decide which dissemination branch applies.

    Args:
        eastern: The acceptance instant in Eastern Time.
        form_type: The EDGAR form string.

    Returns:
        The rule that governs this acceptance.
    """
    if not is_business_day(eastern.date()):
        return DisseminationRule.NON_BUSINESS_DAY

    ownership = is_ownership_form(form_type)
    cutoff = OWNERSHIP_CUTOFF if ownership else STANDARD_CUTOFF
    if eastern.time() > cutoff:
        return DisseminationRule.NEXT_BUSINESS_DAY
    return (
        DisseminationRule.SAME_DAY_OWNERSHIP
        if ownership
        else DisseminationRule.SAME_DAY
    )


def _next_release(after: date) -> Timestamp:
    """Return the next business day's release instant, in UTC.

    Args:
        after: The acceptance date in Eastern Time.

    Returns:
        06:00 ET on the next business day, converted to UTC.
    """
    release_day = next_business_day(after)
    local = datetime.combine(release_day, NEXT_DAY_RELEASE, tzinfo=EASTERN)
    return local.astimezone(UTC)


def next_business_day(after: date) -> date:
    """Return the first business day strictly after a date.

    Args:
        after: The date to advance from.

    Returns:
        The next weekday that is not an observed federal holiday.
    """
    candidate = after + timedelta(days=1)
    while not is_business_day(candidate):
        candidate += timedelta(days=1)
    return candidate


def is_business_day(day: date) -> bool:
    """Report whether EDGAR accepts and disseminates on a date.

    Args:
        day: The date to test.

    Returns:
        ``True`` for a weekday that is not an observed federal holiday.
    """
    return day.weekday() < 5 and day not in observed_federal_holidays(day.year)


@lru_cache(maxsize=64)
def observed_federal_holidays(year: int) -> frozenset[date]:
    """Return the observed US federal holidays for a year.

    **Computed from the statutory rules, not enumerated.** A literal table would
    need extending every year and would be silently wrong the first year nobody
    remembered to extend it; rules are correct for any year in the validity
    window. Pure, cached, and free of I/O.

    **Coverage:** valid from :data:`CALENDAR_VALID_FROM` (1971, when the uniform
    Monday-holiday act took effect) onward, with Juneteenth included from
    :data:`JUNETEENTH_FROM` (2021). EDGAR itself begins in 1993, comfortably
    inside the window.

    **Maintenance burden, stated plainly:** Congress creating or abolishing a
    federal holiday requires a change here. That has happened once since 1983
    (Juneteenth, 2021). There is no way to avoid this without taking a dependency
    on a maintained calendar package, which `tech_stack.md` §10 would require an
    ADR for and which this milestone declined to add.

    This calendar deliberately tracks **federal** holidays, not NYSE trading
    holidays. EDGAR closes on federal holidays; the two sets differ — Good
    Friday closes the exchange but not the government.

    Args:
        year: The calendar year.

    Returns:
        Every observed holiday date falling within that year.

    Raises:
        ValueError: If the year predates the calendar's validity window. Raised
            rather than guessed: returning a plausible-looking set for 1960 would
            be fabricating a fact about a legal regime that did not exist.
    """
    if year < CALENDAR_VALID_FROM:
        raise ValueError(
            f"federal-holiday rules are encoded from {CALENDAR_VALID_FROM} onward "
            f"(the uniform Monday-holiday act); got {year}. EDGAR data begins in "
            f"1993, so this indicates a corrupt acceptance timestamp."
        )

    holidays = {
        _observed(date(year, 1, 1)),  # New Year's Day
        _nth_weekday(year, 1, weekday=0, nth=3),  # Martin Luther King Jr. Day
        _nth_weekday(year, 2, weekday=0, nth=3),  # Washington's Birthday
        _last_weekday(year, 5, weekday=0),  # Memorial Day
        _observed(date(year, 7, 4)),  # Independence Day
        _nth_weekday(year, 9, weekday=0, nth=1),  # Labor Day
        _nth_weekday(year, 10, weekday=0, nth=2),  # Columbus Day
        _observed(date(year, 11, 11)),  # Veterans Day
        _nth_weekday(year, 11, weekday=3, nth=4),  # Thanksgiving
        _observed(date(year, 12, 25)),  # Christmas Day
    }
    if year >= JUNETEENTH_FROM:
        holidays.add(_observed(date(year, 6, 19)))

    # A New Year's Day falling on a Saturday is observed on the preceding Friday,
    # which lands in December of the *previous* year. Without this, 31 December
    # 2021 would be treated as a business day when the government was closed.
    new_year_next = _observed(date(year + 1, 1, 1))
    if new_year_next.year == year:
        holidays.add(new_year_next)

    return frozenset(holidays)


def _observed(day: date) -> date:
    """Apply the weekend-observation rule to a fixed-date holiday.

    Args:
        day: The statutory date.

    Returns:
        The Friday before if it falls on a Saturday, the Monday after if it falls
        on a Sunday, otherwise the date itself.
    """
    if day.weekday() == 5:
        return day - timedelta(days=1)
    if day.weekday() == 6:
        return day + timedelta(days=1)
    return day


def _nth_weekday(year: int, month: int, *, weekday: int, nth: int) -> date:
    """Return the nth occurrence of a weekday in a month.

    Args:
        year: The calendar year.
        month: The month, 1-12.
        weekday: Target weekday, Monday 0 through Sunday 6.
        nth: Which occurrence, 1-based.

    Returns:
        The date of that occurrence.
    """
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (nth - 1))


def _last_weekday(year: int, month: int, *, weekday: int) -> date:
    """Return the last occurrence of a weekday in a month.

    Args:
        year: The calendar year.
        month: The month, 1-12.
        weekday: Target weekday, Monday 0 through Sunday 6.

    Returns:
        The date of the final occurrence.
    """
    next_month = date(year + month // 12, month % 12 + 1, 1)
    last = next_month - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)
