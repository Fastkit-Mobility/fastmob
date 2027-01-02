//! Directed endpoint segments for network.match.
use fastmob_core::network::segment_search::{SegmentIndex, project_onto_segment};
use pyo3::prelude::*;

#[pyclass(frozen)]
pub struct EdgeIndex {
    segments: Vec<[f64; 4]>,
    index: SegmentIndex,
    radius: f64,
}

#[pymethods]
impl EdgeIndex {
    #[new]
    fn new(segments: Vec<[f64; 4]>, radius: f64) -> PyResult<Self> {
        let index = SegmentIndex::new(&segments, radius).ok_or_else(|| {
            pyo3::exceptions::PyValueError::new_err(
                "expected a finite radius and at most 2^32 - 1 segments",
            )
        })?;
        Ok(Self {
            segments,
            index,
            radius,
        })
    }
    fn query(&self, lat: f64, lng: f64) -> Vec<(usize, f64, f64)> {
        let mut found = Vec::new();
        self.index.candidates(lat, lng, &mut found);
        found
            .into_iter()
            .filter_map(|i| {
                let (fraction, distance) = project_onto_segment(&self.segments[i], lat, lng);
                (distance <= self.radius).then_some((i, fraction, distance))
            })
            .collect()
    }
}
