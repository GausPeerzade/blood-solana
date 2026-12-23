//! Transfers SPL tokens with `TransferChecked`. The contract is programs/blood/token_checked.
#![no_std]
use common::{ensure, error::ProgramError, require_token_program, token_transfer_checked, Context, ProgramResult};

common::entrypoint!(process);

#[inline(always)]
fn process(c: Context) -> ProgramResult {
    let [from, mint, to, authority, token] = c.accounts()?;
    // SAFETY: bytes.
    let data = unsafe { c.data::<[u8; 9]>()? };
    let amount = u64::from_le_bytes([data[0], data[1], data[2], data[3], data[4], data[5], data[6], data[7]]);
    ensure!(authority.signer != 0, ProgramError::MissingRequiredSignature);
    require_token_program(token)?;
    token_transfer_checked(token, from, mint, to, authority, amount, data[8], &[]);
    Ok(())
}
