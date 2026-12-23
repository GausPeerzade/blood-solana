//! Accrues interest on a lending reserve, then checks a loan against its collateral.
//!
//! Accounts: `[reserve (writable)]`. Data: `collateral: u64, debt shares: u64`.
//! Returns the debt in tokens, rounded up. `Custom(2)` means the loan is too large.
#![no_std]
#![allow(unexpected_cfgs)]
use common::{
    ensure,
    math::{mul_div, mul_div_by, mul_div_up_by, sum},
    owner, return_u64,
};
use pinocchio::{
    address::address_eq,
    entrypoint::{InstructionContext, MaybeAccount},
    error::ProgramError,
    lazy_program_entrypoint, no_allocator, nostd_panic_handler,
    sysvars::{clock::Clock, Sysvar},
    ProgramResult,
};

lazy_program_entrypoint!(process);
no_allocator!();
nostd_panic_handler!();

const ONE: u64 = 1_000_000_000;
const INDEX_ONE: u64 = 1_000_000_000_000;
const YEAR: u64 = 31_536_000;

/// Owned by this program.
#[repr(C)]
struct Reserve {
    available: u64,
    borrowed: u64,
    /// 1e12 is 1.
    index: u64,
    /// Unix seconds.
    updated: u64,
    /// Rates are a year's, with 1e9 as 100%.
    base: u64,
    slope_below: u64,
    slope_above: u64,
    kink: u64,
    loan_to_value: u64,
    /// 1e9 is one debt token.
    price: u64,
}

/// The yearly rate for a utilization: one slope up to the kink, another after.
#[inline(always)]
fn borrow_rate(utilization: u64, r: &Reserve) -> Result<u64, ProgramError> {
    ensure!(r.kink != 0 && r.kink < ONE && utilization <= ONE, ProgramError::InvalidAccountData);
    if utilization <= r.kink {
        sum(r.base, mul_div(r.slope_below, utilization, r.kink)?)
    } else {
        sum(sum(r.base, r.slope_below)?, mul_div(r.slope_above, utilization - r.kink, ONE - r.kink)?)
    }
}

#[inline(always)]
fn process(mut context: InstructionContext) -> ProgramResult {
    ensure!(context.remaining() != 0, ProgramError::NotEnoughAccountKeys);
    // SAFETY: there is an account, and the loader never marks the first one as a duplicate.
    let mut reserve = unsafe {
        match context.next_account_unchecked() {
            MaybeAccount::Account(a) => a,
            MaybeAccount::Duplicated(_) => core::hint::unreachable_unchecked(),
        }
    };
    let ix = context.instruction_data();
    ensure!(ix.len() == 16, ProgramError::InvalidInstructionData);
    // SAFETY: 16 bytes hold two `u64`s, and the loader aligns the first.
    let [collateral, shares] = unsafe { *ix.as_ptr().cast::<[u64; 2]>() };
    ensure!(reserve.is_writable(), ProgramError::InvalidArgument);
    ensure!(address_eq(owner(&reserve), context.program_id()), ProgramError::InvalidAccountOwner);
    ensure!(reserve.data_len() == size_of::<Reserve>(), ProgramError::InvalidAccountData);
    // SAFETY: ten `u64`s of that size, aligned by the loader, and borrowed only here.
    let state = unsafe { &mut *reserve.data_mut_ptr().cast::<Reserve>() };
    let now = Clock::get()?.unix_timestamp as u64;
    ensure!(now >= state.updated, ProgramError::InvalidAccountData);

    let elapsed = now - state.updated;
    if elapsed > 0 && state.borrowed > 0 {
        let utilization = mul_div(state.borrowed, ONE, sum(state.available, state.borrowed)?)?;
        let rate = borrow_rate(utilization, state)?;
        // Interest for the elapsed part of a year, with 1e12 as 100%, rounded up for the lenders.
        ensure!(rate <= u64::MAX / 1000, ProgramError::ArithmeticOverflow);
        let growth = mul_div_up_by::<YEAR>(rate * 1000, elapsed)?;
        state.borrowed = sum(state.borrowed, mul_div_up_by::<INDEX_ONE>(state.borrowed, growth)?)?;
        state.index = sum(state.index, mul_div_up_by::<INDEX_ONE>(state.index, growth)?)?;
    }
    // A zeroed reserve would make every debt 0.
    ensure!(state.index >= INDEX_ONE, ProgramError::InvalidAccountData);
    state.updated = now;

    let debt = mul_div_up_by::<INDEX_ONE>(shares, state.index)?;
    let value = mul_div_by::<ONE>(collateral, state.price)?;
    ensure!(debt <= mul_div_by::<ONE>(value, state.loan_to_value)?, ProgramError::Custom(2));
    return_u64(debt);
    Ok(())
}
