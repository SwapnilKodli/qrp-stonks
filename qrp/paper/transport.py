"""The one thing in ``qrp.paper`` that touches a network, and the seam over it.

`roadmap.md` M-PAPER.1 §0.5: no SDK and no new dependency. This is stdlib
``urllib.request``, which is deliberate rather than merely frugal — it is the
chokepoint ``tests/conftest.py``'s ``refuse_network`` fixture patches. A client
library brings its own transport and would slip past that guard entirely, which
is the blind spot ADR-0027 records for MLflow. Keeping the call here keeps this
package inside the guard: an unmarked test that reached Alpaca would fail loudly
rather than succeed quietly.

The seam
--------

:class:`Transport` is a Protocol declared **in the consumer**, the same shape
``qrp/data/market/ecb.py`` and ``qrp/intelligence/filings`` use. The default
suite injects a transport backed by committed fixtures and makes no network
call; the one ``@pytest.mark.live`` test injects :class:`UrllibTransport`. The
adapter above cannot tell them apart, which is what makes the fixture tests
evidence about the shipped code rather than about a double.

Credentials
-----------

The key and secret are sent as request headers and appear nowhere else. No
message in this module renders a header, a value, a prefix or a length; failures
name the **method and path** only. :class:`PaperCredentials` redacts under
``repr``, so the dataclass ``repr`` of a transport holding one is already safe —
asserted in ``tests/paper/test_transport.py`` rather than assumed.

A status code is not evidence of content
-----------------------------------------

The M-DATA.1 survey found BSE answering HTTP 200 with an HTML error page.
:func:`decode_json` therefore refuses on shape, with three distinguishable
kinds, before anything reads a field off the result.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Final, Protocol

from qrp.core.exceptions import QRPError
from qrp.paper.credentials import PaperCredentials
from qrp.paper.endpoint import paper_url, require_paper_endpoint

#: The two headers Alpaca authenticates with, in order: key id, then secret.
#: Header **names**; no credential value is recorded in this module and nothing
#: here logs a request.
#:
#: One tuple rather than two named constants, deliberately. A constant whose NAME
#: says "secret" and whose VALUE is a string literal reads to flake8-bandit as a
#: committed credential (S105) -- and the answer to a false positive is to remove
#: the ambiguity, not to add a per-file carve-out that would then also silence a
#: real one.
AUTH_HEADERS: Final[tuple[str, str]] = ("APCA-API-KEY-ID", "APCA-API-SECRET-KEY")


class PaperVenueError(QRPError):
    """A failure talking to the paper venue.

    A ``qrp.core`` exception rather than a ``urllib`` one: the
    :class:`~qrp.core.ports.trading.ExecutionPort` conformance suite requires
    that no adapter-native exception crosses the port, because handling code
    that imports ``urllib.error`` cannot be shared with a runtime that does not.
    """


class ContentShapeError(PaperVenueError):
    """The response was not the JSON it claimed to be.

    Attributes:
        kind: Which way it was wrong -- ``"empty"``, ``"html"`` or
            ``"malformed"``. Carried as a field so a caller distinguishes the
            three without matching on prose. They have different causes: an
            empty body is a failed transfer, an HTML body is an interposed proxy
            or an error page behind a 200, and a malformed body is a truncated
            read.
    """

    def __init__(self, kind: str, message: str) -> None:
        """Record the kind alongside the message.

        Args:
            kind: ``"empty"``, ``"html"`` or ``"malformed"``.
            message: What went wrong and why it is refused rather than parsed.
        """
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True, slots=True)
class VenueResponse:
    """One response from the paper venue, reduced to what a caller needs.

    Attributes:
        status: The HTTP status. Non-2xx statuses are **returned, not raised**:
            Alpaca reports a rejected order and a duplicate client order id with
            a 4xx, and both are outcomes this platform must map onto the order
            FSM rather than exceptions it must catch.
        body: The raw bytes, unparsed.
    """

    status: int
    body: bytes


class Transport(Protocol):
    """Make one request to the paper venue and return the response.

    Declared in the consumer, so a test supplies bytes without a socket.
    """

    def request(
        self, method: str, path: str, payload: Mapping[str, object] | None = None
    ) -> VenueResponse:
        """Perform one request.

        Args:
            method: The HTTP method.
            path: The absolute request path. **Not a URL** — the host is not
                expressible here; see :mod:`qrp.paper.endpoint`.
            payload: The JSON body, if any.

        Returns:
            The response, whatever its status.
        """
        ...


@dataclass(frozen=True)
class UrllibTransport:
    """The stdlib transport. No dependency, and inside ``refuse_network``'s reach.

    Attributes:
        credentials: The paper account's credentials. Sent as headers and
            rendered nowhere: :class:`PaperCredentials` redacts under ``repr``,
            so this dataclass's own ``repr`` is safe by inheritance rather than
            by a rule someone has to remember.
        timeout_seconds: Bound on a single request. An unbounded request against
            a venue is a runtime that hangs instead of reporting.
    """

    credentials: PaperCredentials
    timeout_seconds: float = field(default=30.0)

    def __post_init__(self) -> None:
        """Refuse a configured base URL that is not the paper endpoint.

        Checked at construction rather than per request, so the refusal happens
        before anything is sent rather than after the first order.

        Raises:
            InvariantViolationError: If ``ALPACA_PAPER_BASE_URL`` names anything
                but the paper host. See
                :func:`~qrp.paper.endpoint.require_paper_endpoint` for why it is
                refused rather than ignored.
        """
        require_paper_endpoint(self.credentials.base_url)

    def request(
        self, method: str, path: str, payload: Mapping[str, object] | None = None
    ) -> VenueResponse:
        """Perform one request against the paper endpoint.

        Args:
            method: The HTTP method.
            path: The absolute request path.
            payload: The JSON body, if any.

        Returns:
            The response. A 4xx or 5xx is returned rather than raised — see
            :class:`VenueResponse`.

        Raises:
            PaperVenueError: If the endpoint could not be reached at all. The
                message names the method and the path, never a header.
        """
        url = paper_url(path)
        if not url.startswith("https://"):
            raise PaperVenueError(
                f"refusing to send {method} {path} over a non-HTTPS URL. This is "
                f"the check S310 asks for, performed one line above the call "
                f"rather than waived: a credential header on a plaintext request "
                f"is a disclosed credential."
            )
        key_header, secret_header = AUTH_HEADERS
        request = urllib.request.Request(
            url,
            method=method,
            data=None if payload is None else json.dumps(payload).encode("utf-8"),
            headers={
                key_header: self.credentials.key_id,
                secret_header: self.credentials.secret_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(
                request, timeout=self.timeout_seconds
            ) as response:
                return VenueResponse(
                    status=int(response.status), body=bytes(response.read())
                )
        except urllib.error.HTTPError as error:
            # Alpaca reports a rejected order and a duplicate client order id
            # with a 4xx carrying a JSON body. urllib raises those; the body is
            # the answer, so it is read and returned rather than discarded.
            return VenueResponse(status=int(error.code), body=bytes(error.read()))
        except urllib.error.URLError as error:
            raise PaperVenueError(
                f"could not reach the paper endpoint for {method} {path}: {error}"
            ) from error


def decode_json(response: VenueResponse, what: str) -> Any:
    """Decode a response body, refusing anything that is not JSON.

    **A status code is not evidence of content.** The M-DATA.1 survey found a
    source answering 200 with an HTML error page; anything that trusts the
    status reads that page as data.

    Args:
        response: The response.
        what: What was being read, for the message. Never a credential.

    Returns:
        The decoded body.

    Raises:
        ContentShapeError: With ``kind`` of ``"empty"``, ``"html"`` or
            ``"malformed"``.
    """
    if not response.body:
        raise ContentShapeError(
            "empty",
            f"the paper venue answered HTTP {response.status} with no bytes when "
            f"reading {what}. That is a failed transfer or an interposed proxy, "
            f"not an empty result, and reading it as 'nothing there' would make "
            f"a lost order indistinguishable from no order.",
        )
    head = response.body[:512].lstrip().lower()
    if head.startswith((b"<!doctype", b"<html")) or b"<html" in head:
        raise ContentShapeError(
            "html",
            f"the paper venue answered HTTP {response.status} with an HTML "
            f"document when reading {what}. This is the shape the M-DATA.1 "
            f"survey found behind a 200: an error page carrying a success "
            f"status. Refused rather than parsed.",
        )
    try:
        return json.loads(response.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ContentShapeError(
            "malformed",
            f"the paper venue's answer for {what} is neither HTML nor valid "
            f"JSON ({error}). That is what a truncated read looks like, and half "
            f"an order book parses.",
        ) from error
