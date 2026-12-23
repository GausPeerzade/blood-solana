//! Walks every account it is given and returns a digest: the wrapping sum of lamports, data lengths
//! and flags. The contract is programs/blood/accounts.
use anchor_lang::prelude::*;

declare_id!("US517G5965aydkZ46HS38QLi7UQiSojurfbQfKCELFx");

#[program]
pub mod accounts_digest {
    use super::*;

    #[instruction(discriminator = [])]
    pub fn digest(ctx: Context<Digest>) -> Result<u64> {
        let mut sum = 0u64;
        for account in ctx.remaining_accounts {
            sum = sum
                .wrapping_add(account.lamports())
                .wrapping_add(account.data_len() as u64)
                .wrapping_add(account.is_signer as u64)
                .wrapping_add(2 * account.is_writable as u64);
        }
        Ok(sum)
    }
}

#[derive(Accounts)]
pub struct Digest {}
