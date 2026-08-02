"""The bitemporal column contract and the leakage guard.

Three timestamps, three different questions:

======================  ==================================================
``event_ts``            **Valid time.** When the fact was true in the world.
``available_ts``        **Knowability.** When the platform could first have
                        known it. The leakage guard filters on this.
``tx_ts``               **Transaction time.** When we recorded it.
======================  ==================================================

Why all three, and why this module exists at all: ArcticDB's own ``as_of``
parameter travels its **version history** — it answers "which version was latest
at that write timestamp". That is the transaction-time leg, and it comes free.

It is **not** the knowability leg. A row can sit inside a version written long
before ``asof`` while describing something the platform could not have known
until after ``asof`` — a restated fundamental, a filing whose dissemination
lagged its period of report, a vendor backfill. Reading with ArcticDB's ``as_of``
alone returns that row, and the resulting backtest trades on information nobody
had. It passes every test that does not look for it.

So every read applies **both** legs: ArcticDB ``as_of`` for transaction time, and
an explicit ``available_ts <= asof`` predicate here for knowability
(ARCHITECTURE.md 6.3, 8.3; skill.md 8).
"""

from __future__ import annotations

from typing import Final

import polars as pl

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError, LeakageError

#: When the fact became true in the world.
EVENT_TS: Final = "event_ts"

#: When the platform could first have known it. The leakage guard reads this.
AVAILABLE_TS: Final = "available_ts"

#: When the platform recorded it.
TX_TS: Final = "tx_ts"

#: Mandatory on every stored row. A frame missing any of these cannot be
#: point-in-time correct, so it is rejected at write rather than at read.
BITEMPORAL_COLUMNS: Final = (EVENT_TS, AVAILABLE_TS, TX_TS)


def require_bitemporal_columns(frame: pl.DataFrame) -> None:
    """Reject a frame that lacks the bitemporal triple.

    Args:
        frame: The frame to check.

    Raises:
        InvariantViolationError: If any of the three columns is absent.
    """
    missing = [column for column in BITEMPORAL_COLUMNS if column not in frame.columns]
    if missing:
        raise InvariantViolationError(
            f"frame is missing bitemporal columns {missing}. Every stored row "
            f"carries {list(BITEMPORAL_COLUMNS)}; without them a read cannot be "
            f"point-in-time correct (ARCHITECTURE.md 6.3)."
        )


def require_utc_columns(frame: pl.DataFrame) -> None:
    """Reject a frame whose temporal columns are naive or non-UTC.

    Args:
        frame: The frame to check.

    Raises:
        InvariantViolationError: If a temporal column is not timezone-aware UTC.
    """
    for column in BITEMPORAL_COLUMNS:
        dtype = frame.schema[column]
        if not isinstance(dtype, pl.Datetime):
            raise InvariantViolationError(
                f"{column} must be a datetime column; got {dtype}"
            )
        if dtype.time_zone != "UTC":
            raise InvariantViolationError(
                f"{column} must be timezone-aware UTC; got time_zone="
                f"{dtype.time_zone!r}. A naive timestamp has no defined instant, "
                f"so event ordering — and therefore the leakage guard — is "
                f"undefined (ARCHITECTURE.md 8.3)."
            )


def require_knowable_after_event(frame: pl.DataFrame) -> None:
    """Reject rows claiming to have been knowable before they happened.

    This is the write-side half of the guard, mirroring the invariant
    :class:`qrp.core.event.Event` enforces on single events.

    Args:
        frame: The frame to check.

    Raises:
        LeakageError: If any row has ``available_ts < event_ts``.
    """
    offending = frame.filter(pl.col(AVAILABLE_TS) < pl.col(EVENT_TS))
    if offending.height:
        first = offending.row(0, named=True)
        raise LeakageError(
            f"{offending.height} row(s) have available_ts before event_ts; the "
            f"first is event_ts={first[EVENT_TS]} available_ts={first[AVAILABLE_TS]}. "
            f"The platform cannot have known a fact before it happened "
            f"(ARCHITECTURE.md 8.3)."
        )


def validate_schema(frame: pl.DataFrame) -> pl.DataFrame:
    """Check the bitemporal columns exist and are UTC.

    Applies to **every** stored frame regardless of kind.

    Args:
        frame: The frame about to be stored.

    Returns:
        The same frame, unchanged.

    Raises:
        InvariantViolationError: If columns are missing or not UTC.
    """
    require_bitemporal_columns(frame)
    require_utc_columns(frame)
    return frame


