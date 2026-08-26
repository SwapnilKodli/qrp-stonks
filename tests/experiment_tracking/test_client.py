"""The MLflow adapter against a live server, and the transport determination.

The live tests each use their **own experiment**, named from the test, so a run
left behind by one cannot be read by another. That is the same fixture
discipline ``tests/database`` applies one level up.
"""

from __future__ import annotations

import os
import urllib.request
import uuid
from decimal import Decimal
from typing import Any, Final

import pytest
from mlflow.tracking import MlflowClient

from qrp.core.exceptions import InvariantViolationError
from qrp.experiment_tracking.client import MlflowTrackingClient
from qrp.experiment_tracking.endpoint import TrackingEndpoint
from qrp.experiment_tracking.provenance import RunProvenance
from qrp.experiment_tracking.runs import TrackedRun
from qrp.experiment_tracking.tags import PROVENANCE_TAGS, TAG_PREFIX

#: Set by the container-dependent CI stage and by a developer running the stack.
#: Absent otherwise, which is why these skip rather than fail -- the same posture
#: as the Postgres, ClickHouse, MinIO and Redpanda suites.
URL_ENVIRONMENT: Final = "QRP_MLFLOW_URL"

LIVE_REASON: Final = (
    f"{URL_ENVIRONMENT} is not set; a local MLflow server is required. Run "
    f"`docker compose up -d mlflow` and export the URL. Skipped rather than "
    f"retried: a container-dependent test that flakes is a defect, not something "
    f"to paper over (CONTRIBUTING.md 17)."
)

live = pytest.mark.skipif(not os.environ.get(URL_ENVIRONMENT), reason=LIVE_REASON)

PROVENANCE: Final = RunProvenance(
    config_hash="a" * 64,
    data_hash="b" * 64,
    code_commit="7a58c3e",
    trial_count=42,
    trial_digest="c" * 64,
)


@pytest.fixture
def client() -> MlflowTrackingClient:
    """Bind a client to the running server.

    Returns:
        The client.
    """
    return MlflowTrackingClient(TrackingEndpoint(os.environ[URL_ENVIRONMENT]))


@pytest.fixture
def experiment() -> str:
    """Name an experiment unique to one test.

    Returns:
        The name.
    """
    return f"qrp-test-{uuid.uuid4().hex}"


# --- the transport determination (P12.4 U1.4) --------------------------------


@pytest.mark.live
@live
def test_the_mlflow_client_does_not_pass_through_the_network_guard(
    client: MlflowTrackingClient, experiment: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """MEASURED: ``refuse_network`` does not observe the MLflow client.

    ``tests/conftest.py``'s guard patches ``urllib.request.urlopen`` and its own
    docstring names the bound: *"a future dependency bringing its own transport
    would not be caught here"*. The MLflow client brings ``requests``, so it is
    exactly that dependency.

    This test asserts the measurement rather than a guarantee that does not hold.
    **If it ever fails, the guard has been widened** -- which is the improvement
    ADR-0027 proposes -- and this test should be inverted rather than deleted.

    The guard is not weakened or exempted anywhere to accommodate this; the
    exposure is closed instead by
    ``tests/architecture/test_tracking_endpoints_are_loopback.py``, which makes a
    non-loopback endpoint unrepresentable in the suite.
    """
    seen: list[object] = []
    real = urllib.request.urlopen

    def spy(target: Any, *args: Any, **kwargs: Any) -> Any:
        seen.append(target)
        return real(target, *args, **kwargs)

    monkeypatch.setattr("urllib.request.urlopen", spy)
    client.record(TrackedRun.build("probe", PROVENANCE, {}, {}), experiment=experiment)

    assert seen == [], (
        f"urllib.request.urlopen observed {len(seen)} call(s) from the MLflow "
        f"client. That is a CHANGE from the P12.4 measurement, in the right "
        f"direction: the client now passes through the chokepoint the suite's "
        f"network guard patches. Invert this assertion and record that "
        f"ADR-0027's blind spot has closed."
    )


# --- live round trip ---------------------------------------------------------


@pytest.mark.live
@live
def test_a_run_round_trips_with_its_full_lineage(
    client: MlflowTrackingClient, experiment: str
) -> None:
    """SV-1.1. Parameters, metrics, trial count and config hash all survive."""
    exact = Decimal("1.2345678901234567890")
    run = TrackedRun.build(
        "round-trip", PROVENANCE, {"lookback": "20"}, {"sharpe": exact}
    )

    run_id = client.record(run, experiment=experiment)
    read = client.read(run_id)

    assert read.name == "round-trip"
    assert read.parameters == (("lookback", "20"),)
    assert dict(read.metrics)["sharpe"] == exact
    assert read.provenance == PROVENANCE
    assert read.identity == run.identity


@pytest.mark.live
@live
def test_a_metric_survives_at_a_precision_a_double_cannot_hold(
    client: MlflowTrackingClient, experiment: str
) -> None:
    """The reason metrics are tagged as text as well as logged as a float.

    Twenty significant figures do not fit in an IEEE 754 double. Reading the
    metric table back would return a different number from the one computed.
    """
    exact = Decimal("0.12345678901234567890123")
    run_id = client.record(
        TrackedRun.build("precision", PROVENANCE, {}, {"ratio": exact}),
        experiment=experiment,
    )

    assert dict(client.read(run_id).metrics)["ratio"] == exact
    assert Decimal(float(exact)) != exact


@pytest.mark.live
@live
def test_reading_a_run_written_without_lineage_is_refused(
    client: MlflowTrackingClient, experiment: str
) -> None:
    """A reconstruction that supplies missing provenance is a fabrication."""
    foreign = MlflowClient(tracking_uri=client.endpoint.uri)
    raw = foreign.create_run(
        experiment_id=client.experiment_id(experiment), run_name="foreign"
    )

    with pytest.raises(InvariantViolationError, match="carries no"):
        client.read(str(raw.info.run_id))


@pytest.mark.live
@live
def test_the_same_run_recorded_twice_keeps_one_identity(
    client: MlflowTrackingClient, experiment: str
) -> None:
    """Two MLflow run ids, one platform identity — which is the point of the tag."""
    run = TrackedRun.build("repeat", PROVENANCE, {"lookback": "20"}, {})

    first = client.record(run, experiment=experiment)
    second = client.record(run, experiment=experiment)

    assert first != second
    assert client.read(first).identity == client.read(second).identity


@pytest.mark.live
@live
def test_a_blank_experiment_name_is_refused(client: MlflowTrackingClient) -> None:
    """MLflow would file the run under a name nobody searches for."""
    with pytest.raises(InvariantViolationError, match="experiment name is blank"):
        client.experiment_id("  ")


@pytest.mark.live
@live
def test_every_lineage_field_reaches_the_store_as_a_tag(
    client: MlflowTrackingClient, experiment: str
) -> None:
    """skill.md 15's four fields, present as queryable tags rather than only in code."""
    run_id = client.record(
        TrackedRun.build("tags", PROVENANCE, {}, {}), experiment=experiment
    )
    foreign = MlflowClient(tracking_uri=client.endpoint.uri)
    tags = dict(foreign.get_run(run_id).data.tags)

    for field in PROVENANCE_TAGS:
        assert f"{TAG_PREFIX}.{field}" in tags, field
