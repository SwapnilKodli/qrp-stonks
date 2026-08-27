"""Access compliance, shared by every intelligence source.

Rate limits and terms of use are **conditions of access**, not performance
settings (`architecture.md` §19). Breaching them gets the operator blocked from a
public source the whole intelligence layer depends on, and the block arrives long
after the commit that caused it.

Three things are asserted here, at the level where they actually hold — across all
sources rather than per package:

- **One rate limiter**, M3.1's, reused rather than reimplemented. Two limiters
  over one process is two ways to breach a ceiling.
- **Zero network calls** in the default suite, with the real-host-literal check
  that caught a genuine defect at M3.1.
- **The credential never reaches a log line or a cache path**, which are the two
  places a leaked key persists longest.

Every rate-limit test drives the injected ``Clock``. **No sleeps.**
"""

from __future__ import annotations

import inspect
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

import pytest

import qrp.intelligence as intelligence_package
from qrp.intelligence.filings.client import RateLimiter
from qrp.intelligence.macro import MacroIngestor
from qrp.intelligence.news import NewsIngestor
from qrp.intelligence.sources import (
    CREDENTIAL_PARAMETERS,
    REDACTED_PARAMETER,
    SourceFetchError,
    SourceSession,
    redact_url,
)
from tests.conftest import REAL_SOURCE_HOSTS, FakeClock
from tests.intelligence.macro.conftest import SERIES, TEST_API_KEY

#: The ceiling used by both new sources.
CEILING: Final = 5.0

#: Root of the **whole** test tree. Widened from ``tests/intelligence`` when the
#: network guard was hoisted to the root conftest (governance.md §8.4): a scan
#: that covers only the package which happens to own the deny-list leaves every
#: other suite free to hardcode a live endpoint. The guard and the scan now share
#: one scope, which is the point — they are two halves of the same rule.
TEST_ROOT: Final = Path(__file__).parents[1]

#: Root of the intelligence package. Resolved from the imported module rather
#: than ``__import__("qrp.intelligence")``, which returns the *top-level* ``qrp``
#: package and would silently widen every scan below to the whole codebase.
PACKAGE_ROOT: Final = Path(str(intelligence_package.__file__)).parent

#: Files exempt from the real-host scan, each for a stated reason. Listed
#: explicitly rather than inferred, so an exemption is a decision somebody made
#: and not a pattern that quietly widened.
#:
#: ``conftest.py``           defines the deny-list itself.
#: this module              names the hosts it is scanning for.
#: ``test_architecture.py`` holds the opt-in ``live`` EDGAR test, which must
#:                          name the real endpoint, and the scan asserting the
#:                          package does not hardcode it.
HOST_SCAN_EXEMPT: Final = frozenset(
    {"conftest.py", "test_architecture.py", Path(__file__).name}
)


# --- one limiter, reused ----------------------------------------------------


def test_both_new_sources_use_the_m31_limiter() -> None:
    """There is exactly one rate limiter in the platform.

    Asserted by identity rather than by behaviour: a second implementation that
    agreed today would drift the first time one was tuned, and the symptom would
    be an IP block rather than a test failure.
    """
    import qrp.intelligence.sources as sources

    # `vars()` rather than attribute access: the name is imported for use, not
    # re-exported, and `mypy --strict` is right to refuse the attribute form.
    assert vars(sources)["RateLimiter"] is RateLimiter


def test_twenty_rapid_requests_are_capped_at_the_configured_rate() -> None:
    """The ceiling, asserted as elapsed time on the injected clock.

    Twenty requests at five per second cannot complete in under three seconds
    once the initial burst of five is spent. The clock advances only by the
    delays the limiter demands, which is what the production caller does.
    """
    limiter = RateLimiter(per_second=CEILING, capacity=CEILING)
    clock = FakeClock(current=datetime(2026, 4, 15, 9, 0, tzinfo=UTC))
    start = clock.now()

    for _ in range(20):
        wait = limiter.reserve(clock.now())
        if wait:
            clock.advance(wait)

    elapsed = clock.now() - start
    assert elapsed >= timedelta(seconds=3.0), (
        f"20 requests completed in {elapsed}, which exceeds {CEILING}/s and "
        f"would breach the source's terms of use (architecture.md 19)"
    )


# --- the credential never leaks ---------------------------------------------


def test_a_credential_on_the_wire_is_redacted_before_it_is_recorded() -> None:
    """A log line and a cache filename are where a leaked key persists longest.

    FRED takes its key as a query parameter, so an unredacted URL is a credential
    in plain text in the two artifacts most likely to outlive the run — one
    shipped to an aggregator and retained for a year, the other sitting on disk.
    """
    url = (
        f"https://alfred.invalid/fred/series/observations"
        f"?api_key={TEST_API_KEY}&series_id={SERIES}"
    )

    redacted = redact_url(url)

    assert TEST_API_KEY in url, "the key must genuinely reach the wire"
    assert TEST_API_KEY not in redacted
    assert REDACTED_PARAMETER in redacted
    assert f"series_id={SERIES}" in redacted


