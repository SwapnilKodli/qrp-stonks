"""The registry adapter: what it refuses offline, and what it does live.

The refusals are the point. A registry is the obvious place for a partial pass
to be introduced by accident — *"it cleared two of three, register it as a
challenger and we will look at the third later"* — and that is the
multiple-testing inflation ROADMAP.md P8.3a exists to stop, arriving one layer
up.

Note which tests need a server and which do not. The verdict refusal fires
**before any network call**, so it is exercised without MLflow running. That is
deliberate: the guarantee that matters most should not depend on a container
being up.
"""

from __future__ import annotations

import os
import uuid
from typing import Final

import pytest

from qrp.core.exceptions import InvariantViolationError
from qrp.experiment_tracking.endpoint import TrackingEndpoint
from qrp.ml.registry.aliases import CHALLENGER_ALIAS
from qrp.ml.registry.client import MlflowRegistryClient
from tests.ml.test_registry_lineage import lineage, verdict

URL_ENVIRONMENT: Final = "QRP_MLFLOW_URL"

LIVE_REASON: Final = (
    f"{URL_ENVIRONMENT} is not set; a local MLflow server is required. Run "
    f"`docker compose up -d mlflow` and export the URL. Skipped rather than "
    f"retried: a container-dependent test that flakes is a defect, not something "
    f"to paper over (CONTRIBUTING.md 17)."
)

live = pytest.mark.skipif(not os.environ.get(URL_ENVIRONMENT), reason=LIVE_REASON)

#: An endpoint that is never connected to. The refusals below fire before any
#: request, so no server is needed to prove them.
UNREACHED: Final = TrackingEndpoint("http://localhost:1")


@pytest.fixture
def client() -> MlflowRegistryClient:
    """Bind a registry client to the running server.

    Returns:
        The client.
    """
    return MlflowRegistryClient(TrackingEndpoint(os.environ[URL_ENVIRONMENT]))


@pytest.fixture
def model_name() -> str:
    """Name a registered model unique to one test.

    Returns:
        The name.
    """
    return f"qrp-test-{uuid.uuid4().hex}"


# --- refusals, no server required --------------------------------------------


def test_a_model_whose_verdict_did_not_advance_cannot_be_registered() -> None:
    """SV-2.2. P8.3a's GoNoGo has no partial-pass state; the registry adds none.

    Fires before any network call, so the guarantee does not depend on a
    container being up.
    """
    registry = MlflowRegistryClient(UNREACHED)

    with pytest.raises(InvariantViolationError) as caught:
        registry.register_challenger(
            "some-model", "run-1", verdict(advances=False), lineage()
        )

    message = str(caught.value)
    assert "did not advance" in message
    assert "t-statistic observed 1.2 against 3.0" in message
    assert "no force and no waive" in message


def test_a_disagreeing_lineage_is_refused_before_anything_is_written() -> None:
    """The registration would record a deflation never applied to it."""
    registry = MlflowRegistryClient(UNREACHED)

    with pytest.raises(InvariantViolationError, match="different study"):
        registry.register_challenger(
            "some-model", "run-1", verdict(count=42), lineage(trial_count=41)
        )


def test_a_blank_model_name_is_refused() -> None:
    """A version filed under a name nobody searches for is not registered."""
    registry = MlflowRegistryClient(UNREACHED)

    with pytest.raises(InvariantViolationError, match="name is blank"):
        registry.register_challenger("   ", "run-1", verdict(), lineage())


def test_the_client_exposes_no_champion_method() -> None:
    """The affordance is absent, not gated.

    Read off the class rather than its source text: a test whose assertion
    string contains the token it asserts absent cannot pass (``CLAUDE.md``
    gotchas). ``tests/architecture/test_champion_is_unwritable.py`` walks the
    whole tree for the same guarantee; this is the type-level half.
    """
    surface = {name for name in dir(MlflowRegistryClient) if not name.startswith("__")}
    promotion_like = {name for name in surface if "champ" in name or "promot" in name}

    assert promotion_like == set()


# --- live ---------------------------------------------------------------------


@pytest.mark.live
@live
def test_a_challenger_registers_with_its_full_lineage(
    client: MlflowRegistryClient, model_name: str
) -> None:
    """SV-2.3. The version, the alias, and the evidence that permitted it."""
    version = client.register_challenger(model_name, "run-1", verdict(), lineage())

    assert version == "1"
    assert client.challenger_version(model_name) == version


@pytest.mark.live
@live
def test_clearing_a_challenger_is_symmetric_with_setting_one(
    client: MlflowRegistryClient, model_name: str
) -> None:
    """U2.4. Both are inert, so neither needs an authorisation the other lacks.

    An asymmetry here would be a one-way door. The champion pair is symmetric
    too — both halves absent — for the reasons in ``qrp.ml.registry.aliases``.
    """
    client.register_challenger(model_name, "run-1", verdict(), lineage())
    assert client.challenger_version(model_name) == "1"

    client.clear_challenger(model_name)

    with pytest.raises(Exception, match="alias"):
        client.challenger_version(model_name)


@pytest.mark.live
@live
def test_registering_twice_moves_the_alias_to_the_newer_version(
    client: MlflowRegistryClient, model_name: str
) -> None:
    """The alias names a candidate, so the newest candidate wins."""
    first = client.register_challenger(model_name, "run-1", verdict(), lineage())
    second = client.register_challenger(model_name, "run-2", verdict(), lineage())

    assert first == "1"
    assert second == "2"
    assert client.challenger_version(model_name) == "2"


@pytest.mark.live
@live
def test_the_only_alias_this_client_writes_is_the_challenger(
    client: MlflowRegistryClient, model_name: str
) -> None:
    """Observed against a live registry, not only asserted from the AST."""
    from mlflow.tracking import MlflowClient

    client.register_challenger(model_name, "run-1", verdict(), lineage())
    foreign = MlflowClient(tracking_uri=client.endpoint.uri)
    model = foreign.get_registered_model(model_name)

    assert set(model.aliases) == {CHALLENGER_ALIAS}
