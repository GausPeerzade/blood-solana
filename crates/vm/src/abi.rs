//! Compares the layouts named in `sdk/abi.blood` with what Solana's own code writes. Blood sees only numbers there, so a
//! wrong one, or one that a new version of Solana moves, would otherwise show as a program that reads the wrong bytes.

use litesvm::LiteSVM;
use solana_account::{Account, AccountSharedData};
use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};
use solana_keypair::Keypair;
use solana_message::Message;
use solana_program_runtime::serialization::serialize_parameters;
use solana_rent::Rent;
use solana_signer::Signer;
use solana_transaction::Transaction;
use solana_transaction_context::{instruction_accounts::InstructionAccount, transaction::TransactionContext};
use std::cell::RefCell;
use std::collections::BTreeMap;

/// The constants of `sdk/abi.blood`, and which of them a test compared.
struct Layout {
    names: BTreeMap<&'static str, usize>,
    used: RefCell<Vec<&'static str>>,
}

impl Layout {
    fn read() -> Self {
        let mut names = BTreeMap::new();
        for line in include_str!("../../../sdk/abi.blood").lines() {
            let Some((_, rest)) = line.split_once("const ") else { continue };
            let (name, value) = rest.split_once(": u64 = ").expect("every constant is a u64");
            assert!(names.insert(name, value.parse().expect("written as a plain number")).is_none());
        }
        Layout { names, used: RefCell::default() }
    }

    fn at(&self, name: &'static str) -> usize {
        self.used.borrow_mut().push(name);
        self.names[name]
    }

    /// Every constant whose name starts with one of `prefixes` was compared.
    fn done(self, prefixes: &[&str]) {
        let used = self.used.into_inner();
        for name in self.names.keys().filter(|n| prefixes.iter().any(|p| n.starts_with(p))) {
            assert!(used.contains(name), "nothing compares {name}");
        }
    }
}

fn u64_at(bytes: &[u8], at: usize) -> u64 {
    u64::from_le_bytes(bytes[at..at + 8].try_into().unwrap())
}

const PROGRAM: Address = Address::new_from_array([7; 32]);
const FIRST: Address = Address::new_from_array([1; 32]);
const SECOND: Address = Address::new_from_array([2; 32]);
const THIRD: Address = Address::new_from_array([6; 32]);
const OWNER: Address = Address::new_from_array([3; 32]);
const DATA: [u8; 5] = [9, 8, 7, 6, 5];

/// An instruction with an account that signs, one that is writable, the first again, and one that is executable.
fn with_input(check: impl FnOnce(&solana_transaction_context::instruction::InstructionContext)) {
    let account = |lamports, data: &[u8], executable, owner| AccountSharedData::from(Account { lamports, data: data.to_vec(), owner, executable, rent_epoch: 0 });
    let accounts = vec![
        (PROGRAM, account(1, &[], true, OWNER)),
        (FIRST, account(1111, &[0xaa; 3], false, OWNER)),
        (SECOND, account(2222, &[0xbb; 8], false, OWNER)),
        (THIRD, account(3333, &[], true, OWNER)),
    ];
    let mut context = TransactionContext::new(accounts, Rent::default(), 5, 64, 1);
    let list = vec![InstructionAccount::new(1, true, false), InstructionAccount::new(2, false, true), InstructionAccount::new(1, true, false), InstructionAccount::new(3, false, false)];
    context.configure_top_level_instruction_for_tests(0, list, DATA.to_vec()).unwrap();
    context.push().unwrap();
    check(&context.get_current_instruction_context().unwrap());
}

