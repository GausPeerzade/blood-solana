//! Holds lamports for an owner at the address `["vault", owner, bump]`. The contract is
//! programs/blood/vault.
use anchor_lang::{prelude::*, system_program};

declare_id!("US517G5965aydkZ46HS38QLi7UQiSojurfbQfKCELFx");

#[program]
pub mod vault {
    use super::*;

    #[instruction(discriminator = 0)]
    pub fn deposit(ctx: Context<Move>, _bump: u8, lamports: u64) -> Result<()> {
        if lamports == 0 {
            return Err(ProgramError::InvalidArgument.into());
        }
        system_program::transfer(
            CpiContext::new(
                ctx.accounts.system_program.key(),
                system_program::Transfer {
                    from: ctx.accounts.owner.to_account_info(),
                    to: ctx.accounts.vault.to_account_info(),
                },
            ),
            lamports,
        )
    }

    #[instruction(discriminator = 1)]
    pub fn withdraw(ctx: Context<Move>, bump: u8, lamports: u64) -> Result<()> {
        if lamports == 0 {
            return Err(ProgramError::InvalidArgument.into());
        }
        let owner = ctx.accounts.owner.key();
        let seeds: &[&[u8]] = &[b"vault", owner.as_ref(), &[bump]];
        system_program::transfer(
            CpiContext::new_with_signer(
                ctx.accounts.system_program.key(),
                system_program::Transfer {
                    from: ctx.accounts.vault.to_account_info(),
                    to: ctx.accounts.owner.to_account_info(),
                },
                &[seeds],
            ),
            lamports,
        )
    }
}

#[derive(Accounts)]
#[instruction(bump: u8)]
pub struct Move<'info> {
    #[account(mut)]
    pub owner: Signer<'info>,
    #[account(mut, seeds = [b"vault", owner.key().as_ref()], bump = bump)]
    pub vault: SystemAccount<'info>,
    pub system_program: Program<'info, System>,
}
