"""Signal generation: a pure, causal function of features at a decision instant.

A signal is **directional intent with conviction, and nothing else.** It carries
no size, no order, no venue. `ARCHITECTURE.md` §3.2 rule 3 forbids
``qrp.strategies`` from importing ``qrp.risk`` or ``qrp.execution`` — enforced by
import-linter contract 3 and its mutation cases — so a strategy structurally
cannot reach around the veto or place an order. Sizing is P6, the veto is P7,
routing is P9.

**``asof`` is mandatory and has no default**, here as everywhere. A signal
computed without an explicit decision instant is a signal computed against all of
history.

**A signal's ``available_ts`` is the maximum over its input features'** — the
M4.1 propagation rule, applied one layer up. A signal is actionable only once the
last feature it depends on was knowable, and taking anything less than the
maximum would claim a decision could have been made before its inputs existed.

Deterministic by construction: no wall clock, no randomness, no process-local
state. Identical features and ``asof`` give identical signals, in this process
and any other.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Final

import polars as pl

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import InstrumentId

#: Column carrying a feature's key in a computed feature frame (M4.1).
FEATURE_COLUMN: Final = "feature"

#: Column carrying a feature's value.
VALUE_COLUMN: Final = "value"

# --- Why this module does not import the leakage guard ----------------------
#
# It cannot. import-linter contract 4 forbids `qrp.strategies` from importing
# `qrp.data`, because a domain package depends on ports in `qrp.core` and never
# on an adapter. That is deliberate and correct, and it is **ADR-0013's tension
# surfacing one layer up**: the guard lives in `qrp/data`, and a second consumer
# outside `qrp.data` has now appeared — exactly the case 0013 said would arrive.
#
# The resolution taken here writes no second guard, which is forbidden and would
# be the worst option available. Instead:
#
#   1. The guard has ALREADY RUN by the time a frame reaches a strategy.
#      `qrp.features.parity.execute` asserts knowability at the feature boundary
#      before any transform sees a row (M4.1). A frame that reached here carrying
#      unknowable rows is an upstream defect, and asserting again from a layer
#      that structurally cannot import the guard would mean reimplementing it.
#
#   2. The knowability COLUMN NAME is a parameter, not a redeclared constant.
#      `AVAILABLE_TS_COLUMN` keeps exactly one owner; callers that already import
#      it pass it in. Declaring a second copy here would be the "seven slightly
#      different implementations" failure 0013 exists to prevent, in miniature.
#
#   3. The `available_ts <= asof` invariant is enforced on the VALUE OBJECT, in
#      `Signal.__post_init__` — the same place `qrp.core.event.Event` enforces
#      its single-row version. That is core-owned, needs no adapter, and cannot
#      be bypassed by constructing a Signal.
#
# This is reported as an ADR-0013 input, not resolved here.


class SignalDirection(StrEnum):
    """Which way a strategy wants to be positioned.

    Deliberately not a number. A signed float invites a caller to read magnitude
    as size, and size is not a strategy's to give (`ARCHITECTURE.md` §4.8: side
    from the strategy, size from the meta-model).
    """

    LONG = "LONG"
    SHORT = "SHORT"
    FLAT = "FLAT"


@dataclass(frozen=True, slots=True)
class Signal:
    """A strategy's directional intent, with conviction and knowability.

    The concrete type for ``qrp.core.ports._payloads.Signal`` (`ROADMAP.md`
    P5.1).

    Attributes:
        strategy_key: The emitting strategy, as ``name@version``.
        instrument_id: The instrument the intent concerns.
        direction: Long, short, or flat.
        conviction: Strength in ``[0, 1]``. **Not a position size** — it is an
            input to sizing, which happens at P6 behind the risk veto. Naming it
            conviction rather than weight is deliberate.
        asof: The decision instant this signal was computed for.
        available_ts: When this signal became actionable: the **maximum** over
            the ``available_ts`` of every feature it read.
    """

    strategy_key: str
    instrument_id: InstrumentId
    direction: SignalDirection
    conviction: Decimal
    asof: Timestamp
    available_ts: Timestamp

    def __post_init__(self) -> None:
        """Validate conviction and the temporal fields.

        Raises:
            InvariantViolationError: If conviction is out of range or a timestamp
                is naive.
        """
        if isinstance(self.conviction, float):
            raise InvariantViolationError(
                f"{self.strategy_key}: conviction must be exact; got float "
                f"{self.conviction!r}. Conviction feeds sizing, and a threshold "
                f"compared with binary floating point can straddle its boundary."
            )
        if not Decimal(0) <= self.conviction <= Decimal(1):
            raise InvariantViolationError(
                f"{self.strategy_key}: conviction must lie in [0, 1]; got "
                f"{self.conviction}. Conviction is not a position size — a value "
                f"outside the unit interval suggests it is being used as one, "
                f"which is P6's job and behind the risk veto (ARCHITECTURE.md 4.8)."
            )
        require_utc(self.asof, "asof")
        require_utc(self.available_ts, "available_ts")

        if self.available_ts > self.asof:
            raise InvariantViolationError(
                f"{self.strategy_key}: signal available_ts "
                f"{self.available_ts.isoformat()} is after asof "
                f"{self.asof.isoformat()}. A signal cannot become actionable "
                f"after the instant it was computed for; this means a feature "
                f"the strategy read was not knowable at the decision instant."
            )


def signal_available_ts(
    features: pl.DataFrame, asof: Timestamp, *, knowability_column: str
) -> Timestamp:
    """Return the instant a signal over these features becomes actionable.

    The **maximum** over the input features' knowability — the M4.1 propagation
    rule at the strategy layer. A signal is actionable only once the last feature
    it depends on is; the minimum, or any single row's, would claim a decision
    could have been taken before its inputs existed.

    Args:
        features: A computed feature frame.
        asof: The decision instant, returned when the frame is empty.
        knowability_column: Name of the column carrying feature knowability.
            **Required, not defaulted**: the constant has exactly one owner
            (``qrp.data.validation.leakage.AVAILABLE_TS_COLUMN``) and this module
            may not import it — see the note above. A default here would be a
            second copy of that name, free to drift.

    Returns:
        The maximum feature knowability, or ``asof`` if there are no features.

    Raises:
        InvariantViolationError: If the column is absent, the maximum is not a
            timestamp, or the maximum is after ``asof``.
    """
    require_utc(asof, "asof")
    if knowability_column not in features.columns:
        raise InvariantViolationError(
            f"the feature frame has no {knowability_column!r} column, so a "
            f"signal over it would have undefined knowability. Features carry "
            f"their own knowability from M4.1; a frame without it did not come "
            f"from the feature store."
        )

    if not features.height:
        # No features read means nothing constrains actionability beyond the
        # decision instant itself. Returning asof is correct and conservative: it
        # never claims the signal was actionable earlier than it was.
        return asof

    latest = features.select(
        pl.col(knowability_column).dt.convert_time_zone("UTC").max()
    ).item()
    if not isinstance(latest, Timestamp):
        raise InvariantViolationError(
            f"the maximum {knowability_column} is {latest!r}, not a timestamp"
        )

    if latest > require_utc(asof, "asof"):
        raise InvariantViolationError(
            f"a feature is knowable only at {latest.isoformat()}, after the "
            f"decision instant {asof.isoformat()}. The feature store asserts "
            f"this at its own boundary (M4.1), so a frame reaching a strategy "
            f"with a later-knowable row did not come through it — which is an "
            f"upstream defect, not something to trim here."
        )
    return latest


def feature_values(features: pl.DataFrame, feature_key: str) -> pl.Series:
    """Extract one feature's values from a long feature frame.

    Args:
        features: A long frame of ``feature``, ``value`` and ``available_ts``.
        feature_key: The ``name@version`` to select.

    Returns:
        That feature's values, in frame order.

    Raises:
        InvariantViolationError: If the feature is absent from the frame.
    """
    for column in (FEATURE_COLUMN, VALUE_COLUMN):
        if column not in features.columns:
            raise InvariantViolationError(
                f"feature frame needs a {column!r} column; got "
                f"{sorted(features.columns)}"
            )

    selected = features.filter(pl.col(FEATURE_COLUMN) == feature_key)
    if not selected.height:
        available = sorted(set(features[FEATURE_COLUMN].to_list()))
        raise InvariantViolationError(
            f"feature {feature_key!r} is absent from the frame, which carries "
            f"{available}. A strategy declares the features it reads so this is "
            f"caught here rather than producing a signal from nothing."
        )
    return selected[VALUE_COLUMN]


def require_declared_features(
    strategy_key: str, declared: Sequence[str], features: pl.DataFrame
) -> None:
    """Raise unless every feature a strategy declared is present.

    Declared rather than inferred, so a signal's ``available_ts`` covers exactly
    the features the strategy reads. An undeclared input would be excluded from
    the maximum and the signal would claim to be actionable earlier than it was.

    Args:
        strategy_key: The strategy, for the message.
        declared: Feature keys the strategy declared.
        features: The frame supplied.

    Raises:
        InvariantViolationError: If a declared feature is missing.
    """
    if FEATURE_COLUMN not in features.columns:
        raise InvariantViolationError(
            f"{strategy_key}: feature frame needs a {FEATURE_COLUMN!r} column"
        )
    present = set(features[FEATURE_COLUMN].to_list())
    missing = [key for key in declared if key not in present]
    if missing:
        raise InvariantViolationError(
            f"{strategy_key}: declared features {missing} are absent from the "
            f"frame, which carries {sorted(present)}. The strategy would emit a "
            f"signal without the inputs it says it depends on."
        )
