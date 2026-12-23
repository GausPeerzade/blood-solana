//! Settles an escrow: the taker pays the maker and receives what the vault holds, and the escrow
//! closes. Setting one up is out of scope here.
//!
//! Accounts: `[taker (signer), maker (writable), escrow (writable), vault (writable),
//! taker's offered tokens (writable), taker's wanted tokens (writable), maker's wanted tokens (writable),
//! token program]`. Data: `least offered amount: u64`, below which the taker does not want to trade.
#![no_std]
#![allow(unexpected_cfgs)]
use common::{MARKER, data, ensure, owner, require_owned_or_signed, require_token_program, token_close, token_transfer, TokenAccount};
use pinocchio::{
    address::address_eq, error::ProgramError, no_allocator, nostd_panic_handler, program_entrypoint_with_r2, AccountView, Address, ProgramResult,
};

program_entrypoint_with_r2!(process);
no_allocator!();
nostd_panic_handler!();

/// At `["escrow", maker, bump]`, owned by this program.
#[repr(C, packed)]
struct Escrow {
    maker: Address,
    wanted_mint: Address,
    offered_mint: Address,
    wanted_amount: u64,
    bump: u8,
    zero: [u8; 8],
}

#[inline(always)]
fn process(program_id: &Address, accounts: &mut [AccountView], ix: &[u8]) -> ProgramResult {
    ensure!(accounts.len() >= 8, ProgramError::NotEnoughAccountKeys);
    let [taker, maker, escrow, vault, taker_offered, taker_wanted, maker_wanted, token, ..] = accounts else { unreachable!() };
    let Ok(least) = <[u8; 8]>::try_from(ix) else { return Err(ProgramError::InvalidInstructionData) };

    ensure!(taker.is_signer(), ProgramError::MissingRequiredSignature);
    ensure!(address_eq(owner(escrow), program_id), ProgramError::InvalidAccountOwner);
    // SAFETY: packed bytes and integers, last read before the escrow closes.
    let state: &Escrow = unsafe { data(escrow)? };
    ensure!(address_eq(maker.address(), &state.maker), ProgramError::InvalidAccountData);
    let parts: [&[u8]; 5] = [b"escrow", maker.address().as_array(), core::slice::from_ref(&state.bump), program_id.as_array(), MARKER];
    require_owned_or_signed(escrow, &parts)?;
    let Some(seeds) = parts.first_chunk::<3>() else { unreachable!() };

    // The vault must be this escrow's, and the payment must reach the maker in the wanted mint.
    let held = TokenAccount::load(vault)?;
    ensure!(address_eq(&held.owner, escrow.address()), ProgramError::InvalidAccountOwner);
    ensure!(address_eq(&held.mint, &state.offered_mint), ProgramError::InvalidAccountData);
    let paid = TokenAccount::load(maker_wanted)?;
    ensure!(address_eq(&paid.owner, maker.address()), ProgramError::InvalidAccountOwner);
    ensure!(address_eq(&paid.mint, &state.wanted_mint), ProgramError::InvalidAccountData);
    // The payment must leave the taker, and something must come back.
    ensure!(!address_eq(taker_wanted.address(), maker_wanted.address()), ProgramError::InvalidArgument);
    let held = held.amount;
    ensure!(held != 0 && held >= u64::from_le_bytes(least), ProgramError::InsufficientFunds);

    require_token_program(token)?;
    token_transfer(token, taker_wanted, maker_wanted, taker, state.wanted_amount, &[]);
    token_transfer(token, vault, taker_offered, escrow, held, seeds);
    token_close(token, vault, maker, escrow, seeds);

    let refund = maker.lamports().checked_add(escrow.lamports());
    ensure!(refund.is_some(), ProgramError::ArithmeticOverflow);
    // SAFETY: nothing refers to the account's data from here on.
    unsafe { escrow.close_unchecked() };
    maker.set_lamports(refund.unwrap_or_default());
    Ok(())
}
