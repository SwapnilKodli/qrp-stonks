"""Typed configuration models.

Every model sets ``extra="forbid"``. A typo'd key is an error, never a silent
no-op: a mistyped ``max_grosss_exposure`` that is quietly ignored leaves the
platform running on a default nobody chose, and the failure surfaces as unexpected
behaviour rather than as a load error (CONTRIBUTING.md 7.1).

Models are frozen. A configuration that can be mutated after resolution no longer
matches the ``config_hash`` bound to the run's lineage records, which would break
reproducibility silently (ARCHITECTURE.md 13).

**Secrets are never inline values.** Credential-bearing fields hold a Vault
*reference* (``vault://path#field``); the value is resolved at runtime and never
persisted, logged, or hashed (ARCHITECTURE.md 14.2).
"""

from __future__ import annotations

import re
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, StringConstraints
from pydantic_settings import BaseSettings, SettingsConfigDict

from qrp.core.logging import LogLevel

#: A Vault secret reference: scheme, path, then the field within the secret.
#: Anchored so that an inline credential cannot pass validation by prefixing it.
VAULT_REFERENCE_PATTERN: Final = r"^vault://[A-Za-z0-9_\-./]+#[A-Za-z0-9_\-.]+$"

_SECRET_REFERENCE_RE: Final = re.compile(VAULT_REFERENCE_PATTERN)

#: A credential-bearing setting. Holds a reference, never a value.
SecretRef = Annotated[str, StringConstraints(pattern=VAULT_REFERENCE_PATTERN)]


def is_secret_reference(value: str) -> bool:
    """Report whether a string is a well-formed secret reference.

    Args:
        value: The string to test.

    Returns:
        ``True`` if the value matches :data:`VAULT_REFERENCE_PATTERN`.
    """
    return bool(_SECRET_REFERENCE_RE.match(value))


class Environment(StrEnum):
    """Deployment environment, which selects the Hydra ``env`` config group."""

    DEV = "dev"
    PAPER = "paper"
    LIVE = "live"


class Plane(StrEnum):
    """One of the Five Independent Planes (ARCHITECTURE.md 18).

    Each plane runs as its own process group with its own service account and
    secrets scope, so the plane a process declares determines what it may read.
    """

    INFERENCE = "inference"
    LEARNING = "learning"
    RESEARCH = "research"
    VALIDATION = "validation"
    DEPLOYMENT = "deployment"


class LogSink(StrEnum):
    """Where structured records are written.

    Exporter-backed sinks arrive at ROADMAP.md P13.1; this milestone writes JSON
    lines to a stream and performs no network egress.
    """

    STDOUT = "stdout"
    STDERR = "stderr"


class StreamOverflowPolicy(StrEnum):
    """What a bounded ingestion queue does when a burst exceeds its capacity.

    Declared here rather than in ``qrp.data`` for the same reason as
    :class:`LogSink`: it is configuration vocabulary, it must be typed inside a
    settings model, and ``config`` sits below ``data`` in the dependency order so
    the reverse import is not available.

    There is deliberately no "grow the queue" option. An unbounded queue is an
    out-of-memory failure waiting for a volatile day, and it fails at the worst
    possible moment (`ARCHITECTURE.md` §4.3, burst overload).
    """

    #: Stop reading the transport until the consumer catches up. **The default.**
    #: Every event is preserved; a consumer that stalls forever stalls the
    #: pipeline, which is loud. The alternative loses data quietly, and quiet data
    #: loss is the failure this platform is built to make impossible.
    BLOCK = "block"

    #: Discard the newest arrivals beyond capacity and raise an alert for each.
    #: For an operator who would rather stay live on stale-tolerant data than
    #: stall. A dropped event is still a *reported* gap, never a silent one.
    DROP_NEWEST = "drop_newest"


class _StrictModel(BaseModel):
    """Base for configuration groups: frozen, and hostile to unknown keys."""

    model_config = ConfigDict(extra="forbid", frozen=True, use_enum_values=False)


class LoggingSettings(_StrictModel):
    """Structured-logging configuration.

    Attributes:
        service_name: Emitting service name, recorded on every log line. Required:
            an unnamed service cannot be attributed in a shared log store.
        level: Minimum severity emitted.
        sink: Destination stream.
    """

    service_name: str
    level: LogLevel = LogLevel.INFO
    sink: LogSink = LogSink.STDOUT


