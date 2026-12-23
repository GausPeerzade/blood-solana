//! A constant-product swap. The contract is programs/blood/amm.
#![no_std]
use common::{
    ensure,
    error::ProgramError,
    math::{mul_div, mul_div_by, sum},
    require_owned_or_signed, require_token_program, same, slice, token_transfer, Address, Context, ProgramResult, TokenAccount, MARKER,
};

common::entrypoint!(process);

static NAME: [u8; 4] = *b"pool";

/// At `["pool", bump]`, owned by this program.
#[repr(C, packed)]
struct Pool {
    vault_a: Address,
    vault_b: Address,
    fee_bps: u16,
    bump: u8,
}

#[inline(always)]
fn swap_output(reserve_in: u64, reserve_out: u64, amount_in: u64, fee_bps: u64) -> Result<u64, ProgramError> {
    ensure!(fee_bps < 10_000, ProgramError::InvalidAccountData);
    // An empty side has no price: any input would take the whole other side.
    ensure!(reserve_in != 0, ProgramError::InsufficientFunds);
    let paid = mul_div_by::<10_000>(amount_in, 10_000 - fee_bps)?;
    mul_div(reserve_out, paid, sum(reserve_in, paid)?)
}

#[inline(always)]
fn process(c: Context) -> ProgramResult {
    let [user, pool, vault_in, vault_out, user_in, user_out, token] = c.accounts()?;
    // SAFETY: integers.
    let [amount_in, least_out] = unsafe { c.data::<[u64; 2]>()? };
    ensure!(amount_in != 0, ProgramError::InvalidArgument);
    let program = c.program();

    ensure!(user.signer != 0, ProgramError::MissingRequiredSignature);
    ensure!(same(&pool.owner, program), ProgramError::InvalidAccountOwner);
    // SAFETY: packed bytes and integers, and nothing writes the pool.
    let state: &Pool = unsafe { pool.state()? };
    // Either direction, but only between this pool's own two vaults.
    let between = |a: &Address, b: &Address| same(&vault_in.address, a) && same(&vault_out.address, b);
    ensure!(between(&state.vault_a, &state.vault_b) || between(&state.vault_b, &state.vault_a), ProgramError::InvalidAccountData);
    let parts = [slice(&NAME), slice(&state.bump), slice(program), slice(&MARKER)];
    require_owned_or_signed(pool, &parts)?;

    let reserve_in = TokenAccount::load(vault_in)?.amount;
    let reserve_out = TokenAccount::load(vault_out)?.amount;
    let amount_out = swap_output(reserve_in, reserve_out, amount_in, u64::from(state.fee_bps))?;
    ensure!(amount_out >= least_out && amount_out != 0, ProgramError::custom(1));

    require_token_program(token)?;
    token_transfer(token, user_in, vault_in, user, amount_in, &[]);
    token_transfer(token, vault_out, user_out, pool, amount_out, &parts[..2]);
    Ok(())
}
