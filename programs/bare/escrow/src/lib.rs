//! Settles an escrow. The contract is programs/blood/escrow.
#![no_std]
use common::{
    ensure, error::ProgramError, require_owned_or_signed, require_token_program, same, slice, token_close, token_transfer, Address, Context, ProgramResult,
    TokenAccount, MARKER,
};

common::entrypoint!(process);

static NAME: [u8; 6] = *b"escrow";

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
fn process(c: Context) -> ProgramResult {
    let [taker, maker, escrow, vault, taker_offered, taker_wanted, maker_wanted, token] = c.accounts()?;
    // SAFETY: an integer.
    let least = unsafe { c.data::<u64>()? };
    let program = c.program();

    ensure!(taker.signer != 0, ProgramError::MissingRequiredSignature);
    ensure!(same(&escrow.owner, program), ProgramError::InvalidAccountOwner);
    // SAFETY: packed bytes and integers, last read before the escrow closes.
    let state: &Escrow = unsafe { escrow.state()? };
    ensure!(same(&maker.address, &state.maker), ProgramError::InvalidAccountData);
    let parts = [slice(&NAME), slice(&maker.address), slice(&state.bump), slice(program), slice(&MARKER)];
    require_owned_or_signed(escrow, &parts)?;

    // The vault must be this escrow's, and the payment must reach the maker in the wanted mint.
    let held = TokenAccount::load(vault)?;
    ensure!(same(&held.owner, &escrow.address), ProgramError::InvalidAccountOwner);
    ensure!(same(&held.mint, &state.offered_mint), ProgramError::InvalidAccountData);
    let paid = TokenAccount::load(maker_wanted)?;
    ensure!(same(&paid.owner, &maker.address), ProgramError::InvalidAccountOwner);
    ensure!(same(&paid.mint, &state.wanted_mint), ProgramError::InvalidAccountData);
    // The payment must leave the taker, and something must come back.
    ensure!(taker_wanted.0 != maker_wanted.0, ProgramError::InvalidArgument);
    let held = held.amount;
    ensure!(held != 0 && held >= least, ProgramError::InsufficientFunds);

    require_token_program(token)?;
    token_transfer(token, taker_wanted, maker_wanted, taker, state.wanted_amount, &[]);
    token_transfer(token, vault, taker_offered, escrow, held, &parts[..3]);
    token_close(token, vault, maker, escrow, &parts[..3]);

    // SAFETY: the calls changed both, so read them again.
    let (a, b) = unsafe { ((&raw const (*maker.0).lamports).read_volatile(), (&raw const (*escrow.0).lamports).read_volatile()) };
    let refund = a.wrapping_add(b);
    ensure!(refund >= a, ProgramError::ArithmeticOverflow);
    escrow.close();
    // SAFETY: the header is the loader's.
    unsafe { (*maker.0).lamports = refund };
    Ok(())
}
