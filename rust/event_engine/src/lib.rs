//! Deterministic event engine driven by a single monotonic clock.
//!
//! ROADMAP.md P8.1a. This is the milestone that makes the platform's central
//! scientific claim **structural rather than tested**: `skill.md` §11 says the
//! defence against look-ahead is an event-driven architecture in which data
//! arrives as a time-stamped stream, *"making look-ahead structurally
//! impossible"*, and `architecture.md` §8.3 says the engine physically delivers
//! data in time order and **there is no API to peek forward**.
//!
//! # There is no forward peek
//!
//! Not guarded — absent. The exposed surface is an iterator and a clock:
//!
//! * [`EventEngine::submit`] pushes an event in.
//! * `__iter__` / `__next__` deliver the next event and advance the clock.
//! * [`EventEngine::now`] reports the clock.
//! * [`EventEngine::delivered`] counts what has **already** been delivered.
//!
//! There is no `peek`, no `remaining`, no `__len__`, no `is_empty`, no index.
//! **A count of what is still coming is information about the future**, even
//! without its contents, so exhaustion is signalled the only way that leaks
//! nothing: `__next__` raises `StopIteration` once there is nothing left, which
//! a caller learns by having already consumed everything.
//!
//! # One clock
//!
//! The engine owns event time. Nothing else advances it, and **nothing in this
//! crate reads a wall clock** — no `std::time`, no `SystemTime`, no `Instant`.
//! `tests/architecture/test_event_engine_surface.py` scans the crate for that
//! and would fail on a reintroduction.
//!
//! # The tie-break, which is where determinism dies
//!
//! Events sharing a timestamp need a **total order** or the engine is
//! non-deterministic. The order here is lexicographic over
//! `(event_ts, available_ts, kind, payload)` — **entirely content-derived, with
//! no reference to arrival order.**
//!
//! That choice is forced. Ordering ties by insertion sequence would be simpler
//! and is what a queue does by default, but it makes the output a function of
//! the order events happened to be submitted in. M6.1a's HRP was exactly that
//! defect: correct in isolation, wrong in aggregate, 0.61 absolute weight
//! divergence, and it passed every test that ran it alone. A content-derived
//! order means a shuffled submission of the same events replays identically.
//!
//! Two events identical in all four fields are interchangeable by construction,
//! so any order among them produces the same delivered stream.
//!
//! # Errors cross the boundary as typed Python exceptions
//!
//! `contributing.md` §7.3: a panic across the FFI boundary is a **process
//! risk**, not a test failure. Nothing here unwraps, expects or panics — the
//! workspace denies all three — and a rejected event surfaces as
//! `qrp.core.exceptions.LeakageError`, the platform's own type, rather than as a
//! generic `ValueError` a caller cannot distinguish.

#![deny(unsafe_code)]

use std::cmp::Ordering;
use std::collections::BinaryHeap;

use pyo3::exceptions::PyStopIteration;
use pyo3::prelude::*;
use pyo3::types::PyType;

/// Returns the version string recorded in this crate's `Cargo.toml`.
#[pyfunction]
fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

/// Builds the platform's `LeakageError` for a rejected event.
///
/// The exception type is imported from `qrp.core.exceptions` rather than
/// defined here, so a leak detected in Rust is the *same* type a leak detected
/// in Python raises. Two exception types for one condition is how a caller ends
/// up catching one and missing the other.
///
/// # Errors
///
/// Returns the import error if `qrp.core.exceptions` cannot be reached, rather
/// than silently degrading to a generic exception.
fn leakage_error(py: Python<'_>, message: String) -> PyErr {
    match py
        .import("qrp.core.exceptions")
        .and_then(|module| module.getattr("LeakageError"))
        .and_then(|attr| attr.cast_into::<PyType>().map_err(PyErr::from))
    {
        Ok(class) => PyErr::from_type(class, message),
        Err(error) => error,
    }
}

/// One event as it sits in the queue, ordered by content alone.
///
/// `Ord` here **is** the tie-break rule, and it deliberately carries no arrival
/// information: there is no insertion index in this struct to order by.
#[derive(Clone, Debug, PartialEq, Eq)]
struct QueuedEvent {
    /// When the event occurred, nanoseconds since the Unix epoch.
    event_ts: i64,
    /// When the platform could first have known it.
    available_ts: i64,
    /// A stable event name, e.g. `bar` or `quote`.
    kind: String,
    /// Opaque payload. The engine never interprets it; it transports it.
    payload: String,
}

impl Ord for QueuedEvent {
    /// Total order: `(event_ts, available_ts, kind, payload)`, lexicographic.
    fn cmp(&self, other: &Self) -> Ordering {
        self.event_ts
            .cmp(&other.event_ts)
            .then_with(|| self.available_ts.cmp(&other.available_ts))
            .then_with(|| self.kind.cmp(&other.kind))
            .then_with(|| self.payload.cmp(&other.payload))
    }
}

