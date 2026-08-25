"""Health, SLOs, alerting and drift monitors — `architecture.md` §3.1, §11.

§11.1's SLO table has been written since P0 and nothing implemented it until
M-RUNTIME.1 U2. `skill.md` §14 makes post-deployment monitoring an **operator
discipline** rather than a dashboard, and §11.3 already routes a risk breach to a
kill-switch transition — P7.1b built that FSM and nothing fed it.

Every monitor is a pure function
---------------------------------

A threshold rule over an observation the caller supplies. No clock is read, no
socket is opened, no process is inspected. That makes a monitor testable,
deterministic, and free of any dependency — and it makes the honest answer to
*"which SLOs are measurable here?"* precise: **every rule in §11.1 is
implemented**, and what differs per row is whether anything in this repository
**produces** the observation. :func:`~qrp.monitoring.slo.unproduced_signals`
names the blocked rows with their reasons rather than leaving a reader to infer
them from what is missing.

Three rows have producers today — data-quality gap rate, model drift and
intraday drawdown. Five do not, and two of those absences are findings rather
than gaps: order-ack latency has no producer because P9.1's journal deliberately
carries no timestamp, and CPU/RAM have none because reading them portably needs a
dependency this milestone may not add.

Breaches are records, not log lines
-------------------------------------

:class:`~qrp.monitoring.slo.BreachRecord` carries a ``control`` field with the
same meaning :class:`~qrp.risk.limits.LimitBreach` gives it, because
:class:`~qrp.risk.kill_switch.BreakerPolicy` keys off control names. A policy can
therefore consume a breach directly.

**The transition is deliberately not wired here.** Advancing the kill switch is a
runtime concern and P10's; a monitoring package making a live-capital state
change is what `skill.md` Axiom 6 forbids wearing a different costume.

What is not here
----------------

**§11.4's continuous-research SLOs** — prediction accuracy, calibration, concept
drift under delayed labels, learning-queue depth — belong to the learning plane
and are P12's. §11.4 itself says research-plane breaches *"page the research
on-call and never touch live capital"*, which is a different escalation path from
the one §11.3 describes and needs the loop that produces those signals.

**No LLM**, anywhere. A monitor decides whether a number crossed a line.
"""

from __future__ import annotations

from qrp.monitoring.drift import (
    MIN_BINS,
    Histogram,
    StabilityIndex,
    population_stability_index,
)
from qrp.monitoring.slo import (
    BROKER_CONNECTIVITY,
    DATA_QUALITY_GAP_RATE,
    INTRADAY_DRAWDOWN,
    MARKET_DATA_FRESHNESS,
    MODEL_DRIFT_PSI,
    ORDER_ACK_LATENCY,
    SERVICE_LEVELS,
    SYSTEM_CPU,
    SYSTEM_RAM,
    Assessment,
    BreachRecord,
    Direction,
    Observation,
    Producer,
    ServiceLevelObjective,
    Severity,
    Threshold,
    assess,
    assess_all,
    breaches,
    unproduced_signals,
)

__all__ = [
    "BROKER_CONNECTIVITY",
    "DATA_QUALITY_GAP_RATE",
    "INTRADAY_DRAWDOWN",
    "MARKET_DATA_FRESHNESS",
    "MIN_BINS",
    "MODEL_DRIFT_PSI",
    "ORDER_ACK_LATENCY",
    "SERVICE_LEVELS",
    "SYSTEM_CPU",
    "SYSTEM_RAM",
    "Assessment",
    "BreachRecord",
    "Direction",
    "Histogram",
    "Observation",
    "Producer",
    "ServiceLevelObjective",
    "Severity",
    "StabilityIndex",
    "Threshold",
    "assess",
    "assess_all",
    "breaches",
    "population_stability_index",
    "unproduced_signals",
]
