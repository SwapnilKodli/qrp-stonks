"""The reusable knowability guard.

Milestone 2.1 enforced ``available_ts <= asof`` inside the historical store. That
was necessary but not sufficient: **every** producer of timestamped data must pass
the same guard — intelligence artifacts at P3, features at P4, and anything after.

This module is that guard, factored out so it is written once. Seven
slightly-different implementations of a leakage check is seven chances to get it
subtly wrong, and the failure mode is silent: the backtest still runs, it just
trades on information nobody had (`skill.md` §8, §11).

Two modes, because leakage can enter at two boundaries:

**Write time** — :func:`require_knowable_at_write` rejects rows whose knowability
cannot be established at all: a missing column, a naive timestamp, a null. A row
that cannot be placed in time cannot be filtered later.

**Read / decision time** — :func:`assert_knowable_at` raises if any row is
knowable only after the decision instant, and :func:`filter_to_knowable` returns
the subset that was knowable. Storage filters; a validation gate asserts.

**Fail-closed throughout.** If knowability cannot be determined, the row is
rejected rather than admitted. A guard that waves through what it cannot classify
is not a guard.

Where this lives, and why it moved
----------------------------------

It lived in ``qrp.data.validation.leakage`` until ROADMAP.md P2.5. Contract 9
forbids ``evaluation``, ``learning`` and ``research_memory`` from importing
``qrp.data``, so the platform's single defence against look-ahead was
**unreachable from the learning plane** — and it cannot move to ``qrp.core``,
which is stdlib-only by contract 1 and by an AST purity scan, because this is a
Polars frame operation.

[ADR-0013](../../docs/adr/0013-leakage-guard-placement.md) recorded that wall and
rejected a shared package as premature, on the stated ground that no second
consumer outside ``qrp.data`` existed. Three then did — ``strategies`` (M5.1),
``portfolio`` (M6.1a) and P8's validation package — and each worked around the
unreachability the same unblessed way. The Founder ratified **Option B** on that
evidence, and this package is it.

**This package imports ``qrp.core`` and third-party only.** It must never reach
``qrp.data`` or any domain package: ADR-0013's Consequences require that
*validation knows nothing about storage*, and an import in that direction would
recreate the coupling the move exists to remove. Contracts 2 and 5 enforce it,
with mutation cases proving they fire.
"""

from __future__ import annotations

from typing import Final

import polars as pl

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError, LeakageError

#: The column every timestamped artifact carries, naming when the platform could
#: first have known the row. **Defined here and nowhere else** -- every consumer
#: imports it rather than declaring its own, and
#: tests/architecture/test_single_knowability_guard.py asserts that mechanically.
AVAILABLE_TS_COLUMN: Final = "available_ts"


def require_knowable_at_write(
    frame: pl.DataFrame, *, column: str = AVAILABLE_TS_COLUMN
) -> pl.DataFrame:
    """Reject rows whose knowability cannot be established.

    The write-time mode. A row admitted here without a usable ``available_ts`` can
    never be filtered correctly afterwards, so the check happens before storage
    rather than after.

    Args:
        frame: The frame about to be stored.
        column: Name of the knowability column.

    Returns:
        The same frame, unchanged, once every check has passed.

    Raises:
        InvariantViolationError: If the column is absent, is not a datetime, is
            timezone-naive, or contains nulls.
    """
    if column not in frame.columns:
        raise InvariantViolationError(
            f"frame has no {column!r} column, so no row can be placed in time. "
            f"Every timestamped artifact carries when the platform could first "
            f"have known it (ARCHITECTURE.md 8.3)."
        )

    dtype = frame.schema[column]
    if not isinstance(dtype, pl.Datetime):
        raise InvariantViolationError(
            f"{column} must be a datetime column; got {dtype}"
        )
    if dtype.time_zone is None:
        raise InvariantViolationError(
            f"{column} is timezone-naive. A naive timestamp has no defined "
            f"instant, so it cannot be compared against a decision instant and "
            f"the leakage guard would be undefined."
        )

    null_count = frame[column].null_count()
    if null_count:
        raise InvariantViolationError(
            f"{null_count} row(s) have a null {column}. Knowability cannot be "
            f"determined, so they are rejected rather than admitted — the guard "
            f"is fail-closed."
        )
    return frame


