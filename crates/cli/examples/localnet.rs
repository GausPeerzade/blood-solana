//! Calls programs that were deployed to a local validator, through its RPC interface, and compares
//! what they did and cost with what LiteSVM measured. `scripts/localnet.sh` runs it.
//!
//! It covers the programs whose accounts a client can create. `escrow`, `amm` and `lending` have no
//! instruction that sets up their state, so there only the deployment is tested.

use serde_json::{json, Value};
use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};
use solana_keypair::Keypair;
use solana_message::Message;
use solana_signer::Signer;
use solana_transaction::Transaction;
use std::collections::BTreeMap;
use std::io::{Read, Write};
use std::time::Duration;

const SYSTEM: Address = Address::new_from_array([0; 32]);
const TOKEN: &str = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA";

type Result<T> = std::result::Result<T, String>;

struct Rpc {
    host: String,
}

struct Done {
    units: u64,
    error: Value,
    return_data: Vec<u8>,
}

impl Rpc {
    fn call(&self, method: &str, params: Value) -> Result<Value> {
        let body = json!({ "jsonrpc": "2.0", "id": 1, "method": method, "params": params }).to_string();
        let text = |e: std::io::Error| format!("{method}: {e}");
        let mut stream = std::net::TcpStream::connect(&self.host).map_err(text)?;
        write!(stream, "POST / HTTP/1.0\r\nHost: {}\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{body}", self.host, body.len()).map_err(text)?;
        let mut answer = String::new();
        stream.read_to_string(&mut answer).map_err(text)?;
        let (_, json) = answer.split_once("\r\n\r\n").ok_or("no HTTP body")?;
        let mut value: Value = serde_json::from_str(json).map_err(|e| format!("{method}: {e}: {json}"))?;
        if !value["error"].is_null() {
            return Err(format!("{method}: {}", value["error"]));
        }
        Ok(value["result"].take())
    }

    /// Sends one transaction and waits until the cluster has confirmed it, whether or not it failed.
    fn send(&self, instructions: &[Instruction], signers: &[&Keypair]) -> Result<Done> {
        let hash = self.call("getLatestBlockhash", json!([{ "commitment": "confirmed" }]))?;
        let hash = hash["value"]["blockhash"].as_str().ok_or("no blockhash")?.parse().map_err(|e| format!("{e:?}"))?;
        let transaction = Transaction::new(signers, Message::new(instructions, Some(&signers[0].pubkey())), hash);
        // The wire format: how many signatures, the signatures, the message.
        let mut bytes = vec![transaction.signatures.len() as u8];
        transaction.signatures.iter().for_each(|s| bytes.extend(s.as_ref()));
        bytes.extend(transaction.message.serialize());
        let bytes = base64::Engine::encode(&base64::prelude::BASE64_STANDARD, bytes);
        let signature = self.call("sendTransaction", json!([bytes, { "encoding": "base64", "skipPreflight": true }]))?;
        for _ in 0..120 {
            let found = self.call("getTransaction", json!([signature, { "commitment": "confirmed", "encoding": "json" }]))?;
            if !found.is_null() {
                let meta = &found["meta"];
                let data = meta["returnData"]["data"][0].as_str().unwrap_or("");
                return Ok(Done {
                    units: meta["computeUnitsConsumed"].as_u64().ok_or("no compute units")?,
                    error: meta["err"].clone(),
                    return_data: base64::Engine::decode(&base64::prelude::BASE64_STANDARD, data).map_err(|e| e.to_string())?,
                });
            }
            std::thread::sleep(Duration::from_millis(250));
        }
        Err(format!("{signature} was not confirmed"))
    }

    fn account(&self, address: &Address) -> Result<(u64, Vec<u8>)> {
        let got = self.call("getAccountInfo", json!([address.to_string(), { "commitment": "confirmed", "encoding": "base64" }]))?;
        let data = got["value"]["data"][0].as_str().unwrap_or("");
        Ok((got["value"]["lamports"].as_u64().unwrap_or(0), base64::Engine::decode(&base64::prelude::BASE64_STANDARD, data).map_err(|e| e.to_string())?))
    }

    fn rent(&self, size: u64) -> Result<u64> {
        self.call("getMinimumBalanceForRentExemption", json!([size]))?.as_u64().ok_or("no rent".into())
    }
}

fn create(payer: &Keypair, new: &Keypair, lamports: u64, space: u64, owner: &Address) -> Instruction {
    let data = [&0u32.to_le_bytes()[..], &lamports.to_le_bytes(), &space.to_le_bytes(), owner.as_ref()].concat();
    Instruction { program_id: SYSTEM, accounts: vec![AccountMeta::new(payer.pubkey(), true), AccountMeta::new(new.pubkey(), true)], data }
}

