"""The single execution path. Offline and online are contexts over it, not copies.

`ARCHITECTURE.md` §7 makes this module's job precise: **the same transformation
code serves training and serving.** Everything here exists so that sentence is a
property of the call graph rather than a claim in a docstring.

The mechanism is small enough to check by reading:

1. :class:`FeatureDefinition` has one ``transform`` field, so a feature cannot
   *hold* two implementations (``qrp.features.registry``).
2. :func:`execute` is the only function in this package that calls a transform.
3. :class:`ExecutionContext` is passed to :func:`execute` but is **never read**
   by it. It cannot branch on the context because it never inspects it — the
   parameter exists to be recorded in logs and lineage, not to steer.

Point 3 is the load-bearing one, and it is why the context is accepted at all
rather than omitted: an execution path that *takes* the context and provably
ignores it is checkable. A path that never sees the context looks identical to
one that has not been written yet.

**``available_ts`` propagation is done here, once, for every feature.** A
feature is knowable only when its last contributing input is knowable, so its
``available_ts`` is the **maximum** over the inputs and over the window — never
the minimum, never the current row's alone. Doing it centrally rather than in
each transform means there is one implementation to get right, and a transform
author cannot forget it.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

import polars as pl

from qrp.core.event import Timestamp
from qrp.core.exceptions import InvariantViolationError
from qrp.data.validation.leakage import AVAILABLE_TS_COLUMN, assert_knowable_at
from qrp.features.registry import FeatureDefinition

#: Column carrying the computed feature's value.
VALUE_COLUMN: Final = "value"

#: Column naming the feature that produced a row.
FEATURE_COLUMN: Final = "feature"


class ExecutionContext(StrEnum):
    """Where a computation is being run.

    Recorded for lineage and logging. **Never** consulted to choose a code path:
    :func:`execute` accepts this and does not read it. See the module docstring.
    """

    OFFLINE = "offline"
    ONLINE = "online"


def execute(
    definition: FeatureDefinition,
    frame: pl.DataFrame,
    asof: Timestamp,
    context: ExecutionContext,
) -> pl.DataFrame:
    """Compute one feature from its inputs. The only transform call site.

    The leakage guard runs **before** the transform, not after. Filtering the
    output would be too late: a windowed transform that has already seen an
    unknowable row has already contaminated every value in that window, and
    trimming the result would hide it rather than prevent it.

    Args:
        definition: The feature to compute.
        frame: Input rows, carrying every column in ``definition.inputs`` and an
            ``available_ts``. Must already be sorted by the caller's time axis;
            a window over unsorted rows is not a window.
        asof: The decision instant. Mandatory, no default, and asserted against
            rather than assumed.
        context: Offline or online. Recorded, never branched on.

    Returns:
        A frame of ``feature``, ``value`` and ``available_ts``, one row per input
        row, where ``available_ts`` is the maximum over the contributing inputs
        and window.

    Raises:
        InvariantViolationError: If a declared input is missing, or the transform
            returns a Series of the wrong length.
        LeakageError: If any input row was not knowable at ``asof``.
    """
    _require_inputs(definition, frame)

    # Fail-closed at the boundary: a gate ASSERTS where a store filters
    # (ADR-0013; qrp.data.validation.leakage). A frame that reached the feature
    # layer carrying unknowable rows is an upstream defect, not something to
    # quietly trim.
    assert_knowable_at(frame, asof)

    values = definition.transform(frame)
    if values.len() != frame.height:
        raise InvariantViolationError(
            f"{definition.key}: transform returned {values.len()} values for "
            f"{frame.height} input rows. A feature transform is row-preserving; "
            f"a transform that changes the row count is a resampling step and "
            f"belongs in qrp.features.transforms.bars, whose output becomes an "
            f"INPUT frame rather than a feature."
        )

    return pl.DataFrame(
        {
            FEATURE_COLUMN: [definition.key] * frame.height,
            VALUE_COLUMN: values.rename(VALUE_COLUMN),
            AVAILABLE_TS_COLUMN: propagate_available_ts(definition, frame),
        }
    )


def propagate_available_ts(
    definition: FeatureDefinition, frame: pl.DataFrame
) -> pl.Series:
    """Return each output row's ``available_ts``: the max over its inputs.

    Two maxima compose, and both are necessary:

    **Across inputs.** A feature reading a price and a filing is knowable only
    once *both* are — so the row-wise value is the maximum across the declared
    input columns' knowability, not the price's alone. Inputs whose knowability
    is not separately carried fall back to the frame's ``available_ts``.

    **Across the window.** A transform with ``window=K`` at row *t* reads rows
    *t-K+1 … t*, so its output is knowable only once the latest of those is —
    a **trailing rolling maximum** of length ``K``.

    The rolling maximum matters because ``available_ts`` is **not monotonic**.
    Prices arrive in order; news does not (`qrp.intelligence.news.knowability` —
    receipt time, with no authoritative anchor). Taking the current row's value
    would understate knowability whenever a late-arriving input sits earlier in
    the time axis, and understating knowability is precisely look-ahead.

    Args:
        definition: The feature, for its window and declared inputs.
        frame: The input rows.

    Returns:
        One timestamp per input row.
    """
    per_input = [pl.col(column) for column in _knowability_columns(definition, frame)]
    row_wise = (
        pl.max_horizontal(per_input) if per_input else pl.col(AVAILABLE_TS_COLUMN)
    )

    windowed = (
        row_wise
        if definition.window == 1
        else row_wise.rolling_max(window_size=definition.window, min_samples=1)
    )
    return frame.select(windowed.alias(AVAILABLE_TS_COLUMN))[AVAILABLE_TS_COLUMN]


def _knowability_columns(
    definition: FeatureDefinition, frame: pl.DataFrame
) -> list[str]:
    """Return the columns carrying knowability for this feature's inputs.

    A multi-input frame may carry one ``available_ts`` per input, named
    ``<input>__available_ts`` by the store's join, or a single shared one. Both
    shapes are supported; the per-input form is what makes the max-across-inputs
    rule observable rather than notional.

    Args:
        definition: The feature.
        frame: The input rows.

    Returns:
        Column names to take a horizontal maximum over. Always non-empty:
        ``available_ts`` itself is included when no per-input column exists.
    """
    per_input = [
        f"{name}__{AVAILABLE_TS_COLUMN}"
        for name in definition.inputs
        if f"{name}__{AVAILABLE_TS_COLUMN}" in frame.columns
    ]
    return per_input or [AVAILABLE_TS_COLUMN]


def _require_inputs(definition: FeatureDefinition, frame: pl.DataFrame) -> None:
    """Raise if a declared input or the knowability column is absent.

    Args:
        definition: The feature.
        frame: The input rows.

    Raises:
        InvariantViolationError: If a declared column is missing.
    """
    missing = [name for name in definition.inputs if name not in frame.columns]
    if missing:
        raise InvariantViolationError(
            f"{definition.key}: declared inputs {missing} are absent from the "
            f"frame, which has {sorted(frame.columns)}. Inputs are declared "
            f"rather than inferred so that available_ts propagation covers "
            f"exactly them; an undeclared input would be silently excluded from "
            f"the maximum and the feature would claim to be knowable earlier "
            f"than it is."
        )
    if AVAILABLE_TS_COLUMN not in frame.columns:
        raise InvariantViolationError(
            f"{definition.key}: the input frame has no {AVAILABLE_TS_COLUMN!r} "
            f"column, so the feature's knowability cannot be established."
        )