def validate_observation(frame: pl.DataFrame) -> pl.DataFrame:
    """Validate a frame of **observations**, such as prices.

    Adds ``available_ts >= event_ts`` to the schema checks: a price cannot be
    observed before it traded.

    **This is deliberately not applied to announcements.** A corporate action or
    an index reconstitution is *published in advance*: the announcement
    (``available_ts``) precedes the ex-date or effective date (``event_ts``), and
    that ordering is normal rather than a leak. Rejecting it would refuse exactly
    the data the store exists to hold, and would have made every announced-ahead
    split unstorable. Use :func:`validate_schema` for those.

    Knowability is guarded the same way in both cases — by
    :func:`filter_knowable` on ``available_ts <= asof`` — which does not depend on
    the two timestamps being ordered.

    Args:
        frame: The observation frame about to be stored.

    Returns:
        The same frame, unchanged.

    Raises:
        InvariantViolationError: If columns are missing or not UTC.
        LeakageError: If an observation claims knowability before it happened.
    """
    validate_schema(frame)
    require_knowable_after_event(frame)
    return frame


def filter_knowable(frame: pl.DataFrame, asof: Timestamp) -> pl.DataFrame:
    """Drop every row the platform could not have known at ``asof``.

    **This is the leakage guard.** It is the valid-time/knowability leg of the
    bitemporal read and is applied on every read path without exception. ArcticDB's
    ``as_of`` does not do this and cannot: it knows when a *version* was written,
    not when the facts inside it became knowable.

    The comparison is ``<=``: a fact knowable at exactly the decision instant is
    usable, since ``asof`` is the decision instant itself (``asof ≡ decision_ts``).

    Args:
        frame: Rows already narrowed by the transaction-time leg.
        asof: The decision instant. Mandatory; there is no default anywhere on
            this path.

    Returns:
        Only the rows with ``available_ts <= asof``.

    Raises:
        InvariantViolationError: If ``asof`` is naive or not UTC, or the frame
            lacks the bitemporal columns.
    """
    require_utc(asof, "asof")
    require_bitemporal_columns(frame)
    return frame.filter(pl.col(AVAILABLE_TS) <= asof)


def normalise_temporal_columns(frame: pl.DataFrame) -> pl.DataFrame:
    """Restore UTC awareness to temporal columns after a storage round-trip.

    ArcticDB stores through pandas, and that round-trip returns timestamps as
    **naive nanosecond** datetimes even when UTC-aware values went in. Left
    unrepaired the consequences are bad in both directions: Polars refuses to
    compare a naive column against an aware ``asof`` — so the leakage guard raises
    instead of filtering — and any code that *did* coerce silently would be
    comparing instants with no defined offset.

    Values are known to be UTC because :func:`validate_for_write` rejects anything
    else at write time, so the timezone is *replaced* rather than converted.

    Args:
        frame: A frame just read back from storage.

    Returns:
        The frame with every present bitemporal column typed as UTC-aware.
    """
    repairs = [
        pl.col(column).dt.replace_time_zone("UTC").alias(column)
        for column in BITEMPORAL_COLUMNS
        if column in frame.columns and _is_naive_datetime(frame.schema[column])
    ]
    return frame.with_columns(repairs) if repairs else frame


def _is_naive_datetime(dtype: pl.DataType) -> bool:
    """Report whether a dtype is a datetime lacking a timezone.

    Args:
        dtype: The column dtype.

    Returns:
        ``True`` for a timezone-naive datetime column.
    """
    return isinstance(dtype, pl.Datetime) and dtype.time_zone is None


def canonicalise(frame: pl.DataFrame) -> str:
    """Render a frame deterministically for golden-master comparison.

    Sorted by the full bitemporal triple then by the remaining columns, so that
    two reads of the same logical content serialise identically regardless of the
    order the store happened to return rows in.

    Args:
        frame: The frame to render.

    Returns:
        A stable CSV rendering.
    """
    ordered_columns = sorted(frame.columns)
    sort_keys = [column for column in BITEMPORAL_COLUMNS if column in frame.columns]
    remaining = [column for column in ordered_columns if column not in sort_keys]
    return frame.select(ordered_columns).sort(sort_keys + remaining).write_csv()
