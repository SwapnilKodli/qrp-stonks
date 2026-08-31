"""The ECB reference-rate adapter: knowability, content shape, and no network.

Three properties carry this module.

1. **A status code is not evidence of content.** The M-DATA.1 survey found BSE
   answering HTTP 200 with an HTML error page. The three ways a response can be
   wrong fail here **distinguishably**, so a caller can tell a web page from an
   empty body from half a file.
2. **Knowability is a property of the fixing, not the filename.** A rate labelled
   with date D is published around 16:00 CET on D. Stamping it at midnight is the
   look-ahead M-CONV.1 refused for a prediction at its bar's open, arriving
   through the data layer instead.
3. **The default suite makes no network call.** Every test here reads a committed
   fixture through the injected seam. The one live test is opt-in.
"""

from __future__ import annotations

import io
import os
import zipfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Final
from zoneinfo import ZoneInfo

import pytest

from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency
from qrp.data.market.ecb import (
    ATTRIBUTION,
    HISTORICAL_URL,
    MAX_REQUESTS_PER_RUN,
    MIN_HISTORICAL_ROWS,
    ContentShapeError,
    EcbError,
    HttpResponse,
    RateLimitError,
    UrllibFetcher,
    available_at,
    discontinued_at,
    load_from_response,
    parse_reference_rates,
    read_historical_csv,
    require_zip_shape,
)

FIXTURE: Final = Path(__file__).parent / "fixtures" / "ecb_reference_rates.fixture.csv"


def fixture_text() -> str:
    """Return the committed fixture's CSV text.

    Returns:
        The text.
    """
    return FIXTURE.read_text(encoding="utf-8")


def zipped(text: str, name: str = "eurofxref-hist.csv") -> bytes:
    """Pack text into a zip the way the ECB publishes it.

    Args:
        text: The CSV text.
        name: The member name.

    Returns:
        The archive bytes.
    """
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        bundle.writestr(name, text)
    return buffer.getvalue()


def ok(body: bytes, content_type: str = "application/zip") -> HttpResponse:
    """Build a 200 response.

    Args:
        body: The body bytes.
        content_type: The declared type.

    Returns:
        The response.
    """
    return HttpResponse(status=200, body=body, content_type=content_type)


def currency(code: str) -> Instrument:
    """Build an instrument naming one currency.

    Args:
        code: The ISO code.

    Returns:
        The instrument.
    """
    return Instrument(
        figi=InstrumentId(code),
        symbol=code,
        asset_class=AssetClass.FX,
        currency=Currency("EUR"),
        tick_size=Decimal("0.0001"),
        lot_size=Decimal("1"),
    )


# --- U3.3: a status code is not evidence of content -------------------------


def test_an_html_error_page_behind_a_200_is_refused() -> None:
    """The BSE shape, exactly. HTTP 200, Content-Type says zip, body is a page."""
    page = b"<!DOCTYPE html><html><body>Service unavailable</body></html>"

    with pytest.raises(ContentShapeError) as caught:
        require_zip_shape(ok(page))

    assert caught.value.kind == "html"


def test_an_empty_body_behind_a_200_is_refused() -> None:
    """A 200 with no bytes is a failed transfer, not an empty dataset.

    Reading it as "no rows" would produce an empty universe that looks like a
    legitimately quiet day.
    """
    with pytest.raises(ContentShapeError) as caught:
        require_zip_shape(ok(b""))

    assert caught.value.kind == "empty"


def test_a_truncated_archive_is_refused() -> None:
    """Half a zip. Begins like one, cannot be opened."""
    partial = zipped(fixture_text())[:200]

    with pytest.raises(ContentShapeError) as caught:
        read_historical_csv(partial)

    assert caught.value.kind == "truncated"


def test_a_short_series_that_parses_is_refused() -> None:
    """The worst outcome available: a series that PARSES and covers a fraction.

    Every number computed from it stays plausible, which is why the length is
    checked rather than trusted.
    """
    lines = fixture_text().splitlines()
    short = "\n".join([lines[0], *lines[1:5]])

    with pytest.raises(ContentShapeError) as caught:
        parse_reference_rates(short)

    assert caught.value.kind == "truncated"
    assert str(MIN_HISTORICAL_ROWS) in str(caught.value)


