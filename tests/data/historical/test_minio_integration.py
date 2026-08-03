r"""Integration: the same store against MinIO over the S3 API.

Skipped when the container is absent rather than failed or retried
(`CONTRIBUTING.md` §17: a flaky test is a defect, and adding a retry hides it).
The rest of the suite runs on ArcticDB's LMDB backend, which exercises the same
versioning and as-of semantics hermetically; this module exists to prove the S3
path the deployed system actually uses.

Run the stack first, and create the bucket — ArcticDB opens buckets, it does not
create them::

    docker compose up -d
    docker run --rm --network qrp_default --entrypoint sh minio/mc:latest -c \\
      "mc alias set l http://minio:9000 $MINIO_ROOT_USER $MINIO_ROOT_PASSWORD && \\
       mc mb --ignore-existing l/qrp-historical-test"

**URI form matters.** This module was authored at ROADMAP.md P2.1 against a
daemon that would not start, so its URI went unexercised until P2.3. Two things
were wrong and are corrected here:

- The endpoint-embedded port form ``s3://host:port:bucket`` reaches the AWS C++
  SDK as an unusable endpoint and fails with ``HttpResponseCode:-1`` after a
  ~70s retry storm. The port must be a **query parameter**.
- ``path_style`` and ``force_uri_lib`` are not ArcticDB parameter names. The
  valid set is ``port``, ``region``, ``use_virtual_addressing``, ``access``,
  ``secret``, ``aws_auth``, ``aws_profile``, ``path_prefix``,
  ``force_uri_lib_config``, ``CA_cert_path``, ``CA_cert_dir``, ``ssl``. MinIO
  needs path-style addressing, which is ``use_virtual_addressing=false``.
"""

from __future__ import annotations

import socket
import urllib.error
import urllib.request
from urllib.parse import urlparse

import pytest

from qrp.core.instrument import Instrument
from qrp.data.historical import (
    ArcticHistoricalStore,
    Lineage,
    StoreLocation,
)
from tests.data.historical.conftest import FrozenClock, RecordingLogger, bar, day, frame

MINIO_ENDPOINT = "http://localhost:9010"
MINIO_BUCKET = "qrp-historical-test"


def _minio_is_reachable() -> bool:
    """Report whether the MinIO container is accepting connections.

    Returns:
        ``True`` if a TCP connection succeeds within a short timeout.
    """
    parsed = urlparse(MINIO_ENDPOINT)
    try:
        with socket.create_connection(
            (parsed.hostname or "localhost", parsed.port or 80), timeout=1.0
        ):
            return True
    except OSError:
        return False


def _bucket_exists() -> bool:
    """Report whether the test bucket has been created.

    ArcticDB opens a bucket; it never creates one. A missing bucket is an
    environment-setup gap of the same kind as an absent container, so it skips
    with an actionable message rather than failing after a 70-second SDK retry
    storm that names nothing useful.

    Returns:
        ``True`` if the bucket responds to a HEAD request. MinIO answers 403 for
        an existing bucket when the request is unsigned, and 404 when it is
        absent, so anything other than 404 counts as present.
    """
    request = urllib.request.Request(f"{MINIO_ENDPOINT}/{MINIO_BUCKET}", method="HEAD")
    try:
        urllib.request.urlopen(request, timeout=2.0)
    except urllib.error.HTTPError as exc:
        return exc.code != 404
    except OSError:
        return False
    return True


requires_minio = pytest.mark.skipif(
    not _minio_is_reachable(),
    reason=(
        f"MinIO is not reachable at {MINIO_ENDPOINT}; run `docker compose up -d`. "
        f"Skipped rather than retried: a container-dependent test that flakes is a "
        f"defect, not something to paper over (CONTRIBUTING.md 17)."
    ),
)

requires_bucket = pytest.mark.skipif(
    not _bucket_exists(),
    reason=(
        f"MinIO bucket {MINIO_BUCKET!r} does not exist; ArcticDB opens buckets but "
        f"never creates them. See this module's docstring for the one-line `mc mb` "
        f"command. Skipped rather than retried (CONTRIBUTING.md 17)."
    ),
)


@requires_minio
@requires_bucket
def test_the_store_round_trips_against_minio(instrument: Instrument) -> None:
    """Write, version and as-of read over the S3 API.

    The credentials come from the environment here because this is a local
    integration fixture; in every deployed plane they are resolved from a Vault
    reference and never appear inline (ARCHITECTURE.md 14.2).
    """
    import os

    parsed = urlparse(MINIO_ENDPOINT)
    access = os.environ.get("MINIO_ROOT_USER", "qrp_local_dev")
    secret = os.environ.get("MINIO_ROOT_PASSWORD", "CHANGE_ME_LOCAL_DEV_ONLY")
    uri = (
        f"s3://{parsed.hostname}:{MINIO_BUCKET}"
        f"?access={access}&secret={secret}&port={parsed.port}"
        f"&use_virtual_addressing=false&region=us-east-1"
    )

    store = ArcticHistoricalStore(
        location=StoreLocation(uri=uri, namespace="itest"),
        clock=FrozenClock(),
        logger=RecordingLogger(),
        lineage=Lineage(run_id="r", config_hash="c", correlation_id="x"),
    )

    store.write_prices(
        instrument,
        frame(
            [
                bar(event_day=1, available_day=1, close=10.0),
                bar(event_day=2, available_day=9, close=20.0),
            ]
        ),
    )

    # The same leakage guarantee must hold over S3 as over LMDB.
    assert store.read(instrument, day(5), adjusted=False)["close"].to_list() == [10.0]
    assert store.read(instrument, day(10), adjusted=False)["close"].to_list() == [
        10.0,
        20.0,
    ]
