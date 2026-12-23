//! Transfers SPL tokens with `TransferChecked`. The contract is programs/blood/token_checked.
#![no_std]
#![allow(unexpected_cfgs)]
use common::{ensure, require_token_program, token_transfer_checked};
use pinocchio::{error::ProgramError, no_allocator, nostd_panic_handler, program_entrypoint_with_r2, AccountView, Address, ProgramResult};

program_entrypoint_with_r2!(process);
no_allocator!();
nostd_panic_handler!();

#[inline(always)]
fn process(_: &Address, accounts: &mut [AccountView], data: &[u8]) -> ProgramResult {
    ensure!(accounts.len() >= 5, ProgramError::NotEnoughAccountKeys);
    let [from, mint, to, authority, token, ..] = accounts else { unreachable!() };
    ensure!(data.len() == 9, ProgramError::InvalidInstructionData);
    // SAFETY: the data is 9 bytes, and the loader aligns it.
    let (amount, decimals) = unsafe { (*data.as_ptr().cast::<u64>(), *data.as_ptr().add(8)) };
    ensure!(authority.is_signer(), ProgramError::MissingRequiredSignature);
    require_token_program(token)?;
    token_transfer_checked(token, from, mint, to, authority, amount, decimals, &[]);
    Ok(())
}
