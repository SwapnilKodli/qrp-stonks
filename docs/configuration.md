# Configuration

Configuration is **typed, layered, content-hashed, and fail-fast**. Every value
the platform runs on is validated at load, and the whole resolved configuration is
reduced to a single `config_hash` that binds to every experiment, backtest and
order (`ARCHITECTURE.md` §13).

## Code and data are separate

| Location | Holds | Importable? |
|---|---|---|
| `qrp/config/` | Python: settings models, Hydra composition, `config_hash`, DI container, logging adapter, secrets | Yes |
| `config/` (repo root) | Hydra YAML groups: `defaults.yaml`, `env/`, `strategy/`, `risk/` | **No** — deliberately not a package |

Root `config/` has no `__init__.py`, and a test asserts it stays that way.
Configuration data is not code: making it importable would invite reading settings
values directly, bypassing composition and the hash that binds a run to them.

> This split is recorded for ratification alongside the open D2 layout decision.
> `ARCHITECTURE.md` §3.1 lists a single `config/` described as "Hydra configs,
> Pydantic settings, risk profiles", which mixes both.

## The layering order

Fixed by `ARCHITECTURE.md` §13. Later layers override earlier ones:

```
defaults  →  env profile  →  strategy config  →  risk profile  →  runtime overrides
```

It lives in exactly one place — the `defaults` list of `config/defaults.yaml`:

```yaml
defaults:
  - _self_          # the base `defaults` layer
  - env: dev
  - strategy: none
  - risk: baseline
```

**`_self_` must come first.** With `_self_` last, this file's own values would win
over every group, and selecting `env=live` would silently resolve to the dev
values — a configuration bug that presents as a deployment bug. That exact mistake
was made and caught during P1.2; `test_self_is_the_first_layer_not_the_last` now
prevents it recurring.

```python
from qrp.config import compose_configuration

resolved = compose_configuration(overrides=["env=live", "logging.level=DEBUG"])
resolved.settings.environment   # Environment.LIVE
resolved.config_hash            # bind this to every lineage record
```

## Validation fails fast

Every model sets `extra="forbid"` and is frozen.

- **Unknown keys are errors.** A typo'd `notaservice` raises at load, naming the
  path. Ignoring it would leave the platform on a default nobody chose, and the
  failure would surface later as unexpected behaviour instead of a load error.
- **Required settings have no masking defaults.** A missing `service_name` is an
  error, not an empty string.
- **Frozen.** A configuration mutated after resolution no longer matches the
  `config_hash` recorded against the run, breaking reproducibility silently.

## Adding a config group

1. Add the YAML under `config/<group>/<name>.yaml`, starting with
   `# @package _global_`.
2. Add the group to the `defaults` list in `config/defaults.yaml`, **in its
   correct layer position**.
3. Add or extend the matching Pydantic model in `qrp/config/settings.py`. Without
   it, `extra="forbid"` rejects the new keys — which is the intended behaviour, not
   an obstacle to work around.
4. Never write a credential inline. Use a `vault://` reference.

## `config_hash`

The configuration leg of the reproducibility tuple — code, data `asof`, model,
config, trial count (`skill.md` §15). An unreproducible result cannot pass a
promotion gate (`skill.md` §11), so this function is load-bearing for the whole
validation pipeline.

**Deterministic.** Keys sorted, separators fixed, encoding explicit, SHA-256 —
never the built-in `hash`, whose string seed is randomised per process. Verified
against a golden digest computed in a separate process.

**Total but strict.** Every value passes through an explicit branch in
`canonicalise`. An unsupported type raises rather than falling back to `repr`,
which embeds memory addresses for many objects and would make identical
configurations hash differently between runs.

`Decimal("1.50")` and `Decimal("1.5")` hash identically — the same quantity must
have one identity.

**Secrets are hashed by reference, never by value.** The hash is computed over the
*unresolved* configuration, where credential fields hold `vault://` strings.
Hashing resolved values would put secret material into a digest stored on every
lineage record, and would change the hash on every credential rotation even though
nothing about the configuration had changed.

`hash_configuration` returns the canonical form alongside the digest. Two digests
tell you *that* something differed; two canonical forms tell you *what*.

## Secret references

Secrets never appear inline. A credential-bearing field holds a reference:

```
vault://qrp/live/postgres#dsn
        └── path ─────┘ └field┘
```

A reference is safe to commit, safe to hash, and safe to log; a value is none of
those (`ARCHITECTURE.md` §14.2). The `SecretRef` type rejects anything that is not
a well-formed reference, so an inline DSN fails validation.

**Development resolution** reads from the environment:
`vault://qrp/dev/postgres#dsn` → `QRP_SECRET_QRP_DEV_POSTGRES_DSN`. An unset
variable raises, so a missing credential fails at startup rather than surfacing as
an authentication error mid-session.

The real HashiCorp Vault client — with leasing, rotation and audit — is deferred;
no Vault dependency is taken yet. **The environment resolver is for development
only and is not suitable for the live plane.**

Every resolved value is registered with the redactor at the moment it is resolved,
so a caller cannot obtain a secret and forget to protect it. See
[logging.md](logging.md).

## Per-plane scoping

Each of the Five Planes runs with its own service account and secrets scope
(`ARCHITECTURE.md` §18.2). The `plane` setting declares which plane a process
belongs to; its references must resolve only within that scope. Inference-plane
credentials cannot read research stores, and research credentials cannot reach a
broker.

Promotion to the `live` profile requires four-eyes approval and an immutable
`validation_history` row (`ARCHITECTURE.md` §18.2). Editing `config/env/live.yaml`
is not a substitute for that gate.
