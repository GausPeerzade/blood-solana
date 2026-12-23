//! Settles an escrow: the taker pays the maker and receives what the vault holds, and the escrow
//! closes. Setting one up is out of scope here.
//!
//! Escrow state, 113 bytes, at `["escrow", maker, bump]`, owned by this program:
//! `maker: address, wanted mint: address, offered mint: address, wanted amount: u64, bump: u8, zero: [u8; 8]`.
//!
//! Accounts: `[taker (signer), maker (writable), escrow (writable), vault (writable),
//! taker's offered tokens (writable), taker's wanted tokens (writable), maker's wanted tokens (writable),
//! token program]`. Data: `least offered amount: u64`, below which the taker does not want to trade.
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
use solana_system_interface::program as system_program;
use spl_token_interface::{
    instruction::{close_account, transfer},
    state::Account as TokenAccount,
};

entrypoint!(process);

struct Escrow {
    maker: Pubkey,
    wanted_mint: Pubkey,
    offered_mint: Pubkey,
    wanted_amount: u64,
    bump: u8,
}

impl Escrow {
    const LEN: usize = 113;

    fn unpack(data: &[u8]) -> Result<Self, ProgramError> {
        if data.len() != Self::LEN {
            return Err(ProgramError::InvalidAccountData);
        }
        let key = |at: usize| Pubkey::new_from_array(data[at..at + 32].try_into().unwrap());
        Ok(Self {
            maker: key(0),
            wanted_mint: key(32),
            offered_mint: key(64),
            wanted_amount: u64::from_le_bytes(data[96..104].try_into().unwrap()),
            bump: data[104],
        })
    }
}

fn token_account(account: &AccountInfo) -> Result<TokenAccount, ProgramError> {
    if !spl_token_interface::check_id(account.owner) {
        return Err(ProgramError::InvalidAccountOwner);
    }
    TokenAccount::unpack(&account.try_borrow_data()?)
}

fn process(program_id: &Pubkey, accounts: &[AccountInfo], data: &[u8]) -> ProgramResult {
    let accounts = &mut accounts.iter();
    let taker = next_account_info(accounts)?;
    let maker = next_account_info(accounts)?;
    let escrow = next_account_info(accounts)?;
    let vault = next_account_info(accounts)?;
    let taker_offered = next_account_info(accounts)?;
    let taker_wanted = next_account_info(accounts)?;
    let maker_wanted = next_account_info(accounts)?;
    let token = next_account_info(accounts)?;
    let least = u64::from_le_bytes(data.try_into().map_err(|_| ProgramError::InvalidInstructionData)?);

    if !taker.is_signer {
        return Err(ProgramError::MissingRequiredSignature);
    }
    if escrow.owner != program_id {
        return Err(ProgramError::InvalidAccountOwner);
    }
    let state = Escrow::unpack(&escrow.try_borrow_data()?)?;
    if *maker.key != state.maker {
        return Err(ProgramError::InvalidAccountData);
    }
    let seeds: &[&[u8]] = &[b"escrow", maker.key.as_ref(), &[state.bump]];
    let derived = Pubkey::create_program_address(seeds, program_id).map_err(|_| ProgramError::InvalidSeeds)?;
    if *escrow.key != derived {
        return Err(ProgramError::InvalidSeeds);
    }

    // The vault must be this escrow's, and the payment must reach the maker in the wanted mint.
    let held = token_account(vault)?;
    if held.owner != *escrow.key {
        return Err(ProgramError::InvalidAccountOwner);
    }
    if held.mint != state.offered_mint {
        return Err(ProgramError::InvalidAccountData);
    }
    let paid = token_account(maker_wanted)?;
    if paid.owner != *maker.key {
        return Err(ProgramError::InvalidAccountOwner);
    }
    if paid.mint != state.wanted_mint {
        return Err(ProgramError::InvalidAccountData);
    }
    // The payment must leave the taker, and something must come back.
    if taker_wanted.key == maker_wanted.key {
        return Err(ProgramError::InvalidArgument);
    }
    if held.amount == 0 || held.amount < least {
        return Err(ProgramError::InsufficientFunds);
    }

    // Each of these refuses any other token program.
    invoke(
        &transfer(token.key, taker_wanted.key, maker_wanted.key, taker.key, &[], state.wanted_amount)?,
        &[taker_wanted.clone(), maker_wanted.clone(), taker.clone(), token.clone()],
    )?;
    invoke_signed(
        &transfer(token.key, vault.key, taker_offered.key, escrow.key, &[], held.amount)?,
        &[vault.clone(), taker_offered.clone(), escrow.clone(), token.clone()],
        &[seeds],
    )?;
    invoke_signed(
        &close_account(token.key, vault.key, maker.key, escrow.key, &[])?,
        &[vault.clone(), maker.clone(), escrow.clone(), token.clone()],
        &[seeds],
    )?;

    let refund = maker.lamports().checked_add(escrow.lamports()).ok_or(ProgramError::ArithmeticOverflow)?;
    **escrow.try_borrow_mut_lamports()? = 0;
    **maker.try_borrow_mut_lamports()? = refund;
    escrow.resize(0)?;
    escrow.assign(&system_program::ID);
    Ok(())
}
