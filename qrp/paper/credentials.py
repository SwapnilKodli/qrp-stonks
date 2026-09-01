"""Alpaca paper credentials: read from the environment, never defaulted.

ADR-0006 splits code from configuration, and `architecture.md` §14.2 forbids an
inline secret value anywhere in configuration. These three values are read from
the process environment with **no defaults**, and their absence is refused at
construction rather than surfacing later as an authentication error against a
venue.

What the refusal says, and what it must never say
--------------------------------------------------

The message names **the variable and where to get it**. It never names a value,
never a prefix of one, and never a length. A credential that reaches a log, an
exception or a traceback has been disclosed — and an exception is the most
widely-copied text in any incident.

Paper only, and the reason it is structural
--------------------------------------------

Alpaca issues **separate keys and a separate base URL** for paper and live.
Holding a live key here does not make this package trade live: the adapter
cannot express a live host at all, so a live key produces failing requests
against the paper endpoint. That is the intended direction of failure, and it is
enforced in `qrp.paper.endpoint` rather than promised here.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Final

from qrp.core.exceptions import InvariantViolationError

#: The three variables, and where the Founder obtains each. Kept as data so the
#: refusal message and the documentation cannot drift apart.
REQUIRED: Final[tuple[tuple[str, str], ...]] = (
    (
        "ALPACA_PAPER_KEY_ID",
        "Alpaca dashboard -> Paper Trading -> API Keys (the key ID)",
    ),
    (
        "ALPACA_PAPER_SECRET_KEY",
        "Alpaca dashboard -> Paper Trading -> API Keys (shown ONCE at "
        "generation; it cannot be retrieved afterwards)",
    ),
    (
        "ALPACA_PAPER_BASE_URL",
        "Alpaca dashboard -> Paper Trading (the paper endpoint URL)",
    ),
)


@dataclass(frozen=True, slots=True)
class PaperCredentials:
    """One paper account's credentials.

    Attributes:
        key_id: The API key ID.
        secret_key: The API secret. **Never rendered.**
        base_url: The paper endpoint.

    Raises:
        InvariantViolationError: If any field is blank.
    """

    key_id: str
    secret_key: str
    base_url: str

    def __post_init__(self) -> None:
        """Refuse a blank field.

        Raises:
            InvariantViolationError: Naming which field, never its value.
        """
        for name in ("key_id", "secret_key", "base_url"):
            if not str(getattr(self, name)).strip():
                raise InvariantViolationError(
                    f"paper credentials have a blank {name}. Every field is "
                    f"required and none is defaulted: a credential guessed from "
                    f"a default authenticates as somebody, and the somebody is "
                    f"not chosen by the person running this."
                )

    def __repr__(self) -> str:
        """Render without the secret.

        The default dataclass ``repr`` would print every field, and a repr
        reaches logs, tracebacks and debuggers. Overridden so the secret cannot
        leave this object by the most ordinary route there is.

        Returns:
            A representation naming the account, never its secret.
        """
        return (
            f"PaperCredentials(key_id=<redacted>, secret_key=<redacted>, "
            f"base_url={self.base_url!r})"
        )

    def __str__(self) -> str:
        """Render without the secret.

        Returns:
            The same redacted form as :meth:`__repr__`.
        """
        return repr(self)


def from_environment(environ: dict[str, str] | None = None) -> PaperCredentials:
    """Read the three variables, refusing when any is absent.

    Args:
        environ: The mapping to read. Defaults to the process environment;
            injected so a test can exercise the refusal without mutating it.

    Returns:
        The credentials.

    Raises:
        InvariantViolationError: If any variable is unset or empty. The message
            names every missing variable and where to get it — **never a
            value**.
    """
    source = os.environ if environ is None else environ
    missing = [
        (name, where) for name, where in REQUIRED if not source.get(name, "").strip()
    ]
    if missing:
        lines = "\n  ".join(f"{name} -- {where}" for name, where in missing)
        raise InvariantViolationError(
            f"{len(missing)} Alpaca paper credential(s) are unset. Copy "
            f".env.example to .env and fill them in:\n  {lines}\n"
            f"They are read with no default, because a default would "
            f"authenticate as an account nobody chose. Nothing here prints a "
            f"credential value, including this message."
        )
    return PaperCredentials(
        key_id=source["ALPACA_PAPER_KEY_ID"].strip(),
        secret_key=source["ALPACA_PAPER_SECRET_KEY"].strip(),
        base_url=source["ALPACA_PAPER_BASE_URL"].strip(),
    )
