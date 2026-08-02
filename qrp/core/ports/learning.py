"""Ports for outcome evaluation, drift detection, research memory and scheduling.

These are the Learning plane's interfaces. The plane observes production and
**never** acts on it: it may propose research, but it may never promote a model,
write a registry alias, or place an order (skill.md Core Axiom 6;
ARCHITECTURE.md 18.1).

That isolation is enforced structurally rather than by convention. Import-linter
contract 8 forbids ``strategies``, ``risk``, ``execution``, ``live`` and ``paper``
from importing ``evaluation``, ``learning`` or ``research_memory``; contract 9
forbids those three from importing ``experiment_tracking``, which is where the
MLflow client lives. Notice what is absent from this module: there is no
``promote``, no ``set_alias``, and no ``deploy`` method anywhere.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from qrp.core.event import Timestamp
from qrp.core.exceptions import InvariantViolationError
from qrp.core.ports._payloads import (
    AttributionVector,
    CalibrationReport,
    DedupKey,
    EvidenceRef,
    JobId,
    LearningRecord,
    MemoryId,
    MemoryRecord,
    ModelVersion,
    PredictionId,
    RealizedOutcome,
    ResearchJob,
    Window,
)


@dataclass(frozen=True, slots=True, kw_only=True)
class DriftSignal:
    """A drift detector's output. Always advisory, never a deployment trigger.

    ``is_early_warning`` is constrained to ``True`` and validated. That looks
    redundant until you consider what a ``False`` would mean: a detector claiming
    authority to force a production change. Under delayed labels no method can
    confirm a change in P(Y|X) from inputs alone, so every such signal is a proxy
    (ARCHITECTURE.md 21.2; ROADMAP.md P12.5 T3). The field is present and checked
    so the guarantee is visible in the type rather than implied by a comment.

    Attributes:
        detector: Detector name, e.g. ``adwin`` or ``nannyml_cbpe``.
        statistic: The detector's test statistic.
        is_early_warning: Always ``True``.
        reasons: Optional human-readable context for triage.
    """

    detector: str
    statistic: Decimal
    is_early_warning: bool = True
    reasons: tuple[str, ...] = field(default=())

    def __post_init__(self) -> None:
        """Reject any signal claiming to be more than an early warning.

        Raises:
            InvariantViolationError: If ``is_early_warning`` is not ``True``.
        """
        if self.is_early_warning is not True:
            raise InvariantViolationError(
                f"drift signal from {self.detector!r} claims is_early_warning=False. "
                f"Detectors advise; they never deploy. Under delayed labels a change "
                f"in P(Y|X) cannot be confirmed from inputs alone, so no detector "
                f"output may trigger a production change (ARCHITECTURE.md 21.2)."
            )


class OutcomeEvaluationPort(Protocol):
    """Resolution of an emitted prediction against its matured outcome.

    Labels mature days to weeks after emission, so resolution is a separate step
    from prediction and must be idempotent: resolving twice must not double-count
    (ARCHITECTURE.md 5.4). Implemented by ``qrp.evaluation`` at ROADMAP.md P12.2.
    """

    def resolve(
        self, prediction_id: PredictionId, outcome: RealizedOutcome
    ) -> LearningRecord:
        """Resolve one prediction and emit a structured learning record.

        Idempotent and order-independent on ``prediction_id``.

        Args:
            prediction_id: The prediction being resolved.
            outcome: The matured, net-of-cost realized outcome.

        Returns:
            The learning record written to the evidence store.
        """
        ...


class AttributionPort(Protocol):
    """Attribution of a realized outcome to features and factors.

    SHAP under correlated features must be interpreted with care; permutation
    importance is computed under purged CV (ARCHITECTURE.md 21.1). Implemented by
    ``qrp.evaluation.attribution`` at ROADMAP.md P12.2.
    """

    def attribute(self, prediction_id: PredictionId) -> AttributionVector:
        """Attribute one resolved prediction across its inputs.

        Args:
            prediction_id: The resolved prediction.

        Returns:
            The per-feature attribution vector.
        """
        ...


class CalibrationPort(Protocol):
    """Calibration assessment of a model's probabilities.

    Calibration matters more than accuracy here because position sizing consumes
    probabilities directly: a miscalibrated 0.7 fed to fractional Kelly is a
    sizing error, not merely a scoring one (ARCHITECTURE.md 21.1). Brier is the
    gate metric; ECE is advisory because it is not a proper scoring rule.

    Implemented by ``qrp.evaluation.calibration`` at ROADMAP.md P12.2.
    """

    def calibrate(
        self, model_version: ModelVersion, window: Window
    ) -> CalibrationReport:
        """Assess calibration over a window.

        Args:
            model_version: The model version to assess.
            window: The evaluation window.

        Returns:
            Brier score, Murphy decomposition and reliability data.
        """
        ...


class DriftDetectorPort(Protocol):
    """Drift detection. Advisory only.

    Detectors enqueue research; they never trigger a deployment. Tuning avoids
    trigger-happiness because false alarms inflate the trial count and thereby
    deflate the Sharpe ratio of everything downstream (ROADMAP.md P12.5 T4).

    Implemented by ``qrp.learning.drift`` at ROADMAP.md P12.5.
    """

    def evaluate(
        self, model_version: ModelVersion, window: Window
    ) -> tuple[DriftSignal, ...]:
        """Evaluate drift for a model over a window.

        Args:
            model_version: The model version to evaluate.
            window: The evaluation window.

        Returns:
            Zero or more signals, every one an early warning.
        """
        ...


class ResearchSchedulerPort(Protocol):
    """The research queue: launches experiments automatically, deploys never.

    Implemented by ``qrp.learning.scheduler`` at ROADMAP.md P12.6.
    """

    def enqueue(self, job: ResearchJob, dedup_key: DedupKey) -> JobId:
        """Enqueue a research experiment, idempotently.

        Idempotent on ``dedup_key`` so that a detector firing repeatedly does not
        multiply the trial count, which would deflate the Deflated Sharpe Ratio of
        every candidate the queue produces (skill.md 11).

        Args:
            job: The experiment to run.
            dedup_key: Stable key identifying this experiment.

        Returns:
            The job id, which is the same for a repeated ``dedup_key``.
        """
        ...


class ResearchMemoryPort(Protocol):
    """The symbolic, versioned store of what the platform has learned.

    Preserves negative results and retired strategies with their evidence and
    reason, so a falsified hypothesis is not re-run years later (skill.md 22).
    Reads are as-of because beliefs are bitemporal: what we believe now differs
    from what we believed when a decision was made.

    Implemented by ``qrp.research_memory.store`` at ROADMAP.md P12.3.
    """

    def recall(self, subject: str, asof: Timestamp) -> tuple[MemoryRecord, ...]:
        """Recall what was believed about a subject at a decision instant.

        Args:
            subject: The entity or hypothesis to recall.
            asof: Decision instant. Mandatory and without a default.

        Returns:
            The claims held at ``asof``, with confidence and evidence.
        """
        ...

    def record(self, claim: MemoryRecord) -> MemoryId:
        """Append a claim, including a negative result.

        Corrections append a new row and close the prior transaction interval;
        nothing is ever overwritten.

        Args:
            claim: The claim to record.

        Returns:
            The identifier of the recorded claim.
        """
        ...


class EvidenceStorePort(Protocol):
    """Retrieval of the evidence underpinning a recorded claim.

    Every asserted relationship links to its source document and timestamp, so a
    claim can always be traced back to what justified it (CONTRIBUTING.md 11).

    Implemented by ``qrp.research_memory.store`` at ROADMAP.md P12.3.
    """

    def evidence_for(
        self, memory_id: MemoryId, asof: Timestamp
    ) -> tuple[EvidenceRef, ...]:
        """Return the evidence supporting a claim as of a decision instant.

        Args:
            memory_id: The claim to trace.
            asof: Decision instant. Mandatory and without a default.

        Returns:
            References to the supporting evidence.
        """
        ...
