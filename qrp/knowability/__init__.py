"""The platform's single knowability guard, reachable by every plane.

`skill.md` §8 and §11 make look-ahead structurally impossible rather than merely
discouraged, and this package is the mechanism: **one** implementation of
*"could the platform have known this row at the decision instant?"*, importable
from anywhere.

Named for the guarantee, not the failure
----------------------------------------

[ADR-0013](../../docs/adr/0013-leakage-guard-placement.md) wrote *"`qrp.leakage`,
say"* — explicitly tentative. The package is ``knowability`` because that is the
module's own vocabulary: :func:`~qrp.knowability.guard.require_knowable_at_write`,
:func:`~qrp.knowability.guard.filter_to_knowable`,
:func:`~qrp.knowability.guard.assert_knowable_at`,
:data:`~qrp.knowability.guard.AVAILABLE_TS_COLUMN`. *Leakage* names the failure
the guard prevents; *knowability* names the guarantee it provides, and
`CLAUDE.md`'s ubiquitous-language rule says to use the vocabulary that already
exists rather than invent a synonym beside it.

Its position in the layer order
-------------------------------

**Immediately above ``qrp.core``, below everything else.** It depends on Polars,
so it cannot live in the kernel — that is the whole reason ADR-0013 exists — and
it must be importable by every plane, including the learning plane, which is the
whole reason Option B was directed.

**The direction must not reverse.** This package imports ``qrp.core`` and
third-party only. Contracts 2 and 5 place it below ``qrp.data``, so an import
back into storage is an upward edge and breaks both, with mutation cases proving
they fire on it.

What this does not change
-------------------------

**Contract 9 is untouched.** ``evaluation``, ``learning`` and ``research_memory``
still may not import ``qrp.data``. What changed is that the guard is no longer
inside ``qrp.data``, so honouring that contract no longer costs the learning
plane its access to the point-in-time law.
"""

from __future__ import annotations

from qrp.knowability.guard import (
    AVAILABLE_TS_COLUMN,
    assert_knowable_at,
    filter_to_knowable,
    require_knowable_at_write,
)

__all__ = [
    "AVAILABLE_TS_COLUMN",
    "assert_knowable_at",
    "filter_to_knowable",
    "require_knowable_at_write",
]