struct Report {
    /// Compute units LiteSVM measured, by program and case.
    measured: BTreeMap<(String, String), u64>,
    failed: usize,
}

impl Report {
    fn check(&mut self, program: &str, case: &str, done: &Done, error: Value, holds: bool) {
        let expected = self.measured.get(&(program.into(), case.into()));
        let same_cost = expected.is_none_or(|e| *e == done.units);
        let ok = done.error == error && holds && same_cost;
        let note = expected.map_or(String::new(), |e| format!(", LiteSVM {e}"));
        println!("{}  {program}: {case} ({} CU{note})", if ok { "ok  " } else { "FAIL" }, done.units);
        if !ok {
            self.failed += 1;
            println!("      error {} (expected {error}), state as expected: {holds}", done.error);
        }
    }
}

fn run(host: &str, results: &str, payer: &str, programs: &BTreeMap<String, Address>) -> Result<usize> {
    let rpc = Rpc { host: host.into() };
    let payer: Vec<u8> = serde_json::from_str(&std::fs::read_to_string(payer).map_err(|e| e.to_string())?).map_err(|e| e.to_string())?;
    let payer = Keypair::try_from(&payer[..]).map_err(|e| e.to_string())?;
    let me = payer.pubkey();
    let program = |name: &str| programs.get(name).copied().ok_or(format!("no address for {name}"));

    let rows: Value = serde_json::from_str(&std::fs::read_to_string(results).map_err(|e| e.to_string())?).map_err(|e| e.to_string())?;
    let mut report = Report { measured: BTreeMap::new(), failed: 0 };
    for row in rows.as_array().ok_or("results are not a list")?.iter().filter(|r| r["label"] == "Blood") {
        for m in row["measured"].as_array().unwrap() {
            report.measured.insert((row["group"].as_str().unwrap().into(), m["case"].as_str().unwrap().into()), m["units"].as_u64().unwrap());
        }
    }
    let ok = Value::Null;
    let custom = |code: u32| json!({ "InstructionError": [0, { "Custom": code }] });

    let done = rpc.send(&[Instruction { program_id: program("noop")?, accounts: vec![], data: vec![] }], &[&payer])?;
    report.check("noop", "does nothing", &done, ok.clone(), true);

    let id = program("counter")?;
    let counter = Keypair::new();
    let made = rpc.send(&[create(&payer, &counter, rpc.rent(8)?, 8, &id)], &[&payer, &counter])?;
    if !made.error.is_null() {
        return Err(format!("cannot create the counter: {}", made.error));
    }
    let add = Instruction { program_id: id, accounts: vec![AccountMeta::new(counter.pubkey(), false)], data: vec![] };
    for want in 1..=3u64 {
        let done = rpc.send(std::slice::from_ref(&add), &[&payer])?;
        report.check("counter", "adds one", &done, ok.clone(), rpc.account(&counter.pubkey())?.1 == want.to_le_bytes());
    }
    let foreign = Keypair::new();
    rpc.send(&[create(&payer, &foreign, rpc.rent(8)?, 8, &program("noop")?)], &[&payer, &foreign])?;
    let done = rpc.send(&[Instruction { program_id: id, accounts: vec![AccountMeta::new(foreign.pubkey(), false)], data: vec![] }], &[&payer])?;
    let untouched = rpc.account(&foreign.pubkey())?.1 == [0; 8];
    report.check("counter", "refuses an account of another program", &done, json!({ "InstructionError": [0, "InvalidAccountOwner"] }), untouched);

    let mut x = 12345u64;
    for round in 0..10 {
        x = (x % 1_000_003) * 678 + round;
    }
    let data = [12345u64, 678, 10].map(u64::to_le_bytes).concat();
    let done = rpc.send(&[Instruction { program_id: program("arithmetic")?, accounts: vec![], data }], &[&payer])?;
    let trimmed = done.return_data.iter().copied().chain(std::iter::repeat(0)).take(8).eq(x.to_le_bytes());
    report.check("arithmetic", "ten rounds", &done, ok.clone(), trimmed);

    let id = program("pda")?;
    let (derived, bump) = Address::find_program_address(&[b"vault", me.as_ref()], &id);
    let accounts = vec![AccountMeta::new_readonly(me, false), AccountMeta::new_readonly(derived, false)];
    let done = rpc.send(&[Instruction { program_id: id, accounts: accounts.clone(), data: vec![1, bump] }], &[&payer])?;
    report.check("pda", "checks a known bump", &done, ok.clone(), true);
    let done = rpc.send(&[Instruction { program_id: id, accounts, data: vec![0] }], &[&payer])?;
    // Its cost depends on how many bumps the address needs.
    report.check("pda", "finds the bump of a new address", &done, ok.clone(), true);

    let to = Keypair::new().pubkey();
    let amount = 2_000_000_000u64;
    let accounts = vec![AccountMeta::new(me, true), AccountMeta::new(to, false), AccountMeta::new_readonly(SYSTEM, false)];
    let done = rpc.send(&[Instruction { program_id: program("cpi")?, accounts, data: amount.to_le_bytes().to_vec() }], &[&payer])?;
    report.check("cpi", "transfers", &done, ok.clone(), rpc.account(&to)?.0 == amount);

    let id = program("vault")?;
    let (vault, bump) = Address::find_program_address(&[b"vault", me.as_ref()], &id);
    let accounts = vec![AccountMeta::new(me, true), AccountMeta::new(vault, false), AccountMeta::new_readonly(SYSTEM, false)];
    let act = |action: u8, amount: u64| Instruction { program_id: id, accounts: accounts.clone(), data: [&[action, bump][..], &amount.to_le_bytes()].concat() };
    let done = rpc.send(&[act(0, amount)], &[&payer])?;
    report.check("vault", "deposits", &done, ok.clone(), rpc.account(&vault)?.0 == amount);
    let done = rpc.send(&[act(1, amount / 2)], &[&payer])?;
    report.check("vault", "withdraws", &done, ok.clone(), rpc.account(&vault)?.0 == amount / 2);
    let done = rpc.send(&[act(1, amount)], &[&payer])?;
    report.check("vault", "refuses more than it holds", &done, custom(1), rpc.account(&vault)?.0 == amount / 2);

    let token: Address = TOKEN.parse().unwrap();
    let (mint, from, into) = (Keypair::new(), Keypair::new(), Keypair::new());
    let call = |accounts: Vec<AccountMeta>, data: Vec<u8>| Instruction { program_id: token, accounts, data };
    let open = |new: &Keypair| call(vec![AccountMeta::new(new.pubkey(), false), AccountMeta::new_readonly(mint.pubkey(), false)], [&[18][..], me.as_ref()].concat());
    let made = rpc.send(
        &[
            create(&payer, &mint, rpc.rent(82)?, 82, &token),
            call(vec![AccountMeta::new(mint.pubkey(), false)], [&[20, 6][..], me.as_ref(), &[0]].concat()),
            create(&payer, &from, rpc.rent(165)?, 165, &token),
            open(&from),
            create(&payer, &into, rpc.rent(165)?, 165, &token),
            open(&into),
        ],
        &[&payer, &mint, &from, &into],
    )?;
    let minted = rpc.send(
        &[call(vec![AccountMeta::new(mint.pubkey(), false), AccountMeta::new(from.pubkey(), false), AccountMeta::new_readonly(me, true)], [&[7][..], &1000u64.to_le_bytes()].concat())],
        &[&payer],
    )?;
    if !made.error.is_null() || !minted.error.is_null() {
        return Err(format!("cannot set up the tokens: {} {}", made.error, minted.error));
    }
    let accounts = vec![
        AccountMeta::new(from.pubkey(), false),
        AccountMeta::new(into.pubkey(), false),
        AccountMeta::new_readonly(me, true),
        AccountMeta::new_readonly(token, false),
    ];
    let done = rpc.send(&[Instruction { program_id: program("token")?, accounts, data: 400u64.to_le_bytes().to_vec() }], &[&payer])?;
    let balance = |a: &Keypair| rpc.account(&a.pubkey()).map(|(_, d)| d[64..72].to_vec());
    let moved = balance(&from)? == 600u64.to_le_bytes() && balance(&into)? == 400u64.to_le_bytes();
    report.check("token", "transfers", &done, ok, moved);
    Ok(report.failed)
}

fn main() -> std::process::ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args == ["--inactive-features"] {
        for feature in litesvm::LiteSVM::mainnet_feature_set().inactive() {
            println!("{feature}");
        }
        return 0.into();
    }
    let [host, results, payer, programs @ ..] = &args[..] else {
        eprintln!("usage: localnet HOST:PORT RESULTS.json PAYER.json NAME=ADDRESS...\n       localnet --inactive-features");
        return 2.into();
    };
    let programs = programs.iter().filter_map(|p| p.split_once('=')).filter_map(|(n, a)| Some((n.to_string(), a.parse().ok()?))).collect();
    match run(host, results, payer, &programs) {
        Ok(0) => 0.into(),
        Ok(failed) => {
            eprintln!("{failed} failed");
            1.into()
        }
        Err(e) => {
            eprintln!("error: {e}");
            1.into()
        }
    }
}
