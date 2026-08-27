"""The model registry client — challenger only, and champion by nobody.

`ARCHITECTURE.md` §3.1 places the *registry client* here in `ml/` and MLflow
*tracking* in `experiment_tracking/`. This package is the registry half. It
reuses that package's endpoint type rather than declaring a second one, which
`.importlinter` contract 5 permits because `ml` sits directly above
`experiment_tracking`.

Four modules
------------

* :mod:`qrp.ml.registry.aliases` — the two aliases, and why only one of them
  exists in this codebase.
* :mod:`qrp.ml.registry.verdict` — a `Protocol` view of P8.3a's ``GoNoGo``,
  because contract 5 makes the real type unreachable by name in either
  direction.
* :mod:`qrp.ml.registry.lineage` — the evidence a registered version must be
  able to account for, and the check that it describes the same study the
  verdict does.
* :mod:`qrp.ml.registry.client` — the adapter.

What cannot happen here
-----------------------

**A model whose verdict did not advance cannot be registered.** P8.3a's
``GoNoGo`` has no partial-pass state, no ``force`` and no ``waive``, and a
registry is the obvious place for one to be introduced by accident.

**The `@champion` alias cannot be written at all** — absent, not gated. The
gated design `ROADMAP.md` P12.4 §0.3 asked for was attempted and is not honestly
achievable today; :mod:`qrp.ml.registry.aliases` records both blockers. Rollback
is absent with it, so the pair stays symmetric.
"""
