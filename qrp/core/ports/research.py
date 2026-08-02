"""Ports for features, strategies, signals, portfolio construction and models.

Feature reads take a mandatory ``asof``. Strategies are pure functions of
information available at time t and emit intent only — they never size, never see
risk, and never reach a venue (ARCHITECTURE.md 4.7; skill.md 16).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from qrp.core.event import Event, Timestamp
from qrp.core.instrument import Instrument
from qrp.core.ports._payloads import (
    CovarianceEstimate,
    CrossValidationScheme,
    FeatureSpec,
    Frame,
    ModelPrediction,
    Signal,
    SizedIntent,
    Weights,
)


class FeaturePort(Protocol):
    """Point-in-time feature computation with offline/online parity.

    The same transformation code path serves training and serving; that single
    path is the mechanism that eliminates train/serve skew, and a feature store
    guarantees schema parity but not freshness parity (ARCHITECTURE.md 7).

    Implemented by ``qrp.features`` at ROADMAP.md P4.1.
    """

    def compute(
        self,
        specs: Sequence[FeatureSpec],
        instruments: Sequence[Instrument],
        asof: Timestamp,
    ) -> Frame:
        """Compute features as of a decision instant.

        Args:
            specs: The feature definitions to evaluate.
            instruments: Instruments to compute for.
            asof: Decision instant, equal to ``decision_ts``. Mandatory and
                without a default; only causal transforms may be applied.

        Returns:
            A frame of feature values, each carrying its ``available_ts``.
        """
        ...


class StrategyPort(Protocol):
    """A strategy: a pure function of available information.

    A strategy may not import ``qrp.risk`` or ``qrp.execution`` — enforced by
    import-linter contract 3 — so it cannot reach around the Risk Engine or place
    an order directly (ARCHITECTURE.md 3.2 rule 3, 4.7).

    Every strategy must declare an ``edge_rationale`` before registration: a
    strategy that cannot say *why* an inefficiency exists is curve-fitting
    (skill.md 1; ROADMAP.md P5.1 T2).

    Implemented by ``qrp.strategies`` at ROADMAP.md P5.1.
    """

    @property
    def edge_rationale(self) -> str:
        """One sentence stating why this inefficiency exists and persists."""
        ...

    def on_event(self, event: Event, features: Frame) -> tuple[Signal, ...]:
        """React to one event, emitting directional intent only.

        Deterministic: an identical event stream must produce identical signals.

        Args:
            event: The event to react to.
            features: Features computed as of the event's decision instant.

        Returns:
            Zero or more signals. Sizing is not a strategy's concern.
        """
        ...


class SignalPort(Protocol):
    """Signal aggregation, decay and meta-labelling.

    Side comes from the strategy; size comes from the meta-model
    (ARCHITECTURE.md 4.8). Implemented by ``qrp.strategies`` at ROADMAP.md P5.1.
    """

    def resolve(
        self, signals: Sequence[Signal], features: Frame, asof: Timestamp
    ) -> tuple[SizedIntent, ...]:
        """Combine raw signals into sized intents.

        Args:
            signals: Raw strategy signals.
            features: Features for the meta-labelling model.
            asof: Decision instant. Mandatory and without a default.

        Returns:
            The sized intents to hand to portfolio construction.
        """
        ...


class PortfolioConstructorPort(Protocol):
    """Translation of sized intents into target weights.

    Mean-variance optimization is explicitly disallowed as an error-maximizer;
    allocation uses HRP with shrinkage covariance, Black-Litterman posteriors for
    expected returns, volatility targeting, and fractional Kelly capped at one
    half (ARCHITECTURE.md 4.9; skill.md 9).

    Implemented by ``qrp.portfolio`` at ROADMAP.md P6.1.
    """

    def target_weights(
        self,
        intents: Sequence[SizedIntent],
        covariance: CovarianceEstimate,
        asof: Timestamp,
    ) -> Weights:
        """Compute target portfolio weights.

        Args:
            intents: The sized intents to allocate across.
            covariance: A shrunk or factor-model covariance estimate.
            asof: Decision instant. Mandatory and without a default.

        Returns:
            Target weights summing within the configured gross and net limits.
        """
        ...


class ModelPort(Protocol):
    """Model training and inference under structural anti-leakage.

    The CV scheme is a required argument, not a default: purged and embargoed
    cross-validation or CPCV only. Plain k-fold is unavailable by construction
    because overlapping labels leak across folds (ARCHITECTURE.md 4.13, 7).

    Complex models are adopted only when they beat regularized linear baselines
    under purged CV (skill.md 6). Implemented by ``qrp.ml`` at ROADMAP.md P12.4.
    """

    def fit(self, features: Frame, labels: Frame, cv: CrossValidationScheme) -> None:
        """Fit the model under an explicit cross-validation scheme.

        Args:
            features: Point-in-time features.
            labels: Triple-barrier labels with uniqueness weights.
            cv: A purged and embargoed scheme. Required; there is no default.
        """
        ...

    def predict(self, features: Frame, asof: Timestamp) -> ModelPrediction:
        """Predict from features available at a decision instant.

        Args:
            features: Point-in-time features.
            asof: Decision instant. Mandatory and without a default.

        Returns:
            The model's calibrated output.
        """
        ...
