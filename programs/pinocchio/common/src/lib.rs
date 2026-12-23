//! What more than one of these programs needs. Everything inlines, so sharing it costs nothing.
#![no_std]
#![allow(unexpected_cfgs)]
use core::mem::MaybeUninit;
use pinocchio::{address::address_eq, error::ProgramError, AccountView, Address, ProgramResult};

pub mod math;
pub use pinocchio::instruction::InstructionAccount as Meta;

pub const SYSTEM_PROGRAM: Address = Address::new_from_array([0; 32]);
/// `TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA`.
pub const TOKEN_PROGRAM: Address = Address::new_from_array([
    6, 221, 246, 225, 215, 101, 161, 147, 217, 203, 225, 70, 206, 235, 121, 172, 28, 180, 133, 237, 95, 91, 55, 145, 58, 140, 245, 133, 126, 255, 0, 169,
]);

/// Returns the error unless the condition holds, with the failure laid out off the main path.
#[macro_export]
macro_rules! ensure {
    ($condition:expr, $error:expr) => {
        if !$condition {
            pinocchio::hint::cold_path();
            return Err($error);
        }
    };
}

/// The program that owns `account`. `AccountView::owner` copies it.
#[inline(always)]
pub fn owner(account: &AccountView) -> &Address {
    // SAFETY: the header outlives the view, and these programs change an owner only when done.
    unsafe { &(*account.account_ptr()).owner }
}

/// The data of `account` as a `T`, if it has exactly that size.
///
/// # Safety
/// `T` must be packed and valid for any bytes, and nothing may write the data while it is read.
#[inline(always)]
pub unsafe fn data<T>(account: &AccountView) -> Result<&T, ProgramError> {
    ensure!(account.data_len() == size_of::<T>(), ProgramError::InvalidAccountData);
    Ok(&*account.data_ptr().cast())
}

/// An SPL token account.
#[repr(C, packed)]
pub struct TokenAccount {
    pub mint: Address,
    pub owner: Address,
    pub amount: u64,
    delegate: [u8; 36],
    state: u8,
    rest: [u8; 56],
}

impl TokenAccount {
    /// Reads `account`, if the SPL Token program owns it and it is initialized.
    #[inline(always)]
    pub fn load(account: &AccountView) -> Result<&Self, ProgramError> {
        ensure!(address_eq(owner(account), &TOKEN_PROGRAM), ProgramError::InvalidAccountOwner);
        // SAFETY: the struct is packed bytes and integers. The fields used after a CPI are copied
        // before it.
        let token: &Self = unsafe { data(account)? };
        ensure!(token.state != 0, ProgramError::UninitializedAccount);
        Ok(token)
    }
}

/// Fails unless `account` is the address `seeds` give, the last one being its bump.
#[inline(always)]
#[cfg_attr(not(any(target_os = "solana", target_arch = "bpf")), allow(unused_mut))]
pub fn require_address<const N: usize>(account: &AccountView, seeds: &[&[u8]; N], program_id: &Address) -> ProgramResult {
    let mut derived = MaybeUninit::<Address>::uninit();
    // The syscall writes the address where it is compared: `Address`'s own wrapper copies it.
    // SAFETY: a Rust slice has the layout the runtime reads, and the output has room.
    #[cfg(any(target_os = "solana", target_arch = "bpf"))]
    let status = unsafe {
        pinocchio::syscalls::sol_create_program_address(
            seeds.as_ptr().cast(),
            N as u64,
            (program_id as *const Address).cast(),
            derived.as_mut_ptr().cast(),
        )
    };
    #[cfg(not(any(target_os = "solana", target_arch = "bpf")))]
    let status = (seeds, program_id, 1).2;
    ensure!(status == 0, ProgramError::InvalidSeeds);
    // SAFETY: the syscall succeeded, so it wrote the address.
    ensure!(address_eq(account.address(), unsafe { derived.assume_init_ref() }), ProgramError::InvalidSeeds);
    Ok(())
}

/// What a derived address hashes after its seeds and the program's address.
pub const MARKER: &[u8] = b"ProgramDerivedAddress";

/// `require_address` for a tenth of its price: hashes `parts`, which are the seeds, the program's address
/// and `MARKER`, and leaves out that the address is off the curve. Only for an account this program owns, or
/// signs for with the same seeds in the same instruction. See `Seeds.require_owned_or_signed` in the Blood SDK.
#[inline(always)]
#[cfg_attr(not(any(target_os = "solana", target_arch = "bpf")), allow(unused_mut))]
pub fn require_owned_or_signed<const N: usize>(account: &AccountView, parts: &[&[u8]; N]) -> ProgramResult {
    let mut derived = MaybeUninit::<Address>::uninit();
    // SAFETY: a Rust slice has the layout the runtime reads, and the output has room.
    #[cfg(any(target_os = "solana", target_arch = "bpf"))]
    unsafe {
        pinocchio::syscalls::sol_sha256(parts.as_ptr().cast(), N as u64, derived.as_mut_ptr().cast())
    };
    #[cfg(not(any(target_os = "solana", target_arch = "bpf")))]
    let _ = (parts, derived.write(Address::new_from_array([0; 32])));
    // SAFETY: the syscall wrote the address: it fails only by ending the transaction.
    ensure!(address_eq(account.address(), unsafe { derived.assume_init_ref() }), ProgramError::InvalidSeeds);
    Ok(())
}