class DataStoreSettings(_StrictModel):
    """Connection settings for the platform's stores.

    Credential-bearing fields hold Vault references. Non-secret endpoints are
    plain values so they remain visible in the hashed configuration.

    Attributes:
        postgres_dsn: Reference to the PostgreSQL DSN.
        clickhouse_url: ClickHouse HTTP endpoint.
        valkey_url: Valkey endpoint.
        object_store_endpoint: S3-compatible object-store endpoint.
        object_store_credentials: Reference to the object-store credentials.
    """

    postgres_dsn: SecretRef
    clickhouse_url: str
    valkey_url: str
    object_store_endpoint: str
    object_store_credentials: SecretRef


class HistoricalStoreSettings(_StrictModel):
    """Where the bitemporal point-in-time store lives (ROADMAP.md P2.1).

    The URI is assembled by the composition root from these parts rather than
    written as one string, so a credential can never be embedded in it: the
    endpoint and bucket are plain values, and the credentials stay a Vault
    reference resolved at runtime.

    Attributes:
        endpoint: S3-compatible endpoint of the object store.
        bucket: Bucket holding the ArcticDB libraries.
        namespace: Library-name prefix, so environments sharing a bucket cannot
            read each other's data.
        credentials: Reference to the object-store credentials.
    """

    endpoint: str
    bucket: str
    namespace: str
    credentials: SecretRef


class DataQualitySettings(_StrictModel):
    """Cleaning and validation thresholds (ROADMAP.md P2.2).

    Every value here is configuration rather than a constant in code. A daily-bar
    pipeline and a minute-bar pipeline disagree about what "stale" means, and a
    threshold hardcoded for one is silently wrong for the other.

    Attributes:
        max_staleness_seconds: How old the newest knowable row may be, measured
            against ``asof`` rather than the wall clock, so the check means the
            same thing in a backtest as in production.
        trailing_window_bars: Bars in the trailing band the outlier rule compares
            against. Strictly preceding the row under test.
        trailing_deviation_threshold: Relative deviation from the trailing median
            above which a row is **flagged for review** — never corrected or
            deleted, because a large move is usually a real event (`skill.md` §3).
    """

    max_staleness_seconds: int
    trailing_window_bars: int
    trailing_deviation_threshold: Decimal


class FeatureStoreSettings(_StrictModel):
    """Feature store configuration (ROADMAP.md P4.1).

    Every value here is configuration rather than a constant in code, for the
    reason `skill.md` §5 gives: an information-driven bar threshold that suits a
    liquid large-cap is meaningless for a thinly-traded one, and a fractional
    differencing order that achieves stationarity on daily bars will
    over-difference on ticks.

    Attributes:
        online_cache_capacity: Entries the in-process online cache retains
            before evicting least-recently-used. The cache is keyed by every
            input to a computation, so it can never change a value — only how
            often one is recomputed.
        fracdiff_order: The differencing order ``d`` in ``[0, 1]``. ``0`` is the
            identity, ``1`` a first difference; between them lies stationarity
            with retained memory (`skill.md` §3).
        fracdiff_weight_threshold: Weights below this magnitude truncate the
            expansion. Measured tradeoff in
            ``qrp.features.transforms.fracdiff``: tightening it from 1e-4 to
            1e-5 buys under 2% more retained memory for a five-fold longer
            window, and the window is dead history during which the feature is
            null.
        tick_bar_threshold: Trades per tick bar.
        volume_bar_threshold: Shares per volume bar.
        dollar_bar_threshold: Currency units of traded value per dollar bar.
        redundancy_notable_correlation: Absolute correlation at or above which a
            feature pair is surfaced in the redundancy report. A **reporting**
            threshold only — nothing is pruned at any value, because which of two
            correlated features to keep is a research decision (`skill.md` §7).
        redundancy_min_overlap: Jointly-observed rows below which a pair is not
            reported at all, so a correlation is never claimed on thin evidence.
    """

    online_cache_capacity: int
    fracdiff_order: float
    fracdiff_weight_threshold: float
    tick_bar_threshold: int
    volume_bar_threshold: Decimal
    dollar_bar_threshold: Decimal
    redundancy_notable_correlation: float
    redundancy_min_overlap: int


