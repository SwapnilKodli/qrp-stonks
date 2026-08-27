"""Ports for market-data acquisition, storage, cleaning and validation.

Every historical read on these ports takes a **mandatory** ``asof`` with no
default. There is no "latest" convenience method anywhere in this module, and none
may be added: ``asof`` is bound to ``decision_ts`` on both the live and backtest
paths, so a read without one is a read of the future (architecture.md 6.3, 8.3).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from typing import Protocol

from qrp.core.event import Event, Timestamp
from qrp.core.instrument import Instrument, InstrumentId
from qrp.core.ports._payloads import (
    DataContract,
    Frame,
    ValidationReport,
)


class MarketDataPort(Protocol):
    """Normalised access to live and recorded market data.

    Implemented by ``qrp.data.market`` adapters — Databento, Massive, IBKR —
    at roadmap.md P2.1 and P2.3 (architecture.md 4.1).
    """

    def subscribe(self, instruments: Sequence[Instrument]) -> AsyncIterator[Event]:
        """Stream normalised market events for the given instruments.

        Args:
            instruments: Instruments to subscribe to.

        Returns:
            An async iterator of events, monotonically ordered in ``event_ts``.
        """
        ...

    def history(
        self,
        instruments: Sequence[Instrument],
        start: Timestamp,
        end: Timestamp,
        asof: Timestamp,
    ) -> Frame:
        """Read recorded market data as it stood at ``asof``.

        Args:
            instruments: Instruments to read.
            start: Inclusive start of the event-time range.
            end: Exclusive end of the event-time range.
            asof: Decision instant. Mandatory and without a default: rows whose
                ``available_ts`` exceeds it must be excluded, not merely flagged.

        Returns:
            A frame of point-in-time-correct rows.
        """
        ...


class HistoricalDataPort(Protocol):
    """Bitemporal, point-in-time historical retrieval.

    Implemented by ``qrp.data.historical`` over ArcticDB at roadmap.md P2.1
    (architecture.md 4.2, 6.3).
    """

    def read(self, instrument: Instrument, asof: Timestamp, *, adjusted: bool) -> Frame:
        """Read one instrument's history as known at ``asof``.

        Args:
            instrument: The instrument to read.
            asof: Decision instant. Mandatory and without a default.
            adjusted: Whether to apply the corporate-action factors knowable at
                ``asof``. Keyword-only and **required, not defaulted**: either
                default silently decides for the caller, and returning adjusted
                prices where unadjusted were meant surfaces months later as an
                unexplained performance discrepancy rather than as an error.
                Added at roadmap.md P2.1; see the milestone record.

        Returns:
            The version of the data that was current at ``asof``.

        Raises:
            LeakageError: If the store cannot honour the as-of constraint.
        """
        ...

    def universe_asof(self, asof: Timestamp) -> Sequence[InstrumentId]:
        """Reconstruct the tradable universe as it stood at ``asof``.

        Survivorship-free by construction: the result includes names that were
        listed at ``asof`` and have since delisted (architecture.md 6.3).

        Args:
            asof: Decision instant. Mandatory and without a default.

        Returns:
            The instrument identifiers that were members at ``asof``.
        """
        ...

    def corporate_actions_asof(self, instrument: Instrument, asof: Timestamp) -> Frame:
        """Read corporate actions applicable as known at ``asof``.

        Actions are stored as factor transformations and applied as-of, never
        destructively, so a backtest cannot see a split before it was announced.

        Args:
            instrument: The instrument to read.
            asof: Decision instant. Mandatory and without a default.

        Returns:
            The applicable adjustment factors.
        """
        ...


class RealTimeDataPort(Protocol):
    """Streaming ingestion with crash-recoverable offsets.

    Implemented by ``qrp.data.realtime`` over Redpanda at roadmap.md P2.3
    (architecture.md 4.3).
    """

    def stream(self, topic: str, from_offset: int | None) -> AsyncIterator[Event]:
        """Consume a durable topic from an offset.

        Args:
            topic: The durable log topic.
            from_offset: Offset to resume from, or ``None`` to start at the
                committed consumer position.

        Returns:
            An async iterator of normalised events.
        """
        ...

    def commit(self, topic: str, offset: int) -> None:
        """Record consumer progress so a restart resumes without gaps.

        Args:
            topic: The durable log topic.
            offset: The offset processed up to and including.
        """
        ...


class DataCleaningPort(Protocol):
    """Deterministic, append-only cleaning.

    Cleaning annotates; it never mutates in place and never silently drops a row.
    An outlier is flagged, not deleted, because over-cleaning erases real events
    (architecture.md 4.4). Implemented by ``qrp.data.cleaning`` at roadmap.md
    P2.2.
    """

    def clean(self, frame: Frame) -> Frame:
        """Return a cleaned copy of a frame with annotations attached.

        Must be idempotent: cleaning twice equals cleaning once.

        Args:
            frame: The raw frame.

        Returns:
            The annotated frame, with the original values retained.
        """
        ...


class DataValidationPort(Protocol):
    """The gatekeeper between ingestion and features.

    Implemented by ``qrp.data.validation`` at roadmap.md P2.2
    (architecture.md 4.5).
    """

    def validate(
        self, frame: Frame, contract: DataContract, asof: Timestamp
    ) -> ValidationReport:
        """Check a frame against its contract, including the leakage guard.

        Args:
            frame: The frame to validate.
            contract: Schema, range and freshness expectations.
            asof: Decision instant. Mandatory and without a default: the leakage
                guard rejects any row whose ``available_ts`` exceeds it.

        Returns:
            A report enumerating every violation found.
        """
        ...