/// `SolAccountInfo`, whose last fields the runtime does not read.
#[repr(C)]
struct Info {
    address: *const Address,
    lamports: *const u64,
    data_len: u64,
    data: *const u8,
    owner: *const Address,
    unused: MaybeUninit<[u64; 2]>,
}

/// `SolInstruction`.
#[repr(C)]
struct Instruction<'a, T> {
    program: &'a Address,
    accounts: *const Meta<'a>,
    accounts_len: u64,
    data: &'a T,
    data_len: u64,
}

/// Calls `program`, signing for the address `seeds` give unless there are none.
///
/// The helper crates `pinocchio-system` and `pinocchio-token` do a little more: they look for live
/// borrows of the accounts, which these programs never hold, and clear the unused fields.
#[inline(always)]
pub fn invoke<T, const N: usize, const S: usize>(program: &Address, metas: [Meta; N], accounts: [&AccountView; N], data: &T, seeds: &[&[u8]; S]) {
    let infos = accounts.map(|a| {
        let a = a.account_ptr();
        // SAFETY: these are addresses within the loader's account header and right after it.
        unsafe {
            Info {
                address: &raw const (*a).address,
                lamports: &raw const (*a).lamports,
                data_len: (*a).data_len,
                data: a.add(1).cast(),
                owner: &raw const (*a).owner,
                unused: MaybeUninit::uninit(),
            }
        }
    });
    let instruction = Instruction { program, accounts: metas.as_ptr(), accounts_len: N as u64, data, data_len: size_of::<T>() as u64 };
    let signer = (seeds.as_ptr(), S as u64);
    let signers = if S == 0 { (core::ptr::null(), 0) } else { (&raw const signer, 1) };
    // SAFETY: every pointer above outlives the call. It always returns 0, because a callee that
    // fails ends the transaction.
    #[cfg(any(target_os = "solana", target_arch = "bpf"))]
    unsafe {
        pinocchio::cpi::sol_invoke_signed_c((&raw const instruction).cast(), infos.as_ptr().cast(), N as u64, signers.0.cast(), signers.1)
    };
    #[cfg(not(any(target_os = "solana", target_arch = "bpf")))]
    let _ = (instruction, infos, signers);
}

/// Moves lamports from an account of the system program. `seeds` as in `invoke`.
#[inline(always)]
pub fn transfer<const S: usize>(program: &AccountView, from: &AccountView, to: &AccountView, lamports: u64, seeds: &[&[u8]; S]) -> ProgramResult {
    #[repr(C, packed)]
    struct Data(u32, u64);
    ensure!(address_eq(program.address(), &SYSTEM_PROGRAM), ProgramError::IncorrectProgramId);
    let metas = [Meta::writable_signer(from.address()), Meta::writable(to.address())];
    invoke(program.address(), metas, [from, to], &Data(2, lamports), seeds);
    Ok(())
}

/// Fails unless `program` is the SPL Token program. Check it once before the calls below.
#[inline(always)]
pub fn require_token_program(program: &AccountView) -> ProgramResult {
    ensure!(address_eq(program.address(), &TOKEN_PROGRAM), ProgramError::IncorrectProgramId);
    Ok(())
}

/// Moves tokens. `seeds` as in `invoke`.
#[inline(always)]
pub fn token_transfer<const S: usize>(
    program: &AccountView,
    from: &AccountView,
    to: &AccountView,
    authority: &AccountView,
    amount: u64,
    seeds: &[&[u8]; S],
) {
    #[repr(C, packed)]
    struct Data(u8, u64);
    token_call(program, from, to, authority, &Data(3, amount), seeds);
}

/// Moves tokens, if the mint is the one meant and has that many decimals.
#[inline(always)]
#[allow(clippy::too_many_arguments)]
pub fn token_transfer_checked<const S: usize>(
    program: &AccountView,
    from: &AccountView,
    mint: &AccountView,
    to: &AccountView,
    authority: &AccountView,
    amount: u64,
    decimals: u8,
    seeds: &[&[u8]; S],
) {
    #[repr(C, packed)]
    struct Data(u8, u64, u8);
    let metas = [Meta::writable(from.address()), Meta::readonly(mint.address()), Meta::writable(to.address()), Meta::readonly_signer(authority.address())];
    invoke(program.address(), metas, [from, mint, to, authority], &Data(12, amount, decimals), seeds);
}

/// Closes an empty token account and sends its lamports to `to`. `seeds` as in `invoke`.
#[inline(always)]
pub fn token_close<const S: usize>(program: &AccountView, account: &AccountView, to: &AccountView, authority: &AccountView, seeds: &[&[u8]; S]) {
    token_call(program, account, to, authority, &9u8, seeds);
}

#[inline(always)]
fn token_call<T, const S: usize>(
    program: &AccountView,
    from: &AccountView,
    to: &AccountView,
    authority: &AccountView,
    data: &T,
    seeds: &[&[u8]; S],
) {
    let metas = [Meta::writable(from.address()), Meta::writable(to.address()), Meta::readonly_signer(authority.address())];
    invoke(program.address(), metas, [from, to, authority], data, seeds);
}

/// Makes `value` the instruction's return data.
#[inline(always)]
pub fn return_u64(value: u64) {
    #[cfg(any(target_os = "solana", target_arch = "bpf"))]
    // SAFETY: the pointer and the length describe `value`.
    unsafe {
        pinocchio::syscalls::sol_set_return_data((&raw const value).cast(), 8)
    };
    #[cfg(not(any(target_os = "solana", target_arch = "bpf")))]
    let _ = value;
}
