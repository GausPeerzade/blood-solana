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

#[derive(Clone)]
pub struct Case {
    /// The address the program is put at.
    pub program: Address,
    /// Unix time, or the VM's own.
    pub now: Option<i64>,
    pub accounts: Vec<(Address, Given)>,
    /// Secret keys. The first pays the fee and gets lamports for it.
    signers: Vec<[u8; 32]>,
    pub metas: Vec<AccountMeta>,
    pub data: Vec<u8>,
    /// Accounts to give back as they are afterwards.
    pub wanted: Vec<Address>,
}

/// An account that exists before the instruction.
#[derive(Clone)]
pub struct Given {
    /// The least that exempts it from rent unless set.
    pub lamports: Option<u64>,
    pub owner: Address,
    pub data: Vec<u8>,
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

impl Case {
    pub fn read(r: &mut Reader) -> Result<Case, String> {
        let address = |r: &mut Reader| r.array().map(Address::new_from_array);
        Ok(Case {
            program: address(r)?,
            now: r.option(|r| Ok(r.u64()? as i64))?,
            accounts: r.list(|r| Ok((address(r)?, Given { lamports: r.option(Reader::u64)?, owner: address(r)?, data: r.bytes()?.to_vec() })))?,
            signers: r.list(Reader::array)?,
            metas: r.list(|r| Ok(AccountMeta { pubkey: address(r)?, is_signer: r.u8()? != 0, is_writable: r.u8()? != 0 }))?,
            data: r.bytes()?.to_vec(),
            wanted: r.list(address)?,
        })
    }

    /// Leaves out the keys that sign for nothing, which a transaction refuses. The first pays, so it stays.
    pub fn drop_idle_signers(&mut self) {
        let mut first = true;
        self.signers.retain(|s| {
            let address = Keypair::new_from_array(*s).pubkey();
            std::mem::take(&mut first) || self.metas.iter().any(|m| m.is_signer && m.pubkey == address)
        });
    }

    /// Fails if the VM did not get as far as running the instruction. The index says which account it
    /// refused, if it was one.
    pub fn run(&self, program: &[u8], mut svm: LiteSVM) -> Result<Done, (Option<usize>, String)> {
        add(&mut svm, self.program, program)?;
        self.run_added(svm)
    }

    /// The same on a VM that already has the program.
    fn run_added(&self, mut svm: LiteSVM) -> Result<Done, (Option<usize>, String)> {
        let refused = |e: String| (None, e);
        if let Some(now) = self.now {
            let mut clock = svm.get_sysvar::<solana_clock::Clock>();
            clock.unix_timestamp = now;
            svm.set_sysvar(&clock);
        }
        let signers: Vec<Keypair> = self.signers.iter().map(|s| Keypair::new_from_array(*s)).collect();
        let payer = signers.first().ok_or_else(|| refused("no fee payer".into()))?.pubkey();
        svm.airdrop(&payer, 1_000_000_000).map_err(|e| refused(format!("{e:?}")))?;
        for (i, (address, a)) in self.accounts.iter().enumerate() {
            let lamports = a.lamports.unwrap_or_else(|| svm.minimum_balance_for_rent_exemption(a.data.len()));
            let account = Account { lamports, data: a.data.clone(), owner: a.owner, executable: false, rent_epoch: 0 };
            svm.set_account(*address, account).map_err(|e| (Some(i), format!("{e:?}")))?;
        }
        let instruction = Instruction { program_id: self.program, accounts: self.metas.clone(), data: self.data.clone() };
        let message = Message::new(&[instruction], Some(&payer));
        let transaction = Transaction::new(&signers.iter().collect::<Vec<_>>(), message, svm.latest_blockhash());
        let (result, meta) = match svm.send_transaction(transaction) {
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

fn add(svm: &mut LiteSVM, address: Address, program: &[u8]) -> Result<(), (Option<usize>, String)> {
    svm.add_program(address, program).map_err(|e| (None, format!("the VM refused the program: {e:?}")))
}

pub type Outcome = Result<Done, (Option<usize>, String)>;

/// Runs the cases side by side, each on a VM of its own, and answers in their order.
pub fn all(program: &[u8], cases: &[Case], traced: bool) -> Vec<Outcome> {
    if traced {
        return side_by_side(cases.len(), || (), |(), n| {
            let (svm, seen) = trace::vm(cases[n].program);
            let mut done = cases[n].run(program, svm)?;
            done.memory = Some(*seen.lock().unwrap());
            Ok(done)
        });
    }
    // Making a VM and loading the program take most of a case's time, so each thread does it once and every case gets a copy.
    let fresh = || {
        let mut svm = LiteSVM::new();
        let address = cases[0].program;
        add(&mut svm, address, program).map(|()| (address, svm))
    };
    side_by_side(cases.len(), fresh, |loaded, n| match loaded {
        Ok((address, svm)) if *address == cases[n].program => cases[n].run_added(svm.clone()),
        _ => cases[n].run(program, LiteSVM::new()),
    })
}

/// The results of `work` for every number below `count`, in order, by as many threads as there are processors. Each thread gets
/// something of its own from `start`.
pub fn side_by_side<S, T: Send>(count: usize, start: impl Fn() -> S + Sync, work: impl Fn(&S, usize) -> T + Sync) -> Vec<T> {
    let width = std::thread::available_parallelism().map_or(4, usize::from);
    let next = std::sync::atomic::AtomicUsize::new(0);
    let mut results: Vec<(usize, T)> = std::thread::scope(|s| {
        let worker = || {
            let mut mine = Vec::new();
            let own = start();
            loop {
                let n = next.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                if n >= count {
                    return mine;
                }
                mine.push((n, work(&own, n)));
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
