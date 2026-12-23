//! Settles an escrow: the taker pays the maker and receives what the vault holds, and the escrow
//! closes. The contract is programs/blood/escrow.
use anchor_lang::prelude::*;
use anchor_spl::token::{self, CloseAccount, Token, TokenAccount, Transfer};

declare_id!("US517G5965aydkZ46HS38QLi7UQiSojurfbQfKCELFx");

#[program]
pub mod escrow {
    use super::*;

    #[instruction(discriminator = [])]
    pub fn settle(ctx: Context<Settle>, least_offered: u64) -> Result<()> {
        let accounts = &ctx.accounts;
        // The payment must leave the taker, and something must come back.
        if accounts.taker_wanted.key() == accounts.maker_wanted.key() {
            return Err(ProgramError::InvalidArgument.into());
        }
        let amount = accounts.vault.amount;
        if amount == 0 || amount < least_offered {
            return Err(ProgramError::InsufficientFunds.into());
        }
        let token_program = accounts.token_program.key();
        token::transfer(
            CpiContext::new(
                token_program,
                Transfer {
                    from: accounts.taker_wanted.to_account_info(),
                    to: accounts.maker_wanted.to_account_info(),
                    authority: accounts.taker.to_account_info(),
                },
            ),
            accounts.escrow.wanted_amount,
        )?;

        let maker = accounts.maker.key();
        let seeds: &[&[u8]] = &[b"escrow", maker.as_ref(), &[accounts.escrow.bump]];
        token::transfer(
            CpiContext::new_with_signer(
                token_program,
                Transfer {
                    from: accounts.vault.to_account_info(),
                    to: accounts.taker_offered.to_account_info(),
                    authority: accounts.escrow.to_account_info(),
                },
                &[seeds],
            ),
            amount,
        )?;
        token::close_account(CpiContext::new_with_signer(
            token_program,
            CloseAccount {
                account: accounts.vault.to_account_info(),
                destination: accounts.maker.to_account_info(),
                authority: accounts.escrow.to_account_info(),
            },
            &[seeds],
        ))
    }
}

#[derive(Accounts)]
pub struct Settle<'info> {
    pub taker: Signer<'info>,
    #[account(mut)]
    pub maker: SystemAccount<'info>,
    #[account(
        mut,
        close = maker,
        has_one = maker,
        seeds = [b"escrow", maker.key().as_ref()],
        bump = escrow.bump,
        constraint = escrow.to_account_info().data_len() == Escrow::INIT_SPACE @ ProgramError::InvalidAccountData,
    )]
    pub escrow: Account<'info, Escrow>,
    #[account(mut, token::mint = escrow.offered_mint, token::authority = escrow)]
    pub vault: Account<'info, TokenAccount>,
    #[account(mut)]
    pub taker_offered: Account<'info, TokenAccount>,
    #[account(mut)]
    pub taker_wanted: Account<'info, TokenAccount>,
    #[account(mut, token::mint = escrow.wanted_mint, token::authority = maker)]
    pub maker_wanted: Account<'info, TokenAccount>,
    pub token_program: Program<'info, Token>,
}

#[derive(AnchorSerialize, AnchorDeserialize, InitSpace, Clone)]
pub struct Escrow {
    pub maker: Pubkey,
    pub wanted_mint: Pubkey,
    pub offered_mint: Pubkey,
    pub wanted_amount: u64,
    pub bump: u8,
    pub reserved: [u8; 8],
}

// `#[account]` without its type tag, which these accounts do not carry and the macro insists on.
impl Discriminator for Escrow {
    const DISCRIMINATOR: &'static [u8] = &[];
}

impl Owner for Escrow {
    fn owner() -> Pubkey {
        crate::ID
    }
}

impl AccountSerialize for Escrow {
    fn try_serialize<W: std::io::Write>(&self, writer: &mut W) -> Result<()> {
        self.serialize(writer).map_err(|_| ErrorCode::AccountDidNotSerialize.into())
    }
}

impl AccountDeserialize for Escrow {
    fn try_deserialize_unchecked(data: &mut &[u8]) -> Result<Self> {
        Self::deserialize(data).map_err(|_| ErrorCode::AccountDidNotDeserialize.into())
    }
}
