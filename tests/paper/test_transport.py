"""The transport: inside the network guard, and rendering no credential.

Two properties, both of which fail silently if nobody checks them.

**The credential never leaves the object.** A transport holds a key and a
secret and is exactly the kind of object that ends up in a log line, a
traceback, or a debugger's locals pane. ``PaperCredentials`` redacts under
``repr``; these tests check that the transport inherits that rather than
undoing it.

**The default suite opens no socket.** ``tests/conftest.py``'s ``refuse_network``
fixture patches ``urllib.request.urlopen``, which is a chokepoint only because
this package uses the stdlib. The test below reaches for the real endpoint
*without* the ``live`` marker and asserts the guard stops it — which is the only
way to know the guard actually observes this package.
"""

from __future__ import annotations

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.paper.credentials import PaperCredentials
from qrp.paper.endpoint import LIVE_HOST, PAPER_HOST
from qrp.paper.transport import (
    AUTH_HEADERS,
    ContentShapeError,
    UrllibTransport,
    VenueResponse,
    decode_json,
)
from tests.paper.conftest import FAKE_KEY_ID, NEVER_RENDERED, paper_credentials


def transport() -> UrllibTransport:
    """Build the stdlib transport over credentials that authenticate nothing.

    Returns:
        The transport.
    """
    return UrllibTransport(credentials=paper_credentials())


# --- the credential never leaves the object ----------------------------------


def test_the_transports_repr_carries_no_credential() -> None:
    """``repr`` is how a value escapes into a log or a traceback."""
    rendered = repr(transport())

    assert NEVER_RENDERED not in rendered
    assert FAKE_KEY_ID not in rendered
    assert "<redacted>" in rendered


def test_an_f_string_of_the_transport_carries_no_credential() -> None:
    """A log line is an f-string, and an f-string calls ``__str__``."""
    assert NEVER_RENDERED not in f"{transport()}"


def test_the_auth_headers_are_names_and_hold_no_value() -> None:
    """The module holds header NAMES. A value here would be a committed secret."""
    assert AUTH_HEADERS == ("APCA-API-KEY-ID", "APCA-API-SECRET-KEY")


# --- the base URL is checked at construction, before anything is sent --------


def test_a_live_base_url_is_refused_when_the_transport_is_built() -> None:
    """Refused before the first request rather than after the first order."""
    with pytest.raises(InvariantViolationError, match="LIVE trading host"):
        UrllibTransport(
            credentials=PaperCredentials(
                key_id=FAKE_KEY_ID,
                secret_key=NEVER_RENDERED,
                base_url=f"https://{LIVE_HOST}",
            )
        )


def test_the_paper_base_url_builds_a_transport() -> None:
    """The check is not refusing everything."""
    assert transport().credentials.base_url == f"https://{PAPER_HOST}"


# --- the default suite opens no socket ---------------------------------------


def test_an_unmarked_test_cannot_reach_the_paper_venue() -> None:
    """``refuse_network`` observes this package, and here is the proof.

    Deliberately NOT marked ``live``. The guard patches
    ``urllib.request.urlopen``, so it can only see a client that uses it — which
    is why this adapter is stdlib rather than an SDK. If a future change brought
    its own transport, this test would start passing for the wrong reason, so it
    asserts the guard's own message rather than merely that something raised.
    """
    with pytest.raises(AssertionError, match="attempted an outbound HTTP call"):
        transport().request("GET", "/v2/account")


# --- a status code is not evidence of content --------------------------------


def test_an_html_body_is_refused_with_its_kind() -> None:
    """A 200 carrying an error page is the shape M-DATA.1 found in the wild."""
    with pytest.raises(ContentShapeError) as caught:
        decode_json(
            VenueResponse(status=200, body=b"<html><body>nope</body></html>"),
            "the account",
        )

    assert caught.value.kind == "html"


def test_an_empty_body_is_refused_with_its_kind() -> None:
    """A 200 with no bytes is a failed transfer, not an empty result."""
    with pytest.raises(ContentShapeError) as caught:
        decode_json(VenueResponse(status=200, body=b""), "the account")

    assert caught.value.kind == "empty"


def test_a_malformed_body_is_refused_with_its_kind() -> None:
    """Half a JSON document parses far enough to be dangerous."""
    with pytest.raises(ContentShapeError) as caught:
        decode_json(VenueResponse(status=200, body=b'{"cash": "1'), "the account")

    assert caught.value.kind == "malformed"


def test_the_shape_refusal_never_quotes_a_credential() -> None:
    """Messages name what was being read, never how the reader authenticated."""
    with pytest.raises(ContentShapeError) as caught:
        decode_json(VenueResponse(status=200, body=b""), "the account")

    assert NEVER_RENDERED not in str(caught.value)
    assert FAKE_KEY_ID not in str(caught.value)


def test_a_well_formed_body_decodes() -> None:
    """The positive case, so the three refusals are not the only evidence."""
    assert decode_json(
        VenueResponse(status=200, body=b'{"cash": "1.00"}'), "the account"
    ) == {"cash": "1.00"}
