//! Transfers SPL tokens with `TransferChecked`. The contract is programs/blood/token_checked.
#![allow(unexpected_cfgs)]
use solana_program::{
    account_info::{next_account_info, AccountInfo},
    entrypoint,
    entrypoint::ProgramResult,
    program::invoke,
    program_error::ProgramError,
    pubkey::Pubkey,
};
use spl_token_interface::instruction::transfer_checked;

entrypoint!(process);

fn process(_: &Pubkey, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    let accounts = &mut accounts.iter();
    let from = next_account_info(accounts)?;
    let mint = next_account_info(accounts)?;
    let to = next_account_info(accounts)?;
    let authority = next_account_info(accounts)?;
    let token = next_account_info(accounts)?;
    let data: [u8; 9] = data.try_into().map_err(|_| ProgramError::InvalidInstructionData)?;
    let amount = u64::from_le_bytes(data[..8].try_into().unwrap());
    if !authority.is_signer {
        return Err(ProgramError::MissingRequiredSignature);
    }
    // `transfer_checked` refuses any other token program.
    let instruction = transfer_checked(token.key, from.key, mint.key, to.key, authority.key, &[], amount, data[8])?;
    invoke(&instruction, &[from.clone(), mint.clone(), to.clone(), authority.clone(), token.clone()])
}