class RealTimeSettings(_StrictModel):
    """Streaming ingestion configuration (ROADMAP.md P2.3).

    Every value is configuration rather than a constant in code. A tick feed and a
    daily-bar feed disagree about every threshold here, and one hardcoded for
    either is silently wrong for the other.

    Attributes:
        brokers: Kafka-API bootstrap endpoint of the durable log. Plain value, not
            a secret, so it stays visible in the hashed configuration.
        topic_prefix: Prefix applied to every topic, so environments sharing a
            cluster cannot consume each other's streams.
        queue_capacity: Bound on the ingestion queue. Strictly positive; an
            unbounded queue is forbidden (`ARCHITECTURE.md` §4.3).
        overflow_policy: What happens when a burst exceeds the bound.
        reorder_window: How far behind the highest sequence number an arrival may
            be and still count as ordinary network reordering.
        sequence_modulus: Size of the venue's sequence space when it wraps, or
            ``None`` for an unbounded counter. Without it every wrap reads as a
            spurious late arrival.
        max_staleness_seconds: How long a feed may be silent before it is
            reported. Measured against the injected ``Clock``, never a wall clock.
    """

    brokers: str
    topic_prefix: str
    queue_capacity: int
    overflow_policy: StreamOverflowPolicy = StreamOverflowPolicy.BLOCK
    reorder_window: int
    sequence_modulus: int | None = None
    max_staleness_seconds: int


class EdgarSettings(_StrictModel):
    """SEC EDGAR access configuration (ROADMAP.md P3.1).

    Every field here is an **access condition**, not a tuning knob
    (`ARCHITECTURE.md` §19). Exceeding the rate ceiling or omitting the
    ``User-Agent`` gets the operator's IP blocked from a public data source the
    platform depends on.

    Attributes:
        base_url: EDGAR origin. Configuration rather than a literal so a test or
            a mirror can point elsewhere without editing code.
        user_agent: Descriptive operator identification, expected to carry a name
            and a contact address. **Mandatory** — EDGAR returns 403 without one.
            A plain value, deliberately not a ``SecretRef``: it is sent in clear
            text to a third party on every request, so it must never hold a
            credential, and keeping it visible in the hashed configuration is the
            point.
        requests_per_second: Fair-access ceiling, enforced by a token bucket in
            code. SEC publishes 10.
        cache_dir: Where fetched responses are cached, or ``None`` to disable.
            A cache is the cheapest way to stay under the ceiling.
    """

    base_url: str
    user_agent: str
    requests_per_second: float
    cache_dir: str | None = None


class NewsSettings(_StrictModel):
    """News feed access configuration (ROADMAP.md P3.2).

    Scope is GDELT or committed fixtures. Commercial vendors are out of scope:
    their licensing is unresolved, and `TECH_STACK.md` §3.23 isolates them behind
    adapters for a later milestone.

    Attributes:
        base_url: Feed origin. Settings-driven; never a literal at a call site.
        user_agent: Descriptive operator identification, sent on every request.
        requests_per_second: Rate ceiling, enforced by P3.1's token bucket.
        cache_dir: Where responses are cached, or ``None`` to disable.
    """

    base_url: str
    user_agent: str
    requests_per_second: float
    cache_dir: str | None = None


class MacroSettings(_StrictModel):
    """ALFRED vintage access configuration (ROADMAP.md P3.2).

    Attributes:
        base_url: ALFRED origin.
        user_agent: Descriptive operator identification.
        requests_per_second: Rate ceiling.
        api_key: **A Vault reference, never an inline key.** FRED takes its
            credential as a query parameter, so the resolved value reaches the
            wire — which is why every logged URL is redacted before it is
            emitted. The reference is what lives in configuration and in the
            config hash; the value never does.
        cache_dir: Where responses are cached, or ``None`` to disable.
    """

    base_url: str
    user_agent: str
    requests_per_second: float
    api_key: SecretRef
    cache_dir: str | None = None


