"""The schemes a tracking endpoint refuses, and why each refusal is not cosmetic.

Two of the three refused schemes are silent-success failures and the third is a
vendor outside ``tech_stack.md``. All three are refused by construction, so the
guarantee is a property of the type rather than a rule somebody follows.
"""

from __future__ import annotations

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.experiment_tracking.endpoint import PERMITTED_SCHEMES, TrackingEndpoint


def test_an_http_endpoint_is_accepted() -> None:
    """The control. A refusal that fired on everything would block every run."""
    assert TrackingEndpoint("http://localhost:5000").uri == "http://localhost:5000"
    assert TrackingEndpoint("https://localhost:5000").uri == "https://localhost:5000"


def test_a_databricks_endpoint_cannot_be_constructed() -> None:
    """``mlflow-skinny`` hard-depends on ``databricks-sdk``; this makes it unreachable.

    The dependency is irreducible -- it is declared by the ratified client
    itself, not chosen here. What is avoidable is any value that would exercise
    it, and refusing the scheme removes every one of them.
    """
    with pytest.raises(InvariantViolationError, match="not an HTTP tracking endpoint"):
        TrackingEndpoint("databricks://some-workspace")


@pytest.mark.parametrize("uri", ["file:///tmp/mlruns", "sqlite:///mlruns.db"])
def test_a_local_store_endpoint_is_refused(uri: str) -> None:
    """A local store records runs successfully and shows them to nobody.

    This is the failure mode that is indistinguishable from success until
    somebody goes looking for a run, which is why it is refused rather than
    warned about.
    """
    with pytest.raises(InvariantViolationError, match="not an HTTP tracking endpoint"):
        TrackingEndpoint(uri)


def test_a_scheme_without_a_host_is_refused() -> None:
    """A scheme alone does not name a server."""
    with pytest.raises(InvariantViolationError, match="carries no host"):
        TrackingEndpoint("http://")


def test_the_permitted_set_is_exactly_http_and_https() -> None:
    """Pinned, so widening it becomes a visible edit rather than a drift."""
    assert frozenset({"http", "https"}) == PERMITTED_SCHEMES
