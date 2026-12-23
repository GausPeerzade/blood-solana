//! Checked arithmetic in a loop, with the answer as return data. The contract is programs/blood/arithmetic.
#![no_std]
use common::{ensure, error::ProgramError, hint::cold_path, return_u64, Context, ProgramResult};

common::entrypoint!(process);

#[inline(always)]
fn process(c: Context) -> ProgramResult {
    // SAFETY: three integers.
    let [mut x, factor, rounds] = unsafe { c.data::<[u64; 3]>()? };
    ensure!(rounds <= 1000, ProgramError::InvalidArgument);
    for round in 0..rounds {
        let Some(product) = checked_mul(x % 1_000_003, factor) else { return Err(ProgramError::ArithmeticOverflow) };
        x = product.wrapping_add(round);
        ensure!(x >= product, ProgramError::ArithmeticOverflow);
    }
    return_u64(x);
    Ok(())
}

/// `u64::checked_mul`, which multiplies 128 bits wide in software here, unless two halves settle it.
#[inline(always)]
fn checked_mul(a: u64, b: u64) -> Option<u64> {
    if (a | b) >> 32 == 0 {
        return Some(a.wrapping_mul(b));
    }
    cold_path();
    a.checked_mul(b)
}