#[test]
fn the_input_is_where_the_sdk_reads_it() {
    let abi = Layout::read();
    let base = solana_sbpf::ebpf::MM_INPUT_START;
    with_input(|instruction| {
        // In one piece, so that the bytes can be read here.
        let (memory, _, accounts, data) = serialize_parameters(instruction, false, false, true).unwrap();
        let bytes = memory.as_slice();
        assert_eq!(u64_at(bytes, 0), 4);
        let headers: Vec<usize> = accounts.iter().map(|a| (a.vm_addr - base) as usize).collect();
        assert_eq!(headers[0], abi.at("INPUT_FIRST_ACCOUNT"));
        let expected = [
            (headers[0], FIRST, 1111, &[0xaa; 3][..], [1, 0, 0]),
            (headers[1], SECOND, 2222, &[0xbb; 8][..], [0, 1, 0]),
            (headers[3], THIRD, 3333, &[][..], [0, 0, 1]),
        ];
        for (header, address, lamports, contents, flags) in expected {
            let h = &bytes[header..];
            assert_eq!([h[abi.at("ACCOUNT_SIGNER")], h[abi.at("ACCOUNT_WRITABLE")], h[abi.at("ACCOUNT_EXECUTABLE")]], flags);
            assert_eq!(h[abi.at("ACCOUNT_ADDRESS")..][..32], address.to_bytes());
            assert_eq!(h[abi.at("ACCOUNT_OWNER")..][..32], OWNER.to_bytes());
            assert_eq!(u64_at(h, abi.at("ACCOUNT_LAMPORTS")), lamports);
            assert_eq!(u64_at(h, abi.at("ACCOUNT_DATA_LEN")), contents.len() as u64);
            assert_eq!(&h[abi.at("ACCOUNT_DATA")..][..contents.len()], contents);
        }
        // `r2`: the data, after its length and before the program's address and the table of accounts.
        let data = if data as u64 >= base { data - base as usize } else { data };
        assert_eq!(u64_at(bytes, data - 8), DATA.len() as u64);
        assert_eq!(bytes[data..data + DATA.len()], DATA);
        assert_eq!(bytes[data + DATA.len()..][..32], PROGRAM.to_bytes());
        let table = (data + DATA.len() + 39) & !7;
        let pointers: Vec<u64> = (0..4).map(|i| u64_at(bytes, table + i * 8)).collect();
        assert_eq!(pointers, [headers[0], headers[1], headers[0], headers[3]].map(|h| base + h as u64));
    });
    abi.done(&["INPUT_", "ACCOUNT_"]);
}

/// Mainnet maps the data of accounts instead of copying it. The addresses that programs see must stay the same distance apart.
#[test]
fn accounts_keep_that_layout_with_mainnets_features() {
    let abi = Layout::read();
    let features = LiteSVM::mainnet_feature_set().runtime_features();
    assert!(features.direct_account_pointers_in_program_input, "the SDK reads the table of accounts");
    with_input(|instruction| {
        let (_, _, accounts, _) = serialize_parameters(instruction, features.virtual_address_space_adjustments, features.account_data_direct_mapping, true).unwrap();
        for a in &accounts {
            assert_eq!(a.vm_key_addr - a.vm_addr, abi.at("ACCOUNT_ADDRESS") as u64);
            assert_eq!(a.vm_owner_addr - a.vm_addr, abi.at("ACCOUNT_OWNER") as u64);
            assert_eq!(a.vm_lamports_addr - a.vm_addr, abi.at("ACCOUNT_LAMPORTS") as u64);
            assert_eq!(a.vm_data_addr - a.vm_addr, abi.at("ACCOUNT_DATA") as u64);
        }
    });
}

#[test]
fn sysvars_are_where_the_sdk_reads_them() {
    let abi = Layout::read();
    let mut svm = LiteSVM::new();
    svm.set_sysvar(&solana_clock::Clock { slot: 11, epoch_start_timestamp: 12, epoch: 13, leader_schedule_epoch: 14, unix_timestamp: 15 });
    let clock = svm.get_account(&"SysvarC1ock11111111111111111111111111111111".parse().unwrap()).unwrap().data;
    assert_eq!(clock.len(), abi.at("CLOCK_LEN"));
    for (name, value) in [("CLOCK_SLOT", 11), ("CLOCK_EPOCH_START", 12), ("CLOCK_EPOCH", 13), ("CLOCK_LEADER_SCHEDULE_EPOCH", 14), ("CLOCK_UNIX_TIME", 15)] {
        assert_eq!(u64_at(&clock, abi.at(name)), value, "{name}");
    }
    let rent = svm.get_account(&"SysvarRent111111111111111111111111111111111".parse().unwrap()).unwrap().data;
    assert_eq!(abi.at("RENT_READ"), abi.at("RENT_YEARS") + 8);
    assert!(rent.len() >= abi.at("RENT_READ"));
    let years = f64::from_bits(u64_at(&rent, abi.at("RENT_YEARS")));
    assert!(years == 1.0 || years == 2.0, "the SDK knows no other");
    for len in [0, 1, 165, 10_000] {
        let least = (len + abi.at("RENT_OVERHEAD")) as u64 * u64_at(&rent, abi.at("RENT_RATE")) * years as u64;
        assert_eq!(svm.minimum_balance_for_rent_exemption(len), least);
    }
    abi.done(&["CLOCK_", "RENT_"]);
}

