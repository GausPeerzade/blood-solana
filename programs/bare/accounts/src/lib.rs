//! Walks every account it is given, duplicates included. The contract is programs/blood/accounts.
#![no_std]
use common::{return_u64, Context, ProgramResult};

common::entrypoint!(process);

#[inline(always)]
fn process(c: Context) -> ProgramResult {
    let mut sum = 0u64;
    let table = c.table();
    for i in 0..c.account_count() {
        // SAFETY: the table has a pointer for each account.
        let a = unsafe { *table.add(i as usize) };
        sum = sum.wrapping_add(a.lamports).wrapping_add(a.data_len).wrapping_add(u64::from(a.signer)).wrapping_add(u64::from(a.writable) * 2);
    }
    return_u64(sum);
    Ok(())
}
