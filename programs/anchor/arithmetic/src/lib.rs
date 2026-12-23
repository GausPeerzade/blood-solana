//! Checked arithmetic in a loop, with the answer as return data. The contract is
//! programs/blood/arithmetic.
use anchor_lang::prelude::*;

declare_id!("US517G5965aydkZ46HS38QLi7UQiSojurfbQfKCELFx");

#[program]
pub mod arithmetic {
    use super::*;

    #[instruction(discriminator = [])]
    pub fn run(_ctx: Context<Run>, start: u64, factor: u64, rounds: u64) -> Result<u64> {
        if rounds > 1000 {
            return Err(ProgramError::InvalidArgument.into());
        }
        let mut x = start;
        for round in 0..rounds {
            x = (x % 1_000_003)
                .checked_mul(factor)
                .and_then(|x| x.checked_add(round))
                .ok_or(ProgramError::ArithmeticOverflow)?;
        }
        Ok(x)
    }
}

#[derive(Accounts)]
pub struct Run {}
