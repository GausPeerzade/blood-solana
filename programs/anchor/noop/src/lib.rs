//! Does nothing: the floor for entry and exit cost. See programs/blood/noop.
use anchor_lang::prelude::*;

declare_id!("US517G5965aydkZ46HS38QLi7UQiSojurfbQfKCELFx");

#[program]
pub mod noop {
    use super::*;

    #[instruction(discriminator = [])]
    pub fn nothing(_ctx: Context<Nothing>) -> Result<()> {
        Ok(())
    }
}

#[derive(Accounts)]
pub struct Nothing {}
