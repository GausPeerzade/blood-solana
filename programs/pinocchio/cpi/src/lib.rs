//! Transfers lamports by calling the system program.
//!
//! Accounts: `[from (signer, writable), to (writable), system program]`. Data: `lamports: u64`.
#![no_std]
#![allow(unexpected_cfgs)]
use common::{ensure, transfer};
use pinocchio::{error::ProgramError, no_allocator, nostd_panic_handler, program_entrypoint_with_r2, AccountView, Address, ProgramResult};

program_entrypoint_with_r2!(process);
no_allocator!();
nostd_panic_handler!();

#[inline(always)]
fn process(_: &Address, accounts: &mut [AccountView], data: &[u8]) -> ProgramResult {
    ensure!(accounts.len() >= 3, ProgramError::NotEnoughAccountKeys);
    let [from, to, system, ..] = accounts else { unreachable!() };
    ensure!(data.len() == 8, ProgramError::InvalidInstructionData);
    // SAFETY: the data is 8 bytes, and the loader aligns it.
    let lamports = unsafe { *data.as_ptr().cast::<u64>() };
    ensure!(from.is_signer(), ProgramError::MissingRequiredSignature);
    transfer(system, from, to, lamports, &[])
}
