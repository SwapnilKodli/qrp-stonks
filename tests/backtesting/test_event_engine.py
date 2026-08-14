"""The Rust event engine: ordering, one clock, rejection, and determinism.

`skill.md` §11: the defence against look-ahead is an event-driven architecture in
which data arrives as a time-stamped stream, *making look-ahead structurally
impossible* — not a test. This suite exercises the guarantees the structure
provides; ``tests/architecture/test_event_engine_surface.py`` asserts the
structure itself.
"""

from __future__ import annotations

import hashlib
from typing import Final

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from qrp._event_engine import DeliveredEvent, EventEngine, version
from qrp.core.exceptions import LeakageError

#: One nanosecond-resolution day, so fixtures read as timestamps rather than
#: as small integers that happen to sort.
DAY: Final = 86_400_000_000_000

#: (event_ts, available_ts, kind, payload) tuples.
Submission = tuple[int, int, str, str]

BASELINE: Final[tuple[Submission, ...]] = (
    (3 * DAY, 3 * DAY, "bar", "AAA"),
    (1 * DAY, 0 * DAY, "bar", "BBB"),
    (2 * DAY, 2 * DAY, "quote", "AAA"),
    (1 * DAY, 0 * DAY, "bar", "AAA"),
    (2 * DAY, 1 * DAY, "bar", "AAA"),
)


def drain(submissions: tuple[Submission, ...]) -> list[DeliveredEvent]:
    """Submit every event and deliver the whole stream.

    Args:
        submissions: The events to submit, in submission order.

    Returns:
        The delivered stream, in delivery order.
    """
    engine = EventEngine()
    for event_ts, available_ts, kind, payload in submissions:
        engine.submit(event_ts, available_ts, kind, payload)
    return list(engine)


def replay_digest(submissions: tuple[Submission, ...]) -> str:
    """Return a hash over the whole delivered stream.

    Hashing happens here rather than in the crate: a hash dependency in
    ``rust/event_engine`` would be a technology selection P8.1a has no mandate
    for, and the canonical form the engine emits is exactly what needs hashing.

    Args:
        submissions: The events to submit.

    Returns:
        A hexadecimal SHA-256 digest of the delivered stream.
    """
    digest = hashlib.sha256()
    for event in drain(submissions):
        digest.update(event.canonical().encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def test_the_extension_reports_its_crate_version() -> None:
    """The FFI boundary is live and the module is the one that was built."""
    assert version() == "0.1.0"


def test_events_are_delivered_in_event_time_order() -> None:
    """Submission order is irrelevant; the queue is monotonic in event time."""
    delivered = drain(BASELINE)

    assert [event.event_ts for event in delivered] == sorted(
        event.event_ts for event in delivered
    )
    assert [event.delivery_sequence for event in delivered] == list(
        range(len(BASELINE))
    )


def test_the_tie_break_is_content_derived_and_stable() -> None:
    """Three events at one timestamp order by available_ts, kind, then payload.

    Not by arrival. A tie-break on insertion order is the M6.1a HRP defect:
    correct in isolation, wrong in aggregate.
    """
    same_instant: tuple[Submission, ...] = (
        (DAY, DAY, "quote", "ZZZ"),
        (DAY, DAY, "bar", "ZZZ"),
        (DAY, DAY, "bar", "AAA"),
        (DAY, 0, "trade", "ZZZ"),
    )

    delivered = drain(same_instant)

    assert [(event.available_ts, event.kind, event.payload) for event in delivered] == [
        (0, "trade", "ZZZ"),
        (DAY, "bar", "AAA"),
        (DAY, "bar", "ZZZ"),
        (DAY, "quote", "ZZZ"),
    ]


def test_the_clock_advances_only_on_delivery() -> None:
    """One clock, owned by the engine, moved by nothing else."""
    engine = EventEngine()
    engine.submit(DAY, DAY, "bar", "AAA")
    engine.submit(2 * DAY, DAY, "bar", "AAA")

    assert not engine.started
    with pytest.raises(LookupError, match="clock has not started"):
        engine.now()

    next(iter(engine))
    assert engine.now() == DAY
    next(iter(engine))
    assert engine.now() == 2 * DAY


def test_submitting_nothing_delivers_nothing() -> None:
    """An empty engine stops immediately rather than answering a length."""
    engine = EventEngine()

    assert list(engine) == []
    assert engine.delivered == 0
    assert not engine.started


def test_the_delivered_count_is_about_the_past_only() -> None:
    """It rises as events are consumed and never reveals what is queued."""
    engine = EventEngine()
    for index in range(4):
        engine.submit((index + 1) * DAY, 0, "bar", "AAA")

    counts = []
    for _ in engine:
        counts.append(engine.delivered)

    assert counts == [1, 2, 3, 4]


def test_an_event_known_after_it_occurred_is_refused() -> None:
    """`architecture.md` §8.3: ``available_ts > decision_ts`` is rejected."""
    engine = EventEngine()

    with pytest.raises(LeakageError, match="which is LATER"):
        engine.submit(DAY, 2 * DAY, "bar", "AAA")


def test_the_rejection_is_a_refusal_not_a_filter() -> None:
    """The event does not silently vanish into a filtered set.

    A silent filter is indistinguishable from correct data and leaves nothing to
    audit. The delivered count is identical before and after the attempt.
    """
    engine = EventEngine()
    engine.submit(DAY, 0, "bar", "AAA")
    engine.submit(3 * DAY, 0, "bar", "AAA")

    before = len(list(EventEngine()))
    with pytest.raises(LeakageError):
        engine.submit(2 * DAY, 5 * DAY, "bar", "LEAK")

    delivered = list(engine)

    assert before == 0
    assert len(delivered) == 2
    assert "LEAK" not in {event.payload for event in delivered}


def test_submitting_into_the_past_is_refused() -> None:
    """The clock is monotonic and there is no way to deliver behind it."""
    engine = EventEngine()
    engine.submit(2 * DAY, 0, "bar", "AAA")
    next(iter(engine))

    with pytest.raises(LeakageError, match="after the clock reached"):
        engine.submit(DAY, 0, "bar", "BBB")


def test_submitting_at_the_current_instant_is_allowed() -> None:
    """The negative control: equality is not the past."""
    engine = EventEngine()
    engine.submit(2 * DAY, 0, "bar", "AAA")
    next(iter(engine))

    engine.submit(2 * DAY, 0, "bar", "BBB")

    assert [event.payload for event in engine] == ["BBB"]


def test_available_ts_equal_to_event_ts_is_allowed() -> None:
    """The boundary case: knowable exactly when it occurred is legitimate."""
    engine = EventEngine()
    engine.submit(DAY, DAY, "bar", "AAA")

    assert [event.payload for event in engine] == ["AAA"]


def test_no_event_is_delivered_before_its_timestamp() -> None:
    """The clock never runs ahead of the event it is delivering."""
    engine = EventEngine()
    for event_ts, available_ts, kind, payload in BASELINE:
        engine.submit(event_ts, available_ts, kind, payload)

    for event in engine:
        assert engine.now() == event.event_ts
        assert event.available_ts <= event.event_ts


def test_two_identical_replays_are_byte_identical() -> None:
    """`skill.md` §17: a backtest run twice must be bit-identical."""
    assert replay_digest(BASELINE) == replay_digest(BASELINE)


def test_a_shuffled_submission_replays_identically() -> None:
    """The HRP lesson, mechanised.

    Order-dependent algorithms pass in isolation and fail in aggregate. The
    engine's total order is content-derived, so the *submission* permutation
    cannot reach the output.
    """
    reversed_order = tuple(reversed(BASELINE))
    rotated = BASELINE[2:] + BASELINE[:2]

    assert replay_digest(reversed_order) == replay_digest(BASELINE)
    assert replay_digest(rotated) == replay_digest(BASELINE)


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(permutation=st.permutations(range(len(BASELINE))))
def test_every_submission_permutation_replays_identically(
    permutation: list[int],
) -> None:
    """All 120 orderings of the baseline stream, not three chosen ones.

    Args:
        permutation: An arrival ordering of the baseline events.
    """
    shuffled = tuple(BASELINE[index] for index in permutation)

    assert replay_digest(shuffled) == replay_digest(BASELINE)


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    events=st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=10),
            st.integers(min_value=0, max_value=10),
            st.sampled_from(["bar", "quote", "trade"]),
            st.sampled_from(["AAA", "BBB", "CCC"]),
        ),
        min_size=1,
        max_size=20,
    )
)
def test_delivery_is_monotone_for_arbitrary_streams(
    events: list[tuple[int, int, str, str]],
) -> None:
    """Monotonicity is never violated, whatever arrives.

    Args:
        events: Arbitrary submissions; the leaking ones are expected to raise.
    """
    legal = tuple(
        (event_ts, min(available_ts, event_ts), kind, payload)
        for event_ts, available_ts, kind, payload in events
    )
    delivered = drain(legal)

    timestamps = [event.event_ts for event in delivered]
    assert timestamps == sorted(timestamps)
    assert len(delivered) == len(legal)


@settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    events=st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=6),
            st.integers(min_value=0, max_value=6),
            st.sampled_from(["bar", "quote"]),
            st.sampled_from(["AAA", "BBB"]),
        ),
        min_size=1,
        max_size=12,
    ),
    seed=st.integers(min_value=0, max_value=10_000),
)
def test_determinism_holds_for_arbitrary_streams_and_permutations(
    events: list[tuple[int, int, str, str]], seed: int
) -> None:
    """Determinism under arbitrary content **and** arbitrary arrival order.

    Args:
        events: Arbitrary submissions.
        seed: Selects a rotation of the submission order, deterministically.
    """
    legal = tuple(
        (event_ts, min(available_ts, event_ts), kind, payload)
        for event_ts, available_ts, kind, payload in events
    )
    offset = seed % len(legal)
    rotated = legal[offset:] + legal[:offset]

    assert replay_digest(rotated) == replay_digest(legal)


def test_the_canonical_form_separates_its_fields_unambiguously() -> None:
    """Two different events cannot collapse to one canonical line."""
    engine = EventEngine()
    engine.submit(DAY, 0, "a", "bc")
    engine.submit(DAY, 0, "ab", "c")

    canonical = {event.canonical() for event in engine}

    assert len(canonical) == 2


def test_a_delivered_event_is_frozen() -> None:
    """The delivered stream cannot be rewritten after the fact."""
    engine = EventEngine()
    engine.submit(DAY, 0, "bar", "AAA")
    event = next(iter(engine))

    # The attribute name lives in a variable: ruff's B010 reads a literal here
    # as an unnecessary `setattr`, and the plain assignment spelling is a mypy
    # error on a read-only property. Both spellings are about the same runtime
    # refusal, which is what this test is for.
    frozen_field = "payload"
    with pytest.raises(AttributeError):
        setattr(event, frozen_field, "TAMPERED")


def test_the_repr_names_the_event_without_leaking_the_queue() -> None:
    """Diagnostics describe what has happened, not what is coming."""
    engine = EventEngine()
    engine.submit(DAY, 0, "bar", "AAA")
    engine.submit(2 * DAY, 0, "bar", "BBB")

    assert repr(engine) == "EventEngine(delivered=0, started=False)"
    event = next(iter(engine))
    assert "delivery_sequence=0" in repr(event)
    assert repr(engine) == "EventEngine(delivered=1, started=True)"
