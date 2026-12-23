//! The loader's memory as it is, for Rust without any framework: raw pointers, syscalls and nothing else.
//! These programs are the control that says how much of a program's cost its framework is. They trust what the
//! loader writes, as the Blood SDK and Pinocchio do. Do not copy them: nothing here keeps a caller from mistakes.
#![no_std]
#![allow(unexpected_cfgs)]
use core::mem::MaybeUninit;
use error::ProgramError;
pub use solana_define_syscall::definitions as syscalls;

// `math.rs` is Pinocchio's own copy, so that both controls do the same arithmetic. It asks for these two names.
extern crate self as pinocchio;
#[path = "../../../pinocchio/common/src/math.rs"]
pub mod math;

pub mod hint {
    #[inline(always)]
    #[cold]
    pub const fn cold_path() {}
}

pub mod error {
    use core::num::NonZeroU64;

    /// The status an entrypoint returns.
    #[derive(Clone, Copy, Debug, PartialEq)]
    pub struct ProgramError(NonZeroU64);

    macro_rules! builtin {
        ($($name:ident = $code:expr;)*) => {
            #[allow(non_upper_case_globals)]
            impl ProgramError {
                $(pub const $name: Self = Self(NonZeroU64::new($code << 32).unwrap());)*
            }
        };
    }
    builtin! {
        InvalidArgument = 2;
        InvalidInstructionData = 3;
        InvalidAccountData = 4;
        InsufficientFunds = 6;
        IncorrectProgramId = 7;
        MissingRequiredSignature = 8;
        UninitializedAccount = 10;
        NotEnoughAccountKeys = 11;
        InvalidSeeds = 14;
        UnsupportedSysvar = 17;
        InvalidAccountOwner = 23;
        ArithmeticOverflow = 24;
    }

    impl ProgramError {
        /// A program's own error. 0 would mean success, so it is not one.
        #[inline(always)]
        pub const fn custom(code: u32) -> Self {
            Self(NonZeroU64::new(code as u64).unwrap())
        }
        #[inline(always)]
        pub fn status(self) -> u64 {
            self.0.get()
        }
    }
}

pub type ProgramResult = Result<(), ProgramError>;
pub type Address = [u8; 32];

pub const SYSTEM_PROGRAM: Address = [0; 32];
/// `TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA`.
pub const TOKEN_PROGRAM: Address = [
    6, 221, 246, 225, 215, 101, 161, 147, 217, 203, 225, 70, 206, 235, 121, 172, 28, 180, 133, 237, 95, 91, 55, 145, 58, 140, 245, 133, 126, 255, 0, 169,
];

/// Returns the error unless the condition holds, with the failure laid out off the main path.
#[macro_export]
macro_rules! ensure {
    ($condition:expr, $error:expr) => {
        if !$condition {
            $crate::hint::cold_path();
            return Err($error);
        }
    };
}

/// The entrypoint, for a function that takes a `Context`.
#[macro_export]
macro_rules! entrypoint {
    ($process:path) => {
        /// # Safety
        /// Only the loader calls it, with the two registers it sets.
        #[no_mangle]
        pub unsafe extern "C" fn entrypoint(input: *mut u8, data: *const u8) -> u64 {
            match $process($crate::Context { input, data }) {
                Ok(()) => 0,
                Err(e) => e.status(),
            }
        }

        #[cfg(not(test))]
        #[panic_handler]
        fn panic(_: &core::panic::PanicInfo) -> ! {
            unsafe { $crate::syscalls::abort() }
        }
    };
}

/// Whether two addresses are equal, stopping at the first word that differs.
#[inline(always)]
pub fn same(a: *const Address, b: *const Address) -> bool {
    let (a, b) = (a.cast::<u64>(), b.cast::<u64>());
    // SAFETY: both are 32 bytes, and sBPF loads words from any address.
    unsafe {
        a.read_unaligned() == b.read_unaligned()
            && a.add(1).read_unaligned() == b.add(1).read_unaligned()
            && a.add(2).read_unaligned() == b.add(2).read_unaligned()
            && a.add(3).read_unaligned() == b.add(3).read_unaligned()
    }
}

