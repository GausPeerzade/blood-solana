//! Holds lamports for an owner at the address `["vault", owner, bump]`.
//!
//! Accounts: `[owner (signer, writable), vault (writable), system program]`.
//! Data: `0, bump, lamports: u64` deposits; `1, bump, lamports: u64` withdraws. The amount must not be 0.
#![allow(unexpected_cfgs)]
use solana_program::{
    account_info::{next_account_info, AccountInfo},
    entrypoint,
    entrypoint::ProgramResult,
    program::{invoke, invoke_signed},
    program_error::ProgramError,
    pubkey::Pubkey,
};
use solana_system_interface::{instruction::transfer, program as system_program};

entrypoint!(process);

fn process(program_id: &Pubkey, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    let accounts = &mut accounts.iter();
    let owner = next_account_info(accounts)?;
    let vault = next_account_info(accounts)?;
    let system = next_account_info(accounts)?;
    let [action, bump, lamports @ ..] = data else { return Err(ProgramError::InvalidInstructionData) };
    let lamports = u64::from_le_bytes(lamports.try_into().map_err(|_| ProgramError::InvalidInstructionData)?);
    if lamports == 0 {
        return Err(ProgramError::InvalidArgument);
    }
    if !owner.is_signer {
        return Err(ProgramError::MissingRequiredSignature);
    }
    let seeds: &[&[u8]] = &[b"vault", owner.key.as_ref(), &[*bump]];
    let derived = Pubkey::create_program_address(seeds, program_id).map_err(|_| ProgramError::InvalidSeeds)?;
    if *vault.key != derived {
        return Err(ProgramError::InvalidSeeds);
    }
    if *action > 1 {
        return Err(ProgramError::InvalidInstructionData);
    }
    if !system_program::check_id(system.key) {
        return Err(ProgramError::IncorrectProgramId);
    }
    if *action == 0 {
        invoke(&transfer(owner.key, vault.key, lamports), &[owner.clone(), vault.clone(), system.clone()])
    } else {
        invoke_signed(&transfer(vault.key, owner.key, lamports), &[vault.clone(), owner.clone(), system.clone()], &[seeds])
    }
}
