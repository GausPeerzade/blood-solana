//! An on-chain counter. Accounts: `[writable, owned by this program, exactly 8 bytes]`. Any
//! instruction adds one.
#![allow(unexpected_cfgs)]
use solana_program::{
    account_info::{next_account_info, AccountInfo},
    entrypoint,
    entrypoint::ProgramResult,
    program_error::ProgramError,
    pubkey::Pubkey,
};

entrypoint!(process);

fn process(program_id: &Pubkey, accounts: &[AccountInfo], _data: &[u8]) -> ProgramResult {
    let counter = next_account_info(&mut accounts.iter())?;
    if !counter.is_writable {
        return Err(ProgramError::InvalidArgument);
    }
    if counter.owner != program_id {
        return Err(ProgramError::InvalidAccountOwner);
    }
    let mut data = counter.try_borrow_mut_data()?;
    let bytes: [u8; 8] = (**data).try_into().map_err(|_| ProgramError::InvalidAccountData)?;
    let value = u64::from_le_bytes(bytes).checked_add(1).ok_or(ProgramError::ArithmeticOverflow)?;
    data.copy_from_slice(&value.to_le_bytes());
    Ok(())
}
