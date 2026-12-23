//! A constant-product swap with a fee, both rounded down. The contract is programs/blood/amm.
use anchor_lang::prelude::*;
use anchor_spl::token::{self, Token, TokenAccount, Transfer};

declare_id!("US517G5965aydkZ46HS38QLi7UQiSojurfbQfKCELFx");

#[program]
pub mod amm {
    use super::*;

    #[instruction(discriminator = [])]
    pub fn swap(ctx: Context<Swap>, amount_in: u64, least_out: u64) -> Result<()> {
        if amount_in == 0 {
            return Err(ProgramError::InvalidArgument.into());
        }
        let accounts = &ctx.accounts;
        let amount_out = accounts.pool.output(accounts.vault_in.amount, accounts.vault_out.amount, amount_in)?;
        require!(amount_out >= least_out && amount_out > 0, AmmError::PriceMoved);

        let token_program = accounts.token_program.key();
        token::transfer(
            CpiContext::new(
                token_program,
                Transfer {
                    from: accounts.user_in.to_account_info(),
                    to: accounts.vault_in.to_account_info(),
                    authority: accounts.user.to_account_info(),
                },
            ),
            amount_in,
        )?;
        let seeds: &[&[u8]] = &[b"pool", &[accounts.pool.bump]];
        token::transfer(
            CpiContext::new_with_signer(
                token_program,
                Transfer {
                    from: accounts.vault_out.to_account_info(),
                    to: accounts.user_out.to_account_info(),
                    authority: accounts.pool.to_account_info(),
                },
                &[seeds],
            ),
            amount_out,
        )
    }
}

#[derive(Accounts)]
pub struct Swap<'info> {
    pub user: Signer<'info>,
    #[account(
        seeds = [b"pool"],
        bump = pool.bump,
        constraint = pool.trades(vault_in.key(), vault_out.key()) @ ProgramError::InvalidAccountData,
        constraint = pool.to_account_info().data_len() == Pool::INIT_SPACE @ ProgramError::InvalidAccountData,
    )]
    pub pool: Account<'info, Pool>,
    #[account(mut)]
    pub vault_in: Account<'info, TokenAccount>,
    #[account(mut)]
    pub vault_out: Account<'info, TokenAccount>,
    #[account(mut)]
    pub user_in: Account<'info, TokenAccount>,
    #[account(mut)]
    pub user_out: Account<'info, TokenAccount>,
    pub token_program: Program<'info, Token>,
}

#[error_code(offset = 0)]
pub enum AmmError {
    #[msg("The price moved past the limit")]
    PriceMoved = 1,
}

#[derive(AnchorSerialize, AnchorDeserialize, InitSpace, Clone)]
pub struct Pool {
    pub vault_a: Pubkey,
    pub vault_b: Pubkey,
    pub fee_bps: u16,
    pub bump: u8,
}

impl Pool {
    /// Either direction, but only between this pool's own two vaults.
    fn trades(&self, vault_in: Pubkey, vault_out: Pubkey) -> bool {
        (vault_in == self.vault_a && vault_out == self.vault_b) || (vault_in == self.vault_b && vault_out == self.vault_a)
    }

    fn output(&self, reserve_in: u64, reserve_out: u64, amount_in: u64) -> Result<u64> {
        let kept_bps = 10_000u128.checked_sub(self.fee_bps.into()).filter(|bps| *bps > 0).ok_or(ProgramError::InvalidAccountData)?;
        // An empty side has no price: any input would take the whole other side.
        if reserve_in == 0 {
            return Err(ProgramError::InsufficientFunds.into());
        }
        let paid = (amount_in as u128 * kept_bps / 10_000) as u64;
        let total = reserve_in.checked_add(paid).ok_or(ProgramError::ArithmeticOverflow)?;
        // `total` is not 0 and the answer is at most `reserve_out`, because `paid < total`.
        Ok((reserve_out as u128 * paid as u128 / total as u128) as u64)
    }
}

// `#[account]` without its type tag, which these accounts do not carry and the macro insists on.
impl Discriminator for Pool {
    const DISCRIMINATOR: &'static [u8] = &[];
}

impl Owner for Pool {
    fn owner() -> Pubkey {
        crate::ID
    }
}

impl AccountSerialize for Pool {
    fn try_serialize<W: std::io::Write>(&self, writer: &mut W) -> Result<()> {
        self.serialize(writer).map_err(|_| ErrorCode::AccountDidNotSerialize.into())
    }
}

impl AccountDeserialize for Pool {
    fn try_deserialize_unchecked(data: &mut &[u8]) -> Result<Self> {
        Self::deserialize(data).map_err(|_| ErrorCode::AccountDidNotDeserialize.into())
    }
}
