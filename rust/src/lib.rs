use pyo3::exceptions::PyRuntimeError;
use pyo3::exceptions::PyIOError;
use pyo3::prelude::*;
use std::fmt::Error;

pub mod engine;
pub mod len_filter;
use len_filter::filter_protein_ids_by_length_mmap;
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
#[pyo3(name = "filter_by_length")]
fn filter_by_length(
    index_file: &str,
    input_ids: Vec<u32>,
    target_min: u16,
    target_max: u16,
) -> PyResult<Vec<u32>> {
    // Call the core Rust logic
    match filter_protein_ids_by_length_mmap(index_file, &input_ids, target_min, target_max) {
        Ok(result) => Ok(result), // PyO3 automatically converts Vec<u32> into a Python List
        Err(e) => Err(PyIOError::new_err(e.to_string())),
    }
    .map_err(|_arg0: pyo3::PyErr| to_pyerr(Error.into()))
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

#[pyclass]
pub struct ProteinSearcher {
    inner: WildcardSearcher,
}

#[pymethods]
impl ProteinSearcher {
    #[new]
    fn new(index_root: &str) -> PyResult<Self> {
        let ws = WildcardSearcher::new(index_root).map_err(to_pyerr)?;
        Ok(Self { inner: ws })
    }

    #[pyo3(signature = (query, limit=None))]
    fn search(&self, py: Python<'_>, query: &str, limit: Option<usize>) -> PyResult<Vec<u64>> {
        py.allow_threads(|| self.inner.search(query, limit)).map_err(to_pyerr)
    }

    #[pyo3(signature = (query, limit=10))]
    fn search_ranked(&self, py: Python<'_>, query: &str, limit: usize) -> PyResult<Vec<(u64, f32)>> {
        py.allow_threads(|| self.inner.search_ranked(query, limit)).map_err(to_pyerr)
    }
}

#[pymodule]
fn protein_search(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<ProteinSearcher>()?;
    m.add_function(wrap_pyfunction!(search, m)?)?;
    m.add_function(wrap_pyfunction!(filter_by_length, m)?)?;
    m.add_function(wrap_pyfunction!(search_ranked, m)?)?;
    Ok(())
}
