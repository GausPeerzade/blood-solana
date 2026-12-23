//! Transfers SPL tokens by calling the token program. The contract is programs/blood/token.
#![no_std]
use common::{ensure, error::ProgramError, require_token_program, token_transfer, Context, ProgramResult};

common::entrypoint!(process);

#[inline(always)]
fn process(c: Context) -> ProgramResult {
    let [from, to, authority, token] = c.accounts()?;
    // SAFETY: an integer.
    let amount = unsafe { c.data::<u64>()? };
    ensure!(authority.signer != 0, ProgramError::MissingRequiredSignature);
    require_token_program(token)?;
    token_transfer(token, from, to, authority, amount, &[]);
    Ok(())
}
