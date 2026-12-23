//! Checked arithmetic in a loop, with the answer as return data.
//!
//! Data: `start: u64, factor: u64, rounds: u64`, exactly 24 bytes, at most 1,000 rounds.
//! Each round is `x = (x % 1_000_003) * factor + round`, checked.
#![allow(unexpected_cfgs)]
use solana_program::{
    account_info::AccountInfo, entrypoint, entrypoint::ProgramResult, program::set_return_data, program_error::ProgramError, pubkey::Pubkey,
};

entrypoint!(process);

fn process(_: &Pubkey, _: &[AccountInfo], data: &[u8]) -> ProgramResult {
    if data.len() != 24 {
        return Err(ProgramError::InvalidInstructionData);
    }
    let field = |at: usize| u64::from_le_bytes(data[at..at + 8].try_into().unwrap());
    let (mut x, factor, rounds) = (field(0), field(8), field(16));
    if rounds > 1000 {
        return Err(ProgramError::InvalidArgument);
    }
    for round in 0..rounds {
        x = (x % 1_000_003).checked_mul(factor).and_then(|x| x.checked_add(round)).ok_or(ProgramError::ArithmeticOverflow)?;
    }
    set_return_data(&x.to_le_bytes());
    Ok(())
}
