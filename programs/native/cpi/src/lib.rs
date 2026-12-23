//! Transfers lamports by calling the system program.
//!
//! Accounts: `[from (signer, writable), to (writable), system program]`. Data: `lamports: u64`.
#![allow(unexpected_cfgs)]
use solana_program::{
    account_info::{next_account_info, AccountInfo},
    entrypoint,
    entrypoint::ProgramResult,
    program::invoke,
    program_error::ProgramError,
    pubkey::Pubkey,
};
use solana_system_interface::{instruction::transfer, program as system_program};

entrypoint!(process);

fn process(_: &Pubkey, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    let accounts = &mut accounts.iter();
    let from = next_account_info(accounts)?;
    let to = next_account_info(accounts)?;
    let system = next_account_info(accounts)?;
    let lamports = u64::from_le_bytes(data.try_into().map_err(|_| ProgramError::InvalidInstructionData)?);
    if !from.is_signer {
        return Err(ProgramError::MissingRequiredSignature);
    }
    if !system_program::check_id(system.key) {
        return Err(ProgramError::IncorrectProgramId);
    }
    invoke(&transfer(from.key, to.key, lamports), &[from.clone(), to.clone(), system.clone()])
}