impl PartialOrd for QueuedEvent {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

/// `BinaryHeap` is a max-heap; the queue needs the *earliest* event first.
#[derive(Clone, Debug, PartialEq, Eq)]
struct EarliestFirst(QueuedEvent);

impl Ord for EarliestFirst {
    fn cmp(&self, other: &Self) -> Ordering {
        other.0.cmp(&self.0)
    }
}

impl PartialOrd for EarliestFirst {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

/// An event the engine has delivered. Frozen and read-only on the Python side.
#[pyclass(frozen, get_all, skip_from_py_object, module = "qrp._event_engine")]
#[derive(Clone, Debug)]
pub struct DeliveredEvent {
    /// When the event occurred, nanoseconds since the Unix epoch.
    pub event_ts: i64,
    /// When the platform could first have known it.
    pub available_ts: i64,
    /// The event's stable kind name.
    pub kind: String,
    /// The opaque payload, returned exactly as submitted.
    pub payload: String,
    /// Position in the **delivered** stream, from zero.
    ///
    /// Assigned on delivery rather than on submission, so it is an output of the
    /// engine's ordering and never an input to it. A sequence assigned at
    /// submission time would smuggle arrival order into the total order.
    pub delivery_sequence: u64,
}

#[pymethods]
impl DeliveredEvent {
    /// Returns the canonical byte-string used for determinism hashing.
    ///
    /// One field separator that cannot occur in a timestamp or a sequence, so
    /// two different events cannot collapse to one line. The caller hashes these
    /// on the Python side; adding a hash dependency to this crate to do it here
    /// would be a technology selection this milestone has no mandate for.
    fn canonical(&self) -> String {
        format!(
            "{}\u{1f}{}\u{1f}{}\u{1f}{}\u{1f}{}",
            self.delivery_sequence, self.event_ts, self.available_ts, self.kind, self.payload
        )
    }

    fn __repr__(&self) -> String {
        format!(
            "DeliveredEvent(delivery_sequence={}, event_ts={}, available_ts={}, kind={:?})",
            self.delivery_sequence, self.event_ts, self.available_ts, self.kind
        )
    }
}

/// The single-clock, ordered-delivery event engine.
///
/// See the module documentation for the guarantees. The short version: one
/// monotonic clock, a content-derived total order, no forward peek, and every
/// rejection loud.
#[pyclass(module = "qrp._event_engine")]
pub struct EventEngine {
    queue: BinaryHeap<EarliestFirst>,
    now: i64,
    delivered: u64,
    started: bool,
}

#[pymethods]
impl EventEngine {
    /// Creates an engine whose clock has not started.
    #[new]
    fn new() -> Self {
        Self {
            queue: BinaryHeap::new(),
            now: i64::MIN,
            delivered: 0,
            started: false,
        }
    }

    /// Submits one event to the queue.
    ///
    /// # Errors
    ///
    /// Raises `qrp.core.exceptions.LeakageError` when the event could not
    /// legitimately be delivered:
    ///
    /// * `available_ts > event_ts` — the event claims to have occurred before
    ///   the platform could have known it. `architecture.md` §8.3 rejects a
    ///   feature whose `available_ts` exceeds its `decision_ts`, and an event's
    ///   own timestamp *is* the decision time it would be acted on at.
    /// * `event_ts < now` — the clock has already passed this event. Delivering
    ///   it would run time backwards; queueing it silently would drop it.
    ///
    /// Both are **refused**, never filtered. A silent filter is indistinguishable
    /// from correct data and leaves nothing to audit.
    fn submit(
        &mut self,
        py: Python<'_>,
        event_ts: i64,
        available_ts: i64,
        kind: String,
        payload: String,
    ) -> PyResult<()> {
        if available_ts > event_ts {
            return Err(leakage_error(
                py,
                format!(
                    "event {kind:?} at event_ts={event_ts} carries \
                     available_ts={available_ts}, which is LATER. The platform could \
                     not have known this event when it occurred, so acting on it at \
                     event_ts would be look-ahead. architecture.md 8.3 rejects a \
                     feature whose available_ts exceeds its decision_ts; this is \
                     REJECTED at ingestion rather than filtered, because a silent \
                     filter is indistinguishable from correct data."
                ),
            ));
        }
        if self.started && event_ts < self.now {
            return Err(leakage_error(
                py,
                format!(
                    "event {kind:?} at event_ts={event_ts} was submitted after the \
                     clock reached {}. The engine's clock is monotonic and there is \
                     no way to deliver into the past. Queueing this event silently \
                     would drop it from the run without a record.",
                    self.now
                ),
            ));
        }
        self.queue.push(EarliestFirst(QueuedEvent {
            event_ts,
            available_ts,
            kind,
            payload,
        }));
        Ok(())
    }