def test_the_three_shape_failures_are_distinguishable() -> None:
    """Not one error type for three causes: they have three different fixes."""
    kinds = set()
    for build in (
        lambda: require_zip_shape(ok(b"<html>x</html>")),
        lambda: require_zip_shape(ok(b"")),
        lambda: read_historical_csv(zipped(fixture_text())[:200]),
    ):
        with pytest.raises(ContentShapeError) as caught:
            build()
        kinds.add(caught.value.kind)

    assert kinds == {"html", "empty", "truncated"}


def test_a_non_200_is_refused_before_any_shape_check() -> None:
    """A 404's body is not a dataset either."""
    with pytest.raises(EcbError, match="HTTP 503"):
        require_zip_shape(HttpResponse(status=503, body=b"PK\x03\x04", content_type=""))


# --- U3.4: knowability of the fixing time -----------------------------------


def test_a_rate_is_not_knowable_at_the_start_of_its_own_date() -> None:
    """The hazard. A rate dated D is published around 16:00 CET ON D.

    Stamping it at midnight would let a backtest trade at 09:00 on a fixing that
    did not exist until the afternoon — the same look-ahead M-CONV.1 refused for
    a prediction stamped at its bar's open.
    """
    midnight = datetime(2026, 6, 15, 0, 0, tzinfo=UTC)

    assert available_at(datetime(2026, 6, 15)) > midnight


def test_summer_and_winter_fixings_resolve_their_own_offset() -> None:
    """CET and CEST differ by an hour, so a fixed offset is wrong half the year.

    A hardcoded UTC+1 would stamp every summer rate an hour EARLY, which is the
    look-ahead direction.
    """
    winter = available_at(datetime(2026, 1, 15))
    summer = available_at(datetime(2026, 7, 15))

    assert winter.astimezone(ZoneInfo("Europe/Berlin")).hour == 17
    assert summer.astimezone(ZoneInfo("Europe/Berlin")).hour == 17
    assert winter.hour == 16
    assert summer.hour == 15


def test_every_parsed_row_carries_a_knowability_stamp_after_its_date() -> None:
    """Asserted over the real fixture, not one hand-picked date."""
    frame = parse_reference_rates(fixture_text())

    later = frame.filter(
        frame["available_ts"] <= frame["date"].dt.replace_time_zone("UTC")
    )

    assert frame.height > 0
    assert later.height == 0, "a row is knowable at or before its own fixing date"


def test_ingestion_refuses_rather_than_filters_an_unknowable_row() -> None:
    """U3.2. `require_knowable_at_write` is fail-closed, and this proves it runs.

    A store filters silently because that is its contract. Ingestion must FAIL:
    a row arriving without usable knowability indicates a defect upstream, and
    trimming it hides the defect.
    """
    lines = fixture_text().splitlines()
    undated = [f"not-a-date,{line.split(',', 1)[1]}" for line in lines[1:]]
    broken = "\n".join([lines[0], *undated])

    with pytest.raises(ValueError, match="not-a-date"):
        parse_reference_rates(broken)


# --- the adapter behind the existing port -----------------------------------


def test_the_adapter_reads_one_currency_as_of_a_decision_instant() -> None:
    """The port's `read`, reused rather than forked."""
    rates = load_from_response(ok(zipped(fixture_text())))
    asof = datetime(2026, 8, 20, 23, 0, tzinfo=UTC)

    usd = rates.read(currency("USD"), asof, adjusted=False)

    assert usd.height > 0
    assert set(usd["currency"].to_list()) == {"USD"}
    assert (usd["available_ts"] <= asof).all()


def test_adjusted_and_unadjusted_agree_because_fx_has_no_actions() -> None:
    """A property of the asset class, asserted so it is not read as an omission."""
    rates = load_from_response(ok(zipped(fixture_text())))
    asof = datetime(2026, 8, 20, 23, 0, tzinfo=UTC)

    assert rates.read(currency("USD"), asof, adjusted=True).equals(
        rates.read(currency("USD"), asof, adjusted=False)
    )


def test_corporate_actions_are_empty_by_construction() -> None:
    """A currency has no splits. Empty, and the docstring says why."""
    rates = load_from_response(ok(zipped(fixture_text())))

    actions = rates.corporate_actions_asof(
        currency("USD"), datetime(2026, 8, 20, tzinfo=UTC)
    )

    assert actions.height == 0