/// Whether the address at `a` is `B`, whose words become immediates instead of loads.
#[inline(always)]
pub fn is(a: *const Address, b: &Address) -> bool {
    let word = |i: usize| u64::from_le_bytes([b[i], b[i + 1], b[i + 2], b[i + 3], b[i + 4], b[i + 5], b[i + 6], b[i + 7]]);
    let a = a.cast::<u64>();
    // SAFETY: as in `same`.
    unsafe {
        a.read_unaligned() == word(0) && a.add(1).read_unaligned() == word(8) && a.add(2).read_unaligned() == word(16) && a.add(3).read_unaligned() == word(24)
    }
}

/// The two entry registers: the serialized input, and the first byte of the instruction's data (SIMD-0321).
#[derive(Clone, Copy)]
pub struct Context {
    pub input: *mut u8,
    pub data: *const u8,
}

impl Context {
    #[inline(always)]
    pub fn account_count(&self) -> u64 {
        // SAFETY: the input starts with this number.
        unsafe { *self.input.cast::<u64>() }
    }
    #[inline(always)]
    pub fn data_len(&self) -> u64 {
        // SAFETY: the length is the word before the data.
        unsafe { *self.data.cast::<u64>().sub(1) }
    }
    /// The program's address, which follows the data.
    #[inline(always)]
    pub fn program(&self) -> *const Address {
        self.data.wrapping_add(self.data_len() as usize).cast()
    }
    /// The first account, which can never be a duplicate. Check that there is one.
    #[inline(always)]
    pub fn first(&self) -> Account {
        Account(self.input.wrapping_add(8).cast())
    }
    /// The loader's table of pointers to the accounts (SIMD-0449).
    #[inline(always)]
    pub fn table(&self) -> *const Account {
        ((self.data as u64 + self.data_len() + 39) & !7) as *const Account
    }
    /// The first `N` accounts. More are allowed.
    #[inline(always)]
    pub fn accounts<const N: usize>(&self) -> Result<[Account; N], ProgramError> {
        ensure!(self.account_count() >= N as u64, ProgramError::NotEnoughAccountKeys);
        // SAFETY: the table has a pointer for each account.
        Ok(unsafe { *self.table().cast() })
    }
    /// The instruction's data as a `T`, if it has exactly that size.
    ///
    /// # Safety
    /// `T` must be valid for any bytes, and aligned to at most 8.
    #[inline(always)]
    pub unsafe fn data<T: Copy>(&self) -> Result<T, ProgramError> {
        ensure!(self.data_len() == size_of::<T>() as u64, ProgramError::InvalidInstructionData);
        Ok(*self.data.cast())
    }
}

/// An account's header, as the loader writes it. The data follows.
#[repr(C)]
pub struct Header {
    pub duplicate: u8,
    pub signer: u8,
    pub writable: u8,
    pub executable: u8,
    pub padding: [u8; 4],
    pub address: Address,
    pub owner: Address,
    pub lamports: u64,
    pub data_len: u64,
}

#[derive(Clone, Copy)]
#[repr(transparent)]
pub struct Account(pub *mut Header);

impl core::ops::Deref for Account {
    type Target = Header;
    #[inline(always)]
    fn deref(&self) -> &Header {
        // SAFETY: every `Account` comes from the loader's table or its first place.
        unsafe { &*self.0 }
    }
}

