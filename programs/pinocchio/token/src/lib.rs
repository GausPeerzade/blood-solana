//! Transfers SPL tokens by calling the token program.
//!
//! Accounts: `[from (writable), to (writable), authority (signer), token program]`.
//! Data: `amount: u64`.
#![no_std]
#![allow(unexpected_cfgs)]
use common::{ensure, require_token_program, token_transfer};
use pinocchio::{error::ProgramError, no_allocator, nostd_panic_handler, program_entrypoint_with_r2, AccountView, Address, ProgramResult};

program_entrypoint_with_r2!(process);
no_allocator!();
nostd_panic_handler!();

#[inline(always)]
fn process(_: &Address, accounts: &mut [AccountView], data: &[u8]) -> ProgramResult {
    ensure!(accounts.len() >= 4, ProgramError::NotEnoughAccountKeys);
    let [from, to, authority, token, ..] = accounts else { unreachable!() };
    ensure!(data.len() == 8, ProgramError::InvalidInstructionData);
    // SAFETY: the data is 8 bytes, and the loader aligns it.
    let amount = unsafe { *data.as_ptr().cast::<u64>() };
    ensure!(authority.is_signer(), ProgramError::MissingRequiredSignature);
    require_token_program(token)?;
    token_transfer(token, from, to, authority, amount, &[]);
    Ok(())
}
