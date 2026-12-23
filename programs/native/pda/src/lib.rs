//! Derives the address `["vault", authority]` and compares it with the account it was given.
//!
//! Accounts: `[authority, derived address]`. Data: `0` finds the bump; `1, bump` checks a known one.
#![allow(unexpected_cfgs)]
use solana_program::{
    account_info::{next_account_info, AccountInfo},
    entrypoint,
    entrypoint::ProgramResult,
    program_error::ProgramError,
    pubkey::Pubkey,
};

entrypoint!(process);

fn process(program_id: &Pubkey, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    let accounts = &mut accounts.iter();
    let authority = next_account_info(accounts)?;
    let vault = next_account_info(accounts)?;
    let derived = match data {
        [0] => Pubkey::try_find_program_address(&[b"vault", authority.key.as_ref()], program_id).ok_or(ProgramError::InvalidSeeds)?.0,
        [1, bump] => Pubkey::create_program_address(&[b"vault", authority.key.as_ref(), &[*bump]], program_id).map_err(|_| ProgramError::InvalidSeeds)?,
        _ => return Err(ProgramError::InvalidInstructionData),
    };
    if *vault.key != derived {
        return Err(ProgramError::InvalidSeeds);
    }
    Ok(())
}
