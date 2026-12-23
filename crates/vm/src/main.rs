//! The part of `blood-solana` that must be Solana's own code: LiteSVM, agave's loader and its verifier.
//! The tool starts it as a child process and sends it requests on standard input. It knows nothing of
//! test files: it takes accounts and an instruction, and says what the VM did.
//!
//! Every message is a `u32` length and that many bytes. `wire.rs` has the encoding, and
//! `tools/cli/vm.blood` is the other end.

#[cfg(test)]
mod abi;
mod compare;
mod loader;
mod run;
mod trace;
mod wire;

use std::io::{Read, Write};
use wire::{Reader, Writer};

/// Changed whenever a message changes, so that two versions installed together say so.
const PROTOCOL: &str = "2";
const CHECK: u8 = 1;
const RUN: u8 = 2;
const COMPARE: u8 = 3;

fn answer(request: &[u8]) -> Result<Vec<u8>, String> {
    let mut r = Reader::new(request);
    let mut w = Writer::default();
    match r.u8()? {
        CHECK => {
            let result = loader::accepts(r.bytes()?);
            r.end()?;
            w.str(&result.err().unwrap_or_default());
        }
        RUN => {
            let program = r.bytes()?.to_vec();
            let traced = r.u8()? != 0;
            let cases = r.list(run::Case::read)?;
            r.end()?;
            for result in run::all(&program, &cases, traced) {
                run::write(&mut w, &result);
            }
        }
        COMPARE => {
            let programs = r.list(|r| Ok(r.bytes()?.to_vec()))?;
            let (seed, runs) = (r.u64()?, r.u64()?);
            let cases = r.list(run::Case::read)?;
            r.end()?;
            if programs.len() < 2 || cases.is_empty() {
                return Err("nothing to compare".into());
            }
            let report = compare::programs(&programs, &cases, seed, runs);
            w.u64(report.succeeded);
            w.u64(report.refused);
            w.u64(report.not_run);
            w.count(report.differences.len());
            for d in report.differences {
                w.count(d.case);
                for list in [d.changes, d.results] {
                    w.count(list.len());
                    list.iter().for_each(|s| w.str(s));
                }
            }
        }
        other => return Err(format!("unknown request {other}")),
    }
    Ok(w.0)
}

fn serve() -> Result<(), String> {
    let (mut input, mut output) = (std::io::stdin().lock(), std::io::stdout().lock());
    let io = |e: std::io::Error| e.to_string();
    loop {
        let mut size = [0; 4];
        // The end of the input is how the tool says that it is done.
        if input.read(&mut size[..1]).map_err(io)? == 0 {
            return Ok(());
        }
        input.read_exact(&mut size[1..]).map_err(io)?;
        let mut request = Vec::new();
        let wanted = u64::from(u32::from_le_bytes(size));
        if input.by_ref().take(wanted).read_to_end(&mut request).map_err(io)? as u64 != wanted {
            return Err("the request ends early".into());
        }
        let answer = answer(&request)?;
        output.write_all(&(answer.len() as u32).to_le_bytes()).and_then(|()| output.write_all(&answer)).and_then(|()| output.flush()).map_err(io)?;
    }
}

fn main() -> std::process::ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let result = match args.iter().map(String::as_str).collect::<Vec<_>>()[..] {
        ["--serve", PROTOCOL] => serve(),
        ["--serve", other] => Err(format!("this is protocol {PROTOCOL}, and the tool that started it speaks {other}; run scripts/install.sh again")),
        // The features a validator must switch off to run as mainnet does, by the list LiteSVM carries.
        ["--inactive-features"] => {
            for feature in litesvm::LiteSVM::mainnet_feature_set().inactive() {
                println!("{feature}");
            }
            Ok(())
        }
        _ => Err("blood-solana starts this program itself. Usage: blood-solana-vm --serve PROTOCOL | --inactive-features".into()),
    };
    match result {
        Ok(()) => 0.into(),
        Err(e) => {
            eprintln!("blood-solana-vm: {e}");
            1.into()
        }
    }
}
