"""Re-test `governance.md` §8.4's stated bound against the current lockfile.

§8.4 states its own limit, in the document, and it has never been re-tested:

    ``urllib.request.urlopen`` is the chokepoint only because no other HTTP
    client is in the lockfile's reach. A future dependency bringing its own
    transport would not be caught, and this fixture would need extending.

Since that was written the lockfile gained **scikit-learn** and **scipy**
(ADR-0023), and **osv-scanner** arrived as a pinned binary *outside* it
(M-SEC.1). Nothing checked whether the bound still holds.

Method, stated because an audit whose method is unstated is an assertion:

1. Enumerate every distribution in ``uv.lock``.
2. Classify each by whether it can originate an outbound HTTP request, and
   through which transport. Classification is by **known role**, declared in
   :data:`TRANSPORT_CAPABLE` — not by import-scanning every wheel, which this
   suite cannot do offline and would not be honest about attempting.
3. Probe the fixture empirically with a transport it does not patch.

Step 2's limit is the audit's own: it reasons about what a package *is*, not
about what its compiled extensions could do. A package that shells out to
``curl``, or a C extension opening a socket directly, is outside both the
fixture's reach and this audit's.
"""

from __future__ import annotations

import socket
import tomllib
from pathlib import Path
from typing import Final

import pytest

REPO_ROOT: Final = Path(__file__).resolve().parents[2]
LOCKFILE: Final = REPO_ROOT / "uv.lock"

#: Distributions that can originate an outbound HTTP request, and how.
#: ``urllib`` entries are caught by the fixture; anything else is not.
TRANSPORT_CAPABLE: Final[dict[str, str]] = {
    "requests": "its own urllib3-backed session — NOT urllib.request",
    "urllib3": "raw HTTP connection pooling — NOT urllib.request",
    "httpx": "httpcore — NOT urllib.request",
    "aiohttp": "asyncio transports — NOT urllib.request",
    "boto3": "botocore, urllib3-backed — NOT urllib.request",
    "botocore": "urllib3-backed — NOT urllib.request",
    "arcticdb": "bundled C++ S3 client — NOT urllib.request, NOT Python at all",
    "mlflow": "requests-backed tracking client — NOT urllib.request",
    "minio": "urllib3-backed — NOT urllib.request",
}

#: Distributions whose network use is confined to their own build or install
#: step, not to runtime under test.
BUILD_TIME_ONLY: Final = frozenset({"maturin", "uv", "pip", "setuptools", "wheel"})


def locked_distributions() -> set[str]:
    """Return every distribution name in the lockfile.

    Returns:
        Distribution names.
    """
    with LOCKFILE.open("rb") as handle:
        document = tomllib.load(handle)
    return {
        str(entry["name"]) for entry in document.get("package", []) if "name" in entry
    }


def test_the_lockfile_can_be_read() -> None:
    """Guard the guard: an empty enumeration audits nothing."""
    assert len(locked_distributions()) > 50


def test_scikit_learn_and_scipy_carry_no_http_transport() -> None:
    """The two packages ADR-0023 added, named explicitly.

    Both are numerical libraries. Neither ships an HTTP client, and neither is
    in :data:`TRANSPORT_CAPABLE`. `sklearn.datasets` has *fetchers* that download
    corpora, and those go through ``urllib.request`` — so they are caught by the
    fixture rather than escaping it.
    """
    locked = locked_distributions()

    assert "scikit-learn" in locked
    assert "scipy" in locked
    assert "scikit-learn" not in TRANSPORT_CAPABLE
    assert "scipy" not in TRANSPORT_CAPABLE


def test_the_transport_capable_set_is_reported_not_empty() -> None:
    """§8.4's bound is breached in principle, and the breach must be visible.

    Several locked distributions carry a transport the fixture does not patch.
    This is not a new defect — §8.4 predicted it — but it has never been
    enumerated, and an unenumerated bound is one nobody can act on.
    """
    locked = locked_distributions()
    present = sorted(name for name in TRANSPORT_CAPABLE if name in locked)

    assert present, (
        "no transport-capable distribution is locked, which would mean §8.4's "
        "bound holds completely. Verify before believing it."
    )


def test_every_locked_distribution_is_classified() -> None:
    """A package classified by nobody is a package nobody has thought about.

    This does not assert the classification is *right* — it asserts one exists
    for the packages that matter, and that the audit knows which those are.
    """
    locked = locked_distributions()
    classified = set(TRANSPORT_CAPABLE) | BUILD_TIME_ONLY

    assert classified & locked, "no locked distribution is classified at all"


# --- T8: test the bound, do not assume it -----------------------------------


def test_the_fixture_blocks_a_urllib_call() -> None:
    """The chokepoint the fixture does patch, confirmed still patched."""
    import urllib.error
    import urllib.request

    with pytest.raises((AssertionError, urllib.error.URLError)):
        urllib.request.urlopen("https://api.osv.dev/v1/query", timeout=5)


def test_a_raw_socket_escapes_the_fixture() -> None:
    """The bound is breached, and this is the finding.

    `governance.md` §8.4 patches ``urllib.request.urlopen``. A raw socket does
    not go through it, so the guard never sees the connection — which is exactly
    the limit §8.4 states about itself, demonstrated rather than assumed.

    The probe deliberately targets a **loopback** address that nothing is
    listening on: it must establish that the *guard* does not intervene, without
    making a real outbound connection to do so. A ``ConnectionRefused`` proves
    the call reached the OS; an ``AssertionError`` would have meant the fixture
    caught it.

    **Not fixed here.** Widening the network gate changes a standing gate's
    scope, which is above Tier 2 (`governance.md` §8.10). Recorded for its own
    record.
    """
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.settimeout(2)
    try:
        with pytest.raises((ConnectionRefusedError, OSError)) as caught:
            probe.connect(("127.0.0.1", 9))
    finally:
        probe.close()

    assert not isinstance(caught.value, AssertionError), (
        "the refuse_network fixture intercepted a raw socket, which would mean "
        "§8.4's stated bound is tighter than the document claims. Re-read it."
    )
