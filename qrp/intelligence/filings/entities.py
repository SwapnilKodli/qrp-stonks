"""CIK resolution, with precision preferred to recall.

`ARCHITECTURE.md` §19 requires resolution to CIK/LEI/FIGI and states the
preference plainly: **a wrong link is worse than a missing one.** A mention
resolved to the wrong issuer silently corrupts every downstream join — the
feature is computed, the backtest runs, the number looks reasonable, and it is
attached to the wrong company. A mention left unresolved is merely absent, and
absence is visible.

So this resolver **never guesses**. It returns :class:`ResolvedCik` on an exact,
unambiguous match and :class:`UnresolvedMention` on anything else, including the
case where two issuers share a surface form. There is no confidence score and no
threshold to tune, because a threshold is a place to quietly trade precision away.

Scope: **CIK only**, EDGAR's native key. LEI and FIGI mapping is later work
(`ROADMAP.md` P3.2); this milestone does not pretend to do it.

Resolution is **as-of**. Company names are reused and reassigned — an issuer
renames, another later adopts the vacated name — so "which CIK was this name" has
no answer without an instant to ask it at.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from qrp.core.event import Timestamp, require_utc
from qrp.core.exceptions import InvariantViolationError

#: EDGAR CIKs are zero-padded to ten digits everywhere in its APIs.
CIK_WIDTH: Final = 10


class UnresolvedReason:
    """Why a mention was not resolved. Namespace, not an enum, for stability."""

    #: No entry matched the normalised surface form.
    NO_MATCH: Final = "no_match"

    #: More than one issuer matched, so any choice would be a guess.
    AMBIGUOUS: Final = "ambiguous"

    #: A match existed but was not yet knowable at ``asof``.
    NOT_YET_KNOWN: Final = "not_yet_known"

    #: The mention was empty or unusable.
    EMPTY: Final = "empty"


@dataclass(frozen=True, slots=True, kw_only=True)
class ResolvedCik:
    """A mention resolved to exactly one CIK.

    Satisfies the ``ResolvedEntity`` payload marker in
    :mod:`qrp.core.ports._payloads`.

    Attributes:
        cik: Ten-digit zero-padded Central Index Key.
        name: The registry name matched.
        matched_on: The normalised surface form that produced the match, so a
            reviewer can see *why* it matched rather than only that it did.

    Raises:
        InvariantViolationError: If the CIK is not ten digits.
    """

    cik: str
    name: str
    matched_on: str

    def __post_init__(self) -> None:
        """Validate the CIK's shape.

        Raises:
            InvariantViolationError: If the CIK is not exactly ten digits.
        """
        if len(self.cik) != CIK_WIDTH or not self.cik.isdigit():
            raise InvariantViolationError(
                f"CIK must be {CIK_WIDTH} zero-padded digits; got {self.cik!r}"
            )


@dataclass(frozen=True, slots=True, kw_only=True)
class UnresolvedMention:
    """A mention resolution declined to link.

    Satisfies the ``Unresolved`` payload marker in
    :mod:`qrp.core.ports._payloads`.

    This is a **result, not an error**. Returning it is the resolver working
    correctly: `ARCHITECTURE.md` §19 prefers precision, so declining is the
    designed outcome whenever a link would be a guess.

    Attributes:
        mention: The surface form that was not resolved.
        reason: One of :class:`UnresolvedReason`.
        candidates: CIKs that matched, when the reason is ambiguity. Recorded so
            a human can adjudicate without re-running the search.
    """

    mention: str
    reason: str
    candidates: tuple[str, ...] = field(default=())


def normalise(mention: str) -> str:
    """Normalise a company surface form for exact matching.

    Case, surrounding whitespace, internal runs of whitespace and trailing
    punctuation are noise; everything else is signal. Corporate suffixes are
    **not** stripped — "Delta Air Lines" and "Delta Apparel" differ, and a
    normaliser aggressive enough to be useful is aggressive enough to collide.

    Args:
        mention: The raw surface form.

    Returns:
        The normalised form.
    """
    return " ".join(mention.strip().rstrip(".,").upper().split())


def pad_cik(raw: str | int) -> str:
    """Render a CIK in EDGAR's ten-digit zero-padded form.

    Args:
        raw: The CIK as an integer or a string, padded or not.

    Returns:
        The ten-digit form.

    Raises:
        InvariantViolationError: If the value is not a positive integer that fits
            in ten digits.
    """
    text = str(raw).strip().upper().removeprefix("CIK")
    if not text.isdigit() or len(text) > CIK_WIDTH:
        raise InvariantViolationError(f"not a usable CIK: {raw!r}")
    return text.zfill(CIK_WIDTH)


@dataclass(frozen=True, slots=True, kw_only=True)
class CompanyRecord:
    """One registry entry.

    Attributes:
        cik: Ten-digit zero-padded CIK.
        name: Registry name.
        available_ts: When this platform could first have known the entry. A
            registry loaded today cannot resolve a mention as of last year
            without asserting knowledge nobody had.
    """

    cik: str
    name: str
    available_ts: Timestamp


@dataclass(frozen=True, slots=True)
class CikResolver:
    """Exact-match CIK resolution over a point-in-time registry.

    Implements :class:`~qrp.core.ports.intelligence.EntityResolverPort` for the
    CIK half of `ARCHITECTURE.md` §19's identifier set.

    Attributes:
        index: Normalised name to the records carrying it. A list rather than a
            single record because collisions are the case that matters: two
            issuers under one surface form must produce an ambiguity, not a
            coin flip.
    """

    index: Mapping[str, tuple[CompanyRecord, ...]]

    @classmethod
    def from_records(cls, records: Sequence[CompanyRecord]) -> CikResolver:
        """Build a resolver from registry records.

        Args:
            records: The registry entries.

        Returns:
            A ready resolver.
        """
        index: dict[str, list[CompanyRecord]] = {}
        for record in records:
            index.setdefault(normalise(record.name), []).append(record)
        return cls(index={key: tuple(value) for key, value in index.items()})

    def resolve(self, mention: str, asof: Timestamp) -> ResolvedCik | UnresolvedMention:
        """Resolve a mention to a CIK as of a decision instant.

        Args:
            mention: The surface form to resolve.
            asof: Decision instant. Mandatory and without a default: a registry
                entry created after ``asof`` was not knowable then, and using it
                would import the future into a backtest through the entity layer
                rather than through the data.

        Returns:
            The resolved CIK, or an explicit unresolved marker. **Never a
            guess**, and never ``None``.

        Raises:
            InvariantViolationError: If ``asof`` is naive or not UTC.
        """
        require_utc(asof, "asof")
        key = normalise(mention)
        if not key:
            return UnresolvedMention(mention=mention, reason=UnresolvedReason.EMPTY)

        matches = self.index.get(key, ())
        if not matches:
            return UnresolvedMention(mention=mention, reason=UnresolvedReason.NO_MATCH)

        knowable = [record for record in matches if record.available_ts <= asof]
        if not knowable:
            return UnresolvedMention(
                mention=mention, reason=UnresolvedReason.NOT_YET_KNOWN
            )

        distinct = {record.cik for record in knowable}
        if len(distinct) > 1:
            return UnresolvedMention(
                mention=mention,
                reason=UnresolvedReason.AMBIGUOUS,
                candidates=tuple(sorted(distinct)),
            )
        return ResolvedCik(cik=knowable[0].cik, name=knowable[0].name, matched_on=key)