class IntelligenceSettings(_StrictModel):
    """Market-intelligence sources (ROADMAP.md P3).

    Attributes:
        edgar: SEC EDGAR access configuration (P3.1).
        news: News feed access configuration (P3.2).
        macro: ALFRED vintage access configuration (P3.2).
    """

    edgar: EdgarSettings
    news: NewsSettings
    macro: MacroSettings


class StrategySettings(_StrictModel):
    """The strategy-configuration layer.

    A placeholder group at ROADMAP.md P1.2: it establishes the layer's position in
    the composition order so P5.1 can populate it without re-ordering anything.

    Attributes:
        name: Identifier of the strategy configuration in force.
    """

    name: str


class SizingSettings(_StrictModel):
    """The sizing operating values, every one of them required.

    `skill.md` §14 fixes de-sizing thresholds before deployment, when the
    operator is calm, so they cannot be softened while a strategy is losing. A
    silently-defaulted risk parameter is worse than a missing one, so **no field
    here has a default** and an unconfigured value fails at construction.

    **Why this is safe to put in configuration, when the group's own note warns
    against exactly that.** ``config/risk/baseline.yaml`` records that position
    limits in YAML "could be widened by editing a file rather than by passing
    the Risk Authority's review". That concern is answered structurally rather
    than by trust: the **ceilings** are not here. ``KellyFraction`` refuses
    anything above one half and ``PositionCap`` anything above 0.20, both in
    ``qrp.core.sizing``, so configuration can only choose a value *inside*
    `skill.md` §9's band. Editing this YAML cannot widen past the ceiling,
    because the type will not hold the result.

    The P7.1 controls the note is really about — the CVaR/ES budget, drawdown
    limits, the kill-switch thresholds — are still **not** here.

    Attributes:
        kelly_fraction: The fraction of the Kelly bet taken. At most 0.5.
        position_cap: Per-position ceiling as a share of the portfolio. At most
            0.20.
        volatility_target: Target annualised portfolio volatility.
        max_leverage: The bound on inverse-volatility scaling.
    """

    kelly_fraction: Decimal
    position_cap: Decimal
    volatility_target: Decimal
    max_leverage: Decimal


class ATRSizingSettings(_StrictModel):
    """Wilder's ATR sizing parameters (ROADMAP.md P7.1 T3, `architecture.md` §9.2).

    Method parameters rather than risk limits, but configured on the same terms:
    no field has a default, because the stop distance decides the position size.

    Attributes:
        period: Wilder's ``n``, in bars.
        multiple: How many ATRs the stop sits away from entry.
        risk_per_trade: Fraction of equity risked when that stop is hit.
    """

    period: int
    multiple: Decimal
    risk_per_trade: Decimal


class TailSettings(_StrictModel):
    """The EVT tail-estimation parameters (ROADMAP.md P7.1 T2).

    ``fraction`` is the parameter of the threshold-selection *method*, not a risk
    limit: the method is a fixed upper-tail fraction of the order statistics,
    whose basis is DuMouchel (1983). The method is chosen in code and documented
    there; the fraction it takes is chosen here, and has no default.

    Attributes:
        fraction: Share of the sample treated as the tail region, in ``(0, 1)``.
    """

    fraction: Decimal


class RiskLimitSettings(_StrictModel):
    """The `architecture.md` §9.2 control-table bounds, none with a default.

    `governance.md` §9 makes the risk veto non-delegable and `skill.md` §14 fixes
    de-sizing thresholds before deployment, when the operator is calm, so they
    cannot be softened while a strategy is losing. A silently-defaulted risk
    limit is worse than a missing one: the missing one fails loudly here, at
    construction, before anything can be evaluated.

    Unlike ``SizingSettings``, **these are not structurally bounded** — there is
    no `skill.md` §9 ceiling above them, because they are the ceilings. What
    stops a limit widening is that ``qrp.risk.limits`` exposes ``tighten()`` and
    no relax method, so a *live* limit cannot loosen; editing this file to load a
    looser one is the sanctioned configuration path §14 governs, and is the
    Founder's to authorise.

    Circuit breakers and the kill-switch thresholds are **not** here: they are
    ROADMAP.md P7.1b.

    Attributes:
        position: Largest single position, as a share of equity.
        gross_exposure: Ceiling on the sum of absolute exposures.
        net_exposure: Ceiling on absolute net exposure.
        sector: Ceiling on any one sector's aggregate absolute exposure.
        correlation: Ceiling on the largest absolute pairwise correlation.
        volatility: Ceiling on forecast annualised volatility.
        drawdown: Ceiling on peak-to-trough loss, as a fraction.
        cvar_budget: The CVaR/ES budget, in loss units.
        cvar_confidence: Confidence level the budget is measured at.
    """

    position: Decimal
    gross_exposure: Decimal
    net_exposure: Decimal
    sector: Decimal
    correlation: Decimal
    volatility: Decimal
    drawdown: Decimal
    cvar_budget: Decimal
    cvar_confidence: Decimal


