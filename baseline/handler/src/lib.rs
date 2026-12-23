//! The counter with Rust account handling and a replaceable scalar step.
#![no_std]
#![allow(unexpected_cfgs)]
use pinocchio::{error::ProgramError, no_allocator, nostd_panic_handler, program_entrypoint, AccountView, Address, ProgramResult};

program_entrypoint!(process);
no_allocator!();
nostd_panic_handler!();

#[cfg(feature = "inline")]
#[inline(always)]
fn counter_next(value: u64, delta: u64) -> u64 {
    value.wrapping_add(delta)
}

#[cfg(not(feature = "inline"))]
fn counter_next(value: u64, delta: u64) -> u64 {
    extern "C" {
        fn counter_next(value: u64, delta: u64) -> u64;
    }
    unsafe { counter_next(value, delta) }
}

fn process(program_id: &Address, accounts: &mut [AccountView], _data: &[u8]) -> ProgramResult {
    let [counter, ..] = accounts else { return Err(ProgramError::NotEnoughAccountKeys) };
    if !counter.is_writable() {
        return Err(ProgramError::InvalidArgument);
    }
    if !counter.owned_by(program_id) {
        return Err(ProgramError::InvalidAccountOwner);
    }
    let mut data = counter.try_borrow_mut()?;
    let bytes: &mut [u8; 8] = (&mut *data).try_into().map_err(|_| ProgramError::InvalidAccountData)?;
    let value = u64::from_le_bytes(*bytes);
    if value == u64::MAX {
        return Err(ProgramError::ArithmeticOverflow);
    }
    *bytes = counter_next(value, 1).to_le_bytes();
    Ok(())
}
