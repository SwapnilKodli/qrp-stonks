"""Where the tracking server is, and the schemes this platform refuses to use.

MLflow resolves a *tracking URI* by scheme, and the set it accepts is wider than
this platform's: ``file:`` writes runs to a local directory, ``sqlite:`` to a
local file, and ``databricks:`` to a commercial hosted service. Two of those are
silent-success failure modes and the third is a vendor this stack has not
selected, so the type refuses all three rather than documenting them.

Why this is a type and not a comment
------------------------------------

``mlflow-skinny`` declares ``databricks-sdk`` as a **hard** dependency, so the
Databricks client is in the resolved environment whether or not anything uses it.
That is not a technology selection -- ``TECH_STACK.md`` 10.1's decision tree
governs choosing a capability, and nothing here chose Databricks -- but leaving
it merely unused is weaker than making it unreachable.

Refusing every scheme but ``http`` and ``https`` removes the affordance: no
value of :attr:`TrackingEndpoint.uri` can route a run to Databricks, because no
such value can be constructed. That is the ``CLAUDE.md`` discipline of making it
structural rather than tested-for, applied to a dependency rather than to a
method.

The ``file:`` refusal earns its place separately. A tracking client pointed at a
local directory records runs successfully, reports success, and leaves nothing
any other process can read -- indistinguishable from working until somebody looks
for the run.
"""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass
from typing import Final

from qrp.core.exceptions import InvariantViolationError

#: The only schemes a tracking endpoint may carry. Not a default and not a
#: preference: every other scheme MLflow accepts is either a local store that
#: fails silently or a vendor outside TECH_STACK.md.
PERMITTED_SCHEMES: Final = frozenset({"http", "https"})


@dataclass(frozen=True, slots=True)
class TrackingEndpoint:
    """An HTTP MLflow tracking server.

    Attributes:
        uri: The server's base URI, e.g. ``http://localhost:5000``.
    """

    uri: str

    def __post_init__(self) -> None:
        """Refuse a URI that is not an HTTP tracking server.

        Raises:
            InvariantViolationError: If the URI carries no host, or a scheme
                outside :data:`PERMITTED_SCHEMES`.
        """
        parts = urllib.parse.urlsplit(self.uri)
        if parts.scheme not in PERMITTED_SCHEMES:
            raise InvariantViolationError(
                f"{self.uri!r} is not an HTTP tracking endpoint (scheme "
                f"{parts.scheme!r}). MLflow also resolves 'file:' and 'sqlite:', "
                f"which record runs to a local store nothing else reads, and "
                f"'databricks:', a hosted service TECH_STACK.md does not select. "
                f"Permitted: {sorted(PERMITTED_SCHEMES)}."
            )
        if not parts.netloc:
            raise InvariantViolationError(
                f"{self.uri!r} carries no host. A scheme alone does not name a "
                f"server, and a client pointed at nothing reports the same "
                f"success as one pointed at the wrong thing."
            )