impl Account {
    #[inline(always)]
    pub fn data(&self) -> *mut u8 {
        self.0.wrapping_add(1).cast()
    }
    /// The data as a `T`, if it has exactly that size.
    ///
    /// # Safety
    /// `T` must be valid for any bytes and aligned to at most 8, and nothing may write the data while it is read.
    #[inline(always)]
    pub unsafe fn state<'a, T>(self) -> Result<&'a T, ProgramError> {
        ensure!(self.data_len == size_of::<T>() as u64, ProgramError::InvalidAccountData);
        Ok(&*self.data().cast())
    }
    /// Empties the account and gives it back to the system program.
    #[inline(always)]
    pub fn close(self) {
        // SAFETY: the header is the loader's, and writable if the account is.
        unsafe {
            (*self.0).lamports = 0;
            (*self.0).data_len = 0;
            (&raw mut (*self.0).owner).cast::<[u64; 4]>().write([0; 4]);
        }
    }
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
    pub fn load<'a>(account: Account) -> Result<&'a Self, ProgramError> {
        ensure!(is(&account.owner, &TOKEN_PROGRAM), ProgramError::InvalidAccountOwner);
        // SAFETY: packed bytes and integers. What is used after a call is copied before it.
        let token: &Self = unsafe { account.state()? };
        ensure!(token.state != 0, ProgramError::UninitializedAccount);
        Ok(token)
    }
}

/// `SolSignerSeed`: one part of what an address is derived from.
#[repr(C)]
#[derive(Clone, Copy)]
pub struct Slice {
    pub at: *const u8,
    pub len: u64,
}

#[inline(always)]
pub fn slice<T>(value: *const T) -> Slice {
    Slice { at: value.cast(), len: size_of::<T>() as u64 }
}

/// Fails unless `account` is the address `seeds` give, the last one being its bump.
#[inline(always)]
pub fn require_address<const N: usize>(account: Account, seeds: &[Slice; N], program: *const Address) -> ProgramResult {
    let mut derived = MaybeUninit::<Address>::uninit();
    // SAFETY: the seeds are live, and the output has room.
    let status = unsafe { syscalls::sol_create_program_address(seeds.as_ptr().cast(), N as u64, program.cast(), derived.as_mut_ptr().cast()) };
    ensure!(status == 0 && same(&account.address, derived.as_ptr()), ProgramError::InvalidSeeds);
    Ok(())
}

/// What a derived address hashes after its seeds and the program's address.
pub static MARKER: [u8; 21] = *b"ProgramDerivedAddress";

/// `require_address` by its hash: only for an account that this program owns, or signs for with the same seeds in
/// the same instruction. See `Seeds.require_owned_or_signed` in the Blood SDK.
#[inline(always)]
pub fn require_owned_or_signed<const N: usize>(account: Account, parts: &[Slice; N]) -> ProgramResult {
    let mut derived = MaybeUninit::<Address>::uninit();
    // SAFETY: the parts are live, and the output has room. It fails only by ending the transaction.
    unsafe { syscalls::sol_sha256(parts.as_ptr().cast(), N as u64, derived.as_mut_ptr().cast()) };
    ensure!(same(&account.address, derived.as_ptr()), ProgramError::InvalidSeeds);
    Ok(())
}

/// `SolAccountMeta`, with both flags in one store: writable is the low byte, signer the high one.
#[repr(C)]
pub struct Meta {
    address: *const Address,
    flags: u16,
}

pub const READ: u16 = 0;
pub const WRITE: u16 = 1;
pub const SIGN: u16 = 0x100;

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
struct Instruction<T> {
    program: *const Address,
    metas: *const Meta,
    metas_len: u64,
    data: *const T,
    data_len: u64,
}