/// The token program itself writes the accounts that are read here.
#[test]
fn token_accounts_and_mints_are_what_the_token_program_writes() {
    let abi = Layout::read();
    let token: Address = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA".parse().unwrap();
    let owner = Keypair::new_from_array([5; 32]);
    let (mint, account, other) = (FIRST, SECOND, Address::new_from_array([4; 32]));
    let mut svm = LiteSVM::new();
    svm.airdrop(&owner.pubkey(), 10_000_000_000).unwrap();
    for (address, len) in [(mint, abi.at("MINT_LEN")), (account, abi.at("TOKEN_ACCOUNT_LEN"))] {
        // The token program refuses any other length.
        svm.set_account(address, Account { lamports: 1_000_000_000, data: vec![0; len], owner: token, executable: false, rent_epoch: 0 }).unwrap();
    }
    let me = owner.pubkey();
    let data = |parts: &[&[u8]]| parts.concat();
    let (writable, signer) = (|a| AccountMeta::new(a, false), AccountMeta::new_readonly(me, true));
    let mut run = |steps: Vec<(Vec<AccountMeta>, Vec<u8>)>| {
        let steps: Vec<Instruction> = steps.into_iter().map(|(accounts, data)| Instruction { program_id: token, accounts, data }).collect();
        svm.send_transaction(Transaction::new(&[&owner], Message::new(&steps, Some(&me)), svm.latest_blockhash())).unwrap();
        [mint, account].map(|a| svm.get_account(&a).unwrap().data)
    };
    let [m, t] = run(vec![
        // Mint with 6 decimals, account, 12345 tokens.
        (vec![writable(mint)], data(&[&[20, 6], me.as_ref(), &[0]])),
        (vec![writable(account), AccountMeta::new_readonly(mint, false)], data(&[&[18], me.as_ref()])),
        (vec![writable(mint), writable(account), signer.clone()], data(&[&[7], &12345u64.to_le_bytes()])),
    ]);
    let tag = |bytes: &[u8], at: usize| u32::from_le_bytes(bytes[at..at + 4].try_into().unwrap());
    assert_eq!(tag(&m, abi.at("MINT_AUTHORITY")), 1);
    assert_eq!(m[abi.at("MINT_AUTHORITY_ADDRESS")..][..32], me.to_bytes());
    assert_eq!(u64_at(&m, abi.at("MINT_SUPPLY")), 12345);
    assert_eq!((m[abi.at("MINT_DECIMALS")], m[abi.at("MINT_INITIALIZED")]), (6, 1));
    assert_eq!(t[abi.at("TOKEN_MINT")..][..32], mint.to_bytes());
    assert_eq!(t[abi.at("TOKEN_OWNER")..][..32], me.to_bytes());
    assert_eq!(u64_at(&t, abi.at("TOKEN_AMOUNT")), 12345);
    assert_eq!(t[abi.at("TOKEN_STATE")], 1);
    let rights = |t: &[u8]| [tag(t, abi.at("TOKEN_DELEGATE")), tag(t, abi.at("TOKEN_CLOSE_AUTHORITY"))];
    assert_eq!(rights(&t), [0, 0]);
    let [_, t] = run(vec![(vec![writable(account), AccountMeta::new_readonly(other, false), signer.clone()], data(&[&[4], &0u64.to_le_bytes()]))]);
    assert_eq!(rights(&t), [1, 0], "a delegate for an amount of 0");
    // The authority to close, which is kind 3.
    let [_, t] = run(vec![(vec![writable(account), signer], data(&[&[6, 3, 1], other.as_ref()]))]);
    assert_eq!(rights(&t), [1, 1]);
    abi.done(&["TOKEN_", "MINT_"]);
}
