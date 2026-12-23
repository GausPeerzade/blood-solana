//! Accrues interest on a lending reserve, then checks a loan against its collateral. The contract is
//! programs/blood/lending.
use anchor_lang::{prelude::*, ZeroCopy};

declare_id!("US517G5965aydkZ46HS38QLi7UQiSojurfbQfKCELFx");

const ONE: u64 = 1_000_000_000;
const INDEX_ONE: u64 = 1_000_000_000_000;
const YEAR: u64 = 31_536_000;

#[program]
pub mod lending {
    use super::*;

    /// Returns the debt in tokens, rounded up.
    #[instruction(discriminator = [])]
    pub fn check_loan(ctx: Context<CheckLoan>, collateral: u64, debt_shares: u64) -> Result<u64> {
        let reserve = &mut ctx.accounts.reserve.load_mut()?;
        reserve.accrue(Clock::get()?.unix_timestamp as u64)?;

        let debt = mul_div_up(debt_shares, reserve.index, INDEX_ONE)?;
        let value = mul_div(collateral, reserve.price, ONE)?;
        require!(debt <= mul_div(value, reserve.loan_to_value, ONE)?, LendingError::LoanTooLarge);
        Ok(debt)
    }
}

#[derive(Accounts)]
pub struct CheckLoan<'info> {
    #[account(
        mut,
        constraint = reserve.to_account_info().data_len() == size_of::<Reserve>() @ ProgramError::InvalidAccountData,
    )]
    pub reserve: AccountLoader<'info, Reserve>,
}

#[error_code(offset = 0)]
pub enum LendingError {
    #[msg("The loan is too large for its collateral")]
    LoanTooLarge = 2,
}

/// Rates, the kink and loan-to-value have 1e9 as 100%; the index has 1e12 as 1.
#[zero_copy]
pub struct Reserve {
    pub available: u64,
    pub borrowed: u64,
    pub index: u64,
    pub last_update: u64,
    pub base_rate: u64,
    pub slope_below: u64,
    pub slope_above: u64,
    pub kink: u64,
    pub loan_to_value: u64,
    pub price: u64,
}

impl Reserve {
    fn accrue(&mut self, now: u64) -> Result<()> {
        let elapsed = now.checked_sub(self.last_update).ok_or(ProgramError::InvalidAccountData)?;
        if elapsed > 0 && self.borrowed > 0 {
            let rate = self.borrow_rate()?;
            // Interest for the elapsed part of a year, with 1e12 as 100%, rounded up for the lenders.
            let growth = mul_div_up(rate.checked_mul(1000).ok_or(ProgramError::ArithmeticOverflow)?, elapsed, YEAR)?;
            self.borrowed = sum(self.borrowed, mul_div_up(self.borrowed, growth, INDEX_ONE)?)?;
            self.index = sum(self.index, mul_div_up(self.index, growth, INDEX_ONE)?)?;
        }
        // A zeroed reserve would make every debt 0.
        if self.index < INDEX_ONE {
            return Err(ProgramError::InvalidAccountData.into());
        }
        self.last_update = now;
        Ok(())
    }

    /// The yearly rate: one slope up to the kink, another after.
    fn borrow_rate(&self) -> Result<u64> {
        let utilization = mul_div(self.borrowed, ONE, sum(self.available, self.borrowed)?)?;
        if self.kink == 0 || self.kink >= ONE {
            return Err(ProgramError::InvalidAccountData.into());
        }
        if utilization <= self.kink {
            sum(self.base_rate, mul_div(self.slope_below, utilization, self.kink)?)
        } else {
            let above = mul_div(self.slope_above, utilization - self.kink, ONE - self.kink)?;
            sum(sum(self.base_rate, self.slope_below)?, above)
        }
    }
}

// `#[account(zero_copy)]` without its type tag, which reserves do not carry and the macro insists on.
impl ZeroCopy for Reserve {}

impl Discriminator for Reserve {
    const DISCRIMINATOR: &'static [u8] = &[];
}

impl Owner for Reserve {
    fn owner() -> Pubkey {
        crate::ID
    }
}

fn sum(a: u64, b: u64) -> Result<u64> {
    Ok(a.checked_add(b).ok_or(ProgramError::ArithmeticOverflow)?)
}

/// `floor(a * b / d)`, for a `d` that is not 0.
fn mul_div(a: u64, b: u64, d: u64) -> Result<u64> {
    let q = a as u128 * b as u128 / d as u128;
    Ok(u64::try_from(q).map_err(|_| ProgramError::ArithmeticOverflow)?)
}

/// `ceil(a * b / d)`, for a `d` that is not 0.
fn mul_div_up(a: u64, b: u64, d: u64) -> Result<u64> {
    let q = (a as u128 * b as u128).div_ceil(d as u128);
    Ok(u64::try_from(q).map_err(|_| ProgramError::ArithmeticOverflow)?)
}
