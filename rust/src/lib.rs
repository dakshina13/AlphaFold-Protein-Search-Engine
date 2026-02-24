use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;

pub mod engine;
use engine::WildcardSearcher;

fn to_pyerr(e: anyhow::Error) -> PyErr {
    PyRuntimeError::new_err(e.to_string())
}

// GIL is released for the duration of the search via py.allow_threads().
// Without this, Python's GIL would be held the entire time the Rust code runs,
// serialising concurrent calls from ThreadPoolExecutor and eliminating any
// parallelism benefit when evaluating multiple queries or AST branches at once.
#[pyfunction]
#[pyo3(signature = (index_root, query, limit=None))]
fn search(py: Python<'_>, index_root: &str, query: &str, limit: Option<usize>) -> PyResult<Vec<u64>> {
    py.allow_threads(|| -> anyhow::Result<Vec<u64>> {
        let ws = WildcardSearcher::new(index_root)?;
        ws.search(query, limit)
    })
    .map_err(to_pyerr)
}

#[pyfunction]
#[pyo3(signature = (index_root, query, limit=10))]
fn search_ranked(py: Python<'_>, index_root: &str, query: &str, limit: usize) -> PyResult<Vec<(u64, f32)>> {
    py.allow_threads(|| -> anyhow::Result<Vec<(u64, f32)>> {
        let ws = WildcardSearcher::new(index_root)?;
        ws.search_ranked(query, limit)
    })
    .map_err(to_pyerr)
}

#[pymodule]
fn protein_search(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(search, m)?)?;
    m.add_function(wrap_pyfunction!(search_ranked, m)?)?;
    Ok(())
}
