//! One instruction on a fresh VM.

use crate::trace::{self, Memory};
use crate::wire::{Reader, Writer};
use litesvm::LiteSVM;
use solana_account::Account;
use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};
use solana_keypair::Keypair;
use solana_message::Message;
use solana_signer::Signer;
use solana_transaction::Transaction;
use std::borrow::Cow;
use std::collections::HashMap;
use std::sync::OnceLock;

#[derive(Clone)]
pub struct Case<'a> {
    /// The address the program is put at.
    pub program: Address,
    /// Unix time, or the VM's own.
    pub now: Option<i64>,
    pub accounts: Vec<(Address, Given<'a>)>,
    /// Whoever there is a secret key for. The first pays the fee and gets lamports for it.
    signers: Vec<Address>,
    pub metas: Vec<AccountMeta>,
    pub data: Vec<u8>,
    /// Accounts to give back as they are afterwards.
    pub wanted: Vec<Address>,
}

/// An account that exists before the instruction.
#[derive(Clone)]
pub struct Given<'a> {
    /// The least that exempts it from rent unless set.
    pub lamports: Option<u64>,
    pub owner: Address,
    /// Still in the request, unless it was changed: all of it can be many megabytes.
    pub data: Cow<'a, [u8]>,
}

pub struct Done {
    /// `ok`, or the name of the instruction's error.
    pub result: String,
    units: u64,
    logs: Vec<String>,
    pub return_data: Vec<u8>,
    pub accounts: Vec<Option<Account>>,
    memory: Option<Memory>,
}

impl Done {
    /// Whether the transaction was refused before any program ran. The first thing a program that runs logs is that.
    pub fn logs_nothing(&self) -> bool {
        self.logs.is_empty()
    }
}

impl<'a> Case<'a> {
    pub fn list(r: &mut Reader<'a>) -> Result<Vec<Self>, String> {
        // Most cases have the same few keys, and an address takes longer to derive than the rest of a case to read.
        let mut keys = HashMap::new();
        r.list(|r| Case::read(r, &mut keys))
    }

    fn read(r: &mut Reader<'a>, keys: &mut HashMap<[u8; 32], Address>) -> Result<Self, String> {
        let address = |r: &mut Reader| r.array().map(Address::new_from_array);
        Ok(Case {
            program: address(r)?,
            now: r.option(|r| Ok(r.u64()? as i64))?,
            accounts: r.list(|r| Ok((address(r)?, Given { lamports: r.option(Reader::u64)?, owner: address(r)?, data: r.bytes()?.into() })))?,
            signers: r.list(|r| {
                let secret = r.array()?;
                Ok(*keys.entry(secret).or_insert_with(|| Keypair::new_from_array(secret).pubkey()))
            })?,
            metas: r.list(|r| Ok(AccountMeta { pubkey: address(r)?, is_signer: r.u8()? != 0, is_writable: r.u8()? != 0 }))?,
            data: r.bytes()?.to_vec(),
            wanted: r.list(address)?,
        })
    }

    /// Leaves out the keys that sign for nothing, which a transaction refuses. The first pays, so it stays.
    pub fn drop_idle_signers(&mut self) {
        let mut first = true;
        self.signers.retain(|s| std::mem::take(&mut first) || self.metas.iter().any(|m| m.is_signer && m.pubkey == *s));
    }

    /// Runs the instruction on `svm`, a copy of one that has the program.
    fn run(&self, mut svm: LiteSVM) -> Outcome {
        let refused = |e: &str| (None, e.to_string());
        if let Some(now) = self.now {
            let mut clock = svm.get_sysvar::<solana_clock::Clock>();
            clock.unix_timestamp = now;
            svm.set_sysvar(&clock);
        }
        let payer = *self.signers.first().ok_or_else(|| refused("no fee payer"))?;
        svm.set_account(payer, airdropped()).map_err(|e| refused(&format!("{e:?}")))?;
        for (i, (address, a)) in self.accounts.iter().enumerate() {
            let lamports = a.lamports.unwrap_or_else(|| svm.minimum_balance_for_rent_exemption(a.data.len()));
            let account = Account { lamports, data: a.data.to_vec(), owner: a.owner, executable: false, rent_epoch: 0 };
            svm.set_account(*address, account).map_err(|e| (Some(i), format!("{e:?}")))?;
        }
        let instruction = Instruction { program_id: self.program, accounts: self.metas.clone(), data: self.data.clone() };
        let mut message = Message::new(&[instruction], Some(&payer));
        message.recent_blockhash = svm.latest_blockhash();
        // The VM does not check signatures, so that nobody has to make them. What they would say is checked here.
        let signing = message.signer_keys();
        if signing.iter().any(|a| !self.signers.contains(a)) || self.signers.iter().any(|a| !signing.contains(&a)) {
            return Err(refused("the keys are not those of the accounts that sign"));
        }
        let (result, meta) = match svm.send_transaction(Transaction::new_unsigned(message)) {
            Ok(meta) => ("ok".to_string(), meta),
            Err(e) => {
                let text = format!("{:?}", e.err);
                let inner = text.strip_prefix("InstructionError(0, ").and_then(|t| t.strip_suffix(')'));
                (inner.unwrap_or(&text).to_string(), e.meta)
            }
        };
        Ok(Done {
            result,
            units: meta.compute_units_consumed,
            logs: meta.logs,
            return_data: meta.return_data.data,
            accounts: self.wanted.iter().map(|a| svm.get_account(a)).collect(),
            memory: None,
        })
    }
}

