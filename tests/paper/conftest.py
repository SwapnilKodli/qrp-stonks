"""Fixtures for the paper-venue suite -- no socket is opened here.

Every response the default suite sees comes from a file in ``fixtures/``, each
named ``*.fixture.json`` so no reader can mistake one for live evidence.

**Provenance, stated because it changes what these tests are evidence of.**
Every body here was **captured from Alpaca's paper venue during the M-PAPER.1 U4
run of 2026-09-01** and committed byte for byte. They are recordings, not shapes,
so what these tests exercise is parsing of the venue's own answers rather than
of an answer this repository imagined. The run and what it measured are in
``docs/paper_trading.md``.

**One redaction, and only one.** ``account.fixture.json``'s ``id`` and
``account_number`` are replaced with zeros. They identify the operator's
account, no parser reads either field, and a fixture is a published file. Every
other byte is the venue's.

The U2 commit shipped these as *shapes* and said so. Two of them were wrong, in
a way only a real response could have shown: the guessed error codes for a
duplicate and for a refusal were **swapped**. That is the whole argument for
recording rather than imagining.

:class:`FixtureTransport` satisfies :class:`~qrp.paper.transport.Transport` and
nothing else. It is not a venue simulator: it answers from recordings, records
what it was asked, and has no opinion about orders. The one behaviour it does
carry — echoing the submitted ``client_order_id`` back into the accepted-order
body — exists because the id is the only field of the response that legitimately
varies per call, and freezing it would make the idempotency assertions vacuous.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Final

import pytest

from qrp.core.instrument import AssetClass, Instrument, InstrumentId
from qrp.core.money import Currency
from qrp.paper.credentials import PaperCredentials
from qrp.paper.endpoint import PAPER_HOST
from qrp.paper.transport import VenueResponse

FIXTURES: Final = Path(__file__).parent / "fixtures"

USD: Final = Currency("USD")

#: The instrument U4 traded, and the one every fixture names. A real US equity
#: with its real FIGI; the venue answers in symbols and this platform's ``Order``
#: carries a FIGI, so the mapping has to exist somewhere and this is where the
#: suite keeps it.
AAPL: Final = Instrument(
    figi=InstrumentId("BBG000B9XRY4"),
    symbol="AAPL",
    asset_class=AssetClass.EQUITY,
    currency=USD,
    tick_size=Decimal("0.01"),
    lot_size=Decimal(1),
)

#: Values that exist only in this suite. If one ever appears in a rendered
#: object, a redaction has failed. Distinct from the ones in
#: ``test_credentials.py`` so a leak can be traced to the module that leaked it.
#:
#: Named ``NEVER_RENDERED`` rather than ``FAKE_SECRET`` on purpose: the latter
#: reads to flake8-bandit as a committed credential (S105) and would need a
#: per-file carve-out that then also silences a real one. Removing the ambiguity
#: is cheaper than excusing it.
FAKE_KEY_ID: Final = "PKTRANSPORTFAKEKEYID"
NEVER_RENDERED: Final = "transportOnlyValueNeverToBeRendered"


def fixture(name: str) -> bytes:
    """Read one committed response body.

    Args:
        name: The fixture's file name.

    Returns:
        Its bytes, exactly as recorded.
    """
    return (FIXTURES / name).read_bytes()


def paper_credentials() -> PaperCredentials:
    """Build credentials that authenticate against nothing.

    The base URL is the real paper host because
    :func:`~qrp.paper.endpoint.require_paper_endpoint` checks it, and a fixture
    that could not be constructed would prove nothing about the transport.

    Returns:
        The credentials.
    """
    return PaperCredentials(
        key_id=FAKE_KEY_ID, secret_key=NEVER_RENDERED, base_url=f"https://{PAPER_HOST}"
    )


@dataclass
class FixtureTransport:
    """A :class:`~qrp.paper.transport.Transport` backed by committed recordings.

    Attributes:
        responses: ``(method, path)`` to the response to return. A path is
            matched by prefix, because the venue's own paths carry ids and query
            strings this table should not have to enumerate.
        calls: Every request made, in order, so a test can assert what was sent
            rather than only what came back.
    """

    responses: dict[tuple[str, str], VenueResponse] = field(default_factory=dict)
    calls: list[tuple[str, str, Mapping[str, object] | None]] = field(
        default_factory=list
    )

    def request(
        self, method: str, path: str, payload: Mapping[str, object] | None = None
    ) -> VenueResponse:
        """Answer from the recordings.

        Args:
            method: The HTTP method.
            path: The absolute request path.
            payload: The JSON body, if any.

        Returns:
            The recorded response, with the submitted client order id echoed
            back into an accepted order.

        Raises:
            AssertionError: If nothing is recorded for that request. A default
                would let a test pass over a call nobody meant to make.
        """
        self.calls.append((method, path, payload))
        matches = sorted(
            (
                (len(prefix), response)
                for (recorded_method, prefix), response in self.responses.items()
                if method == recorded_method and path.startswith(prefix)
            ),
            key=lambda item: item[0],
        )
        if matches:
            # Longest prefix wins, so `/v2/orders:by_client_order_id` is not
            # answered by the `/v2/orders` recording it happens to start with.
            return _with_client_order_id(matches[-1][1], payload)
        raise AssertionError(
            f"no recorded response for {method} {path}. The default suite answers "
            f"from committed fixtures only; add the recording rather than letting "
            f"the transport invent one."
        )


def _with_client_order_id(
    response: VenueResponse, payload: Mapping[str, object] | None
) -> VenueResponse:
    """Echo a submitted client order id back into an accepted-order body.

    The only field of a recorded response that legitimately varies per call.
    Freezing it would make ``test_distinct_orders_are_not_duplicates`` compare
    one id against itself and pass without checking anything.

    Args:
        response: The recorded response.
        payload: The submitted body, if any.

    Returns:
        The response, with the id substituted when there is one to substitute.
    """
    if payload is None or "client_order_id" not in payload or response.status >= 400:
        return response
    body = json.loads(response.body.decode("utf-8"))
    if not isinstance(body, dict):
        return response
    body["client_order_id"] = payload["client_order_id"]
    return VenueResponse(status=response.status, body=json.dumps(body).encode("utf-8"))


def accepting_transport() -> FixtureTransport:
    """Return a transport that answers every M-PAPER.1 path from a recording.

    Returns:
        The transport.
    """
    return FixtureTransport(
        responses={
            ("POST", "/v2/orders"): VenueResponse(
                status=200, body=fixture("order_submitted.fixture.json")
            ),
            ("DELETE", "/v2/orders"): VenueResponse(status=204, body=b"{}"),
            ("GET", "/v2/orders:by_client_order_id"): VenueResponse(
                status=200, body=fixture("order_filled.fixture.json")
            ),
            ("GET", "/v2/orders"): VenueResponse(
                status=200, body=fixture("open_orders.fixture.json")
            ),
            ("GET", "/v2/positions"): VenueResponse(
                status=200, body=fixture("positions.fixture.json")
            ),
            ("GET", "/v2/account"): VenueResponse(
                status=200, body=fixture("account.fixture.json")
            ),
        }
    )


@pytest.fixture
def transport() -> FixtureTransport:
    """A transport answering every path from a committed recording."""
    return accepting_transport()
