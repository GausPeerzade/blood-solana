//! Holds lamports for an owner at the address `["vault", owner, bump]`.
//!
//! Accounts: `[owner (signer, writable), vault (writable), system program]`.
//! Data: `0, bump, lamports: u64` deposits; `1, bump, lamports: u64` withdraws. The amount must not be 0.
#![no_std]
#![allow(unexpected_cfgs)]
use common::{ensure, require_address, transfer};
use pinocchio::{
    error::ProgramError, hint::cold_path, no_allocator, nostd_panic_handler, program_entrypoint_with_r2, AccountView, Address, ProgramResult,
};

program_entrypoint_with_r2!(process);
no_allocator!();
nostd_panic_handler!();

#[inline(always)]
fn process(program_id: &Address, accounts: &mut [AccountView], data: &[u8]) -> ProgramResult {
    ensure!(accounts.len() >= 3, ProgramError::NotEnoughAccountKeys);
    let [owner, vault, system, ..] = accounts else { unreachable!() };
    ensure!(data.len() == 10, ProgramError::InvalidInstructionData);
    // SAFETY: the data is 10 bytes.
    let lamports = unsafe { data.as_ptr().add(2).cast::<u64>().read_unaligned() };
    ensure!(lamports != 0, ProgramError::InvalidArgument);
    ensure!(owner.is_signer(), ProgramError::MissingRequiredSignature);
    let seeds: [&[u8]; 3] = [b"vault", owner.address().as_array(), &data[1..2]];
    require_address(vault, &seeds, program_id)?;
    match data[0] {
        0 => transfer(system, owner, vault, lamports, &[]),
        1 => transfer(system, vault, owner, lamports, &seeds),
        _ => {
            cold_path();
            Err(ProgramError::InvalidInstructionData)
        }
    }
}
