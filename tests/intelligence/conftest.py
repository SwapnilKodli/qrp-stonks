"""Fixtures shared by every intelligence suite.

**No test under ``tests/intelligence`` makes a network call.** The guard is here
rather than in each package so a new source added later inherits it by default
instead of by remembering. It is the M3.1 mechanism, widened: patch
``urllib.request.urlopen`` to fail loudly, and lift it only for a test explicitly
marked ``live``, which is itself skipped unless its own environment flag is set.

Rate limits and terms of use are access **conditions** (`ARCHITECTURE.md` §19). A
suite that reaches a public source on every run eventually gets the operator
blocked, and the block arrives long after the commit that caused it.
"""

from __future__ import annotations

from typing import Final

import pytest


@pytest.fixture(autouse=True)
def refuse_network(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    """Make any outbound HTTP call under ``tests/intelligence`` fail loudly.

    A belt-and-braces guard, not a substitute for fixtures: every test here is
    already served from committed data. It exists because the failure it prevents
    is expensive and delayed.

    ``urllib.request.urlopen`` is the single chokepoint — it is the only path the
    stdlib fetcher can take, and no other HTTP client is in the lockfile's reach.

    Args:
        monkeypatch: pytest's patcher, scoped to one test.
        request: Used to detect the ``live`` marker.
    """
    if request.node.get_closest_marker("live") is not None:
        return

    def _refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError(
            "a test attempted an outbound HTTP call. Intelligence suites run "
            "against committed fixtures only: source rate limits and terms are "
            "conditions of use, and a suite that reaches out on every run "
            "eventually gets the operator blocked (ARCHITECTURE.md 19)."
        )

    monkeypatch.setattr("urllib.request.urlopen", _refuse)


#: Hosts that must never appear in a fixture or a test module. Reserved TLDs are
#: used instead, so a fixture URL that looks live cannot become live by accident.
REAL_SOURCE_HOSTS: Final = (
    "data.sec.gov",
    "api.stlouisfed.org",
    "api.gdeltproject.org",
)
