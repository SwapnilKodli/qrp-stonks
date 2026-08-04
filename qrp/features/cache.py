"""The online cache seam.

`ARCHITECTURE.md` §7 puts a cache on the online path so a serving lookup does not
recompute a window from history. This module is the seam that cache sits behind.

**The cache can never change a feature's value.** It is keyed by
``(feature key, instrument, asof)`` — every input to the computation — so a hit
and a miss are answering the same question. That is what lets
:mod:`qrp.features.parity` hold under cache hit, cache miss and cold start
without the cache appearing anywhere in the parity argument: a cache that could
change an answer would be a second implementation by another name.

**No Valkey client is in the lockfile, and none is added here.** `TECH_STACK.md`
selects Valkey as the online store, but the milestone's dependency rules approve
no new package, and adding a client would be a `TECH_STACK.md` §10 decision taken
under milestone pressure rather than deliberately. So this ships the seam and one
genuine adapter, exactly as ADR-0015 did for the Kafka client: the seam is
narrower than any client's surface, and :class:`InProcessFeatureCache` satisfies
the whole contract rather than standing in for something that does.

The seam is four methods. Consumer groups, eviction policies, pipelining and
clustering are real Valkey concepts that no caller here needs to name, and
keeping them out is what bounds the eventual swap.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Protocol

import polars as pl

from qrp.core.event import Timestamp
from qrp.core.exceptions import InvariantViolationError


@dataclass(frozen=True, slots=True)
class CacheKey:
    """Everything a cached value depends on.

    Every input to the computation appears here. That is deliberate: a key
    missing an input would let the cache return a value computed for a
    *different* question, which is the one way a cache could break parity.

    Attributes:
        feature_key: The definition's ``name@version``.
        fingerprint: The definition's content hash, so a redefined feature
            cannot read a stale predecessor's values even under the same key.
        instrument_id: The instrument the value was computed for.
        asof: The decision instant.
    """

    feature_key: str
    fingerprint: str
    instrument_id: str
    asof: Timestamp

    def token(self) -> str:
        """Return a flat string form, for adapters with string-only keys."""
        return (
            f"qrp:feature:{self.feature_key}:{self.fingerprint[:16]}"
            f":{self.instrument_id}:{self.asof.isoformat()}"
        )


class FeatureCache(Protocol):
    """A read-through cache for computed feature frames."""

    def get(self, key: CacheKey) -> pl.DataFrame | None:
        """Return a cached frame, or ``None`` on a miss.

        Args:
            key: The full computation key.

        Returns:
            The cached frame, or ``None``.
        """
        ...

    def put(self, key: CacheKey, frame: pl.DataFrame) -> None:
        """Store a computed frame.

        Args:
            key: The full computation key.
            frame: The computed result.
        """
        ...

    def invalidate(self, key: CacheKey) -> None:
        """Drop one entry.

        Args:
            key: The entry to drop.
        """
        ...

    def clear(self) -> None:
        """Drop every entry, returning the cache to cold start."""
        ...


class InProcessFeatureCache:
    """A bounded in-process cache, evicting least-recently-used first.

    A genuine adapter, not a test double: it satisfies the whole
    :class:`FeatureCache` contract, and the online path runs against it in
    production wherever a shared cache is not required. Frames are cloned on the
    way in and out, so a caller mutating a returned frame cannot corrupt another
    caller's next read — an aliasing bug here would look exactly like a parity
    failure and would be diagnosed as one.
    """

    def __init__(self, capacity: int) -> None:
        """Create a cache.

        Args:
            capacity: Maximum entries retained.

        Raises:
            InvariantViolationError: If the capacity is not positive.
        """
        if capacity < 1:
            raise InvariantViolationError(
                f"cache capacity must be >= 1; got {capacity}. A zero-capacity "
                f"cache is a cache that never hits, which is better expressed by "
                f"not configuring one."
            )
        self._capacity = capacity
        self._entries: OrderedDict[str, pl.DataFrame] = OrderedDict()
        self.hits = 0
        self.misses = 0

    def get(self, key: CacheKey) -> pl.DataFrame | None:
        """Return a cached frame, or ``None`` on a miss.

        Args:
            key: The full computation key.

        Returns:
            A clone of the cached frame, or ``None``.
        """
        token = key.token()
        found = self._entries.get(token)
        if found is None:
            self.misses += 1
            return None
        self._entries.move_to_end(token)
        self.hits += 1
        return found.clone()

    def put(self, key: CacheKey, frame: pl.DataFrame) -> None:
        """Store a computed frame, evicting the least recently used if full.

        Args:
            key: The full computation key.
            frame: The computed result.
        """
        token = key.token()
        self._entries[token] = frame.clone()
        self._entries.move_to_end(token)
        while len(self._entries) > self._capacity:
            self._entries.popitem(last=False)

    def invalidate(self, key: CacheKey) -> None:
        """Drop one entry.

        Args:
            key: The entry to drop.
        """
        self._entries.pop(key.token(), None)

    def clear(self) -> None:
        """Drop every entry and reset the counters, returning to cold start."""
        self._entries.clear()
        self.hits = 0
        self.misses = 0

    def __len__(self) -> int:
        """Return the number of retained entries."""
        return len(self._entries)


class NullFeatureCache:
    """A cache that never retains anything.

    Every lookup is a miss, so the online path recomputes. Useful where caching
    is undesirable — a determinism check, or a parity run that must exercise the
    computation rather than a stored answer — and it makes "cache disabled" an
    explicit configuration rather than a ``None`` threaded through the store.
    """

    def get(self, key: CacheKey) -> pl.DataFrame | None:
        """Return ``None``: this cache never holds a value.

        Args:
            key: Ignored.

        Returns:
            ``None``, always.
        """
        return None

    def put(self, key: CacheKey, frame: pl.DataFrame) -> None:
        """Discard the frame.

        Args:
            key: Ignored.
            frame: Ignored.
        """

    def invalidate(self, key: CacheKey) -> None:
        """Do nothing; there is nothing to invalidate.

        Args:
            key: Ignored.
        """

    def clear(self) -> None:
        """Do nothing; the cache is always empty."""