class KillSwitchSettings(_StrictModel):
    """The kill-switch breaker policy (ROADMAP.md P7.1b, `architecture.md` §9.3).

    **No field has a default**, on the same standing as ``RiskLimitSettings``:
    `skill.md` §14 fixes these before deployment, when the operator is calm, so
    they cannot be softened while a strategy is losing.

    The classification is what decides whether a breach *degrades* the system or
    *halts* it, so it is a policy decision rather than a mechanism. A control
    appearing in both lists is refused at ``BreakerPolicy`` construction.

    Attributes:
        soft_controls: §9.2 control names whose breach is a soft limit breach —
            ``NORMAL`` to ``DEGRADED``.
        hard_controls: Control names whose breach is a hard limit breach —
            ``DEGRADED`` to ``HALT_NEW``.
        emergency_controls: Control names whose breach in ``FLATTEN`` reaches
            ``SHUTDOWN``.
        degross_factor: The fraction every limit is tightened to on entering
            ``DEGRADED``. In ``(0, 1)``.
        consecutive_vetoes_to_trip: Consecutive vetoes in ``HALT_NEW`` before the
            circuit breaker reaches ``FLATTEN``.
    """

    soft_controls: tuple[str, ...]
    hard_controls: tuple[str, ...]
    emergency_controls: tuple[str, ...]
    degross_factor: Decimal
    consecutive_vetoes_to_trip: int


class RiskProfileSettings(_StrictModel):
    """The risk-profile layer.

    Complete as of ROADMAP.md P7.1b: sizing, the control table, and the
    kill-switch breaker policy.

    Attributes:
        name: Identifier of the risk profile in force.
        sizing: The P6.1b sizing operating values, structurally bounded by
            ``qrp.core.sizing`` so configuration cannot exceed `skill.md` §9.
        limits: The P7.1a control-table bounds. Every one required.
        atr: Wilder's ATR sizing parameters.
        tail: EVT tail-estimation parameters.
        kill_switch: The P7.1b breaker policy.
    """

    name: str
    sizing: SizingSettings
    limits: RiskLimitSettings
    atr: ATRSizingSettings
    tail: TailSettings
    kill_switch: KillSwitchSettings


class QRPSettings(BaseSettings):
    """The fully resolved platform configuration.

    Environment variables use the ``QRP_`` prefix and ``__`` to descend into
    nested groups, e.g. ``QRP_LOGGING__LEVEL=DEBUG``.

    Attributes:
        environment: Deployment environment.
        plane: The plane this process belongs to.
        logging: Structured-logging configuration.
        datastores: Store connection settings.
        historical_store: Point-in-time store location (ROADMAP.md P2.1).
        data_quality: Cleaning and validation thresholds (ROADMAP.md P2.2).
        realtime: Streaming ingestion configuration (ROADMAP.md P2.3).
        features: Feature store configuration (ROADMAP.md P4.1).
        intelligence: Market-intelligence sources (ROADMAP.md P3.1).
        strategy: Strategy-configuration layer.
        risk_profile: Risk-profile layer.
    """

    model_config = SettingsConfigDict(
        extra="forbid",
        frozen=True,
        env_prefix="QRP_",
        env_nested_delimiter="__",
    )

    environment: Environment
    plane: Plane
    logging: LoggingSettings
    datastores: DataStoreSettings
    historical_store: HistoricalStoreSettings
    data_quality: DataQualitySettings
    realtime: RealTimeSettings
    features: FeatureStoreSettings
    intelligence: IntelligenceSettings
    strategy: StrategySettings
    risk_profile: RiskProfileSettings