@pytest.mark.parametrize("parameter", CREDENTIAL_PARAMETERS)
def test_every_credential_parameter_is_redacted(parameter: str) -> None:
    """Sources spell the parameter differently; all of them are stripped.

    Args:
        parameter: A credential-bearing query-parameter name.
    """
    url = f"https://source.invalid/data?{parameter}=super-secret&series_id=X"

    redacted = redact_url(url)

    assert "super-secret" not in redacted
    assert "series_id=X" in redacted


def test_a_url_without_a_query_is_returned_unchanged() -> None:
    """Redaction is total and does not mangle a bare URL."""
    assert redact_url("https://source.invalid/data") == "https://source.invalid/data"


def test_a_user_agent_carrying_a_credential_is_refused() -> None:
    """The header is sent in clear text on every request."""
    from qrp.core.exceptions import InvariantViolationError

    with pytest.raises(InvariantViolationError, match="credential"):
        SourceSession(
            name="news",
            base_url="https://news.invalid",
            user_agent="QRP token=abc123 research@example.invalid",
            requests_per_second=CEILING,
        )


def test_a_missing_user_agent_fails_loudly() -> None:
    """Several public sources refuse a request without one."""
    from qrp.core.exceptions import InvariantViolationError

    with pytest.raises(InvariantViolationError, match="mandatory"):
        SourceSession(
            name="news",
            base_url="https://news.invalid",
            user_agent="   ",
            requests_per_second=CEILING,
        )


def test_an_unnamed_source_is_refused() -> None:
    """The name is how an operator attributes a rate-limit breach."""
    from qrp.core.exceptions import InvariantViolationError

    with pytest.raises(InvariantViolationError, match="must be named"):
        SourceSession(
            name="  ",
            base_url="https://news.invalid",
            user_agent="QRP Research research@example.invalid",
            requests_per_second=CEILING,
        )


def test_no_fixture_contains_a_plausible_live_credential() -> None:
    """A real key committed to a fixture is a key leaked permanently.

    The placeholder is recognisable as one. This asserts nothing longer or more
    entropic has crept in beside it.
    """
    for path in sorted(TEST_ROOT.rglob("*.json")):
        text = path.read_text(encoding="utf-8")
        assert "api_key" not in text, (
            f"{path.name} carries an api_key field; credentials belong in a "
            f"secret store, never in a committed fixture"
        )


# --- zero network calls -----------------------------------------------------


def test_no_test_module_points_at_a_real_source_host() -> None:
    """Fixtures are served from reserved TLDs that can never resolve.

    A fixture served from a URL that looks live is one keystroke from becoming
    live. This check caught a genuine defect at M3.1 and is widened here to
    every source.
    """
    offenders: list[str] = []
    for path in sorted(TEST_ROOT.rglob("*.py")):
        if path.name in HOST_SCAN_EXEMPT:
            continue
        text = path.read_text(encoding="utf-8")
        offenders.extend(
            f"{path.name}:{host}" for host in REAL_SOURCE_HOSTS if host in text
        )

    assert offenders == [], f"{offenders} reference a real source host"


def test_no_fixture_points_at_a_real_source_host() -> None:
    """The same rule for committed data, where it is easier to overlook."""
    offenders: list[str] = []
    for path in sorted(TEST_ROOT.rglob("*.json")):
        text = path.read_text(encoding="utf-8")
        offenders.extend(
            f"{path.name}:{host}" for host in REAL_SOURCE_HOSTS if host in text
        )

    assert offenders == []


def test_the_network_guard_is_active() -> None:
    """The guard fires when something tries to reach out.

    A monkeypatch that silently failed to apply would leave the suite one
    mistake away from live traffic, and nothing would say so.
    """
    from qrp.intelligence.filings import UrllibFetcher

    with pytest.raises(AssertionError, match="outbound HTTP call"):
        UrllibFetcher().get("https://source.invalid/anything.json", {})


def test_no_intelligence_module_reads_a_wall_clock() -> None:
    """Time enters through the injected ``Clock`` and nowhere else.

    An AST walk, not a substring search: these modules discuss ``datetime.now()``
    in their docstrings precisely in order to forbid it.
    """
    import ast

    forbidden = {("datetime", "now"), ("time", "time")}
    offenders: list[str] = []

    for path in sorted(PACKAGE_ROOT.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            if (
                isinstance(function, ast.Attribute)
                and isinstance(function.value, ast.Name)
                and (function.value.id, function.attr) in forbidden
            ):
                offenders.append(f"{path.name}:{node.lineno}")

    assert offenders == []


def test_no_http_type_crosses_an_ingestor_surface() -> None:
    """Transport concepts stop at the adapter.

    A consumer that could see one would make swapping the client a domain
    change rather than a configuration change.
    """
    from typing import get_type_hints

    forbidden = {"urllib", "http", "socket", "httpresponse"}
    for ingestor in (NewsIngestor, MacroIngestor):
        for name, member in inspect.getmembers(ingestor, inspect.isfunction):
            if name.startswith("_"):
                continue
            rendered = str(get_type_hints(member)).lower()
            assert not any(token in rendered for token in forbidden), (
                f"{ingestor.__name__}.{name} names a transport type"
            )


def test_source_failures_are_core_exceptions() -> None:
    """The domain handles a failure without importing the transport."""
    from qrp.core.exceptions import QRPError

    assert issubclass(SourceFetchError, QRPError)
