"""Gate invocation parity: every gate must run the same way everywhere.

A gate is invoked from up to four places — ``.github/workflows/ci.yml``,
``scripts/verify_cold_clone.py``, ``.pre-commit-config.yaml`` and `CLAUDE.md`'s
Commands block. Queue 2's drift check asserts every CI job *has* a harness stage.
It does not assert they run the **same command**, and that gap is how a real
defect survived two milestones:

    M-GATE.1 pinned a coverage floor on ``scripts/check_tier_gating.py``,
    measured with a bare ``--cov``. CI ran ``--cov=qrp``, which does not measure
    ``scripts/`` at all. The floor could not pass in CI and nothing noticed,
    because presence matched and only the flags differed.

That is the project's most-repeated defect class at its sixth instance: **a gate
reporting green while measuring something other than what it claims.** The
delimiter inversion, the CI check matching the job *name* ``"mypy --strict"``
rather than running it, the tier check blind to untracked files, the tier regex
matching prose, the two dormant guards collected but never observed — and this.

What this check does
--------------------

Extracts the actual command from each site and compares them token by token. A
difference is a **finding**, not a nuance. Differences that are deliberate are
declared in :data:`DECLARED_DIFFERENCES` with a reason; an **undeclared**
difference fails the run.

That is the ``UNPROBED_GATES`` idiom from the gate-integrity meta-test: the gap
is stated rather than implied absent, so a new divergence has to be argued for
rather than merely arriving.

`CLAUDE.md` is checked, not merely reported
-------------------------------------------

It used to be reported. M-GATE.3 found four commands there weaker than CI's and
printed them every run; nothing closed them, which is `governance.md` §8.1's
definition of not-enforcement. M-DOC.1 corrected all four **in the strengthening
direction** — the documentation now matches CI — and an undeclared divergence
here fails like any other.

The direction matters and is not symmetric: a documented command weaker than the
enforced one is how a developer is green locally and red in CI, and it is why a
coverage floor that could not pass in CI went unexercised for two milestones.
**Never reconcile by trimming a CI flag.** That is weakening a gate, Tier 4.

One declared variant remains: `CLAUDE.md` documents the full `uv sync --locked`
alongside CI's `--no-install-project` form, because work needing the Rust
extension requires it. It does *more* than CI's, not less.

Usage:
    uv run python scripts/check_gate_parity.py

Exit status:
    0  every enforcement site invokes each gate identically, or the difference
       is declared.
    1  an undeclared invocation difference exists.
    2  a site could not be read — reported, never silently passed.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Final

REPO_ROOT: Final = Path(__file__).resolve().parents[1]
CI_WORKFLOW: Final = REPO_ROOT / ".github" / "workflows" / "ci.yml"
PRE_COMMIT: Final = REPO_ROOT / ".pre-commit-config.yaml"
CLAUDE_MD: Final = REPO_ROOT / "CLAUDE.md"


@dataclass(frozen=True, slots=True)
class Difference:
    """One invocation that differs between two sites.

    Attributes:
        gate: Which gate.
        left_site: The site treated as authoritative.
        left: Its command tokens.
        right_site: The differing site.
        right: Its command tokens.
    """

    gate: str
    left_site: str
    left: tuple[str, ...]
    right_site: str
    right: tuple[str, ...]

    @property
    def key(self) -> tuple[str, str]:
        """Return the identity used to look the difference up as declared."""
        return (self.gate, self.right_site)

    def rendered(self) -> str:
        """Render for the report.

        Returns:
            A two-line description naming both invocations.
        """
        return (
            f"  {self.gate} differs between {self.left_site} and {self.right_site}\n"
            f"      {self.left_site:<10} {' '.join(self.left)}\n"
            f"      {self.right_site:<10} {' '.join(self.right)}"
        )


#: Differences that are deliberate, each with the reason it is not a defect.
#: Keyed by (harness stage id or gate name, site). An UNDECLARED difference fails.
DECLARED_DIFFERENCES: Final[dict[tuple[str, str], str]] = {
    ("1a", "harness"): (
        "CI runs `uv sync --locked --no-install-project` for the Python jobs, "
        "keeping them off the Rust toolchain; the wheels job proves the mixed "
        "build separately. The cold-clone harness runs a FULL sync on purpose -- "
        "it exists to prove the repository builds from nothing, and a sync that "
        "skips the project would not."
    ),
    ("7", "harness"): (
        "CI builds the wheel through PyO3/maturin-action on manylinux 2014, "
        "which is a `uses:` step with no shell command to compare against. The "
        "harness runs a local debug `maturin build`, already recorded on the "
        "stage as weaker_than_ci and printed in every harness report."
    ),
    ("uv sync", "CLAUDE.md"): (
        "CLAUDE.md documents BOTH sync forms and marks which the gates use. The "
        "gate form is `--locked --no-install-project`, identical to CI and listed "
        "first. The full `uv sync --locked` is the convenience variant for work "
        "needing the Rust extension -- it does MORE than CI's, not less, which is "
        "why it is a variant rather than a weakening. M-DOC.1 corrected the four "
        "divergences that WERE weakenings; this is the one that was not."
    ),
}


def _read(path: Path) -> str:
    """Read a site file.

    Args:
        path: The file.

    Returns:
        Its text.

    Raises:
        FileNotFoundError: If it is absent. A parity check that silently skips a
            site reports parity it did not establish.
    """
    if not path.exists():
        # `relative_to` raises ValueError for a path outside the repository, and
        # a check that crashes while REPORTING a missing site hides the site it
        # just failed to read.
        try:
            named = path.relative_to(REPO_ROOT).as_posix()
        except ValueError:
            named = path.as_posix()
        raise FileNotFoundError(
            f"{named} is missing; refusing to report parity across sites one of "
            f"which was not read."
        )
    return path.read_text(encoding="utf-8")


def ci_run_commands() -> list[tuple[str, ...]]:
    """Extract every shell command CI actually executes.

    Only ``run:`` steps. A ``uses:`` step invokes an action and has no command to
    compare, which is why the maturin difference is declared rather than derived.

    Returns:
        One token tuple per command.
    """
    text = _read(CI_WORKFLOW)
    commands: list[tuple[str, ...]] = []
    for match in re.finditer(r"^\s*(?:- )?run:\s*(.+)$", text, re.MULTILINE):
        raw = match.group(1).strip()
        if raw == "|":  # a block scalar; multi-line installers, not gates
            continue
        commands.append(tuple(raw.split()))
    return commands


def harness_stages() -> dict[str, tuple[str, ...]]:
    """Extract the cold-clone harness's stage commands.

    Imported rather than parsed: the harness is Python and its stage table is the
    authority. Parsing its source would be a second reading that could drift from
    the first.

    Returns:
        Mapping of stage id to command tokens, for stages that name a CI job.
    """
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    try:
        from verify_cold_clone import STAGES
    finally:
        sys.path.pop(0)
    return {
        stage.stage_id: stage.command for stage in STAGES if stage.ci_job is not None
    }


def precommit_entries() -> dict[str, tuple[str, ...]]:
    """Extract the local pre-commit hook commands.

    Returns:
        Mapping of hook id to command tokens.
    """
    text = _read(PRE_COMMIT)
    entries: dict[str, tuple[str, ...]] = {}
    current: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("- id:"):
            current = stripped.removeprefix("- id:").strip()
        elif stripped.startswith("entry:") and current is not None:
            entries[current] = tuple(stripped.removeprefix("entry:").strip().split())
            current = None
    return entries


def claude_md_commands() -> list[tuple[str, ...]]:
    """Extract the Commands block from `CLAUDE.md`.

    Returns:
        One token tuple per documented command, comments stripped.
    """
    text = _read(CLAUDE_MD)
    # Prose may sit between the heading and the fence. The first version of this
    # pattern required the fence to follow the heading immediately; when a
    # paragraph was added between them it silently extracted NOTHING, and the
    # parity check reported "0 undeclared" while comparing an empty list. That is
    # the exact defect class this script exists to catch, inside the script
    # itself. Hence the emptiness guard in main().
    match = re.search(r"## Commands\b.*?```bash\n(.*?)```", text, re.DOTALL)
    if match is None:
        return []
    commands: list[tuple[str, ...]] = []
    for line in match.group(1).splitlines():
        without_comment = line.split("#", 1)[0].strip()
        if not without_comment:
            continue
        # `CLAUDE.md` chains commands with `&&` and prefixes the Rust chain with
        # `cd rust`. Splitting matters: the Rust line hides three separate gates
        # behind one `cd`, and comparing it whole would silently skip all three —
        # which is how `cargo clippy` came to be documented WITHOUT
        # `--all-features` while CI enforces it with.
        for part in without_comment.split("&&"):
            tokens = tuple(part.strip().split())
            if tokens and tokens[0] != "cd":
                commands.append(tokens)
    return commands


def gate_name(command: tuple[str, ...]) -> str:
    """Derive a stable gate name from a command.

    Naming by truncating a joined string was the first attempt and it was wrong:
    ``cargo clippy --all-targets -- -D warnings`` became ``cargo clippy warning``,
    which then failed to match its own entry in DECLARED_DIFFERENCES and reported
    a declared difference as undeclared. The name has to come from the command's
    *shape*, not from a character count.

    Args:
        command: The command tokens.

    Returns:
        The tool and subcommand, e.g. ``cargo clippy``, ``ruff check``, ``pytest``.
    """
    meaningful = [token for token in command if not token.startswith("-")]
    # Strip the `uv run` RUNNER prefix only, and only as a pair. Stripping a bare
    # leading "uv" would turn `uv sync` into `sync`, which then fails to match its
    # own declaration -- the same shape as the truncation bug this function
    # replaced.
    if meaningful[:2] == ["uv", "run"]:
        meaningful = meaningful[2:]

    name: list[str] = []
    for word in meaningful[:2]:
        # A path argument is not part of the gate's identity: `pytest tests/x`
        # and `pytest --cov` are the same gate invoked two ways.
        if "/" in word or word.endswith(".py") or word == ".":
            break
        name.append(word)
    return " ".join(name) or " ".join(command[:2])


def _matches_a_ci_command(
    command: tuple[str, ...], ci: list[tuple[str, ...]]
) -> tuple[str, ...] | None:
    """Find the CI command sharing this one's head, if any.

    Compared by the leading tokens up to the first flag, so `uv run pytest ...`
    is matched against CI's pytest step rather than against `uv run mypy`.

    Args:
        command: The command to place.
        ci: Every CI command.

    Returns:
        The CI command with the same head, or ``None`` when the gate is absent
        from CI entirely — which queue 2's presence check already reports.
    """
    head = tuple(token for token in command if not token.startswith("-"))[:4]
    sharing = [
        candidate
        for candidate in ci
        if tuple(t for t in candidate if not t.startswith("-"))[:4] == head and head
    ]
    if not sharing:
        return None
    # One head can cover several genuinely different invocations -- `pytest
    # --cov=...` and `pytest --benchmark-only` share `uv run pytest`. Taking the
    # first would compare a benchmark stage against the coverage command and
    # report a difference that is really a mis-pairing. Pick the closest by token
    # overlap instead.
    return max(sharing, key=lambda candidate: len(set(candidate) & set(command)))


def harness_differences() -> list[Difference]:
    """Compare every harness stage against its CI counterpart.

    **This is the check queue 2's drift audit is missing.** It compares commands
    rather than presence, so a stage running `pytest --cov=qrp` where CI runs
    `pytest --cov=qrp --cov=scripts --cov-branch` is a finding rather than green.

    Returns:
        Every differing invocation.
    """
    ci = ci_run_commands()
    found: list[Difference] = []
    for stage_id, command in harness_stages().items():
        counterpart = _matches_a_ci_command(command, ci)
        if counterpart is None or counterpart == command:
            continue
        found.append(Difference(stage_id, "CI", counterpart, "harness", command))
    return found


def documentation_differences() -> list[Difference]:
    """Compare `CLAUDE.md`'s documented commands against CI's.

    Reported, not enforced. `CLAUDE.md` is a human quick-reference and its
    divergences are owned by the documentation milestone — but they are printed
    every run, because a documented command weaker than the enforced one is how a
    developer comes to believe a gate passed.

    Returns:
        Every differing invocation.
    """
    ci = ci_run_commands()
    found: list[Difference] = []
    for command in claude_md_commands():
        counterpart = _matches_a_ci_command(command, ci)
        if counterpart is None or counterpart == command:
            continue
        found.append(
            Difference(gate_name(command), "CI", counterpart, "CLAUDE.md", command)
        )
    return found


def undeclared(differences: list[Difference]) -> list[Difference]:
    """Select the differences that carry no recorded justification.

    Args:
        differences: Every difference found.

    Returns:
        Those absent from :data:`DECLARED_DIFFERENCES`.
    """
    return [d for d in differences if d.key not in DECLARED_DIFFERENCES]


def main() -> int:
    """Run the parity check.

    Returns:
        A process exit status.
    """
    try:
        harness = harness_differences()
        documentation = documentation_differences()
    except FileNotFoundError as exc:
        sys.stderr.write(f"check_gate_parity: {exc}\n")
        return 2

    # Guard the guard. An extractor returning nothing makes every comparison
    # below vacuous, and the run reports OK having checked nothing — the defect
    # class this script exists to catch. It happened: a prose paragraph added
    # between CLAUDE.md's heading and its code fence silently emptied the
    # documentation extractor, and the check went green.
    extracted = (
        len(ci_run_commands()),
        len(harness_stages()),
        len(claude_md_commands()),
    )
    if min(extracted) == 0:
        sys.stderr.write(
            "\ncheck_gate_parity: AN EXTRACTOR RETURNED NOTHING.\n\n"
            f"  CI commands:        {extracted[0]}\n"
            f"  harness stages:     {extracted[1]}\n"
            f"  CLAUDE.md commands: {extracted[2]}\n\n"
            "  A parity check comparing an empty list reports OK having checked\n"
            "  nothing. Refusing rather than passing vacuously.\n"
        )
        return 2

    every = harness + documentation
    unexplained = undeclared(every)

    for difference in every:
        reason = DECLARED_DIFFERENCES.get(difference.key)
        if reason is not None:
            sys.stdout.write(
                f"\nDECLARED DIFFERENCE\n{difference.rendered()}\n"
                f"      reason: {reason}\n"
            )

    if unexplained:
        sys.stderr.write(
            "\ncheck_gate_parity: UNDECLARED INVOCATION DIFFERENCE.\n\n"
            + "\n".join(d.rendered() for d in unexplained)
            + "\n\nA gate invoked differently in two places enforces two "
            "different things, and\nthe weaker one is the one that will pass. "
            "Either make them match, or declare\nthe difference in "
            "DECLARED_DIFFERENCES with the reason it is deliberate.\n"
        )
        return 1

    sys.stdout.write(
        f"\ncheck_gate_parity: {len(every)} declared difference(s), 0 undeclared. OK\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
