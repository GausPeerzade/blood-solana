//! A constant-product swap: `out = reserve_out * paid / (reserve_in + paid)`, rounded down, where
//! `paid` is the input less the fee, also rounded down.
//!
//! Accounts: `[user (signer), pool, vault in (writable), vault out (writable), user in (writable),
//! user out (writable), token program]`. Data: `amount in: u64, least amount out: u64`.
//! `Custom(1)` means the price moved past the limit.
#![no_std]
#![allow(unexpected_cfgs)]
use common::{MARKER, data, ensure, math::{mul_div, mul_div_by, sum}, owner, require_owned_or_signed, require_token_program, token_transfer, TokenAccount};
use pinocchio::{
    address::address_eq, error::ProgramError, no_allocator, nostd_panic_handler, program_entrypoint_with_r2, AccountView, Address, ProgramResult,
};

program_entrypoint_with_r2!(process);
no_allocator!();
nostd_panic_handler!();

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
fn process(program_id: &Address, accounts: &mut [AccountView], ix: &[u8]) -> ProgramResult {
    ensure!(accounts.len() >= 7, ProgramError::NotEnoughAccountKeys);
    let [user, pool, vault_in, vault_out, user_in, user_out, token, ..] = accounts else { unreachable!() };
    ensure!(ix.len() == 16, ProgramError::InvalidInstructionData);
    // SAFETY: 16 bytes hold two `u64`s, and the loader aligns the first.
    let [amount_in, least_out] = unsafe { *ix.as_ptr().cast::<[u64; 2]>() };
    ensure!(amount_in != 0, ProgramError::InvalidArgument);

    ensure!(user.is_signer(), ProgramError::MissingRequiredSignature);
    ensure!(address_eq(owner(pool), program_id), ProgramError::InvalidAccountOwner);
    // SAFETY: packed bytes and integers, and nothing writes the pool.
    let state: &Pool = unsafe { data(pool)? };
    // Either direction, but only between this pool's own two vaults.
    let between = |a: &Address, b: &Address| address_eq(vault_in.address(), a) && address_eq(vault_out.address(), b);
    ensure!(between(&state.vault_a, &state.vault_b) || between(&state.vault_b, &state.vault_a), ProgramError::InvalidAccountData);
    let parts: [&[u8]; 4] = [b"pool", core::slice::from_ref(&state.bump), program_id.as_array(), MARKER];
    require_owned_or_signed(pool, &parts)?;
    let Some(seeds) = parts.first_chunk::<2>() else { unreachable!() };

    let reserve_in = TokenAccount::load(vault_in)?.amount;
    let reserve_out = TokenAccount::load(vault_out)?.amount;
    let amount_out = swap_output(reserve_in, reserve_out, amount_in, u64::from(state.fee_bps))?;
    ensure!(amount_out >= least_out && amount_out != 0, ProgramError::Custom(1));

    require_token_program(token)?;
    token_transfer(token, user_in, vault_in, user, amount_in, &[]);
    token_transfer(token, vault_out, user_out, pool, amount_out, seeds);
    Ok(())
}
