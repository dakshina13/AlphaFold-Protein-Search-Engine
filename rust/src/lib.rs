use pyo3::exceptions::PyRuntimeError;
//use pyo3::exceptions::PyIOError;
use pyo3::prelude::*;
//use std::fmt::Error;

pub mod engine;
// pub mod len_filter; // Deprecated: Length filtering is now handled internally by the engine
use engine::{WildcardSearcher, SearchFilters};

fn to_pyerr(e: anyhow::Error) -> PyErr {
    PyRuntimeError::new_err(e.to_string())
}

/// Helper function to marshal optional Python bounds into the Rust SearchFilters struct.
fn build_filters(
    min_id: Option<u64>,
    max_id: Option<u64>,
    min_len: Option<usize>,
    max_len: Option<usize>,
) -> SearchFilters {
    let doc_id_range = match (min_id, max_id) {
        (Some(min), Some(max)) => Some((min, max)),
        (Some(min), None) => Some((min, u64::MAX)),
        (None, Some(max)) => Some((0, max)),
        (None, None) => None,
    };

    let length_range = match (min_len, max_len) {
        (Some(min), Some(max)) => Some((min, max)),
        (Some(min), None) => Some((min, usize::MAX)),
        (None, Some(max)) => Some((0, max)),
        (None, None) => None,
    };

    SearchFilters {
        doc_id_range,
        length_range,
    }
}


// GIL is released for the duration of the search via py.allow_threads().
// Without this, Python's GIL would be held the entire time the Rust code runs,
// serialising concurrent calls from ThreadPoolExecutor and eliminating any
// parallelism benefit when evaluating multiple queries or AST branches at once.
// Standalone search function
#[pyfunction]
#[pyo3(signature = (index_root, query, limit=None, min_id=None, max_id=None, min_len=None, max_len=None))]
fn search(
    py: Python<'_>, 
    index_root: &str, 
    query: &str, 
    limit: Option<usize>,
    min_id: Option<u64>,
    max_id: Option<u64>,
    min_len: Option<usize>,
    max_len: Option<usize>,
) -> PyResult<Vec<u64>> {
    let filters = build_filters(min_id, max_id, min_len, max_len);
    
    py.allow_threads(|| -> anyhow::Result<Vec<u64>> {
        let ws = WildcardSearcher::new(index_root)?;
        ws.search(query, limit, &filters)
    })
    .map_err(to_pyerr)
}

// Standalone ranked search function
#[pyfunction]
#[pyo3(signature = (index_root, query, limit=10, min_id=None, max_id=None, min_len=None, max_len=None))]
fn search_ranked(
    py: Python<'_>, 
    index_root: &str, 
    query: &str, 
    limit: usize,
    min_id: Option<u64>,
    max_id: Option<u64>,
    min_len: Option<usize>,
    max_len: Option<usize>,
) -> PyResult<Vec<(u64, f32)>> {
    let filters = build_filters(min_id, max_id, min_len, max_len);

    py.allow_threads(|| -> anyhow::Result<Vec<(u64, f32)>> {
        let ws = WildcardSearcher::new(index_root)?;
        ws.search_ranked(query, limit, &filters)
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

    // Class search method
    #[pyo3(signature = (query, limit=None, min_id=None, max_id=None, min_len=None, max_len=None))]
    fn search(
        &self, 
        py: Python<'_>, 
        query: &str, 
        limit: Option<usize>,
        min_id: Option<u64>,
        max_id: Option<u64>,
        min_len: Option<usize>,
        max_len: Option<usize>,
    ) -> PyResult<Vec<u64>> {
        let filters = build_filters(min_id, max_id, min_len, max_len);
        py.allow_threads(|| self.inner.search(query, limit, &filters)).map_err(to_pyerr)
    }

    // Class ranked search method
    #[pyo3(signature = (query, limit=10, min_id=None, max_id=None, min_len=None, max_len=None))]
    fn search_ranked(
        &self, 
        py: Python<'_>, 
        query: &str, 
        limit: usize,
        min_id: Option<u64>,
        max_id: Option<u64>,
        min_len: Option<usize>,
        max_len: Option<usize>,
    ) -> PyResult<Vec<(u64, f32)>> {
        let filters = build_filters(min_id, max_id, min_len, max_len);
        py.allow_threads(|| self.inner.search_ranked(query, limit, &filters)).map_err(to_pyerr)
    }
}

#[pymodule]
fn protein_search(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<ProteinSearcher>()?;
    m.add_function(wrap_pyfunction!(search, m)?)?;
    m.add_function(wrap_pyfunction!(search_ranked, m)?)?;
    // filter_by_length has been removed from the module export
    Ok(())
}