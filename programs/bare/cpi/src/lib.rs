//! Transfers lamports by calling the system program. The contract is programs/blood/cpi.
#![no_std]
use common::{ensure, error::ProgramError, transfer, Context, ProgramResult};

common::entrypoint!(process);

#[inline(always)]
fn process(c: Context) -> ProgramResult {
    let [from, to, system] = c.accounts()?;
    // SAFETY: an integer.
    let lamports = unsafe { c.data::<u64>()? };
    ensure!(from.signer != 0, ProgramError::MissingRequiredSignature);
    transfer(system, from, to, lamports, &[])
}
