# ADR-0006: Configuration code/data split

- **Status:** Accepted — ratified 2026-08-12 by Founder (S. Kodli)
- **Tier:** 3 (`governance.md` §4.2)
- **Reversal-Cost:** files=14, lines=UNMEASURED — file count measured during the ADR-0018 triage (7 modules in `qrp/config/` plus 7 data files in root `config/`); the line count was never taken, and most of those files would move rather than be rewritten. Closing it means performing the move on a branch and running `git diff --numstat`.
- **Date:** 2026-08-02
- **Raised at:** `roadmap.md` P1 M1.2
- **Contingent on:** [ADR-0004](0004-repository-layout.md)
- **Decision requested:** *Ratify that `qrp/config/` holds configuration **code** and root `config/` holds Hydra YAML **data** with no `__init__.py`, and amend `architecture.md` §3.1's single `config/` entry to name both.*

## Ratification — 2026-08-12

**Accepted as filed** by Founder (S. Kodli) at the M-GOV.1 sitting. `qrp/config/` holds
configuration *code*; root `config/` holds configuration *data*. No option was
chosen because none was offered; this record proposed one split and it stands.

Recorded as assent to what was filed. Nothing below has been rewritten.

## Context

`architecture.md` §3.1 lists one directory, `config/`, described as "Hydra
configs, Pydantic settings, risk profiles". That description mixes two different
kinds of artifact: YAML *data* (Hydra config groups, risk profiles) and Python
*code* (Pydantic Settings models).

`roadmap.md` M1.2 names both forms — "Files to Create: `qrp/config/…`" and
"`config/*.yaml`" — without saying whether they are one directory or two.

Milestone 1.2 built them as two:

| Location | Holds | Importable |
|---|---|---|
| `qrp/config/` | Settings models, Hydra composition, `config_hash`, DI container, logging adapter, secrets resolver and redactor | Yes |
| `config/` (root) | `defaults.yaml`, `env/`, `strategy/`, `risk/` | **No** — no `__init__.py` |

## Decision

Ratify the split. Keep root `config/` free of `__init__.py`, enforced by
`test_config_directory_is_data_not_a_python_package`.

## Consequences

### Positive

- **Configuration data is not importable, by construction.** An `__init__.py` in
  root `config/` would invite `from config.env.live import datastores`, reading a
  settings value directly and bypassing both Hydra composition and the
  `config_hash` that binds a run to its configuration. That would silently break
  the reproducibility guarantee of `architecture.md` §13 — a run whose behaviour
  depended on a value never included in its hash.
- Hydra needs a plain directory of YAML groups; a package adds nothing it uses.
- The code/data boundary matches the ports/adapters boundary the platform already
  draws everywhere else.

### Negative — accepted

- Two directories named `config` in one repository is a mild readability cost. It
  is mitigated by the rule being one line: *root is data, `qrp/` is code.*
- `architecture.md` §3.1 needs amending, so this cannot be ratified silently.

### Neutral

- Contingent on ADR-0004. If `src/qrp/` is adopted, the code half becomes
  `src/qrp/config/` and the data half stays at root; the split itself is
  unaffected.

## References

- `architecture.md` §3.1, §13
- `roadmap.md` P1 M1.2
- `docs/configuration.md`
