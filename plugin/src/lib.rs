use pyo3::prelude::*;

mod bridge;
mod conversion;
mod sensors;

#[pymodule]
fn _native(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_class::<bridge::Bridge>()
}
