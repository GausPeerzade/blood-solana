//! Accrues interest on a lending reserve, then checks a loan against its collateral.
//!
//! Reserve state, 80 bytes, owned by this program, all `u64`: `available, borrowed, index (1e12 = 1),
//! last update (unix seconds), base rate, slope below the kink, slope above it, kink (all 1e9 = 100%
//! a year), loan-to-value (1e9), collateral price (1e9 = 1 debt token)`.
//!
//! Accounts: `[reserve (writable)]`. Data: `collateral: u64, debt shares: u64`.
//! Returns the debt in tokens, rounded up. `Custom(2)` means the loan is too large.
#![allow(unexpected_cfgs)]
use solana_program::{
    account_info::{next_account_info, AccountInfo},
    clock::Clock,
    entrypoint,
    entrypoint::ProgramResult,
    program::set_return_data,
    program_error::ProgramError,
    pubkey::Pubkey,
    sysvar::Sysvar,
};

entrypoint!(process);

const ONE: u64 = 1_000_000_000;
const INDEX_ONE: u64 = 1_000_000_000_000;
const YEAR: u64 = 31_536_000;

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

impl Reserve {
    const LEN: usize = 80;

    fn unpack(data: &[u8]) -> Result<Self, ProgramError> {
        if data.len() != Self::LEN {
            return Err(ProgramError::InvalidAccountData);
        }
        let field = |i: usize| u64::from_le_bytes(data[8 * i..8 * i + 8].try_into().unwrap());
        Ok(Self {
            available: field(0),
            borrowed: field(1),
            index: field(2),
            updated: field(3),
            base: field(4),
            slope_below: field(5),
            slope_above: field(6),
            kink: field(7),
            loan_to_value: field(8),
            price: field(9),
        })
    }

    /// Writes back the fields that change.
    fn pack(&self, data: &mut [u8]) {
        data[8..16].copy_from_slice(&self.borrowed.to_le_bytes());
        data[16..24].copy_from_slice(&self.index.to_le_bytes());
        data[24..32].copy_from_slice(&self.updated.to_le_bytes());
    }

    /// The yearly rate for a utilization, both with 1e9 as 100%: one slope up to the kink, another after.
    fn borrow_rate(&self, utilization: u64) -> Result<u64, ProgramError> {
        if self.kink == 0 || self.kink >= ONE || utilization > ONE {
            return Err(ProgramError::InvalidAccountData);
        }
        if utilization <= self.kink {
            sum(self.base, mul_div(self.slope_below, utilization, self.kink)?)
        } else {
            sum(sum(self.base, self.slope_below)?, mul_div(self.slope_above, utilization - self.kink, ONE - self.kink)?)
        }
    }
}

fn sum(a: u64, b: u64) -> Result<u64, ProgramError> {
    a.checked_add(b).ok_or(ProgramError::ArithmeticOverflow)
}

/// `floor(a * b / d)`, or an error when `d` is 0 or the answer does not fit.
fn mul_div(a: u64, b: u64, d: u64) -> Result<u64, ProgramError> {
    (u128::from(a) * u128::from(b)).checked_div(u128::from(d)).and_then(|q| u64::try_from(q).ok()).ok_or(ProgramError::ArithmeticOverflow)
}

/// `ceil(a * b / d)` for a constant `d`: rounding must favour the program.
fn mul_div_up(a: u64, b: u64, d: u64) -> Result<u64, ProgramError> {
    u64::try_from((u128::from(a) * u128::from(b)).div_ceil(u128::from(d))).map_err(|_| ProgramError::ArithmeticOverflow)
}

fn process(program_id: &Pubkey, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    let reserve = next_account_info(&mut accounts.iter())?;
    if data.len() != 16 {
        return Err(ProgramError::InvalidInstructionData);
    }
    let collateral = u64::from_le_bytes(data[..8].try_into().unwrap());
    let shares = u64::from_le_bytes(data[8..].try_into().unwrap());
    if !reserve.is_writable {
        return Err(ProgramError::InvalidArgument);
    }
    if reserve.owner != program_id {
        return Err(ProgramError::InvalidAccountOwner);
    }
    let mut state = Reserve::unpack(&reserve.try_borrow_data()?)?;
    let now = Clock::get()?.unix_timestamp as u64;
    if now < state.updated {
        return Err(ProgramError::InvalidAccountData);
    }

    if now > state.updated && state.borrowed > 0 {
        let utilization = mul_div(state.borrowed, ONE, sum(state.available, state.borrowed)?)?;
        let rate = state.borrow_rate(utilization)?;
        // Interest for the elapsed part of a year, with 1e12 as 100%, rounded up for the lenders.
        let growth = mul_div_up(rate.checked_mul(1000).ok_or(ProgramError::ArithmeticOverflow)?, now - state.updated, YEAR)?;
        state.borrowed = sum(state.borrowed, mul_div_up(state.borrowed, growth, INDEX_ONE)?)?;
        state.index = sum(state.index, mul_div_up(state.index, growth, INDEX_ONE)?)?;
    }
    // A zeroed reserve would make every debt 0.
    if state.index < INDEX_ONE {
        return Err(ProgramError::InvalidAccountData);
    }
    state.updated = now;
    state.pack(&mut reserve.try_borrow_mut_data()?);

    let debt = mul_div_up(shares, state.index, INDEX_ONE)?;
    let value = mul_div(collateral, state.price, ONE)?;
    if debt > mul_div(value, state.loan_to_value, ONE)? {
        return Err(ProgramError::Custom(2));
    }
    set_return_data(&debt.to_le_bytes());
    Ok(())
}
