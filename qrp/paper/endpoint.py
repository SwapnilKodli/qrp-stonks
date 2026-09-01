"""The paper endpoint, and why the live one is not expressible here.

Alpaca issues **separate keys and a separate base URL** for paper and live
(ADR-0047). The obvious design points a ``base_url`` at whichever the operator
configured, which makes "we only trade paper" a property of a configuration file
nobody re-reads. `roadmap.md` M-PAPER.1 §0.3 rejects that: under the Founder's
ruling that paper is *the operating mode rather than a stage*, this adapter will
run for months without anyone looking at its wiring again.

So the host is **not an input to anything**. There is one module constant, it is
interpolated directly into the only URL this package builds, and no function in
``qrp.paper`` accepts a host, a base URL or an endpoint. A live host is not
"defaulted away from" — there is no expression in this package that produces one.

Three properties make that mechanical rather than asserted, and
``tests/paper/test_live_endpoint_is_unreachable.py`` walks the AST of every
shipped module in this package to check them:

1. :data:`PAPER_HOST` is assigned once, to a literal, and **must begin with the
   ``paper-`` prefix**. Alpaca's live host is ``api.alpaca.markets`` and its
   paper host is ``paper-api.alpaca.markets``, so a constant constrained to that
   prefix cannot name the live venue.
2. No string literal anywhere in ``qrp.paper`` carries a scheme followed by a
   host, and every URL f-string interpolates :data:`PAPER_HOST` immediately after
   its ``://``.
3. :func:`paper_url` takes a path and nothing else, and it is the only thing the
   transport hands to ``urllib``.

:func:`require_paper_endpoint` then closes the remaining hole, which is not a
code path but a person: ``ALPACA_PAPER_BASE_URL`` exists in ``.env`` and the
Founder could paste the live URL into it. It is never used to build a request —
it is **checked**, and a live URL there is refused by name rather than silently
ignored. Ignoring it would be worse than using it: the operator would believe
they had configured live and would be trading paper without knowing which.
"""

from __future__ import annotations

import urllib.parse
from typing import Final

from qrp.core.exceptions import InvariantViolationError

#: The required prefix on :data:`PAPER_HOST`. The structural claim of this
#: module in one constant: Alpaca's paper venue is the ``paper-`` prefixed host
#: and its live venue is not, so a host constrained to this prefix is a host that
#: cannot be live.
PAPER_PREFIX: Final = "paper-"

#: The only host this package can reach. Interpolated directly; never a
#: parameter, never read from configuration, never assembled.
PAPER_HOST: Final = "paper-api.alpaca.markets"

#: Alpaca's live host. Present **only** so :func:`require_paper_endpoint` can
#: name it when refusing — a refusal that says "this is not the paper endpoint"
#: without saying what it recognised is a refusal the operator argues with. It is
#: never interpolated into a URL, and the AST walk asserts that no scheme literal
#: is ever followed by it.
LIVE_HOST: Final = "api.alpaca.markets"


def paper_url(path: str) -> str:
    """Build the full URL for one paper-endpoint path.

    The single point at which a URL exists in this package. Note the signature:
    there is no host parameter, so no caller — however configured, however
    mistaken — can aim this anywhere else.

    Args:
        path: The absolute request path, beginning with ``/``.

    Returns:
        The absolute URL against the paper host.

    Raises:
        InvariantViolationError: If the path is not absolute or smuggles an
            authority section. ``//evil.example/x`` is a *protocol-relative URL*,
            not a path: joined naively it would replace the host, which is the
            one thing this module exists to prevent.
    """
    if not path.startswith("/"):
        raise InvariantViolationError(
            f"a paper endpoint path must begin with '/'; got {path!r}. A "
            f"relative path would be resolved against whatever came before it, "
            f"and this module's whole guarantee is that nothing before it "
            f"chooses a host."
        )
    if path.startswith("//"):
        raise InvariantViolationError(
            f"a paper endpoint path may not begin with '//'; got {path!r}. That "
            f"is a protocol-relative URL and its next segment is an AUTHORITY, "
            f"not a path segment -- it would name a host, which is precisely the "
            f"expression this package must not be able to produce."
        )
    return f"https://{PAPER_HOST}{path}"


def require_paper_endpoint(base_url: str) -> None:
    """Refuse a configured base URL that is not the paper endpoint.

    Never used to build a request. ``ALPACA_PAPER_BASE_URL`` is checked here and
    then plays no part in addressing: :func:`paper_url` ignores it entirely.
    What this catches is the human error the code cannot have — a live URL
    pasted into the paper variable — and it catches it **loudly**, because
    silently ignoring the value would leave an operator convinced they had
    pointed the platform somewhere it has never been.

    Args:
        base_url: The value of ``ALPACA_PAPER_BASE_URL``.

    Raises:
        InvariantViolationError: If the URL does not name :data:`PAPER_HOST`.
            The message names the live host when it recognises it, because
            "wrong host" without saying which one is a refusal nobody can act on.
    """
    host = (urllib.parse.urlsplit(base_url.strip()).hostname or "").lower()
    if host == PAPER_HOST:
        return
    recognised = (
        " That is Alpaca's LIVE trading host."
        if host == LIVE_HOST
        else " No host could be determined from it."
        if not host
        else ""
    )
    raise InvariantViolationError(
        f"ALPACA_PAPER_BASE_URL names {host or 'nothing'!r}, not {PAPER_HOST!r}."
        f"{recognised} This value does not address anything -- qrp.paper builds "
        f"every URL from a module constant and cannot express another host -- so "
        f"the request would have gone to the paper venue regardless. It is "
        f"refused rather than ignored: an operator who believes they configured "
        f"one venue and reached another has lost the ability to say where their "
        f"orders went."
    )
