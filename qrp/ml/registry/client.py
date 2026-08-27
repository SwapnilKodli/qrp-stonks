"""Registering a model version as a challenger, with the evidence that allowed it.

`architecture.md` §3.1 places the **registry client** in ``ml/`` and MLflow
*tracking* in ``experiment_tracking/``. This is the registry half; it reuses the
tracking package's endpoint type rather than declaring a second one, which
`.importlinter` contract 5 permits because ``ml`` sits directly above
``experiment_tracking``.

What cannot be registered
-------------------------

**A model whose validation verdict did not advance.** P8.3a's ``GoNoGo`` has no
partial-pass state, no ``force`` and no ``waive``, and the registry is the
obvious place for one to be introduced by accident — *"it passed two of three,
just register it as a challenger and we will look at the third later."* That is
the multiple-testing inflation P8.3a exists to stop, arriving one layer up, so
:func:`MlflowRegistryClient.register_challenger` refuses it.

**A model with no lineage.** ``skill.md`` §13: the number never travels alone. A
version in a registry with no verdict attached is a version nobody can account
for, and it is indistinguishable from one that was validated.

What cannot be written at all
-----------------------------

The ``@champion`` alias. See :mod:`qrp.ml.registry.aliases` — it is absent
rather than gated, for two measured reasons, and rollback is absent with it so
the pair stays symmetric.
"""

from __future__ import annotations

from typing import Final

from mlflow.tracking import MlflowClient

from qrp.core.exceptions import InvariantViolationError
from qrp.experiment_tracking.endpoint import TrackingEndpoint
from qrp.ml.registry.aliases import CHALLENGER_ALIAS
from qrp.ml.registry.lineage import RegistrationLineage
from qrp.ml.registry.verdict import ValidationVerdictLike

#: Tag namespace for the evidence carried on every registered version.
TAG_PREFIX: Final = "qrp"


class MlflowRegistryClient:
    """Registers model versions as challengers, never as champions.

    Attributes:
        endpoint: Where the registry is.
    """

    def __init__(self, endpoint: TrackingEndpoint) -> None:
        """Bind a client to one registry.

        Args:
            endpoint: The server. Its type has already refused every scheme but
                HTTP.
        """
        self.endpoint = endpoint
        self._client = MlflowClient(tracking_uri=endpoint.uri)

    def register_challenger(
        self,
        model_name: str,
        source_run_id: str,
        verdict: ValidationVerdictLike,
        lineage: RegistrationLineage,
    ) -> str:
        """Register a version and mark it the challenger.

        Args:
            model_name: The registered model's name.
            source_run_id: The tracking run this version came from.
            verdict: The three-gate Go/No-Go outcome.
            lineage: The evidence that must travel with the version.

        Returns:
            The new model version.

        Raises:
            InvariantViolationError: If the verdict did not advance, or the
                lineage does not describe the same study as the verdict.
        """
        if not verdict.advances:
            refused = ", ".join(
                f"{outcome.name} observed {outcome.observed} against "
                f"{outcome.threshold}"
                for outcome in verdict.refusals
            )
            raise InvariantViolationError(
                f"{model_name!r} cannot be registered: its validation verdict "
                f"did not advance. Refused by: {refused}. roadmap.md P8.3a's "
                f"GoNoGo has no partial-pass state, no force and no waive, and "
                f"the registry must not become the place one is introduced -- "
                f"registering a two-of-three candidate is the multiple-testing "
                f"inflation the three gates exist to stop, one layer up."
            )

        lineage.require_agreement_with(verdict)

        self._ensure_model(model_name)
        version = self._client.create_model_version(
            name=model_name,
            source=f"runs:/{source_run_id}/model",
            run_id=source_run_id,
            tags=lineage.tags(verdict),
        )
        self._client.set_registered_model_alias(
            name=model_name,
            alias=CHALLENGER_ALIAS,
            version=str(version.version),
        )
        return str(version.version)

    def clear_challenger(self, model_name: str) -> None:
        """Remove the challenger alias.

        Symmetric with :meth:`register_challenger` and inert for the same
        reason: a challenger names a candidate, so neither writing nor clearing
        it changes what production serves.

        Args:
            model_name: The registered model's name.
        """
        self._client.delete_registered_model_alias(
            name=model_name, alias=CHALLENGER_ALIAS
        )

    def challenger_version(self, model_name: str) -> str:
        """Return the version currently marked challenger.

        Args:
            model_name: The registered model's name.

        Returns:
            The version.
        """
        found = self._client.get_model_version_by_alias(
            name=model_name, alias=CHALLENGER_ALIAS
        )
        return str(found.version)

    def _ensure_model(self, name: str) -> None:
        """Create the registered model if it does not exist.

        Args:
            name: The model name.

        Raises:
            InvariantViolationError: If the name is blank.
        """
        if not name.strip():
            raise InvariantViolationError(
                "a registered model name is blank. The version would be filed "
                "under a name nobody searches for, which is indistinguishable "
                "from not registering it."
            )
        for existing in self._client.search_registered_models(
            filter_string=f"name = '{name}'"
        ):
            if existing.name == name:
                return
        self._client.create_registered_model(name)
