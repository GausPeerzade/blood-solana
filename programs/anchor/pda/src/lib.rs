//! Derives the address `["vault", authority]` and compares it with the account it was given, finding
//! the bump or checking a known one. The contract is programs/blood/pda.
use anchor_lang::prelude::*;

declare_id!("US517G5965aydkZ46HS38QLi7UQiSojurfbQfKCELFx");

#[program]
pub mod pda {
    use super::*;

    #[instruction(discriminator = 0)]
    pub fn find(_ctx: Context<Find>) -> Result<()> {
        Ok(())
    }

    #[instruction(discriminator = 1)]
    pub fn check(_ctx: Context<Check>, _bump: u8) -> Result<()> {
        Ok(())
    }
}

#[derive(Accounts)]
pub struct Find<'info> {
    /// CHECK: only its address is used
    pub authority: UncheckedAccount<'info>,
    /// CHECK: only its address is used
    #[account(seeds = [b"vault", authority.key().as_ref()], bump)]
    pub vault: UncheckedAccount<'info>,
}

#[derive(Accounts)]
#[instruction(bump: u8)]
pub struct Check<'info> {
    /// CHECK: only its address is used
    pub authority: UncheckedAccount<'info>,
    /// CHECK: only its address is used
    #[account(seeds = [b"vault", authority.key().as_ref()], bump = bump)]
    pub vault: UncheckedAccount<'info>,
}
