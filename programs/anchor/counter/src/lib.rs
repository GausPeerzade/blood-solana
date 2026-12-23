//! Adds one to a `u64` in an account of this program. The contract is programs/blood/counter.
use anchor_lang::prelude::*;

declare_id!("US517G5965aydkZ46HS38QLi7UQiSojurfbQfKCELFx");

#[program]
pub mod counter {
    use super::*;

    #[instruction(discriminator = [])]
    pub fn increment(ctx: Context<Increment>) -> Result<()> {
        let counter = &mut ctx.accounts.counter;
        counter.value = counter.value.checked_add(1).ok_or(ProgramError::ArithmeticOverflow)?;
        Ok(())
    }
}

#[derive(Accounts)]
pub struct Increment<'info> {
    #[account(
        mut,
        constraint = counter.to_account_info().data_len() == Counter::INIT_SPACE @ ProgramError::InvalidAccountData,
    )]
    pub counter: Account<'info, Counter>,
}

#[derive(AnchorSerialize, AnchorDeserialize, InitSpace, Clone)]
pub struct Counter {
    pub value: u64,
}

// `#[account]` without its type tag, which these accounts do not carry and the macro insists on.
impl Discriminator for Counter {
    const DISCRIMINATOR: &'static [u8] = &[];
}

impl Owner for Counter {
    fn owner() -> Pubkey {
        crate::ID
    }
}

impl AccountSerialize for Counter {
    fn try_serialize<W: std::io::Write>(&self, writer: &mut W) -> Result<()> {
        self.serialize(writer).map_err(|_| ErrorCode::AccountDidNotSerialize.into())
    }
}

impl AccountDeserialize for Counter {
    fn try_deserialize_unchecked(data: &mut &[u8]) -> Result<Self> {
        Self::deserialize(data).map_err(|_| ErrorCode::AccountDidNotDeserialize.into())
    }
}
