"""Shared test infrastructure for the whole suite.

Hypothesis profiles, deterministic fakes, a capturing logger, a test container,
and the golden-master comparison scaffold. Fixtures defined here are visible to
every test module; package-local ``conftest.py`` files add narrower ones.

Determinism is the standing rule. Nothing here reads a wall clock or draws
randomness without a fixed seed. CONTRIBUTING.md 17 gives flaky tests zero
tolerance: an intermittent failure in this suite is a defect in the platform, not
a test to be retried.
"""

from __future__ import annotations

import os
import urllib.parse
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final

import pytest
from hypothesis import HealthCheck, Verbosity, settings

from qrp.config.container import Container
from qrp.config.secrets import Redactor
from qrp.core.event import Timestamp
from qrp.core.logging import LogRecord

REPO_ROOT: Final = Path(__file__).resolve().parents[1]

# --- The tree-wide outbound-network guard -----------------------------------
#
# GOVERNANCE.md 8.4. This guard began in tests/intelligence/filings, was widened
# to tests/intelligence in M3.2, and is here now for the same reason both earlier
# moves happened: a new suite should inherit it by default rather than by someone
# remembering. The ADR-0019 audit found its scope was still one package, not the
# tree, while 8.4's heading claimed the whole suite.
#
# Scoped by DESTINATION, not by an exemption list. Loopback is allowed because
# MinIO and Redpanda are local containers, not third parties -- and because a
# named-fixture allowlist rots: it must be edited every time a container test is
# added, and the edit that is forgotten is silent. A destination rule needs no
# maintenance and still refuses every real host.

#: Hosts a test may reach: local containers only (ROADMAP.md P2 integration
#: suites). Anything else is a third party with rate limits and terms of use.
#: The unspecified address is deliberately absent — it is a bind address, not a
#: destination, so including it would widen the allowlist for no reachable case.
LOOPBACK_HOSTS: Final = frozenset({"localhost", "127.0.0.1", "::1"})

#: Hosts that must never appear in a fixture or a test module. Reserved TLDs are
#: used instead, so a fixture URL that looks live cannot become live by accident.
REAL_SOURCE_HOSTS: Final = (
    "data.sec.gov",
    "api.stlouisfed.org",
    "api.gdeltproject.org",
)


def _destination_host(target: str | urllib.request.Request) -> str:
    """Extract the hostname a urlopen call is aimed at.

    Args:
        target: The first argument to ``urllib.request.urlopen`` — either a URL
            string or a :class:`urllib.request.Request`.

    Returns:
        The lowercased hostname, or ``""`` if none could be determined. An
        undeterminable destination is treated as external, never as loopback:
        the guard fails closed.
    """
    url = target.full_url if isinstance(target, urllib.request.Request) else target
    return (urllib.parse.urlsplit(url).hostname or "").lower()


