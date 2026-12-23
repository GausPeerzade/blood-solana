//! Transfers SPL tokens by calling the token program.
//!
//! Accounts: `[from (writable), to (writable), authority (signer), token program]`.
//! Data: `amount: u64`.
#![allow(unexpected_cfgs)]
use solana_program::{
    account_info::{next_account_info, AccountInfo},
    entrypoint,
    entrypoint::ProgramResult,
    program::invoke,
    program_error::ProgramError,
    pubkey::Pubkey,
};
use spl_token_interface::instruction::transfer;

entrypoint!(process);

fn process(_: &Pubkey, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    let accounts = &mut accounts.iter();
    let from = next_account_info(accounts)?;
    let to = next_account_info(accounts)?;
    let authority = next_account_info(accounts)?;
    let token = next_account_info(accounts)?;
    let amount = u64::from_le_bytes(data.try_into().map_err(|_| ProgramError::InvalidInstructionData)?);
    if !authority.is_signer {
        return Err(ProgramError::MissingRequiredSignature);
    }
    // `transfer` refuses any other token program.
    let instruction = transfer(token.key, from.key, to.key, authority.key, &[], amount)?;
    invoke(&instruction, &[from.clone(), to.clone(), authority.clone(), token.clone()])
}
