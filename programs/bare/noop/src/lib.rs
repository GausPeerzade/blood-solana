//! Does nothing: the floor for entry and exit cost.
#![no_std]
use common::{Context, ProgramResult};

common::entrypoint!(process);

#[inline(always)]
fn process(_: Context) -> ProgramResult {
    Ok(())
}