    /// Returns the engine itself; the engine **is** the iterator.
    fn __iter__(slf: PyRef<'_, Self>) -> PyRef<'_, Self> {
        slf
    }

    /// Delivers the next event in time order and advances the clock.
    ///
    /// # Errors
    ///
    /// Raises `StopIteration` once the queue is drained. That is the only
    /// exhaustion signal, and deliberately so: a `remaining()` or `__len__`
    /// would tell a caller how much future there is, which is information about
    /// the future even without its contents.
    fn __next__(&mut self) -> PyResult<DeliveredEvent> {
        match self.queue.pop() {
            None => Err(PyStopIteration::new_err(())),
            Some(EarliestFirst(event)) => {
                self.now = event.event_ts;
                self.started = true;
                let delivered = DeliveredEvent {
                    event_ts: event.event_ts,
                    available_ts: event.available_ts,
                    kind: event.kind,
                    payload: event.payload,
                    delivery_sequence: self.delivered,
                };
                self.delivered += 1;
                Ok(delivered)
            }
        }
    }

    /// Returns the current event time in nanoseconds since the Unix epoch.
    ///
    /// # Errors
    ///
    /// Raises `LookupError` before the first delivery. There is no default
    /// "now": a clock that answers zero before it has started would let a caller
    /// compare against an instant the engine never occupied.
    fn now(&self) -> PyResult<i64> {
        if self.started {
            Ok(self.now)
        } else {
            Err(pyo3::exceptions::PyLookupError::new_err(
                "the engine's clock has not started: no event has been delivered \
                 yet, so there is no current event time. A default of zero would \
                 be an instant the engine never occupied.",
            ))
        }
    }

    /// Returns how many events have **already** been delivered.
    ///
    /// About the past, not the future. This is what a caller needs to report
    /// progress; the number still queued is deliberately unavailable.
    #[getter]
    fn delivered(&self) -> u64 {
        self.delivered
    }

    /// Reports whether the clock has started.
    #[getter]
    fn started(&self) -> bool {
        self.started
    }

    fn __repr__(&self) -> String {
        // Python spelling for the bool: a repr that reads `false` is a repr from
        // a different language, and this one is read by Python operators.
        let started = if self.started { "True" } else { "False" };
        format!(
            "EventEngine(delivered={}, started={started})",
            self.delivered
        )
    }
}

impl Default for EventEngine {
    fn default() -> Self {
        Self::new()
    }
}

/// Registers the engine with the Python interpreter.
///
/// # Errors
///
/// Returns a `PyErr` if a member cannot be added to the module.
#[pymodule]
fn _event_engine(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(version, module)?)?;
    module.add_class::<EventEngine>()?;
    module.add_class::<DeliveredEvent>()?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::{EarliestFirst, EventEngine, QueuedEvent};

    fn queued(event_ts: i64, available_ts: i64, kind: &str, payload: &str) -> QueuedEvent {
        QueuedEvent {
            event_ts,
            available_ts,
            kind: kind.to_owned(),
            payload: payload.to_owned(),
        }
    }

    #[test]
    fn version_matches_cargo_manifest() {
        assert_eq!(super::version(), env!("CARGO_PKG_VERSION"));
    }

    #[test]
    fn the_total_order_is_by_timestamp_first() {
        assert!(queued(1, 1, "z", "z") < queued(2, 0, "a", "a"));
    }

    #[test]
    fn ties_break_on_available_ts_then_kind_then_payload() {
        assert!(queued(1, 0, "b", "b") < queued(1, 1, "a", "a"));
        assert!(queued(1, 1, "a", "z") < queued(1, 1, "b", "a"));
        assert!(queued(1, 1, "a", "a") < queued(1, 1, "a", "b"));
    }

    #[test]
    fn the_total_order_carries_no_arrival_information() {
        // The struct has four fields and every one is content. There is nowhere
        // for an insertion index to live, which is what makes a shuffled
        // submission replay identically.
        let first = queued(5, 5, "bar", "AAA");
        let second = queued(5, 5, "bar", "AAA");
        assert_eq!(first.cmp(&second), std::cmp::Ordering::Equal);
    }

    #[test]
    fn the_heap_wrapper_inverts_the_order_so_earliest_pops_first() {
        assert!(EarliestFirst(queued(2, 0, "a", "a")) < EarliestFirst(queued(1, 0, "a", "a")));
    }

    #[test]
    fn a_fresh_engine_has_not_started() {
        let engine = EventEngine::new();
        assert!(!engine.started);
        assert_eq!(engine.delivered, 0);
    }

    #[test]
    fn default_matches_new() {
        assert_eq!(
            EventEngine::default().delivered,
            EventEngine::new().delivered
        );
    }
}
