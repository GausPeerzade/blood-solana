//! An on-chain counter. The contract is programs/blood/counter.
#![no_std]
use common::{ensure, error::ProgramError, same, Context, ProgramResult};

common::entrypoint!(process);

#[inline(always)]
fn process(c: Context) -> ProgramResult {
    ensure!(c.account_count() != 0, ProgramError::NotEnoughAccountKeys);
    let counter = c.first();
    ensure!(counter.writable != 0, ProgramError::InvalidArgument);
    ensure!(same(&counter.owner, c.program()), ProgramError::InvalidAccountOwner);
    ensure!(counter.data_len == 8, ProgramError::InvalidAccountData);
    // SAFETY: the data is 8 bytes, aligned by the loader, and borrowed only here.
    let value = unsafe { &mut *counter.data().cast::<u64>() };
    ensure!(*value != u64::MAX, ProgramError::ArithmeticOverflow);
    *value += 1;
    Ok(())
}
