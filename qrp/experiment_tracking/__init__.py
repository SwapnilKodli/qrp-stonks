"""MLflow lineage binding code, data, config, model, results, and trial count.

`ARCHITECTURE.md` §3.1 places *"MLflow integration, trial registry (counts every
trial)"* here, and the **registry client** in `qrp/ml` — a split this package
keeps rather than blurs. Nothing here writes a registry alias, which is what
narrows the surface `ARCHITECTURE.md` §18.1's plane-rights guarantee rests on.

Four modules, in dependency order
----------------------------------

* :mod:`qrp.experiment_tracking.endpoint` — where the server is, and the schemes
  refused by construction. ``file:`` and ``sqlite:`` record runs nothing else
  reads; ``databricks:`` names a vendor `TECH_STACK.md` has not selected. All
  three are unrepresentable rather than discouraged.
* :mod:`qrp.experiment_tracking.provenance` — `skill.md` §15's four required
  fields, with no defaults. A run cannot be built without its **trial count**,
  and the count arrives with the sealed ledger digest that makes it checkable.
* :mod:`qrp.experiment_tracking.runs` — a run as a value: canonically ordered,
  `Decimal`-valued, with a content-derived identity that does not move between
  two identical runs.
* :mod:`qrp.experiment_tracking.client` — the only module that touches a network.

The one thing measured here that is not guaranteed
---------------------------------------------------

The MLflow client uses ``requests``. `tests/conftest.py`'s ``refuse_network``
guard patches ``urllib.request.urlopen`` and therefore **does not observe it** —
measured at `ROADMAP.md` P12.4 U1.4 with zero interceptions across a full round
trip. That is the blind spot ADR-0027 records and ``refuse_network``'s own
docstring anticipates.

The guard is not weakened to accommodate it. The exposure is closed from the
other side instead: `TrackingEndpoint` refuses every non-HTTP scheme, and
`tests/architecture/test_tracking_endpoints_are_loopback.py` makes a non-loopback
endpoint unrepresentable anywhere in the suite.
"""
