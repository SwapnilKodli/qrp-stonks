"""The evidence that travels with a registered version, and the number's context.

``skill.md`` §13: the number never travels alone. A model version sitting in a
registry with no verdict attached is one nobody can account for — and, worse, it
is **indistinguishable from one that was validated**, which is the property that
makes the gap survive.

So a registration carries the run it came from, the configuration that produced
it, the trial count it was deflated by, and the verdict that permitted it. All
four are refused when absent; none has a default.

Why the trial count is checked against the verdict
--------------------------------------------------

The lineage carries a trial count and so does the verdict's own sealed universe.
If they disagree, one of them describes a different study — and the registered
version would then record a deflation that was never applied to it. That is the
same failure ``qrp.optimization.gates.evaluate_gates`` refuses when its three
statistics carry different universes; this is the one-layer-up instance.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from qrp.core.exceptions import InvariantViolationError
from qrp.ml.registry.verdict import ValidationVerdictLike

#: Tag namespace, matching qrp.experiment_tracking.tags so a reader sees one
#: vocabulary across the tracking store and the registry.
TAG_PREFIX: Final = "qrp"


@dataclass(frozen=True, slots=True)
class RegistrationLineage:
    """What a registered version must be able to account for.

    Attributes:
        run_identity: The tracked run's content-derived identity.
        config_hash: The configuration that produced the model.
        trial_count: How many configurations the search evaluated.
        trial_digest: The sealed ledger's head digest for that search.
    """

    run_identity: str
    config_hash: str
    trial_count: int
    trial_digest: str

    def __post_init__(self) -> None:
        """Refuse lineage that cannot account for the version.

        Raises:
            InvariantViolationError: If any field is blank or the trial count is
                below one.
        """
        for name, value in (
            ("run_identity", self.run_identity),
            ("config_hash", self.config_hash),
            ("trial_digest", self.trial_digest),
        ):
            if not value.strip():
                raise InvariantViolationError(
                    f"{name} is blank. skill.md 13: the number never travels "
                    f"alone. A registered version missing it is one nobody can "
                    f"account for, and it reads exactly like one that was."
                )
        if self.trial_count < 1:
            raise InvariantViolationError(
                f"trial_count is {self.trial_count}. A study that evaluated "
                f"nothing has no maximum to deflate against."
            )

    def require_agreement_with(self, verdict: ValidationVerdictLike) -> None:
        """Refuse lineage that describes a different study from the verdict.

        Args:
            verdict: The verdict permitting the registration.

        Raises:
            InvariantViolationError: If the trial counts or ledger digests
                disagree.
        """
        if self.trial_count != verdict.universe.count:
            raise InvariantViolationError(
                f"the lineage records {self.trial_count} trials and the verdict "
                f"was computed over {verdict.universe.count}. One of them "
                f"describes a different study, and the registered version would "
                f"record a deflation that was never applied to it."
            )
        head = verdict.universe.trials[-1].digest
        if self.trial_digest != head:
            raise InvariantViolationError(
                f"the lineage's ledger digest {self.trial_digest[:12]}... does "
                f"not match the verdict's sealed universe "
                f"{head[:12]}.... The counts agree but the searches do not, "
                f"which is the harder case to notice and the one a bare integer "
                f"cannot catch."
            )

    def tags(self, verdict: ValidationVerdictLike) -> dict[str, str]:
        """Render the lineage and the verdict as registry tags.

        Args:
            verdict: The verdict permitting the registration.

        Returns:
            Tags carrying the evidence, each namespaced.
        """
        tags = {
            f"{TAG_PREFIX}.run_identity": self.run_identity,
            f"{TAG_PREFIX}.config_hash": self.config_hash,
            f"{TAG_PREFIX}.trial_count": str(self.trial_count),
            f"{TAG_PREFIX}.trial_digest": self.trial_digest,
            f"{TAG_PREFIX}.verdict.advances": str(verdict.advances),
        }
        for outcome in verdict.outcomes:
            prefix = f"{TAG_PREFIX}.verdict.{outcome.name}"
            tags[f"{prefix}.passed"] = str(outcome.passed)
            tags[f"{prefix}.observed"] = str(outcome.observed)
            tags[f"{prefix}.threshold"] = str(outcome.threshold)
        return tags