def filter_to_knowable(
    frame: pl.DataFrame, asof: Timestamp, *, column: str = AVAILABLE_TS_COLUMN
) -> pl.DataFrame:
    """Return only the rows knowable at a decision instant.

    The read-time mode used by storage. The comparison is ``<=``: a fact knowable
    at exactly the decision instant is usable, because ``asof`` *is* that instant
    (``asof ≡ decision_ts``).

    Args:
        frame: Rows to filter.
        asof: The decision instant. Mandatory; there is no default anywhere on
            this path.
        column: Name of the knowability column.

    Returns:
        Only the rows with ``available_ts <= asof``.

    Raises:
        InvariantViolationError: If ``asof`` is naive, or the column is unusable.
    """
    require_utc(asof, "asof")
    require_knowable_at_write(frame, column=column)
    return frame.filter(_knowability(column) <= asof)


def assert_knowable_at(
    frame: pl.DataFrame, asof: Timestamp, *, column: str = AVAILABLE_TS_COLUMN
) -> pl.DataFrame:
    """Raise if any row was not knowable at a decision instant.

    The read-time mode used by a validation gate, as distinct from storage: a
    store filters silently because that is its contract, whereas a gate between
    pipeline stages must *fail* — a frame that reached features carrying
    unknowable rows indicates a defect upstream, not something to quietly trim.

    Args:
        frame: Rows to check.
        asof: The decision instant. Mandatory.
        column: Name of the knowability column.

    Returns:
        The same frame, unchanged, if every row was knowable.

    Raises:
        LeakageError: If any row has ``available_ts > asof``. The message names
            the column, the offending timestamp and the ``asof``, so a failure
            deep in a P8 backtest is diagnosable without reading this source.
        InvariantViolationError: If ``asof`` is naive, or the column is unusable.
    """
    require_utc(asof, "asof")
    require_knowable_at_write(frame, column=column)

    offending = frame.filter(_knowability(column) > asof)
    if offending.height:
        raise LeakageError(
            f"{offending.height} row(s) have {column} after asof: the earliest "
            f"offender is {_render(offending[column].min())} and the latest is "
            f"{_render(offending[column].max())}, against asof={asof.isoformat()}. "
            f"The platform could not have known these rows at the decision "
            f"instant, so returning them would be look-ahead "
            f"(ARCHITECTURE.md 8.3; skill.md 8)."
        )
    return frame


def _knowability(column: str) -> pl.Expr:
    """Return the knowability column as a UTC-comparable expression.

    Polars refuses to compare two aware datetimes whose time zones are *named*
    differently, even though both denote real instants: a column tagged
    ``Asia/Tokyo`` against a UTC ``asof`` raises ``SchemaError`` rather than
    ordering them. Left unhandled, a producer outside this package would meet an
    opaque storage-engine error where it expected a leakage verdict.

    Normalising to UTC for the comparison is lossless — an aware timestamp names
    one instant regardless of the label — and the *returned rows* keep their
    original dtype, because only the predicate is converted.

    Naive columns are still rejected upstream by
    :func:`require_knowable_at_write`. Namelessness is the failure mode here, not
    the name.

    Args:
        column: Name of the knowability column.

    Returns:
        The column expression converted to UTC.
    """
    return pl.col(column).dt.convert_time_zone("UTC")


def _render(value: object) -> str:
    """Render an aggregate for a diagnostic message.

    Polars types a series aggregate as a union wide enough to include ``bytes``,
    which cannot be interpolated safely. Conversion is explicit here rather than
    implicit in the f-string, so the intent is stated once and the message stays
    readable for the datetime this column actually holds.

    Args:
        value: The aggregate to render.

    Returns:
        Its string form.
    """
    return str(value)
