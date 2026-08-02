//! Deterministic event engine driven by a single monotonic clock.
//!
//! PLACEHOLDER. ROADMAP.md P0 M0.1 contains zero business logic; this crate exists
//! only so that the maturin/PyO3 toolchain is proven to build from commit #1.
//! The real implementation is delivered by ROADMAP.md P8.1.

#![deny(unsafe_code)]

use pyo3::prelude::*;

/// Returns the version string recorded in this crate's `Cargo.toml`.
///
/// This is the trivial exported symbol that gives `maturin develop` something to
/// build and gives the CI wheel job something to import.
#[pyfunction]
fn version() -> &'static str {
    env!("CARGO_PKG_VERSION")
}

/// Registers the placeholder module with the Python interpreter.
///
/// # Errors
///
/// Returns a `PyErr` if the function cannot be added to the module.
#[pymodule]
fn _event_engine(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(version, module)?)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::version;

    #[test]
    fn version_matches_cargo_manifest() {
        assert_eq!(version(), env!("CARGO_PKG_VERSION"));
    }
}