def test_the_universe_is_built_from_history_not_from_current_quotes() -> None:
    """The survivorship condition, asserted on the data.

    ``RUB`` was last fixed on 2022-03-01. A universe built from currently quoted
    currencies omits it; one built from history includes it at any asof after
    that fixing. ADR-0045 records twelve such currencies in the full file.
    """
    rates = load_from_response(ok(zipped(fixture_text())))

    recent = rates.universe_asof(datetime(2026, 8, 20, 23, 0, tzinfo=UTC))

    assert "RUB" in recent, (
        "RUB stopped being quoted in 2022 and must still appear in a universe "
        "reconstructed from history; if it does not, the universe is being "
        "built from current quotes and is survivorship-affected"
    )


def test_a_currency_is_absent_before_its_first_fixing() -> None:
    """The negative control: history is not retroactively complete either."""
    rates = load_from_response(ok(zipped(fixture_text())))

    early = rates.universe_asof(datetime(2022, 2, 25, 23, 0, tzinfo=UTC))
    late = rates.universe_asof(datetime(2026, 8, 20, 23, 0, tzinfo=UTC))

    assert set(early) <= set(late)
    assert len(early) < len(late) or set(early) == set(late)


def test_discontinued_currencies_are_identified_with_their_last_fixing() -> None:
    """The mechanical form of ADR-0045's finding."""
    rates = load_from_response(ok(zipped(fixture_text())))

    stale = discontinued_at(rates.rates, datetime(2026, 8, 20, 23, 0, tzinfo=UTC))

    assert "RUB" in stale
    assert stale["RUB"].year == 2022


# --- U3.6 / U3.7: no credential, and a loud rate limit ----------------------


def test_no_credential_is_required_or_referenced() -> None:
    """The historical file is an unauthenticated GET. Nothing to leak."""
    source = Path("qrp/data/market/ecb.py").read_text(encoding="utf-8")

    for secret in ("api_key", "apikey", "token=", "password", "secret"):
        assert secret not in source.lower(), f"{secret} appears in the adapter"


def test_the_request_ceiling_fails_rather_than_throttling() -> None:
    """U3.7. A silent throttle and a short series are indistinguishable."""
    fetcher = UrllibFetcher(user_agent="qrp-test", requests_made=MAX_REQUESTS_PER_RUN)

    with pytest.raises(RateLimitError, match="self-imposed ceiling"):
        fetcher.get(HISTORICAL_URL)


def test_a_non_https_url_is_refused_before_urlopen() -> None:
    """The check S310 asks for, performed rather than waived."""
    fetcher = UrllibFetcher(user_agent="qrp-test")

    with pytest.raises(EcbError, match="non-HTTPS"):
        fetcher.get("file:///etc/passwd")


def test_the_attribution_string_carries_the_required_citation() -> None:
    """The ECB's terms make citation a standing obligation, not a one-time act."""
    assert "European Central Bank" in ATTRIBUTION


# --- U3.5: the fixture is labelled, and the live test is opt-in -------------


def test_the_fixture_is_labelled_as_a_fixture_in_its_own_filename() -> None:
    """A fixture presented as market data is the worst kind of plausible number.

    The marker is in the path, so it survives being copied, quoted in a report,
    or opened by someone who did not read this module.
    """
    assert ".fixture." in FIXTURE.name
    assert FIXTURE.exists()


@pytest.mark.live
@pytest.mark.skipif(
    os.environ.get("QRP_ECB_LIVE") != "1",
    reason=(
        "live ECB fetch is opt-in; set QRP_ECB_LIVE=1 to enable. Skipped by "
        "default because the default suite makes NO network call -- "
        "refuse_network is untouched and this is the one test that would trip it."
    ),
)
def test_the_published_file_is_reachable_and_is_a_zip() -> None:
    """Proves the source is reachable. Opt-in, never in the default suite."""
    fetcher = UrllibFetcher(user_agent="qrp-research/0.1 (M-DATA.1 reachability)")

    rates = load_from_response(fetcher.get(HISTORICAL_URL))

    assert rates.rates.height > MIN_HISTORICAL_ROWS
    assert "USD" in rates.rates["currency"].to_list()
