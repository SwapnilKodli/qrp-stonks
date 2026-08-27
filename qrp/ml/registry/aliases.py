"""The two aliases, and why only one of them exists in this codebase.

`ARCHITECTURE.md` §18 names two registry aliases. They are not two settings of
one switch; they are different kinds of fact, and this platform can honestly
write only one of them.

``@challenger`` — inert
-----------------------

Names a **candidate**. Nothing routes traffic to it, no capital is at risk, and
moving it changes no production behaviour. Writing it is a bookkeeping act, and
this package writes it.

``@champion`` — a deployment
----------------------------

Names the version **serving production traffic**. Moving it is deployment to
live capital, which `GOVERNANCE.md` §9 makes one of two non-delegable red lines
and §9.2 states without qualification: *there must be no path by which an AI
alone promotes a model.*

**So there is no such path here — not a gated one, an absent one.**

Why absent rather than gated
----------------------------

`ROADMAP.md` P12.4 §0.3 asked for a champion write that structurally requires an
authorisation artifact this codebase cannot produce. That was attempted and is
**not honestly achievable today**. Two independent blockers, both measured:

1. **No verification primitive is ratified.** An artifact this code can *verify*
   it can also *forge*, unless the signing key lives outside the process — which
   needs asymmetric signature verification. `TECH_STACK.md` names **no**
   cryptographic signing library anywhere, so adding one is a §10.1 technology
   decision, and P12.4 §0.4 is explicit that MLflow is ratified and nothing else
   is.

2. **The artifact §18.2 actually requires does not exist.** The only legal
   Research → Production path runs through an immutable ``validation_history``
   row and a Governance Gate with an independent reviewer and four-eyes.
   ``validation_history`` has no schema and no ratified record; the Governance
   Gate is P11.1 and is unbuilt.

Anything this package could have called an authorisation would therefore have
been a boolean in disguise — *"not a flag, not a config value, not a boolean
anyone can set"* is exactly what it would have been. P12.4 §0.3 names the right
answer for that case: **a registry client that could promote autonomously, with
a comment saying it shouldn't, is worse than one that cannot promote at all.**

Rollback is symmetric because both halves are absent
-----------------------------------------------------

`ARCHITECTURE.md` §18.2 makes one-click armed rollback the reverse of promotion —
it moves the champion alias back. That is the same non-delegable act in the
other direction, so it is absent for the same reason. An asymmetry here would be
a one-way door: a system that cannot promote but can demote still changes what
production serves.

Deleting a **challenger** alias is permitted, and is symmetric with writing one:
both are inert, neither touches capital.
"""

from __future__ import annotations

from typing import Final

#: The candidate alias. Inert: it names a version, routes no traffic, and risks
#: no capital.
CHALLENGER_ALIAS: Final = "challenger"

#: The production alias. Declared as a NAME so the gate that forbids writing it
#: has something unambiguous to look for, and so this module can say plainly
#: which alias is meant. **Nothing in this codebase writes it** -- see the module
#: docstring, and tests/architecture/test_champion_is_unwritable.py, which walks
#: the whole qrp tree and asserts it.
CHAMPION_ALIAS: Final = "champion"
