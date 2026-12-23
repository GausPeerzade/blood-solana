//! Walks every account it is given, duplicates included, and returns a digest: the sum of lamports,
//! data lengths and flags, all wrapping.
#![no_std]
#![allow(unexpected_cfgs)]
use common::return_u64;
use pinocchio::{no_allocator, nostd_panic_handler, program_entrypoint_with_r2, AccountView, Address, ProgramResult};

program_entrypoint_with_r2!(process);
no_allocator!();
nostd_panic_handler!();

#[inline(always)]
fn process(_: &Address, accounts: &mut [AccountView], _: &[u8]) -> ProgramResult {
    let mut sum = 0u64;
    for a in accounts.iter() {
        // SAFETY: the pointer is the loader's account header, and nothing writes it. The loader
        // stores each flag as 0 or 1, so they add up without a branch.
        let header = unsafe { &*a.account_ptr() };
        sum = sum
            .wrapping_add(header.lamports)
            .wrapping_add(header.data_len)
            .wrapping_add(u64::from(header.is_signer))
            .wrapping_add(u64::from(header.is_writable) * 2);
    }
    return_u64(sum);
    Ok(())
}
