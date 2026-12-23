//! An on-chain counter. Accounts: `[writable, owned by this program, exactly 8 bytes]`. Any
//! instruction adds one.
#![no_std]
#![allow(unexpected_cfgs)]
use common::{ensure, owner};
use pinocchio::{
    address::address_eq,
    entrypoint::{InstructionContext, MaybeAccount},
    error::ProgramError,
    lazy_program_entrypoint, no_allocator, nostd_panic_handler, ProgramResult,
};

lazy_program_entrypoint!(process);
no_allocator!();
nostd_panic_handler!();

#[inline(always)]
fn process(mut context: InstructionContext) -> ProgramResult {
    ensure!(context.remaining() != 0, ProgramError::NotEnoughAccountKeys);
    // SAFETY: there is an account, and the loader never marks the first one as a duplicate.
    let mut counter = unsafe {
        match context.next_account_unchecked() {
            MaybeAccount::Account(a) => a,
            MaybeAccount::Duplicated(_) => core::hint::unreachable_unchecked(),
        }
    };
    ensure!(counter.is_writable(), ProgramError::InvalidArgument);
    ensure!(address_eq(owner(&counter), context.program_id()), ProgramError::InvalidAccountOwner);
    ensure!(counter.data_len() == 8, ProgramError::InvalidAccountData);
    // SAFETY: the data is 8 bytes, aligned by the loader, and borrowed only here.
    let value = unsafe { &mut *counter.data_mut_ptr().cast::<u64>() };
    ensure!(*value != u64::MAX, ProgramError::ArithmeticOverflow);
    *value += 1;
    Ok(())
}