/// What `LiteSVM::airdrop` of 1 SOL leaves at an address that had nothing.
fn airdropped() -> Account {
    Account { lamports: 1_000_000_000, rent_epoch: u64::MAX, ..Account::default() }
}

/// What the VM did, or why it did not get as far as running the instruction. The index says which account it refused, if it
/// was one.
pub type Outcome = Result<Done, (Option<usize>, String)>;

/// A program on VMs of its own, one for each address that a case puts it at. Making a VM and loading a program take far longer
/// than a case does, so both are done once and every case gets a copy.
pub struct Loaded {
    vms: Vec<(Address, Result<LiteSVM, String>)>,
    traced: bool,
}

impl Loaded {
    pub fn new(program: &[u8], cases: &[Case], traced: bool) -> Self {
        let mut vms: Vec<(Address, Result<LiteSVM, String>)> = Vec::new();
        for case in cases {
            if vms.iter().all(|(address, _)| *address != case.program) {
                let mut svm = fresh(traced).clone();
                let added = svm.add_program(case.program, program);
                vms.push((case.program, added.map(|()| svm).map_err(|e| format!("the VM refused the program: {e:?}"))));
            }
        }
        Loaded { vms, traced }
    }

    /// `case` must be one of those it was made with, or put the program at the same address as one of them.
    pub fn run(&self, case: &Case) -> Outcome {
        let (_, svm) = self.vms.iter().find(|(address, _)| *address == case.program).expect("loaded for every case");
        let mut svm = svm.clone().map_err(|e| (None, e))?;
        if !self.traced {
            return case.run(svm);
        }
        let seen = trace::watch(&mut svm, case.program);
        let mut done = case.run(svm)?;
        done.memory = Some(*seen.lock().unwrap());
        Ok(done)
    }
}

/// The VM that every other one is a copy of. It keeps no history, because nobody asks for it.
fn fresh(traced: bool) -> &'static LiteSVM {
    static PLAIN: OnceLock<LiteSVM> = OnceLock::new();
    static TRACED: OnceLock<LiteSVM> = OnceLock::new();
    let vm = if traced { &TRACED } else { &PLAIN };
    let new = || if traced { LiteSVM::new_debuggable(true) } else { LiteSVM::new() };
    vm.get_or_init(|| new().with_sigverify(false).with_transaction_history(0))
}

/// Runs the cases side by side, each on a VM of its own, and answers in their order.
pub fn all(program: &[u8], cases: &[Case], traced: bool) -> Vec<Outcome> {
    let loaded = Loaded::new(program, cases, traced);
    side_by_side(cases.len(), |n| loaded.run(&cases[n]))
}

/// The results of `work` for every number below `count`, in order, by as many threads as there are processors.
pub fn side_by_side<T: Send>(count: usize, work: impl Fn(usize) -> T + Sync) -> Vec<T> {
    let width = std::thread::available_parallelism().map_or(4, usize::from);
    let next = std::sync::atomic::AtomicUsize::new(0);
    let mut results: Vec<(usize, T)> = std::thread::scope(|s| {
        let worker = || {
            let mut mine = Vec::new();
            loop {
                let n = next.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                if n >= count {
                    return mine;
                }
                mine.push((n, work(n)));
            }
        };
        let workers: Vec<_> = (0..width.min(count)).map(|_| s.spawn(worker)).collect();
        workers.into_iter().flat_map(|w| w.join().expect("a test case panicked")).collect()
    });
    results.sort_by_key(|(n, _)| *n);
    results.into_iter().map(|(_, r)| r).collect()
}

pub fn write(w: &mut Writer, outcome: &Outcome) {
    let done = match outcome {
        Err((account, why)) => {
            w.u8(0);
            w.count(account.map_or(0, |i| i + 1));
            return w.str(why);
        }
        Ok(done) => done,
    };
    w.u8(1);
    w.str(&done.result);
    w.u64(done.units);
    w.count(done.logs.len());
    done.logs.iter().for_each(|l| w.str(l));
    w.bytes(&done.return_data);
    for account in &done.accounts {
        w.u8(account.is_some().into());
        if let Some(a) = account {
            w.u64(a.lamports);
            w.0.extend(a.owner.as_ref());
            w.bytes(&a.data);
        }
    }
    if let Some(m) = done.memory {
        w.u64(m.stack);
        w.u64(m.heap);
        w.u64(m.own_units);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A transfer of the system program's, in place of a program's instruction: nothing has to be built for it.
    fn transfer(signers: Vec<Address>, from: Address, to: Address) -> Case<'static> {
        Case {
            program: Address::default(),
            now: None,
            accounts: Vec::new(),
            signers,
            metas: vec![AccountMeta::new(from, true), AccountMeta::new(to, false)],
            data: [&2u32.to_le_bytes()[..], &1_000_000u64.to_le_bytes()].concat(),
            wanted: vec![from, to],
        }
    }

    #[test]
    fn the_payer_has_what_an_airdrop_gives() {
        let payer = Address::new_from_array([1; 32]);
        let mut svm = LiteSVM::new();
        svm.airdrop(&payer, 1_000_000_000).unwrap();
        assert_eq!(svm.get_account(&payer), Some(airdropped()));
    }

    #[test]
    fn everyone_who_signs_needs_a_key_and_no_one_else_has_one() {
        let [a, b, c] = [1, 2, 3].map(|n| Address::new_from_array([n; 32]));
        let run = |signers: &[Address], from| transfer(signers.to_vec(), from, c).run(fresh(false).clone());
        assert_eq!(run(&[a], a).unwrap().result, "ok");
        for (signers, from) in [(&[a][..], b), (&[a, b], a), (&[], a)] {
            assert!(run(signers, from).is_err());
        }
    }
}
