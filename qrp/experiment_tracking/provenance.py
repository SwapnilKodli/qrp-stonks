"""What every tracked run must carry before it is allowed to exist.

``skill.md`` 15 states the requirement in one sentence:

    log every backtest with its config, data hash, code commit, **and the count
    of trials** (essential for Deflated Sharpe).

:class:`RunProvenance` is those four fields with no defaults, so a run cannot be
recorded without them. That is the point of the type: the alternative -- optional
fields filled in when convenient -- produces a tracking store whose rows are not
comparable, and the gap is invisible because a run with no trial count looks
exactly like a run whose trial count was one.

The trial count is the load-bearing one
---------------------------------------

ROADMAP.md P8.3a built a trial ledger precisely so a Deflated Sharpe could never
be computed against a trial count somebody remembered. Recording a run without it
would reintroduce the same defect through a different door: the number reaches
the store, the store is later read to reconstruct a result, and the deflation is
applied against a count nothing verified.

So the count arrives with :attr:`RunProvenance.trial_digest`, the sealed ledger's
head digest. The pair is checkable against the ledger that produced it; a bare
integer is not. This is ``CLAUDE.md``'s standing rule that a pinned number
carries its context, applied to the one number the validation gate depends on.

Determinism
-----------

:func:`run_identity` derives a run's identity from its content. Not from a clock,
not from a counter, and not from MLflow's own run id -- those make the same run
recorded twice into two different runs, which is exactly what stops a tracking
store from answering "has this already been tried?".
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Final

from qrp.core.exceptions import InvariantViolationError

#: A SHA-256 hexdigest, which is what ``qrp.config.hashing`` produces and what a
#: content-addressed data snapshot is identified by.
_SHA256_HEX: Final = re.compile(r"^[0-9a-f]{64}$")

#: A git commit, full or abbreviated. Abbreviated is permitted because that is
#: what a human pastes; below seven characters a prefix stops being unique in a
#: repository of any size.
_GIT_COMMIT: Final = re.compile(r"^[0-9a-f]{7,40}$")

#: The smallest honest trial count. A study that evaluated nothing has no
#: maximum to deflate against -- the same floor
#: :func:`qrp.optimization.metrics.expected_maximum_sharpe` enforces.
MINIMUM_TRIAL_COUNT: Final = 1


@dataclass(frozen=True, slots=True)
class RunProvenance:
    """The four things ``skill.md`` 15 requires of every tracked run.

    Attributes:
        config_hash: SHA-256 of the composed configuration, from
            :attr:`qrp.config.composition.ResolvedConfiguration.config_hash`.
        data_hash: SHA-256 identifying the content-addressed data snapshot the
            run read.
        code_commit: The git commit the run executed at.
        trial_count: How many configurations the search evaluated.
        trial_digest: The sealed trial ledger's head digest, which is what makes
            ``trial_count`` checkable rather than merely asserted.
    """

    config_hash: str
    data_hash: str
    code_commit: str
    trial_count: int
    trial_digest: str

    def __post_init__(self) -> None:
        """Refuse provenance that cannot identify what produced the run.

        Raises:
            InvariantViolationError: If any hash is malformed, the commit is not
                a git object name, or the trial count is below
                :data:`MINIMUM_TRIAL_COUNT`.
        """
        for name, value in (
            ("config_hash", self.config_hash),
            ("data_hash", self.data_hash),
            ("trial_digest", self.trial_digest),
        ):
            if not _SHA256_HEX.match(value):
                raise InvariantViolationError(
                    f"{name} is {value!r}, which is not a SHA-256 hexdigest. "
                    f"Lineage is only as good as the identifiers in it, and a "
                    f"malformed one resolves to nothing while still reading like "
                    f"a record."
                )
        if not _GIT_COMMIT.match(self.code_commit):
            raise InvariantViolationError(
                f"code_commit is {self.code_commit!r}, which is not a git object "
                f"name. skill.md 15 requires the commit a run executed at; a "
                f"branch name or a tag moves, and a moving identifier cannot "
                f"reproduce anything."
            )
        if self.trial_count < MINIMUM_TRIAL_COUNT:
            raise InvariantViolationError(
                f"trial_count is {self.trial_count}, below {MINIMUM_TRIAL_COUNT}. "
                f"ROADMAP.md P8.3a built a trial ledger so a Deflated Sharpe "
                f"could never be deflated against a count nobody kept. A run "
                f"recorded without one puts that defect back through a different "
                f"door -- the store is later read to reconstruct the result, and "
                f"the deflation is applied against a number nothing verified."
            )

    @property
    def canonical(self) -> str:
        """Return the provenance as ordered ``key=value`` lines.

        Returns:
            One field per line, in declaration order, so the text is stable
            across processes and readable in a diff.
        """
        return "\n".join(
            (
                f"config_hash={self.config_hash}",
                f"data_hash={self.data_hash}",
                f"code_commit={self.code_commit}",
                f"trial_count={self.trial_count}",
                f"trial_digest={self.trial_digest}",
            )
        )


def run_identity(name: str, provenance: RunProvenance, parameters: str) -> str:
    """Derive a run's identity from its content.

    Deliberately not a clock reading, a counter or MLflow's own run id. A tracking
    store exists partly to answer *has this already been tried?*, and an identity
    that changes between two identical runs cannot answer it.

    Args:
        name: The run's name.
        provenance: Its lineage.
        parameters: The canonical rendering of its parameters.

    Returns:
        A SHA-256 hexdigest over the canonical form.
    """
    canonical = f"name={name}\n{provenance.canonical}\nparameters:\n{parameters}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
