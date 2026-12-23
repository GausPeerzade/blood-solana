//! Checked arithmetic in a loop, with the answer as return data.
//!
//! Data: `start: u64, factor: u64, rounds: u64`, exactly 24 bytes, at most 1,000 rounds.
//! Each round is `x = (x % 1_000_003) * factor + round`, checked.
#![no_std]
#![allow(unexpected_cfgs)]
use common::{ensure, return_u64};
use pinocchio::{
    entrypoint::InstructionContext, error::ProgramError, hint::cold_path, lazy_program_entrypoint, no_allocator, nostd_panic_handler, ProgramResult,
};

lazy_program_entrypoint!(process);
no_allocator!();
nostd_panic_handler!();

#[inline(always)]
fn process(context: InstructionContext) -> ProgramResult {
    let data = context.instruction_data();
    ensure!(data.len() == 24, ProgramError::InvalidInstructionData);
    // SAFETY: 24 bytes hold three `u64`s, and the loader aligns the first.
    let [mut x, factor, rounds] = unsafe { *data.as_ptr().cast::<[u64; 3]>() };
    ensure!(rounds <= 1000, ProgramError::InvalidArgument);
    for round in 0..rounds {
        let product = checked_mul(x % 1_000_003, factor);
        ensure!(product.is_some(), ProgramError::ArithmeticOverflow);
        // SAFETY: checked above.
        let product = unsafe { product.unwrap_unchecked() };
        x = product.wrapping_add(round);
        ensure!(x >= product, ProgramError::ArithmeticOverflow);
    }
    return_u64(x);
    Ok(())
}

/// `u64::checked_mul`, which multiplies 128 bits wide in software here, some 40 units, unless two
/// halves settle it.
#[inline(always)]
fn checked_mul(a: u64, b: u64) -> Option<u64> {
    if cfg!(not(feature = "plain")) && (a | b) >> 32 == 0 {
        return Some(a.wrapping_mul(b));
    }
    cold_path();
    a.checked_mul(b)
}
