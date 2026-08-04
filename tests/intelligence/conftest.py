"""Fixtures shared by every intelligence suite.

**The outbound-network guard no longer lives here.** It was hoisted to the root
``tests/conftest.py`` so the whole tree inherits it, closing the scope gap the
ADR-0019 audit found in `GOVERNANCE.md` §8.4: the guard covered
``tests/intelligence`` while §8.4's heading claimed the default suite. That is
the third widening — ``filings`` → ``intelligence`` (M3.2) → the tree — and each
happened for the same reason: a new suite should inherit the guard by default
rather than by someone remembering.

``REAL_SOURCE_HOSTS`` also moved to the root conftest and is re-exported here so
``test_access_compliance`` keeps its existing import. Rate limits and terms of use
are access **conditions** (`ARCHITECTURE.md` §19), not performance settings.
"""

from __future__ import annotations

from tests.conftest import REAL_SOURCE_HOSTS

__all__ = ["REAL_SOURCE_HOSTS"]