@pytest.fixture(autouse=True)
def refuse_network(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    """Make any outbound HTTP call to a non-loopback host fail loudly.

    A belt-and-braces guard, not a substitute for fixtures: suites are already
    served from committed data. It exists because the failure it prevents is
    expensive and *delayed* — a suite that reaches a public source on every run
    eventually gets the operator blocked, long after the commit that caused it.
    Rate limits and terms of use are access **conditions** (`ARCHITECTURE.md`
    §19), not performance settings.

    ``urllib.request.urlopen`` is the chokepoint: it is the only path the stdlib
    fetcher takes, and no other HTTP client is in the lockfile's reach. Note the
    bound it therefore has — a future dependency bringing its own transport
    would not be caught here, and this fixture would need extending.

    Lifted entirely for a test marked ``live``, which is itself skipped unless
    its own environment flag is set.

    Args:
        monkeypatch: pytest's patcher, scoped to one test.
        request: Used to detect the ``live`` marker.
    """
    if request.node.get_closest_marker("live") is not None:
        return

    real_urlopen = urllib.request.urlopen

    def _guarded(
        target: str | urllib.request.Request, *args: Any, **kwargs: Any
    ) -> Any:
        host = _destination_host(target)
        if host in LOOPBACK_HOSTS:
            return real_urlopen(target, *args, **kwargs)
        raise AssertionError(
            f"a test attempted an outbound HTTP call to {host or 'an unknown host'!r}. "
            f"Suites run against committed fixtures only; local containers "
            f"({', '.join(sorted(LOOPBACK_HOSTS))}) are permitted. Source rate "
            f"limits and terms are conditions of use, and a suite that reaches "
            f"out on every run eventually gets the operator blocked "
            f"(ARCHITECTURE.md 19). Mark the test `live` if it genuinely must."
        )

    monkeypatch.setattr("urllib.request.urlopen", _guarded)


#: A canary credential that must never appear in any log sink. Distinctive
#: enough that a search over captured output is conclusive. Named a canary
#: rather than a secret so linters do not read it as a committed credential;
#: it is a test fixture and grants access to nothing.
LEAK_CANARY: Final = "sk-live-NEVER-LOG-ME-8f3a9c21"

# --- Hypothesis profiles ----------------------------------------------------
#
# `dev` is fast enough to run on every save; `ci` trades wall clock for coverage
# of the input space. Both pin `derandomize` so a failure reproduces from the same
# inputs on a rerun — a property test that finds a different counterexample each
# time cannot be bisected.

settings.register_profile(
    "dev",
    max_examples=50,
    deadline=timedelta(milliseconds=500),
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.register_profile(
    "ci",
    max_examples=500,
    deadline=None,
    derandomize=True,
    verbosity=Verbosity.normal,
)
settings.load_profile(os.environ.get("QRP_HYPOTHESIS_PROFILE", "dev"))


@dataclass(eq=False)
class FakeClock:
    """A deterministic :class:`~qrp.core.clock.Clock` for tests.

    Satisfies the Protocol's monotonicity contract: :meth:`now` never returns an
    earlier instant than a previous call, and time advances only when a test says
    so. Milestone 1.1 declared the Clock Protocol but shipped no fake — no test
    then needed one — so this is its first implementation.

    Attributes:
        current: The instant :meth:`now` returns.
    """

    current: Timestamp = datetime(2026, 1, 15, 14, 30, tzinfo=UTC)

    def now(self) -> Timestamp:
        """Return the current simulated instant."""
        return self.current

    def advance(self, delta: timedelta) -> Timestamp:
        """Move time forward.

        Args:
            delta: How far to advance. Must be non-negative; a backwards step
                would violate the Clock monotonicity contract.

        Returns:
            The new instant.

        Raises:
            ValueError: If ``delta`` is negative.
        """
        if delta < timedelta(0):
            raise ValueError(
                f"cannot move a Clock backwards by {delta}; event time is monotonic "
                f"(ARCHITECTURE.md 8.3)"
            )
        self.current = self.current + delta
        return self.current


@dataclass(eq=False)
class CapturingLogger:
    """An in-memory :class:`~qrp.core.logging.LoggerPort` for assertions.

    Records are captured **after** redaction when wired behind the real redactor,
    so a test can assert on exactly what a sink would have received.

    Attributes:
        records: Every record emitted, in order.
    """

    records: list[LogRecord] = field(default_factory=list)

    def emit(self, record: LogRecord) -> None:
        """Capture a record.

        Args:
            record: The record emitted.
        """
        self.records.append(record)

    def events(self) -> list[str]:
        """Return the event names captured, in order."""
        return [record.event for record in self.records]


@dataclass(frozen=True, slots=True)
class GoldenMaster:
    """Scaffold for golden-master comparison (ARCHITECTURE.md 12).

    Records a canonical serialisation and diffs it against a committed file. The
    first real golden master is the bit-for-bit reproducible backtest at
    ROADMAP.md P8.1; this milestone ships the harness only, with no content.

    Updating is deliberately awkward — it requires ``QRP_UPDATE_GOLDEN=1`` — so
    that a golden file is never refreshed reflexively to make a red test green.
    Regenerating a golden master is how a genuine regression gets blessed into the
    baseline.

    Attributes:
        path: File holding the committed golden content.
    """

    path: Path

    def compare(self, actual: str) -> None:
        """Assert that ``actual`` matches the committed golden content.

        Args:
            actual: The canonical serialisation produced by the code under test.

        Raises:
            AssertionError: If the content differs, or no golden file exists and
                updating was not requested.
        """
        if os.environ.get("QRP_UPDATE_GOLDEN") == "1":
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(actual, encoding="utf-8")
            return
        if not self.path.is_file():
            raise AssertionError(
                f"no golden master at {self.path}. Re-run with QRP_UPDATE_GOLDEN=1 "
                f"to record one, then review the recorded content before committing "
                f"it — an unreviewed golden file blesses whatever the code did."
            )
        expected = self.path.read_text(encoding="utf-8")
        assert actual == expected, (
            f"output differs from the golden master at {self.path}. If the change "
            f"is intended, re-record with QRP_UPDATE_GOLDEN=1 and justify the diff "
            f"in the pull request."
        )


@pytest.fixture
def fake_clock() -> FakeClock:
    """A deterministic clock fixed at a known instant."""
    return FakeClock()


@pytest.fixture
def redactor() -> Redactor:
    """A fresh redactor with no registered secrets."""
    return Redactor()


@pytest.fixture
def capturing_logger() -> CapturingLogger:
    """An in-memory logger capturing emitted records."""
    return CapturingLogger()


@pytest.fixture
def container() -> Container:
    """An empty DI container.

    A new instance per test: the container is not a singleton, so one test's
    wiring can never affect another's.
    """
    return Container()


@pytest.fixture
def golden_master(request: pytest.FixtureRequest, tmp_path: Path) -> GoldenMaster:
    """A golden-master comparator scoped to the requesting test.

    Args:
        request: pytest request, used to name the golden file after the test.
        tmp_path: Fallback directory; real golden files live beside their suite.

    Returns:
        The comparator.
    """
    return GoldenMaster(path=tmp_path / f"{request.node.name}.golden")


@pytest.fixture
def clean_secret_environment() -> Iterator[None]:
    """Remove any ``QRP_SECRET_*`` variables for the duration of a test.

    Prevents a developer's real environment from making a test pass that would
    fail in CI, and vice versa.
    """
    saved = {k: v for k, v in os.environ.items() if k.startswith("QRP_SECRET_")}
    for key in saved:
        del os.environ[key]
    try:
        yield
    finally:
        os.environ.update(saved)
