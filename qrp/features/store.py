"""The feature store: two execution contexts over one transformation.

Implements ``qrp.core.ports.research.FeaturePort`` (`ROADMAP.md` P4.1).

The offline path reads history and computes over it. The online path consults a
cache and, on a miss, computes over the same history with the same code. Neither
path contains a transform call: both delegate to
:func:`qrp.features.parity.execute`, which is the package's only transform call
site. **That is the parity guarantee** — not a test, a call graph.

`ARCHITECTURE.md` §7 also warns that a feature store guarantees *schema* parity
but not *freshness* parity. This store makes freshness explicit rather than
implicit: every value carries the ``available_ts`` at which it became knowable,
so a consumer can tell a fresh value from a stale one instead of assuming.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

import polars as pl

from qrp.core.clock import Clock
from qrp.core.event import Timestamp, require_utc
from qrp.core.instrument import Instrument
from qrp.data.validation.leakage import AVAILABLE_TS_COLUMN, filter_to_knowable
from qrp.features.cache import CacheKey, FeatureCache, NullFeatureCache
from qrp.features.parity import (
    FEATURE_COLUMN,
    VALUE_COLUMN,
    ExecutionContext,
    execute,
)
from qrp.features.registry import FeatureDefinition, FeatureRegistry

#: Column naming the instrument a feature row was computed for.
INSTRUMENT_COLUMN = "instrument_id"

#: Columns every computed feature frame carries.
FEATURE_FRAME_COLUMNS = (
    INSTRUMENT_COLUMN,
    FEATURE_COLUMN,
    VALUE_COLUMN,
    AVAILABLE_TS_COLUMN,
)


class HistorySource(Protocol):
    """Supplies the input rows a feature is computed from.

    A package-local seam, **not** a `core` port. `ARCHITECTURE.md` §3.2 puts
    ports in `core` for cross-plane contracts; this is narrower — it exists so
    the store can be driven by the bitemporal store, by an artifact table, or by
    a fixture, without any of those types crossing ``FeaturePort``. Keeping it
    here rather than in `core` is what satisfies the milestone's rule that no
    store or cache type appears on a port surface.
    """

    def read(self, instrument: Instrument, asof: Timestamp) -> pl.DataFrame:
        """Return the rows for an instrument knowable at a decision instant.

        Args:
            instrument: The instrument to read.
            asof: The decision instant. Mandatory — this seam has no "latest"
                read, for the same reason nothing else in the platform does.

        Returns:
            Input rows carrying an ``available_ts`` column.
        """
        ...


@dataclass(frozen=True, slots=True)
class FeatureRequest:
    """One feature computed for one instrument.

    Attributes:
        definition: The feature to compute.
        instrument: The instrument to compute it for.
    """

    definition: FeatureDefinition
    instrument: Instrument


@dataclass
class FeatureStore:
    """Computes features point-in-time, offline or online, from one definition.

    Attributes:
        registry: The registered definitions.
        history: Reads input rows for an instrument as of a decision instant.
        clock: Injected time source. Present for lineage stamping; **never** used
            to supply a default ``asof`` — there is no default anywhere on this
            path (`ARCHITECTURE.md` §8.3).
        cache: The online cache. Defaults to one that never retains, so an
            unconfigured store recomputes rather than silently serving stale
            values.
    """

    registry: FeatureRegistry
    history: HistorySource
    clock: Clock
    cache: FeatureCache = field(default_factory=NullFeatureCache)

    def compute(
        self,
        specs: Sequence[FeatureDefinition],
        instruments: Sequence[Instrument],
        asof: Timestamp,
    ) -> pl.DataFrame:
        """Compute features as of a decision instant. The ``FeaturePort`` method.

        Args:
            specs: Feature definitions to evaluate.
            instruments: Instruments to compute for.
            asof: The decision instant, equal to ``decision_ts``. **Mandatory**,
                with no default: a feature computed without one would be a
                feature computed against all of history, which is look-ahead by
                construction.

        Returns:
            A frame of :data:`FEATURE_FRAME_COLUMNS`.

        Raises:
            InvariantViolationError: If ``asof`` is naive.
        """
        return self._compute(specs, instruments, asof, ExecutionContext.OFFLINE)

    def compute_online(
        self,
        specs: Sequence[FeatureDefinition],
        instruments: Sequence[Instrument],
        asof: Timestamp,
    ) -> pl.DataFrame:
        """Compute features on the serving path, consulting the cache.

        Identical in every respect except that results are cached, because the
        cache is keyed by every input to the computation and therefore cannot
        change an answer.

        Args:
            specs: Feature definitions to evaluate.
            instruments: Instruments to compute for.
            asof: The decision instant. Mandatory.

        Returns:
            A frame of :data:`FEATURE_FRAME_COLUMNS`.
        """
        return self._compute(specs, instruments, asof, ExecutionContext.ONLINE)

    def _compute(
        self,
        specs: Sequence[FeatureDefinition],
        instruments: Sequence[Instrument],
        asof: Timestamp,
        context: ExecutionContext,
    ) -> pl.DataFrame:
        """Compute every (feature, instrument) pair.

        Args:
            specs: Feature definitions.
            instruments: Instruments.
            asof: The decision instant.
            context: Offline or online.

        Returns:
            The concatenated result, or a correctly-typed empty frame.
        """
        require_utc(asof, "asof")

        frames = [
            self._compute_one(FeatureRequest(definition, instrument), asof, context)
            for definition in specs
            for instrument in instruments
        ]
        usable = [f for f in frames if f.height]
        if not usable:
            return _empty_feature_frame()
        return pl.concat(usable, how="vertical")

    def _compute_one(
        self, request: FeatureRequest, asof: Timestamp, context: ExecutionContext
    ) -> pl.DataFrame:
        """Compute one feature for one instrument, via cache where applicable.

        Args:
            request: The feature and instrument.
            asof: The decision instant.
            context: Offline or online.

        Returns:
            The computed frame.
        """
        key = CacheKey(
            feature_key=request.definition.key,
            fingerprint=request.definition.fingerprint,
            instrument_id=str(request.instrument.figi),
            asof=asof,
        )

        if context is ExecutionContext.ONLINE:
            cached = self.cache.get(key)
            if cached is not None:
                return cached

        computed = self._compute_uncached(request, asof, context)

        if context is ExecutionContext.ONLINE:
            self.cache.put(key, computed)
        return computed

    def _compute_uncached(
        self, request: FeatureRequest, asof: Timestamp, context: ExecutionContext
    ) -> pl.DataFrame:
        """Read history and run the transform: the only computation path.

        Both contexts reach here. There is no offline variant and no online
        variant; the context is carried through for lineage and is not consulted
        to choose behaviour. Adding a branch on ``context`` in this method is the
        single change that would break the parity guarantee, which is why it is
        the only place worth watching.

        Args:
            request: The feature and instrument.
            asof: The decision instant.
            context: Offline or online — recorded, not branched on.

        Returns:
            The computed frame, empty if the instrument has no knowable history.
        """
        rows = self.history.read(request.instrument, asof)
        if not rows.height:
            return _empty_feature_frame()

        # Storage FILTERS to what was knowable (ADR-0013's read-time mode), then
        # parity.execute ASSERTS. Both, deliberately: the filter is the contract
        # of a point-in-time read, and the assertion catches an input that
        # arrived from somewhere other than this reader.
        knowable = filter_to_knowable(rows, asof)
        if not knowable.height:
            return _empty_feature_frame()

        computed = execute(request.definition, knowable, asof, context)
        return computed.with_columns(
            pl.lit(str(request.instrument.figi)).alias(INSTRUMENT_COLUMN)
        ).select(FEATURE_FRAME_COLUMNS)


def _empty_feature_frame() -> pl.DataFrame:
    """Return an empty frame with the feature schema.

    A schema-less empty frame fails a downstream join in a way that is hard to
    read, so the shape is preserved even when there are no rows.

    Returns:
        An empty, correctly-typed frame.
    """
    return pl.DataFrame(
        schema={
            INSTRUMENT_COLUMN: pl.String(),
            FEATURE_COLUMN: pl.String(),
            VALUE_COLUMN: pl.Float64(),
            AVAILABLE_TS_COLUMN: pl.Datetime(time_unit="us", time_zone="UTC"),
        }
    )
