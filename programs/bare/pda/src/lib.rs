//! Derives the address `["vault", authority]`. The contract is programs/blood/pda.
#![no_std]
use common::{ensure, error::ProgramError, require_address, same, slice, syscalls, Address, Context, ProgramResult};
use core::mem::MaybeUninit;

common::entrypoint!(process);

static NAME: [u8; 5] = *b"vault";

#[inline(always)]
fn process(c: Context) -> ProgramResult {
    let [authority, vault] = c.accounts()?;
    let seeds = [slice(&NAME), slice(&authority.address)];
    // SAFETY: each byte is read only if the data is that long.
    let (len, tag, bump) = unsafe { (c.data_len(), c.data, c.data.add(1)) };
    if len == 1 && unsafe { *tag } == 0 {
        let mut derived = MaybeUninit::<Address>::uninit();
        let mut found = MaybeUninit::<u8>::uninit();
        // SAFETY: the seeds are live, and both outputs have room.
        let status = unsafe {
            syscalls::sol_try_find_program_address(seeds.as_ptr().cast(), 2, c.program().cast(), derived.as_mut_ptr().cast(), found.as_mut_ptr())
        };
        ensure!(status == 0 && same(&vault.address, derived.as_ptr()), ProgramError::InvalidSeeds);
        return Ok(());
    }
    ensure!(len == 2 && unsafe { *tag } == 1, ProgramError::InvalidInstructionData);
    require_address(vault, &[seeds[0], seeds[1], slice(bump)], c.program())
}