/// Calls `program`, signing for the address `seeds` give unless there are none.
#[inline(always)]
pub fn invoke<T, const N: usize>(program: Account, accounts: [(Account, u16); N], data: &T, seeds: &[Slice]) {
    let metas = accounts.map(|(a, flags)| Meta { address: &a.address, flags });
    let infos = accounts.map(|(a, _)| Info {
        address: &a.address,
        lamports: &a.lamports,
        data_len: a.data_len,
        data: a.data(),
        owner: &a.owner,
        unused: MaybeUninit::uninit(),
    });
    let instruction = Instruction { program: &program.address, metas: metas.as_ptr(), metas_len: N as u64, data, data_len: size_of::<T>() as u64 };
    let signer = Slice { at: seeds.as_ptr().cast(), len: seeds.len() as u64 };
    // SAFETY: everything pointed to outlives the call. A callee that fails ends the transaction.
    unsafe {
        syscalls::sol_invoke_signed_c(
            (&raw const instruction).cast(),
            infos.as_ptr().cast(),
            N as u64,
            (&raw const signer).cast(),
            u64::from(!seeds.is_empty()),
        )
    };
}

/// Moves lamports from an account of the system program. `seeds` as in `invoke`.
#[inline(always)]
pub fn transfer(program: Account, from: Account, to: Account, lamports: u64, seeds: &[Slice]) -> ProgramResult {
    #[repr(C, packed)]
    struct Data(u32, u64);
    ensure!(is(&program.address, &SYSTEM_PROGRAM), ProgramError::IncorrectProgramId);
    invoke(program, [(from, WRITE | SIGN), (to, WRITE)], &Data(2, lamports), seeds);
    Ok(())
}

/// Fails unless `program` is the SPL Token program. Check it once before the calls below.
#[inline(always)]
pub fn require_token_program(program: Account) -> ProgramResult {
    ensure!(is(&program.address, &TOKEN_PROGRAM), ProgramError::IncorrectProgramId);
    Ok(())
}

/// Moves tokens. `seeds` as in `invoke`.
#[inline(always)]
pub fn token_transfer(program: Account, from: Account, to: Account, authority: Account, amount: u64, seeds: &[Slice]) {
    #[repr(C, packed)]
    struct Data(u8, u64);
    invoke(program, [(from, WRITE), (to, WRITE), (authority, SIGN)], &Data(3, amount), seeds);
}

/// Moves tokens, if the mint is the one meant and has that many decimals.
#[inline(always)]
pub fn token_transfer_checked(program: Account, from: Account, mint: Account, to: Account, authority: Account, amount: u64, decimals: u8, seeds: &[Slice]) {
    #[repr(C, packed)]
    struct Data(u8, u64, u8);
    invoke(program, [(from, WRITE), (mint, READ), (to, WRITE), (authority, SIGN)], &Data(12, amount, decimals), seeds);
}

/// Closes an empty token account and sends its lamports to `to`. `seeds` as in `invoke`.
#[inline(always)]
pub fn token_close(program: Account, account: Account, to: Account, authority: Account, seeds: &[Slice]) {
    invoke(program, [(account, WRITE), (to, WRITE), (authority, SIGN)], &9u8, seeds);
}

/// Makes `value` the instruction's return data.
#[inline(always)]
pub fn return_u64(value: u64) {
    // SAFETY: the pointer and the length describe `value`.
    unsafe { syscalls::sol_set_return_data((&raw const value).cast(), 8) }
}

/// The clock's unix time.
#[inline(always)]
pub fn unix_time() -> Result<i64, ProgramError> {
    /// `SysvarC1ock11111111111111111111111111111111`.
    static CLOCK: Address = [
        6, 167, 213, 23, 24, 199, 116, 201, 40, 86, 99, 152, 105, 29, 94, 182, 139, 94, 184, 163, 155, 75, 109, 92, 115, 85, 91, 33, 0, 0, 0, 0,
    ];
    let mut time = MaybeUninit::<i64>::uninit();
    // SAFETY: the output has room for the 8 bytes at offset 32.
    let status = unsafe { syscalls::sol_get_sysvar(CLOCK.as_ptr(), time.as_mut_ptr().cast(), 32, 8) };
    ensure!(status == 0, ProgramError::UnsupportedSysvar);
    // SAFETY: the syscall succeeded, so it wrote them.
    Ok(unsafe { time.assume_init() })
}
