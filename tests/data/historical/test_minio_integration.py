"""Integration: the same store against MinIO over the S3 API.

Skipped when the container is absent rather than failed or retried
(`CONTRIBUTING.md` §17: a flaky test is a defect, and adding a retry hides it).
The rest of the suite runs on ArcticDB's LMDB backend, which exercises the same
versioning and as-of semantics hermetically; this module exists to prove the S3
path the deployed system actually uses.

Run the stack first::

    docker compose up -d
"""

from __future__ import annotations

import socket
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


requires_minio = pytest.mark.skipif(
    not _minio_is_reachable(),
    reason=(
        f"MinIO is not reachable at {MINIO_ENDPOINT}; run `docker compose up -d`. "
        f"Skipped rather than retried: a container-dependent test that flakes is a "
        f"defect, not something to paper over (CONTRIBUTING.md 17)."
    ),
)


@requires_minio
def test_the_store_round_trips_against_minio(instrument: Instrument) -> None:
    """Write, version and as-of read over the S3 API.

    The credentials come from the environment here because this is a local
    integration fixture; in every deployed plane they are resolved from a Vault
    reference and never appear inline (ARCHITECTURE.md 14.2).
    """
    import os

    access = os.environ.get("MINIO_ROOT_USER", "qrp_local_dev")
    secret = os.environ.get("MINIO_ROOT_PASSWORD", "CHANGE_ME_LOCAL_DEV_ONLY")
    uri = (
        f"s3://{urlparse(MINIO_ENDPOINT).netloc}:{MINIO_BUCKET}"
        f"?access={access}&secret={secret}&path_style=true&force_uri_lib=awssdk"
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
