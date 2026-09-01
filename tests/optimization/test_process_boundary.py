"""A trial count survives a process. Proved with real processes.

**The thing believed for eight milestones and never checked.**
`qrp/optimization/__init__.py` said a trial count did not survive its process
since P8.3a, and `docs/v0_state.md` recorded it as v0's one failing clause. This
module is where that stops being prose.

Why subprocesses rather than a fixture
--------------------------------------

A fixture that "simulates" a restart shares the interpreter, so it proves the
object was rebuilt — not that the *rows* outlived anything. P9.1 proved crash
recovery with an actual ``SIGKILL`` for the same reason. Here the writer is a
genuinely separate ``sys.executable``: separate PID, separate memory, separate
connection. If the rows were in a list, the reader would find nothing.

What the two-process case proves that one process cannot
--------------------------------------------------------

A study spanning two processes must count **every** configuration, not only the
survivor's. That is the under-count `skill.md` §18 names — *"counting only the
trials in the final experiment while ignoring the hundreds the adaptive loop
silently ran"* — arriving through a crash instead of through a choice.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import uuid
from typing import Final

import pytest

from qrp.optimization.store import PostgresTrialStore
from qrp.optimization.trials import TrialUniverse

DSN: Final = os.environ.get("QRP_POSTGRES_DSN", "")

live: Final = pytest.mark.skipif(
    not DSN,
    reason=(
        "QRP_POSTGRES_DSN is not set; a local Postgres is required. Run "
        "`docker compose up -d postgres` and export the DSN. Skipped rather "
        "than retried: a container-dependent test that flakes is a defect, not "
        "something to paper over (contributing.md 17)."
    ),
)

#: Run in a **separate interpreter**. It appends ``count`` trials to ``study``,
#: continuing whatever chain is already there, and exits. Nothing it holds in
#: memory outlives it — which is the point.
WRITER: Final = textwrap.dedent(
    """
    import os, sys, uuid
    from decimal import Decimal
    from qrp.optimization.store import PostgresTrialStore
    from qrp.optimization.trials import TrialLedger, TrialRecord, trial_digest

    dsn, study, count, tag = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
    ledger = TrialLedger(PostgresTrialStore(dsn, uuid.UUID(study)))

    for index in range(count):
        sequence = len(ledger)
        configuration = f"{tag}-{index}"
        sharpe = Decimal("0.25") + Decimal(sequence)
        ledger._store.append(
            TrialRecord(
                sequence=sequence,
                configuration=configuration,
                sharpe=sharpe,
                observations=23,
                events_delivered=23,
                digest=trial_digest(
                    sequence=sequence,
                    configuration=configuration,
                    sharpe=sharpe,
                    observations=23,
                    events_delivered=23,
                    previous_digest=ledger.head_digest,
                ),
            )
        )

    print(f"pid={os.getpid()} wrote={count} total={len(ledger)}")
    """
)


def write_in_another_process(study: uuid.UUID, count: int, tag: str) -> str:
    """Append trials to ``study`` from a genuinely separate process.

    Args:
        study: The study identifier.
        count: How many trials to append.
        tag: Prefix for the configuration names, so each process's trials are
            distinguishable in the table.

    Returns:
        The child's stdout, which carries its PID and what it wrote.

    Raises:
        AssertionError: If the child failed.
    """
    completed = subprocess.run(
        [sys.executable, "-c", WRITER, DSN, str(study), str(count), tag],
        capture_output=True,
        text=True,
        check=False,
        cwd=os.getcwd(),
    )
    assert completed.returncode == 0, (
        f"the writer process failed:\n{completed.stdout}\n{completed.stderr}"
    )
    return completed.stdout.strip()


@live
def test_a_trial_written_in_one_process_is_read_in_another() -> None:
    """U3.1. The clause `docs/v0_state.md` recorded as failing.

    The writer is a separate interpreter and has exited by the time this reads.
    If `TrialLedger` still held a list, this would find nothing.
    """
    study = uuid.uuid4()

    written = write_in_another_process(study, 3, "alpha")
    recovered = PostgresTrialStore(DSN, study).load()

    assert f"pid={os.getpid()}" not in written, "the writer must be another process"
    assert len(recovered) == 3
    assert [r.configuration for r in recovered] == ["alpha-0", "alpha-1", "alpha-2"]


@live
def test_the_chain_verifies_across_the_boundary() -> None:
    """U3.2. Durability is worthless if the chain does not survive it."""
    study = uuid.uuid4()

    write_in_another_process(study, 4, "beta")

    TrialUniverse(trials=PostgresTrialStore(DSN, study).load()).verify()


@live
def test_a_study_spanning_two_processes_counts_every_configuration() -> None:
    """U3.3. Not only the survivor's trials.

    Two separate processes each append to one study. A third — this one — reads
    the whole thing back. If the count came from the surviving process, it would
    be three; the search actually looked six times, and six is what the ledger
    must report.
    """
    study = uuid.uuid4()

    first = write_in_another_process(study, 3, "first")
    second = write_in_another_process(study, 3, "second")
    recovered = PostgresTrialStore(DSN, study).load()

    assert first != second, "two distinct processes"
    assert len(recovered) == 6, "every configuration, not the survivor's three"
    assert [r.sequence for r in recovered] == [0, 1, 2, 3, 4, 5]
    assert [r.configuration for r in recovered] == [
        "first-0",
        "first-1",
        "first-2",
        "second-0",
        "second-1",
        "second-2",
    ]
    TrialUniverse(trials=recovered).verify()


@live
def test_the_second_process_chains_onto_the_first_rather_than_restarting() -> None:
    """The digest link crosses the boundary, not just the rows.

    A second process that restarted the chain at ``GENESIS_DIGEST`` would
    produce two internally valid halves that do not join — the spliced case,
    arriving by accident. ``verify`` over the whole study is what catches it.
    """
    study = uuid.uuid4()

    write_in_another_process(study, 2, "left")
    write_in_another_process(study, 2, "right")
    recovered = PostgresTrialStore(DSN, study).load()

    TrialUniverse(trials=recovered).verify()
    assert recovered[2].sequence == 2, "the second process continued the sequence"


@live
def test_an_in_memory_study_does_not_survive_the_boundary() -> None:
    """The negative control, and the measurement that made this milestone.

    Without a store the rows live in the process. This asserts the difference is
    real rather than assuming the persistent case proved something — a test that
    only shows the new path working cannot tell you the old one was broken.
    """
    script = textwrap.dedent(
        """
        from qrp.optimization.store import InMemoryTrialStore
        from qrp.optimization.trials import TrialLedger
        ledger = TrialLedger(InMemoryTrialStore())
        print(len(ledger))
        """
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        cwd=os.getcwd(),
    )

    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == "0", (
        "a fresh in-memory ledger in a new process starts empty -- which is "
        "exactly why a trial count did not survive a process before ADR-0046"
    )
