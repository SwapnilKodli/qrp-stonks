"""Verify the locked reference backtest reproduces bit-for-bit.

`architecture.md` §12.2: *"a locked reference backtest whose net EV / DSR / PBO
must reproduce bit-for-bit; any drift fails CI."* **All three are covered as of
P8.3b**; P8.1d pinned the net-EV half and left DSR and PBO for the milestone that
built them.

**Across processes, not merely across calls.** CPython randomises ``str`` hashing
per process, so an output whose ordering derives from set or dict iteration over
string keys is stable within a run and unstable between runs. A reference pinned
under one ``PYTHONHASHSEED`` and verified under the same one is a check that
cannot fail. This runs the reference in **separate subprocesses under several
seeds** and requires every one to agree.

``PYTHONHASHSEED`` is deliberately **not** pinned to make that work. Pinning it
would hide the dependency rather than remove it, and the instability would
resurface wherever the seed differs — which is everywhere this repository does
not control.

Regeneration is a deliberate act
--------------------------------

``--update`` additionally requires ``--reason``, and the reason is written into
the committed file. There is **no auto-update mode**: a reference that refreshes
itself agrees with whatever it last measured, which is the same defect as a
performance budget that updates on every run.

Usage:
    uv run python scripts/check_golden_master.py
    uv run python scripts/check_golden_master.py --update --reason "<why>"

Exit status:
    0  the reference reproduces under every seed and matches the committed hash.
    1  a drift, or a disagreement between seeds.
    2  the fixture or the committed reference is missing.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE = REPO_ROOT / "tests" / "backtesting" / "fixtures" / "reference_stream.json"
REFERENCE = REPO_ROOT / "tests" / "backtesting" / "fixtures" / "golden_master.json"
CANONICAL_FORM = (
    REPO_ROOT / "tests" / "backtesting" / "fixtures" / "golden_master_canonical.txt"
)

#: The hash seeds the reference must agree under. **Zero disables randomisation;
#: the other two enable it with different tables**, so a dependency on ``str``
#: hash order shows up as a disagreement between seeds rather than as a stable
#: wrong answer. Three is the minimum that distinguishes "randomisation off" from
#: "randomisation on, one particular table".
HASH_SEEDS = ("0", "1", "524287")

#: The subprocess that computes one digest. It writes the digest and nothing
#: else, so the parent parses one value rather than scraping output.
#:
#: **P8.3b moved the entry point.** `architecture.md` §12.2 requires the reference
#: to cover net EV *and* DSR *and* PBO, and contract 2 places ``optimization``
#: above ``backtesting`` -- so ``golden.py`` cannot compute the last two.
#: ``qrp.optimization.reference`` composes both halves, and its canonical form
#: opens with P8.1d's unchanged, so a cost drift and a statistics drift are
#: distinguishable in the diff.
_WORKER = (
    "import sys;"
    "from pathlib import Path;"
    "from qrp.optimization.reference import extended_digest;"
    "sys.stdout.write(extended_digest(Path(sys.argv[1])))"
)

#: The same, emitting the canonical form so a drift can be diffed rather than
#: merely reported.
_CANONICAL_WORKER = (
    "import sys;"
    "from pathlib import Path;"
    "from qrp.optimization.reference import extended_canonical;"
    "sys.stdout.write(extended_canonical(Path(sys.argv[1])))"
)


def _say(message: str) -> None:
    """Write one line to standard output.

    The house idiom: ``print`` is banned repository-wide by ``T20``, and the
    other gate scripts write to the stream directly.

    Args:
        message: The line, without its terminator.
    """
    sys.stdout.write(message + "\n")


def _run_worker(source: str, seed: str) -> str:
    """Run one worker in a fresh process under a given hash seed.

    Args:
        source: The worker program.
        seed: The ``PYTHONHASHSEED`` value.

    Returns:
        The worker's standard output.

    Raises:
        RuntimeError: If the subprocess failed, reported with its stderr. A
            crashed worker and a drifted hash are different problems and must
            not look alike.
    """
    completed = subprocess.run(
        [sys.executable, "-c", source, str(FIXTURE)],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        env=dict(os.environ, PYTHONHASHSEED=seed),
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"the reference run failed under PYTHONHASHSEED={seed}: "
            f"{completed.stderr.strip()}"
        )
    return completed.stdout


def digest_under(seed: str) -> str:
    """Compute the reference digest in a fresh process under one hash seed.

    Args:
        seed: The ``PYTHONHASHSEED`` value.

    Returns:
        The digest that process produced.
    """
    return _run_worker(_WORKER, seed).strip()


def canonical_under(seed: str) -> str:
    """Compute the reference canonical form in a fresh process.

    Args:
        seed: The ``PYTHONHASHSEED`` value.

    Returns:
        The canonical text.
    """
    return _run_worker(_CANONICAL_WORKER, seed)


def digests_across_seeds() -> dict[str, str]:
    """Compute the digest under every seed.

    Returns:
        Seed to digest.
    """
    return {seed: digest_under(seed) for seed in HASH_SEEDS}


def report_seed_disagreement(obtained: dict[str, str]) -> None:
    """Report the finding when seeds disagree.

    Args:
        obtained: Seed to digest.
    """
    _say("check_golden_master: THE REFERENCE DOES NOT REPRODUCE ACROSS SEEDS.")
    _say("")
    for seed, value in obtained.items():
        _say(f"  PYTHONHASHSEED={seed:>8}  {value}")
    _say("")
    _say("  This is a DEFECT, not a configuration problem. Some ordering in the")
    _say("  run derives from set or dict iteration over string keys, which")
    _say("  CPython randomises per process. Find it and make the ordering")
    _say("  explicit. DO NOT pin PYTHONHASHSEED to make this pass: that hides")
    _say("  the dependency and it resurfaces wherever the seed differs.")


def regenerate(digest: str, reason: str) -> int:
    """Write a new reference, deliberately.

    Args:
        digest: The verified digest.
        reason: Why the reference legitimately changed.

    Returns:
        The exit status.
    """
    if not reason.strip():
        _say("check_golden_master: --update requires --reason.")
        _say("")
        _say("  architecture.md 12.2 makes drift a CI failure, which only means")
        _say("  something if regeneration is hard to do by reflex. A reference")
        _say("  that can be refreshed without saying why agrees with whatever it")
        _say("  last measured -- the same defect as a budget that auto-updates.")
        return 1
    REFERENCE.write_text(
        json.dumps(
            {
                "digest": digest,
                "seeds_verified": list(HASH_SEEDS),
                "reason": reason.strip(),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    CANONICAL_FORM.write_text(canonical_under(HASH_SEEDS[0]), encoding="utf-8")
    _say(f"check_golden_master: reference REGENERATED to {digest}")
    _say(f"  verified under seeds {list(HASH_SEEDS)}")
    _say(f"  reason: {reason.strip()}")
    return 0


def readable_diff() -> str:
    """Return what changed, not merely that something did.

    A hash comparison tells a reader something moved. This tells them which
    field of which row, which is the difference between a gate they can act on
    and one they regenerate out of frustration.

    Returns:
        A field-level account of the first differences.
    """
    if not CANONICAL_FORM.exists():
        return "  (no stored canonical form to diff against; regenerate to make one)"
    sys.path.insert(0, str(REPO_ROOT))
    from qrp.backtesting.golden import first_difference

    return first_difference(
        CANONICAL_FORM.read_text(encoding="utf-8"), canonical_under(HASH_SEEDS[0])
    )


def main() -> int:
    """Run the check.

    Returns:
        The process exit status.
    """
    parser = argparse.ArgumentParser(description="Verify the golden master.")
    parser.add_argument(
        "--update",
        action="store_true",
        help="regenerate the reference. Requires --reason. Never automatic.",
    )
    parser.add_argument(
        "--reason",
        default="",
        help="why the reference legitimately changed. Recorded in the file.",
    )
    arguments = parser.parse_args()

    if not FIXTURE.exists():
        _say(f"check_golden_master: fixture missing at {FIXTURE}.")
        return 2

    try:
        obtained = digests_across_seeds()
    except RuntimeError as error:
        _say(f"check_golden_master: {error}")
        return 1

    distinct = sorted(set(obtained.values()))
    if len(distinct) != 1:
        report_seed_disagreement(obtained)
        return 1
    digest = distinct[0]

    if arguments.update:
        return regenerate(digest, arguments.reason)

    if not REFERENCE.exists():
        _say(f"check_golden_master: no committed reference at {REFERENCE}.")
        _say("  Create one deliberately: --update --reason '<why>'.")
        return 2

    committed = json.loads(REFERENCE.read_text(encoding="utf-8"))
    if committed["digest"] != digest:
        _say("check_golden_master: THE REFERENCE BACKTEST HAS DRIFTED.")
        _say("")
        _say(f"  committed : {committed['digest']}")
        _say(f"  this run  : {digest}")
        _say(f"  last regenerated because: {committed['reason']}")
        _say("")
        _say(readable_diff())
        _say("")
        _say("  architecture.md 12.2: any drift fails CI. If the change is")
        _say("  intended, regenerate DELIBERATELY with --update --reason '<why>'.")
        return 1

    _say(
        f"check_golden_master: reference reproduces under {len(HASH_SEEDS)} hash "
        f"seeds {list(HASH_SEEDS)}; digest {digest[:16]}... OK"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
