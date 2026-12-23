//! Walks every account it is given, duplicates included, and returns a digest: the sum of lamports,
//! data lengths and flags, all wrapping.
#![allow(unexpected_cfgs)]
use solana_program::{account_info::AccountInfo, entrypoint, entrypoint::ProgramResult, program::set_return_data, pubkey::Pubkey};

entrypoint!(process);

fn process(_: &Pubkey, accounts: &[AccountInfo], _: &[u8]) -> ProgramResult {
    let mut sum = 0u64;
    for a in accounts {
        sum = sum.wrapping_add(a.lamports()).wrapping_add(a.data_len() as u64);
        if a.is_signer {
            sum = sum.wrapping_add(1);
        }
        if a.is_writable {
            sum = sum.wrapping_add(2);
        }
    }
    set_return_data(&sum.to_le_bytes());
    Ok(())
}
