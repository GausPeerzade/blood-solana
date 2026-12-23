//! Accrues interest on a lending reserve, then checks a loan. The contract is programs/blood/lending.
#![no_std]
use common::{
    ensure,
    error::ProgramError,
    math::{mul_div, mul_div_by, mul_div_up_by, sum},
    return_u64, same, unix_time, Context, ProgramResult,
};

common::entrypoint!(process);

const ONE: u64 = 1_000_000_000;
const INDEX_ONE: u64 = 1_000_000_000_000;
const YEAR: u64 = 31_536_000;

/// Owned by this program.
#[repr(C)]
struct Reserve {
    available: u64,
    borrowed: u64,
    index: u64,
    updated: u64,
    base: u64,
    slope_below: u64,
    slope_above: u64,
    kink: u64,
    loan_to_value: u64,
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
fn process(c: Context) -> ProgramResult {
    ensure!(c.account_count() != 0, ProgramError::NotEnoughAccountKeys);
    let reserve = c.first();
    // SAFETY: integers.
    let [collateral, shares] = unsafe { c.data::<[u64; 2]>()? };
    ensure!(reserve.writable != 0, ProgramError::InvalidArgument);
    ensure!(same(&reserve.owner, c.program()), ProgramError::InvalidAccountOwner);
    ensure!(reserve.data_len == size_of::<Reserve>() as u64, ProgramError::InvalidAccountData);
    // SAFETY: ten integers of that size, aligned by the loader, and borrowed only here.
    let state = unsafe { &mut *reserve.data().cast::<Reserve>() };
    let now = unix_time()? as u64;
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
    ensure!(debt <= mul_div_by::<ONE>(value, state.loan_to_value)?, ProgramError::custom(2));
    return_u64(debt);
    Ok(())
}
