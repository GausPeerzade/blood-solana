//! Does nothing: the floor for entry and exit cost.
#![no_std]
#![allow(unexpected_cfgs)]
use pinocchio::{entrypoint::InstructionContext, lazy_program_entrypoint, no_allocator, nostd_panic_handler, ProgramResult};

lazy_program_entrypoint!(process);
no_allocator!();
nostd_panic_handler!();

#[inline(always)]
fn process(_: InstructionContext) -> ProgramResult {
    Ok(())
}
