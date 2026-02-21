use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;

pub mod engine;
use engine::WildcardSearcher;

fn to_pyerr(e: anyhow::Error) -> PyErr {
    PyRuntimeError::new_err(e.to_string())
}

#[pyfunction]
fn search(py: Python<'_>, index_root: &str, query: &str) -> PyResult<Vec<u64>> {
    py.allow_threads(|| -> anyhow::Result<Vec<u64>> {
        let ws = WildcardSearcher::new(index_root)?;
        ws.search(query, None)
    })
    .map_err(to_pyerr)
}

#[pymodule]
fn protein_search(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(search, m)?)?;
    Ok(())
}
