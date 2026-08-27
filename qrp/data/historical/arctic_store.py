"""The ArcticDB adapter implementing :class:`~qrp.core.ports.data.HistoricalDataPort`.

**No ArcticDB type crosses the port boundary.** Frames go in and out as Polars,
symbols as strings, errors as ``qrp.core`` exceptions. A caller cannot tell which
store is behind the port — which is what keeps the Apache Iceberg fallback named
in `tech_stack.md` §3.7 a bounded adapter swap rather than a rewrite, a live
concern while ArcticDB's production licensing remains open under ADR-0003.

**Two temporal axes, kept deliberately separate** (see :mod:`.bitemporal`):

1. **Knowability** — an explicit ``available_ts <= asof`` predicate, applied on
   **every** read path without exception. This is the leakage guard. It excludes
   restatements, backfills and late-disseminated filings that were physically
   present in the store but that nobody could have known at the decision instant.
2. **Transaction time** — ArcticDB ``as_of`` travels the store's version history,
   answering "what did we believe on date X". Driven by the separate ``tx_asof``
   argument, defaulting to current beliefs.

The two must not be conflated, and conflating them fails in **both** directions.
Using ArcticDB ``as_of`` alone leaks: it knows when a *version* was written, not
when the facts inside it became knowable. Driving ArcticDB ``as_of`` from the
*decision instant* silently discards data: a backfill loaded today legitimately
carries ``available_ts`` years in the past, but its version is stamped today, so a
historical decision instant would match no version and return nothing.

``qrp.core`` already models this split — see
:meth:`~qrp.core.ports.intelligence.EdgeLogPort.replay_asof`, which takes ``asof``
and ``tx_asof`` as distinct parameters.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Final

import pandas as pd
import polars as pl
from arcticdb import Arctic
from arcticdb.exceptions import ArcticException

from qrp.core.clock import Clock
from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError
from qrp.core.instrument import Instrument, InstrumentId
from qrp.core.logging import LoggerPort
from qrp.data.cleaning.annotations import apply_annotations
from qrp.data.historical.audit import (
    Lineage,
    ReadAuditRecord,
    WriteAuditRecord,
    emit_read_audit,
    emit_write_audit,
)
from qrp.data.historical.bitemporal import (
    AVAILABLE_TS,
    EVENT_TS,
    TX_TS,
    filter_knowable,
    normalise_temporal_columns,
    validate_observation,
    validate_schema,
)
from qrp.data.historical.corporate_actions import (
    CorporateAction,
    CorporateActionKind,
    cumulative_factor,
)
from qrp.data.historical.universe import (
    MembershipAction,
    MembershipEvent,
    reconstruct_universe,
)

#: Library suffixes within the configured namespace.
PRICES_LIBRARY: Final = "prices"
UNIVERSE_LIBRARY: Final = "universe"
ACTIONS_LIBRARY: Final = "actions"

#: Cleaning annotations (roadmap.md P2.2). Separate from prices by design: an
#: annotation is a fact *about* a row, never an edit *to* it.
ANNOTATIONS_LIBRARY: Final = "annotations"

#: The single symbol under which membership history is stored. Membership is one
#: append-only log for the whole universe, not per-instrument.
UNIVERSE_SYMBOL: Final = "membership"

#: Price columns a corporate-action factor scales. Volume is deliberately absent:
#: a split multiplies share count, so it does not scale like a price.
ADJUSTABLE_COLUMNS: Final = ("open", "high", "low", "close")


class HistoricalStoreError(InvariantViolationError):
    """The store could not satisfy a request.

    A ``qrp.core`` exception by design: an ``ArcticException`` escaping to a caller
    would leak the storage choice straight through the port.
    """


@dataclass(frozen=True, slots=True, kw_only=True)
class StoreLocation:
    """Where the store lives.

    Held as one object so the adapter constructor stays within the parameter limit
    and a URI can never be supplied without its namespace.

    Attributes:
        uri: An ArcticDB URI — ``lmdb://<path>`` for local and test use,
            ``s3://<endpoint>:<bucket>?...`` for MinIO. Always supplied by the
            caller from resolved settings; never hardcoded, and never carrying an
            inline credential.
        namespace: Prefix for this deployment's libraries, so environments sharing
            a bucket cannot read each other's data.
    """

    uri: str
    namespace: str

    def library_for(self, kind: str) -> str:
        """Return the fully qualified library name for a data kind.

        Args:
            kind: One of the library suffix constants in this module.

        Returns:
            The namespaced library name.
        """
        return f"{self.namespace}.{kind}"


@dataclass(eq=False)
class ArcticHistoricalStore:
    """Bitemporal point-in-time store over ArcticDB.

    Everything it needs is injected: no module-level connection, no global state,
    no I/O at import time. Time enters through ``clock``; the adapter never calls
    ``datetime.now()``.

    Attributes:
        location: Store URI and namespace.
        clock: Source of the platform's monotonic event time.
        logger: Sink for the structured write and read audit.
        lineage: Run identity stamped on every audit line.
    """

    location: StoreLocation
    clock: Clock
    logger: LoggerPort
    lineage: Lineage
    _arctic: Arctic | None = field(default=None, init=False, repr=False)

    # --- storage plumbing --------------------------------------------------

    def _library(self, kind: str) -> Any:
        """Open a library, connecting on first use.

        Args:
            kind: One of the library suffix constants.

        Returns:
            The ArcticDB library handle. Annotated ``Any`` because ArcticDB ships
            no ``py.typed`` marker, so there is no upstream type to name. This is
            a **private** method: the handle never reaches the public surface, and
            ``test_port_surface_is_storage_agnostic`` asserts that no ArcticDB
            type appears in any signature a caller can see.

        Raises:
            HistoricalStoreError: If the store or library cannot be opened. The
                URI is redacted, since an S3 URI can carry an access key.
        """
        try:
            if self._arctic is None:
                self._arctic = Arctic(self.location.uri)
            name = self.location.library_for(kind)
            if not self._arctic.has_library(name):
                self._arctic.create_library(name)
            return self._arctic[name]
        except ArcticException as exc:
            raise HistoricalStoreError(
                f"cannot open historical store library {kind!r} at "
                f"{_redact_uri(self.location.uri)}: {type(exc).__name__}"
            ) from exc

    def _read_version(
        self, kind: str, symbol: str, tx_asof: Timestamp | None
    ) -> pl.DataFrame:
        """Apply the transaction-time leg.

        ``tx_asof`` travels ArcticDB's **version history**, which is stamped with
        the *physical* time each write happened. That is a different axis from the
        decision instant, and the distinction is easy to get wrong:

        A backfill loaded today carries ``available_ts`` values years in the past —
        legitimately, because that is when the market could have known those facts.
        Its ArcticDB version, however, is stamped *today*. Passing a historical
        decision instant as ``as_of`` would find no version and return nothing,
        discarding the entire backfill.

        So the two axes stay separate, exactly as
        :meth:`~qrp.core.ports.intelligence.EdgeLogPort.replay_asof` already models
        them. ``tx_asof=None`` means "the store as it stands now" — the normal
        research case. Supplying it answers the audit question "what did we believe
        on date X", which is a different question from "what could we have known".

        Knowability is **never** carried by this leg; it is always applied
        separately by :func:`~qrp.data.historical.bitemporal.filter_knowable`.

        Args:
            kind: Library suffix.
            symbol: The store symbol.
            tx_asof: Store-belief instant, or ``None`` for current beliefs.

        Returns:
            The rows in the selected version, or an empty frame when the symbol or
            version does not exist. An absent symbol is not an error: the correct
            point-in-time answer is that nothing was known.
        """
        library = self._library(kind)
        try:
            if tx_asof is None:
                item = library.read(symbol)
            else:
                stamp = pd.Timestamp(require_utc(tx_asof, "tx_asof"))
                item = library.read(symbol, as_of=stamp)
        except ArcticException:
            return _empty_frame()
        frame = pl.from_pandas(item.data)
        if not frame.height:
            return _empty_frame()
        return normalise_temporal_columns(frame)

    def _append_version(self, kind: str, symbol: str, frame: pl.DataFrame) -> int:
        """Write a new immutable version.

        Corrections are new versions; nothing is ever overwritten in place
        (architecture.md 6.3).

        Args:
            kind: Library suffix.
            symbol: The store symbol.
            frame: The validated frame to store.

        Returns:
            The version number the store assigned.
        """
        library = self._library(kind)
        return int(library.write(symbol, frame.to_pandas()).version)

    # --- prices ------------------------------------------------------------

    def write_prices(self, instrument: Instrument, frame: pl.DataFrame) -> int:
        """Store a new immutable version of an instrument's price history.

        Args:
            instrument: The instrument the frame describes.
            frame: Rows carrying the bitemporal triple plus price columns.

        Returns:
            The version number assigned.

        Raises:
            InvariantViolationError: If the bitemporal columns are missing or not
                UTC.
            LeakageError: If a row claims knowability before it happened.
        """
        validate_observation(frame)
        version = self._append_version(PRICES_LIBRARY, instrument.figi, frame)
        earliest, latest = _event_ts_bounds(frame)
        emit_write_audit(
            self.logger,
            WriteAuditRecord(
                symbol=instrument.figi,
                library=self.location.library_for(PRICES_LIBRARY),
                version=version,
                row_count=frame.height,
                earliest_event_ts=earliest,
                latest_event_ts=latest,
                written_at=self.clock.now(),
                lineage=self.lineage,
            ),
        )
        return version

    def read(
        self,
        instrument: Instrument,
        asof: Timestamp,
        *,
        adjusted: bool,
        tx_asof: Timestamp | None = None,
    ) -> pl.DataFrame:
        """Read an instrument's history exactly as it was knowable at ``asof``.

        Args:
            instrument: The instrument to read.
            asof: The decision instant, equal to ``decision_ts``. Mandatory, with
                no default and no overload that omits it. Drives the knowability
                leg, which is the leakage guard.
            adjusted: Whether to apply corporate-action factors knowable at
                ``asof``. Required rather than defaulted: silently returning
                adjusted where unadjusted was meant surfaces months later as an
                unexplained performance discrepancy.
            tx_asof: Store-belief instant for the transaction-time leg, or
                ``None`` for current beliefs. Defaulting is safe here and only
                here, because it cannot weaken the leakage guard — ``asof`` still
                bounds knowability regardless. Supply it to answer "what did we
                believe on date X", as distinct from "what could we have known".

        Returns:
            Only the rows the platform could have known at ``asof``.
        """
        require_utc(asof, "asof")
        frame = filter_knowable(
            self._read_version(PRICES_LIBRARY, instrument.figi, tx_asof), asof
        )
        if adjusted:
            frame = self._apply_factors(instrument, frame, asof)
        emit_read_audit(
            self.logger,
            ReadAuditRecord(
                symbol=instrument.figi,
                asof=asof,
                row_count=frame.height,
                adjusted=adjusted,
                read_at=self.clock.now(),
                lineage=self.lineage,
            ),
        )
        return frame

    # --- universe ----------------------------------------------------------

    def write_membership(self, events: list[MembershipEvent]) -> int:
        """Append membership history.

        Args:
            events: Assert/retract events. Never a list of current members: a
                current-members list cannot answer who was a member in the past,
                because delisted names are simply gone from it.

        Returns:
            The version number assigned.
        """
        frame = pl.DataFrame(
            [
                {
                    "instrument_id": event.instrument_id,
                    "action": event.action.value,
                    EVENT_TS: event.event_ts,
                    AVAILABLE_TS: event.available_ts,
                    TX_TS: event.tx_ts,
                }
                for event in events
            ]
        )
        validate_schema(frame)
        return self._append_version(UNIVERSE_LIBRARY, UNIVERSE_SYMBOL, frame)

    def universe_asof(self, asof: Timestamp) -> tuple[InstrumentId, ...]:
        """Reconstruct survivorship-free universe membership as-of a date.

        Args:
            asof: The decision instant. Mandatory; no default.

        Returns:
            The members at ``asof``, including names that have since delisted.
        """
        require_utc(asof, "asof")
        frame = self._read_version(UNIVERSE_LIBRARY, UNIVERSE_SYMBOL, tx_asof=None)
        if frame.is_empty():
            return ()
        return reconstruct_universe(
            (
                MembershipEvent(
                    instrument_id=InstrumentId(str(row["instrument_id"])),
                    action=MembershipAction(row["action"]),
                    event_ts=row[EVENT_TS],
                    available_ts=row[AVAILABLE_TS],
                    tx_ts=row[TX_TS],
                )
                for row in frame.iter_rows(named=True)
            ),
            asof,
        )

    # --- cleaning annotations ----------------------------------------------

    def write_annotations(self, instrument: Instrument, frame: pl.DataFrame) -> int:
        """Store a new immutable version of an instrument's cleaning annotations.

        Annotations are facts about rows, not edits to them: the price library is
        never touched by this call. Corrections are new versions, so an annotation
        set can be revised without losing what an earlier run concluded.

        The frame is validated with :func:`validate_schema` rather than
        :func:`validate_observation`, because an annotation is an observation
        *about* data whose knowability is its own — a rule can only fire once the
        row it judges is knowable, so ``available_ts`` is never before the target's
        ``event_ts`` by construction, but the two are not otherwise ordered.

        Args:
            instrument: The instrument the annotations concern.
            frame: An annotation frame carrying the bitemporal triple.

        Returns:
            The version number assigned.
        """
        validate_schema(frame)
        version = self._append_version(ANNOTATIONS_LIBRARY, instrument.figi, frame)
        earliest, latest = _event_ts_bounds(frame)
        emit_write_audit(
            self.logger,
            WriteAuditRecord(
                symbol=instrument.figi,
                library=self.location.library_for(ANNOTATIONS_LIBRARY),
                version=version,
                row_count=frame.height,
                earliest_event_ts=earliest,
                latest_event_ts=latest,
                written_at=self.clock.now(),
                lineage=self.lineage,
            ),
        )
        return version

    def annotations_asof(self, instrument: Instrument, asof: Timestamp) -> pl.DataFrame:
        """Return the annotations knowable at a decision instant.

        An annotation created after ``asof`` is invisible here, exactly as a
        corporate action announced after ``asof`` is: a cleaning conclusion reached
        last week cannot retroactively have been available to a decision made last
        year.

        Args:
            instrument: The instrument to read.
            asof: The decision instant. Mandatory; no default.

        Returns:
            The knowable annotations, or an empty frame.
        """
        require_utc(asof, "asof")
        return filter_knowable(
            self._read_version(ANNOTATIONS_LIBRARY, instrument.figi, tx_asof=None), asof
        )

    def read_annotated(
        self, instrument: Instrument, asof: Timestamp, *, adjusted: bool
    ) -> pl.DataFrame:
        """Read prices with the cleaning flags knowable at ``asof`` attached.

        Raw values are returned untouched; the flags are computed on the way out.
        Both the bars and the annotations are filtered on knowability first, so
        neither a late bar nor a late annotation can reach the caller.

        Args:
            instrument: The instrument to read.
            asof: The decision instant. Mandatory and without a default.
            adjusted: Whether to apply corporate-action factors knowable at
                ``asof``. Required, not defaulted.

        Returns:
            The knowable bars with a flag column attached.
        """
        bars = self.read(instrument, asof, adjusted=adjusted)
        return apply_annotations(bars, self.annotations_asof(instrument, asof))

    # --- generic bitemporal artifacts --------------------------------------

    def write_artifacts(self, kind: str, key: str, frame: pl.DataFrame) -> int:
        """Store a new immutable version of a non-price bitemporal artifact.

        The generic path, added at roadmap.md P3.1 so that intelligence artifacts
        — filings now, news and macro later — persist through the same
        bitemporal machinery as prices without this package learning what any of
        them mean. ``kind`` names a library; the store treats the frame as
        opaque beyond its bitemporal triple.

        Validated with :func:`validate_schema`, **not**
        :func:`validate_observation`. Intelligence artifacts are frequently
        announcements about the future — an 8-K naming a future effective date
        has an ``event_ts`` after its ``available_ts`` — so the ordering guard
        that holds for prices would reject exactly the data this path exists to
        carry. The same distinction P2.1 drew for corporate actions announced
        ahead of their ex-date.

        Args:
            kind: Library suffix, e.g. ``filings``. Namespaced per environment by
                :meth:`StoreLocation.library_for`.
            key: The store symbol, e.g. a zero-padded CIK.
            frame: Rows carrying the bitemporal triple.

        Returns:
            The version number assigned.

        Raises:
            InvariantViolationError: If the bitemporal columns are missing or not
                UTC.
        """
        validate_schema(frame)
        version = self._append_version(kind, key, frame)
        earliest, latest = _event_ts_bounds(frame)
        emit_write_audit(
            self.logger,
            WriteAuditRecord(
                symbol=key,
                library=self.location.library_for(kind),
                version=version,
                row_count=frame.height,
                earliest_event_ts=earliest,
                latest_event_ts=latest,
                written_at=self.clock.now(),
                lineage=self.lineage,
            ),
        )
        return version

    def artifacts_asof(self, kind: str, key: str, asof: Timestamp) -> pl.DataFrame:
        """Return the artifacts of a kind knowable at a decision instant.

        The knowability leg is P2.2's guard, applied here exactly as on every
        other read path. An artifact disseminated after ``asof`` is invisible,
        which for filings is the whole point: a 10-K accepted after the close was
        not readable that afternoon.

        Args:
            kind: Library suffix.
            key: The store symbol.
            asof: The decision instant. Mandatory; there is no default and no
                "latest" variant.

        Returns:
            The knowable artifacts, or an empty frame.

        Raises:
            InvariantViolationError: If ``asof`` is naive or not UTC.
        """
        require_utc(asof, "asof")
        return filter_knowable(self._read_version(kind, key, tx_asof=None), asof)

    # --- corporate actions -------------------------------------------------

    def write_corporate_actions(self, actions: list[CorporateAction]) -> int:
        """Append corporate-action history for one instrument.

        Args:
            actions: Actions for a single instrument, stored as versioned facts.
                Raw prices are never rewritten.

        Returns:
            The version number assigned.

        Raises:
            InvariantViolationError: If the actions span more than one instrument.
        """
        symbols = {action.instrument_id for action in actions}
        if len(symbols) != 1:
            raise InvariantViolationError(
                f"corporate actions are stored per instrument; got {sorted(symbols)}"
            )
        frame = pl.DataFrame(
            [
                {
                    "instrument_id": action.instrument_id,
                    "kind": action.kind.value,
                    "factor": str(action.factor),
                    EVENT_TS: action.event_ts,
                    AVAILABLE_TS: action.available_ts,
                    TX_TS: action.tx_ts,
                }
                for action in actions
            ]
        )
        validate_schema(frame)
        return self._append_version(ACTIONS_LIBRARY, symbols.pop(), frame)

    def corporate_actions_asof(
        self, instrument: Instrument, asof: Timestamp
    ) -> tuple[CorporateAction, ...]:
        """Return the actions for an instrument knowable at ``asof``.

        Args:
            instrument: The instrument to read.
            asof: The decision instant. Mandatory; no default.

        Returns:
            The knowable actions, ordered deterministically.
        """
        require_utc(asof, "asof")
        frame = filter_knowable(
            self._read_version(ACTIONS_LIBRARY, instrument.figi, tx_asof=None), asof
        )
        if frame.is_empty():
            return ()
        return tuple(
            CorporateAction(
                instrument_id=InstrumentId(str(row["instrument_id"])),
                kind=CorporateActionKind(row["kind"]),
                factor=Decimal(str(row["factor"])),
                event_ts=row[EVENT_TS],
                available_ts=row[AVAILABLE_TS],
                tx_ts=row[TX_TS],
            )
            for row in frame.iter_rows(named=True)
        )

    def _apply_factors(
        self, instrument: Instrument, frame: pl.DataFrame, asof: Timestamp
    ) -> pl.DataFrame:
        """Scale price columns by the factors knowable at ``asof``.

        Non-destructive: the stored series is untouched, so an action announced
        after ``asof`` cannot reach back into history.

        Compounding is exact — :func:`cumulative_factor` multiplies in ``Decimal``
        — and the result is converted to float exactly once, immediately before
        the vectorised multiply against float price columns.

        Args:
            instrument: The instrument being adjusted.
            frame: Rows already narrowed by both temporal legs.
            asof: The decision instant.

        Returns:
            A new frame with the adjustable price columns scaled.
        """
        actions = self.corporate_actions_asof(instrument, asof)
        present = [column for column in ADJUSTABLE_COLUMNS if column in frame.columns]
        if not actions or frame.is_empty() or not present:
            return frame
        factors = pl.Series(
            "_factor",
            [
                float(cumulative_factor(actions, asof, event_ts))
                for event_ts in frame[EVENT_TS].to_list()
            ],
        )
        return frame.with_columns(
            [(pl.col(column) * factors).alias(column) for column in present]
        )


def _event_ts_bounds(frame: pl.DataFrame) -> tuple[Timestamp, Timestamp]:
    """Return the earliest and latest valid time in a frame.

    Args:
        frame: A non-empty frame carrying ``event_ts``.

    Returns:
        The ``(earliest, latest)`` pair for the audit record.

    Raises:
        InvariantViolationError: If the bounds are not datetimes, which would mean
            the column was stored with the wrong dtype and every temporal
            comparison downstream is suspect.
    """
    earliest, latest = frame[EVENT_TS].min(), frame[EVENT_TS].max()
    if not isinstance(earliest, datetime) or not isinstance(latest, datetime):
        raise InvariantViolationError(
            f"{EVENT_TS} bounds are not datetimes (got {type(earliest).__name__} "
            f"and {type(latest).__name__}); the column dtype is wrong"
        )
    return earliest, latest


def _empty_frame() -> pl.DataFrame:
    """Return an empty frame carrying the bitemporal schema.

    Returns:
        An empty Polars frame with UTC temporal columns, so downstream filters and
        schema checks behave identically to the populated case.
    """
    return pl.DataFrame(
        schema={
            EVENT_TS: pl.Datetime(time_unit="us", time_zone="UTC"),
            AVAILABLE_TS: pl.Datetime(time_unit="us", time_zone="UTC"),
            TX_TS: pl.Datetime(time_unit="us", time_zone="UTC"),
        }
    )


def _redact_uri(uri: str) -> str:
    """Strip the query string from a store URI.

    Args:
        uri: The store URI.

    Returns:
        A form safe for an error message: an S3 URI can carry an access key in its
        query string, and an exception message is a log line.
    """
    return uri.split("?", 1)[0]
