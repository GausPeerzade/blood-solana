//! A constant-product swap: `out = reserve_out * paid / (reserve_in + paid)`, rounded down, where
//! `paid` is the input less the fee, also rounded down.
//!
//! Pool state, 67 bytes, at `["pool", bump]`, owned by this program:
//! `vault A: address, vault B: address, fee in basis points: u16, bump: u8`.
//!
//! Accounts: `[user (signer), pool, vault in (writable), vault out (writable), user in (writable),
//! user out (writable), token program]`. Data: `amount in: u64, least amount out: u64`.
//! `Custom(1)` means the price moved past the limit.
#![allow(unexpected_cfgs)]
use solana_program::{
    account_info::{next_account_info, AccountInfo},
    entrypoint,
    entrypoint::ProgramResult,
    program::{invoke, invoke_signed},
    program_error::ProgramError,
    program_pack::Pack,
    pubkey::Pubkey,
};
use spl_token_interface::{instruction::transfer, state::Account as TokenAccount};

entrypoint!(process);

struct Pool {
    vault_a: Pubkey,
    vault_b: Pubkey,
    fee_bps: u16,
    bump: u8,
}

impl Pool {
    const LEN: usize = 67;

    fn unpack(data: &[u8]) -> Result<Self, ProgramError> {
        if data.len() != Self::LEN {
            return Err(ProgramError::InvalidAccountData);
        }
        let key = |at: usize| Pubkey::new_from_array(data[at..at + 32].try_into().unwrap());
        Ok(Self { vault_a: key(0), vault_b: key(32), fee_bps: u16::from_le_bytes([data[64], data[65]]), bump: data[66] })
    }
}

/// `floor(a * b / d)`, or an error when `d` is 0 or the answer does not fit.
fn mul_div(a: u64, b: u64, d: u64) -> Result<u64, ProgramError> {
    (u128::from(a) * u128::from(b)).checked_div(u128::from(d)).and_then(|q| u64::try_from(q).ok()).ok_or(ProgramError::ArithmeticOverflow)
}

/// The output of a swap, before any transfer.
fn swap_output(reserve_in: u64, reserve_out: u64, amount_in: u64, fee_bps: u64) -> Result<u64, ProgramError> {
    if fee_bps >= 10_000 {
        return Err(ProgramError::InvalidAccountData);
    }
    // An empty side has no price: any input would take the whole other side.
    if reserve_in == 0 {
        return Err(ProgramError::InsufficientFunds);
    }
    let paid = mul_div(amount_in, 10_000 - fee_bps, 10_000)?;
    let total = reserve_in.checked_add(paid).ok_or(ProgramError::ArithmeticOverflow)?;
    mul_div(reserve_out, paid, total)
}

/// The balance of an initialized SPL token account.
fn token_balance(account: &AccountInfo) -> Result<u64, ProgramError> {
    if !spl_token_interface::check_id(account.owner) {
        return Err(ProgramError::InvalidAccountOwner);
    }
    Ok(TokenAccount::unpack(&account.try_borrow_data()?)?.amount)
}

fn process(program_id: &Pubkey, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    let accounts = &mut accounts.iter();
    let user = next_account_info(accounts)?;
    let pool = next_account_info(accounts)?;
    let vault_in = next_account_info(accounts)?;
    let vault_out = next_account_info(accounts)?;
    let user_in = next_account_info(accounts)?;
    let user_out = next_account_info(accounts)?;
    let token = next_account_info(accounts)?;
    if data.len() != 16 {
        return Err(ProgramError::InvalidInstructionData);
    }
    let amount_in = u64::from_le_bytes(data[..8].try_into().unwrap());
    let least_out = u64::from_le_bytes(data[8..].try_into().unwrap());
    if amount_in == 0 {
        return Err(ProgramError::InvalidArgument);
    }

    if !user.is_signer {
        return Err(ProgramError::MissingRequiredSignature);
    }
    if pool.owner != program_id {
        return Err(ProgramError::InvalidAccountOwner);
    }
    let state = Pool::unpack(&pool.try_borrow_data()?)?;
    // Either direction, but only between this pool's own two vaults.
    let a_to_b = *vault_in.key == state.vault_a && *vault_out.key == state.vault_b;
    let b_to_a = *vault_in.key == state.vault_b && *vault_out.key == state.vault_a;
    if !a_to_b && !b_to_a {
        return Err(ProgramError::InvalidAccountData);
    }
    let seeds: &[&[u8]] = &[b"pool", &[state.bump]];
    let derived = Pubkey::create_program_address(seeds, program_id).map_err(|_| ProgramError::InvalidSeeds)?;
    if *pool.key != derived {
        return Err(ProgramError::InvalidSeeds);
    }

    let amount_out = swap_output(token_balance(vault_in)?, token_balance(vault_out)?, amount_in, state.fee_bps.into())?;
    if amount_out < least_out || amount_out == 0 {
        return Err(ProgramError::Custom(1));
    }

    // Each of these refuses any other token program.
    invoke(
        &transfer(token.key, user_in.key, vault_in.key, user.key, &[], amount_in)?,
        &[user_in.clone(), vault_in.clone(), user.clone(), token.clone()],
    )?;
    invoke_signed(
        &transfer(token.key, vault_out.key, user_out.key, pool.key, &[], amount_out)?,
        &[vault_out.clone(), user_out.clone(), pool.clone(), token.clone()],
        &[seeds],
    )
}
