"""Parsing submissions metadata, and the timestamps it must not confuse.

Two failure modes are specific to EDGAR's format and both are silent.

**The ``Z`` suffix lies.** EDGAR renders ``acceptanceDateTime`` in Eastern Time
and appends a ``Z`` that does not mean UTC. Trusting it shifts every acceptance
by four or five hours — enough to move a 17:29 filing across the 17:30 cutoff and
release it a business day early.

**The ``recent`` block is column-oriented.** Parallel arrays zipped by index. A
ragged block zipped to the longest column pairs one filing's form with another's
acceptance time, producing a fabricated timestamp with entirely correct types.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.intelligence.filings import (
    EASTERN,
    DisseminationRule,
    Filing,
    link_amendments,
    parse_acceptance,
    parse_event_date,
    parse_submissions,
)
from tests.intelligence.filings.conftest import (
    FIXTURE_CIK,
    INGEST_TX_TS,
    fixture_document,
)


def parsed() -> dict[str, Filing]:
    """Parse the committed fixture, keyed by accession.

    Returns:
        The successfully parsed filings.
    """
    result = parse_submissions(fixture_document(), tx_ts=INGEST_TX_TS, cik=FIXTURE_CIK)
    return {filing.accession: filing for filing in result.filings}


# --- acceptance parsing -----------------------------------------------------


def test_the_trailing_z_is_not_treated_as_utc() -> None:
    """EDGAR's ``Z`` means Eastern, and reading it as UTC leaks five hours.

    17:29:59 with a ``Z`` is 22:29:59 UTC in February. Read as UTC it would be
    12:29:59 ET, which is nowhere near the cutoff — and the filing would be
    released same-day whether it belonged there or not.
    """
    parsed_ts = parse_acceptance("2026-02-13T17:29:59.000Z")

    assert parsed_ts == datetime(2026, 2, 13, 22, 29, 59, tzinfo=UTC)
    assert parsed_ts.astimezone(EASTERN).hour == 17


@pytest.mark.parametrize(
    "raw",
    [
        "2026-02-13T17:29:59.000Z",
        "2026-02-13T17:29:59Z",
        "2026-02-13T17:29:59.000",
        "2026-02-13T17:29:59",
        "2026-02-13 17:29:59",
    ],
)
def test_every_known_acceptance_spelling_parses(raw: str) -> None:
    """EDGAR is inconsistent across endpoints; all forms mean the same instant.

    Args:
        raw: One of the observed spellings.
    """
    assert parse_acceptance(raw).astimezone(EASTERN).hour == 17


def test_an_unparseable_acceptance_raises_rather_than_defaulting() -> None:
    """A guessed acceptance time is a guessed leakage boundary."""
    with pytest.raises(InvariantViolationError, match="unparseable"):
        parse_acceptance("13 February 2026")


def test_acceptance_parsing_handles_summer_time() -> None:
    """July is EDT, so the same wall time is a different instant."""
    assert parse_acceptance("2026-07-15T17:29:59Z") == datetime(
        2026, 7, 15, 21, 29, 59, tzinfo=UTC
    )


# --- event date -------------------------------------------------------------


def test_report_date_is_preferred_for_the_event_date() -> None:
    """``reportDate`` is the period the filing describes."""
    assert parse_event_date("2025-12-31", "2026-02-13") == datetime(
        2025, 12, 31, tzinfo=UTC
    )


def test_filing_date_stands_in_when_report_date_is_absent() -> None:
    """Many 8-Ks carry no ``reportDate``; the filing date is the closest thing."""
    assert parse_event_date("", "2026-02-11") == datetime(2026, 2, 11, tzinfo=UTC)


def test_an_unparseable_report_date_falls_through_to_filing_date() -> None:
    """A malformed period must not lose an otherwise good filing."""
    assert parse_event_date("not-a-date", "2026-02-11") == datetime(
        2026, 2, 11, tzinfo=UTC
    )


def test_a_filing_with_no_usable_date_is_refused() -> None:
    """With neither field the filing describes no locatable instant."""
    with pytest.raises(InvariantViolationError, match="parseable date"):
        parse_event_date("", "")


# --- the column-oriented block ----------------------------------------------


def test_the_fixture_parses_every_well_formed_row() -> None:
    """Six of seven rows parse; the seventh is malformed by design."""
    result = parse_submissions(fixture_document(), tx_ts=INGEST_TX_TS, cik=FIXTURE_CIK)

    assert len(result.filings) == 6
    assert len(result.annotations) == 1


def test_a_ragged_block_is_bounded_by_its_shortest_column() -> None:
    """Zipping to the longest column would fabricate a timestamp.

    Here ``form`` has two entries and ``acceptanceDateTime`` one. Pairing the
    second form with nothing — or worse, with the first acceptance — would
    produce a filing whose type and dissemination instant came from different
    submissions, with every type correct.
    """
    document = {
        "filings": {
            "recent": {
                "accessionNumber": ["a", "b"],
                "filingDate": ["2026-02-13", "2026-02-13"],
                "reportDate": ["2025-12-31", "2025-12-31"],
                "acceptanceDateTime": ["2026-02-13T12:00:00Z"],
                "form": ["10-K", "10-Q"],
                "primaryDocument": ["a.htm", "b.htm"],
            }
        }
    }

    result = parse_submissions(document, tx_ts=INGEST_TX_TS, cik=FIXTURE_CIK)

    assert len(result.filings) == 1
    assert result.filings[0].accession == "a"


def test_a_document_without_a_recent_block_is_annotated() -> None:
    """An empty result and a malformed document must not look alike."""
    result = parse_submissions({"cik": "1"}, tx_ts=INGEST_TX_TS, cik=FIXTURE_CIK)

    assert result.filings == ()
    assert "no filings.recent block" in result.annotations[0].detail


def test_a_non_dict_filings_key_is_annotated() -> None:
    """EDGAR occasionally returns shapes the schema does not describe."""
    result = parse_submissions(
        {"filings": ["unexpected"]}, tx_ts=INGEST_TX_TS, cik=FIXTURE_CIK
    )

    assert result.filings == ()
    assert result.annotations


def test_a_non_dict_recent_key_is_annotated() -> None:
    """The inner shape is checked as well as the outer."""
    result = parse_submissions(
        {"filings": {"recent": "unexpected"}}, tx_ts=INGEST_TX_TS, cik=FIXTURE_CIK
    )

    assert result.filings == ()
    assert result.annotations


def test_an_empty_recent_block_yields_nothing_and_no_annotation() -> None:
    """A filer with no filings is a fact, not a defect."""
    result = parse_submissions(
        {"filings": {"recent": {"form": [], "accessionNumber": []}}},
        tx_ts=INGEST_TX_TS,
        cik=FIXTURE_CIK,
    )

    assert result.filings == ()
    assert result.annotations == ()


def test_a_row_without_a_form_type_is_annotated() -> None:
    """Form type drives the dissemination cutoff; without it nothing is derivable."""
    document = {
        "filings": {
            "recent": {
                "accessionNumber": ["a"],
                "filingDate": ["2026-02-13"],
                "reportDate": ["2025-12-31"],
                "acceptanceDateTime": ["2026-02-13T12:00:00Z"],
                "form": [""],
                "primaryDocument": ["a.htm"],
            }
        }
    }

    result = parse_submissions(document, tx_ts=INGEST_TX_TS, cik=FIXTURE_CIK)

    assert "no form type" in result.annotations[0].detail


def test_a_null_json_value_becomes_empty_text() -> None:
    """JSON ``null`` is absence, not the string "None"."""
    document = {
        "filings": {
            "recent": {
                "accessionNumber": ["a"],
                "filingDate": ["2026-02-13"],
                "reportDate": [None],
                "acceptanceDateTime": ["2026-02-13T12:00:00Z"],
                "form": ["8-K"],
                "primaryDocument": [None],
            }
        }
    }

    result = parse_submissions(document, tx_ts=INGEST_TX_TS, cik=FIXTURE_CIK)

    assert result.filings[0].event_ts == datetime(2026, 2, 13, tzinfo=UTC)
    assert result.filings[0].primary_document == ""


# --- the Filing value object ------------------------------------------------


def test_a_filing_may_describe_the_future() -> None:
    """``available_ts >= event_ts`` deliberately does not hold for filings.

    Making ``Filing`` a ``core.Event`` would make this unrepresentable, and the
    platform could not store a forward-looking 8-K at all.
    """
    forward = parsed()["0000320193-26-000006"]

    assert forward.event_ts > forward.available_ts


def test_a_filing_must_name_its_accession() -> None:
    """Without it an amendment cannot be linked to what it amends."""
    with pytest.raises(InvariantViolationError, match="accession"):
        Filing(
            cik=FIXTURE_CIK,
            accession="  ",
            form_type="10-K",
            event_ts=INGEST_TX_TS,
            available_ts=INGEST_TX_TS,
            tx_ts=INGEST_TX_TS,
            acceptance_ts=INGEST_TX_TS,
            dissemination_rule=DisseminationRule.SAME_DAY,
        )


def test_a_filing_must_name_its_cik() -> None:
    """An unattributed filing cannot be joined to anything."""
    with pytest.raises(InvariantViolationError, match="CIK"):
        Filing(
            cik="",
            accession="x",
            form_type="10-K",
            event_ts=INGEST_TX_TS,
            available_ts=INGEST_TX_TS,
            tx_ts=INGEST_TX_TS,
            acceptance_ts=INGEST_TX_TS,
            dissemination_rule=DisseminationRule.SAME_DAY,
        )


def test_amendment_detection_is_by_suffix() -> None:
    """``/A`` is EDGAR's amendment marker."""
    assert parsed()["0000320193-26-000004"].is_amendment
    assert not parsed()["0000320193-26-000001"].is_amendment


# --- amendment linking ------------------------------------------------------


def test_linking_leaves_originals_untouched() -> None:
    """Nothing is overwritten; the link is recorded on the amendment only."""
    linked = link_amendments(list(parsed().values()))
    by_accession = {f.accession: f for f in linked}

    assert by_accession["0000320193-26-000001"].amends is None
    assert by_accession["0000320193-26-000004"].amends == "0000320193-26-000001"


def test_an_amendment_with_no_visible_parent_stays_unlinked() -> None:
    """A guessed parent is worse than an absent one."""
    orphan = Filing(
        cik=FIXTURE_CIK,
        accession="orphan",
        form_type="10-K/A",
        event_ts=INGEST_TX_TS,
        available_ts=INGEST_TX_TS,
        tx_ts=INGEST_TX_TS,
        acceptance_ts=INGEST_TX_TS,
        dissemination_rule=DisseminationRule.SAME_DAY,
    )

    assert link_amendments([orphan])[0].amends is None


def test_linking_returns_every_filing() -> None:
    """Linking is annotation, not filtering."""
    filings = list(parsed().values())

    assert len(link_amendments(filings)) == len(filings)
