"""The shared source layer: URLs, caching, throttling and failure classification.

This module sits under both new sources, so a defect here is a defect in two
places at once — and it carries the credential, which makes its cache and log
paths the highest-consequence code in the milestone.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from qrp.core.exceptions import QRPError
from qrp.data.historical import Lineage
from qrp.intelligence.filings.client import HttpResponse, RateLimiter
from qrp.intelligence.sources import (
    SourceClient,
    SourceFetchError,
    SourceSession,
)
from tests.conftest import CapturingLogger, FakeClock
from tests.intelligence.filings.conftest import RecordingFetcher

NOW = datetime(2026, 4, 15, 9, 0, tzinfo=UTC)
LINEAGE = Lineage(run_id="r", config_hash="c", correlation_id="x")
BASE = "https://source.invalid"
AGENT = "QRP Research (test) research@example.invalid"


def client(
    responses: dict[str, HttpResponse],
    *,
    logger: CapturingLogger | None = None,
    api_key: str | None = None,
    cache_dir: Path | None = None,
) -> tuple[SourceClient, RecordingFetcher]:
    """Build a client over a fixture response table.

    Args:
        responses: URL to response.
        logger: Capturing logger, or ``None`` for a fresh one.
        api_key: Resolved credential, or ``None`` for an open source.
        cache_dir: Cache root, or ``None`` to disable caching.

    Returns:
        The client and its fetcher.
    """
    fetcher = RecordingFetcher(responses)
    return (
        SourceClient(
            session=SourceSession(
                name="probe",
                base_url=BASE,
                user_agent=AGENT,
                requests_per_second=5.0,
                api_key=api_key,
                cache_dir=cache_dir,
            ),
            fetcher=fetcher,
            limiter=RateLimiter(per_second=5, capacity=5),
            clock=FakeClock(current=NOW),
            logger=logger or CapturingLogger(),
            lineage=LINEAGE,
        ),
        fetcher,
    )


def ok(payload: dict[str, object]) -> HttpResponse:
    """Build a 200 response carrying JSON.

    Args:
        payload: The body.

    Returns:
        The response.
    """
    return HttpResponse(
        status=200, headers={}, body=json.dumps(payload).encode("utf-8")
    )


# --- URL construction -------------------------------------------------------


def test_parameters_are_sorted_so_a_cache_key_is_stable() -> None:
    """Parameter order must not change the URL.

    Two callers passing the same parameters in different orders must hit the same
    cache entry, or the cache silently halves its own hit rate and the request
    rate creeps toward the ceiling.
    """
    source, fetcher = client(
        {f"{BASE}/data?a=1&b=2": ok({"ok": True})},
    )

    source.fetch_json("data", {"b": "2", "a": "1"})

    assert fetcher.calls == [f"{BASE}/data?a=1&b=2"]


def test_a_path_with_no_parameters_has_no_query() -> None:
    """A bare URL is not decorated with an empty query string."""
    source, fetcher = client({f"{BASE}/status": ok({"ok": True})})

    source.fetch_json("status", {})

    assert fetcher.calls == [f"{BASE}/status"]


def test_the_credential_is_appended_by_the_client() -> None:
    """No caller ever handles the key, so no caller can log it."""
    url = f"{BASE}/data?api_key=k-123&series=X"
    source, fetcher = client({url: ok({"ok": True})}, api_key="k-123")

    source.fetch_json("data", {"series": "X"})

    assert fetcher.calls == [url]


# --- failure classification -------------------------------------------------


@pytest.mark.parametrize("status", [429, 503])
def test_a_throttling_response_is_reported_not_retried(status: int) -> None:
    """Being asked to slow down is a condition to honour, not an error to loop on.

    Args:
        status: The throttling status.
    """
    source, _ = client(
        {f"{BASE}/data": HttpResponse(status=status, headers={}, body=b"{}")}
    )

    with pytest.raises(SourceFetchError, match="slow down"):
        source.fetch_json("data", {})


def test_a_non_200_is_reported_with_a_redacted_url() -> None:
    """The failure message must not leak the credential either."""
    url = f"{BASE}/data?api_key=k-123"
    source, _ = client(
        {url: HttpResponse(status=404, headers={}, body=b"{}")}, api_key="k-123"
    )

    with pytest.raises(SourceFetchError) as excinfo:
        source.fetch_json("data", {})

    assert "k-123" not in str(excinfo.value)
    assert "REDACTED" in str(excinfo.value)


def test_a_non_json_body_is_reported() -> None:
    """An HTML error page where JSON was expected fails with a clear message."""
    source, _ = client(
        {f"{BASE}/data": HttpResponse(status=200, headers={}, body=b"<html/>")}
    )

    with pytest.raises(SourceFetchError, match="not valid JSON"):
        source.fetch_json("data", {})


def test_a_json_array_is_rejected() -> None:
    """Valid JSON of the wrong shape is still wrong."""
    source, _ = client(
        {f"{BASE}/data": HttpResponse(status=200, headers={}, body=b"[1,2]")}
    )

    with pytest.raises(SourceFetchError, match="expected a JSON object"):
        source.fetch_json("data", {})


def test_failures_are_core_exceptions() -> None:
    """The domain handles them without importing the transport."""
    assert issubclass(SourceFetchError, QRPError)


@pytest.mark.parametrize(
    ("header", "seconds"),
    [("30", 30), ("", 1), ("soon", 1), ("-5", 0), ("999999", 120)],
)
def test_retry_after_is_bounded_and_total(header: str, seconds: int) -> None:
    """A hostile or malformed header must not park a run for a day.

    Args:
        header: The raw ``Retry-After`` value.
        seconds: The delay that should be honoured.
    """
    source, _ = client({})
    response = HttpResponse(status=429, headers={"retry-after": header}, body=b"{}")

    assert source.retry_after(response) == timedelta(seconds=seconds)


# --- caching ----------------------------------------------------------------


def test_a_cached_response_avoids_a_second_request(tmp_path: Path) -> None:
    """The cheapest way to stay under a ceiling is not to make the request."""
    source, fetcher = client(
        {f"{BASE}/data": ok({"ok": True})}, cache_dir=tmp_path / "c"
    )

    first = source.fetch_json("data", {})
    second = source.fetch_json("data", {})

    assert first == second
    assert len(fetcher.calls) == 1


def test_a_cache_filename_never_contains_the_credential(tmp_path: Path) -> None:
    """A cache path is a durable, world-readable place to leak a key."""
    cache = tmp_path / "c"
    source, _ = client(
        {f"{BASE}/data?api_key=k-123&series=X": ok({"ok": True})},
        api_key="k-123",
        cache_dir=cache,
    )

    source.fetch_json("data", {"series": "X"})

    written = [path.name for path in cache.iterdir()]
    assert written
    assert all("k-123" not in name for name in written)
    assert any("REDACTED" in name for name in written)


def test_a_corrupt_cache_entry_is_a_miss_not_an_error(tmp_path: Path) -> None:
    """Failing a run over a bad cache file would make the cache worse than none."""
    cache = tmp_path / "c"
    cache.mkdir()
    source, fetcher = client({f"{BASE}/data": ok({"ok": True})}, cache_dir=cache)
    source.fetch_json("data", {})
    entry = next(iter(cache.iterdir()))
    entry.write_text("{not json", encoding="utf-8")

    assert source.fetch_json("data", {}) == {"ok": True}
    assert len(fetcher.calls) == 2


def test_a_cached_json_array_is_ignored(tmp_path: Path) -> None:
    """A cache entry of the wrong shape is a miss, like a corrupt one."""
    cache = tmp_path / "c"
    cache.mkdir()
    source, fetcher = client({f"{BASE}/data": ok({"ok": True})}, cache_dir=cache)
    source.fetch_json("data", {})
    next(iter(cache.iterdir())).write_text("[1,2]", encoding="utf-8")

    assert source.fetch_json("data", {}) == {"ok": True}
    assert len(fetcher.calls) == 2


def test_a_cache_write_failure_does_not_fail_the_fetch(tmp_path: Path) -> None:
    """A blocked cache path degrades to no caching, not an error."""
    blocked = tmp_path / "occupied"
    blocked.write_text("not a directory", encoding="utf-8")
    logger = CapturingLogger()
    source, _ = client(
        {f"{BASE}/data": ok({"ok": True})},
        logger=logger,
        cache_dir=blocked / "c",
    )

    assert source.fetch_json("data", {}) == {"ok": True}
    assert any(record.event == "source.cache_failed" for record in logger.records)


def test_caching_is_off_when_no_directory_is_configured(tmp_path: Path) -> None:
    """Two fetches, two requests: nothing is written anywhere."""
    source, fetcher = client({f"{BASE}/data": ok({"ok": True})})

    source.fetch_json("data", {})
    source.fetch_json("data", {})

    assert len(fetcher.calls) == 2
    assert list(tmp_path.iterdir()) == []


# --- logging ----------------------------------------------------------------


def test_every_request_is_logged_with_its_lineage() -> None:
    """A request nobody can attribute cannot be investigated."""
    logger = CapturingLogger()
    source, _ = client({f"{BASE}/data": ok({"ok": True})}, logger=logger)

    source.fetch_json("data", {})

    (record,) = [r for r in logger.records if r.event == "source.request"]
    assert record.run_id == "r"
    assert record.config_hash == "c"
    assert record.correlation_id == "x"
    assert record.fields["source"] == "probe"
    assert record.fields["requests_per_second_cap"] == 5.0
