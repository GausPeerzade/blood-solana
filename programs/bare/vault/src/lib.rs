//! Holds lamports for an owner at the address `["vault", owner, bump]`. The contract is programs/blood/vault.
#![no_std]
use common::{ensure, error::ProgramError, require_address, require_owned_or_signed, slice, transfer, Context, ProgramResult, MARKER};

common::entrypoint!(process);

static NAME: [u8; 5] = *b"vault";

#[repr(C, packed)]
#[derive(Clone, Copy)]
struct Data {
    action: u8,
    bump: u8,
    lamports: u64,
}

#[inline(always)]
fn process(c: Context) -> ProgramResult {
    let [owner, vault, system] = c.accounts()?;
    // SAFETY: packed bytes and an integer.
    let data = unsafe { c.data::<Data>()? };
    ensure!(data.lamports != 0, ProgramError::InvalidArgument);
    ensure!(owner.signer != 0, ProgramError::MissingRequiredSignature);
    let program = c.program();
    let [name, who, bump] = [slice(&NAME), slice(&owner.address), slice(c.data.wrapping_add(1))];
    match data.action {
        0 => {
            // Nothing signs for the vault here, so the runtime must check that it can.
            require_address(vault, &[name, who, bump], program)?;
            transfer(system, owner, vault, data.lamports, &[])
        }
        1 => {
            let parts = [name, who, bump, slice(program), slice(&MARKER)];
            require_owned_or_signed(vault, &parts)?;
            transfer(system, vault, owner, data.lamports, &parts[..3])
        }
        _ => Err(ProgramError::InvalidInstructionData),
    }
}
