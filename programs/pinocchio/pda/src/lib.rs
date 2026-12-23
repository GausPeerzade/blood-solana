//! Derives the address `["vault", authority]` and compares it with the account it was given.
//!
//! Accounts: `[authority, derived address]`. Data: `0` finds the bump; `1, bump` checks a known one.
#![no_std]
#![allow(unexpected_cfgs)]
use common::{ensure, require_address};
use core::mem::MaybeUninit;
use pinocchio::{
    address::address_eq, error::ProgramError, hint::cold_path, no_allocator, nostd_panic_handler, program_entrypoint_with_r2, AccountView, Address,
    ProgramResult,
};

program_entrypoint_with_r2!(process);
no_allocator!();
nostd_panic_handler!();

#[inline(always)]
fn process(program_id: &Address, accounts: &mut [AccountView], data: &[u8]) -> ProgramResult {
    ensure!(accounts.len() >= 2, ProgramError::NotEnoughAccountKeys);
    let [authority, vault, ..] = accounts else { unreachable!() };
    let authority = authority.address().as_array();
    match data {
        [0] => find(vault, &[b"vault", authority], program_id),
        [1, bump] => require_address(vault, &[b"vault", authority, core::slice::from_ref(bump)], program_id),
        _ => {
            cold_path();
            Err(ProgramError::InvalidInstructionData)
        }
    }
}

/// Fails unless `account` is the address `seeds` give with the largest bump that gives one.
#[inline(always)]
fn find<const N: usize>(account: &AccountView, seeds: &[&[u8]; N], program_id: &Address) -> ProgramResult {
    let mut derived = MaybeUninit::<Address>::uninit();
    let mut bump = MaybeUninit::<u8>::uninit();
    // SAFETY: a Rust slice has the layout the runtime reads, and both outputs have room.
    #[cfg(any(target_os = "solana", target_arch = "bpf"))]
    let status = unsafe {
        pinocchio::syscalls::sol_try_find_program_address(
            seeds.as_ptr().cast(),
            N as u64,
            (program_id as *const Address).cast(),
            derived.as_mut_ptr().cast(),
            bump.as_mut_ptr(),
        )
    };
    #[cfg(not(any(target_os = "solana", target_arch = "bpf")))]
    let status = (seeds, program_id, bump.as_mut_ptr(), derived.as_mut_ptr(), 1).4;
    ensure!(status == 0, ProgramError::InvalidSeeds);
    // SAFETY: the syscall succeeded, so it wrote the address.
    ensure!(address_eq(account.address(), unsafe { derived.assume_init_ref() }), ProgramError::InvalidSeeds);
    Ok(())
}
