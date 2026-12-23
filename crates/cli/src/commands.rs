use crate::{loader, scenario};
use sbpf_build::{retarget::Options, toolchain::Toolchain, Build};
use std::path::{Path, PathBuf};
use std::process::Command;

/// The workspace: the nearest folder up from here with a `workspace.blood`.
pub fn root() -> Result<PathBuf, String> {
    let here = std::env::current_dir().map_err(|e| e.to_string())?;
    here.ancestors()
        .find(|d| d.join("workspace.blood").is_file())
        .map(Path::to_path_buf)
        .ok_or_else(|| "no workspace.blood here or above; start one with `blood-solana init NAME`".to_string())
}

/// Folders that may hold programs, and the programs in them: a package whose entry is `NAME.main`.
pub fn programs(root: &Path) -> Vec<(String, PathBuf)> {
    let mut found = Vec::new();
    for parent in ["programs", "programs/blood"] {
        let Ok(entries) = std::fs::read_dir(root.join(parent)) else { continue };
        for dir in entries.flatten().map(|e| e.path()) {
            let name = dir.file_name().unwrap_or_default().to_string_lossy().into_owned();
            let manifest = std::fs::read_to_string(dir.join("package.blood")).unwrap_or_default();
            if manifest.contains(&format!("entry: \"{name}.main\"")) {
                found.push((name, dir));
            }
        }
    }
    found.sort();
    found
}

/// Splits `--null-checks` from program names; no names means every program.
fn select(root: &Path, args: &[String]) -> Result<(Vec<(String, PathBuf)>, Options), String> {
    let mut options = Options::default();
    let all = programs(root);
    let mut picked = Vec::new();
    for a in args {
        if a == "--null-checks" {
            options.null_checks = true;
        } else if a.starts_with('-') {
            return Err(format!("unknown option `{a}`"));
        } else {
            picked.push(all.iter().find(|(n, _)| n == a).cloned().ok_or_else(|| format!("no program named `{a}`"))?);
        }
    }
    if picked.is_empty() {
        picked = all;
    }
    if picked.is_empty() {
        return Err("no programs in programs/".into());
    }
    Ok((picked, options))
}

pub fn build_one(tools: &Toolchain, root: &Path, name: &str, out: &Path, options: Options) -> Result<Build, String> {
    std::fs::create_dir_all(out).map_err(|e| format!("{}: {e}", out.display()))?;
    let built = sbpf_build::build(tools, root, &format!("{name}.main"), out, options).map_err(|e| format!("{name}: {e}"))?;
    loader::accepts(&built.bytes).map_err(|e| format!("{name}: {e}"))?;
    Ok(built)
}

pub fn build(args: &[String]) -> Result<(), String> {
    let root = root()?;
    let (picked, options) = select(&root, args)?;
    let tools = Toolchain::find()?;
    for (name, _) in picked {
        let b = build_one(&tools, &root, &name, &root.join("build"), options)?;
        println!(
            "{name}: {} bytes, {} instructions, largest frame {} bytes, syscalls: {}",
            b.image.file_bytes,
            b.image.instructions,
            b.largest_frame,
            if b.image.syscalls.is_empty() { "none".to_string() } else { b.image.syscalls.join(", ") }
        );
    }
    Ok(())
}

pub fn test(args: &[String]) -> Result<(), String> {
    let root = root()?;
    let (picked, options) = select(&root, args)?;
    let tools = Toolchain::find()?;
    let host = Command::new(&tools.blood)
        .current_dir(&root)
        .env("BLOOD_TOOLCHAIN", "local")
        .arg("test")
        .output()
        .map_err(|e| format!("cannot run blood: {e}"))?;
    let text = format!("{}{}", String::from_utf8_lossy(&host.stdout), String::from_utf8_lossy(&host.stderr));
    print!("{text}");
    // Exit status 2 is "no test matched", which is fine for a workspace that has none.
    if !host.status.success() && host.status.code() != Some(2) {
        return Err("Blood tests failed".into());
    }
    let (mut ran, mut failed) = (0, 0);
    for (name, dir) in picked {
        let cases = dir.join("cases.toml");
        if !cases.is_file() {
            println!("{name}: no cases.toml");
            continue;
        }
        let suite = scenario::load(&cases)?;
        let built = build_one(&tools, &root, &name, &root.join("build"), options)?;
        let program = built.bytes;
        // Each case has its own VM, so they run side by side.
        let width = std::thread::available_parallelism().map_or(4, usize::from);
        let results: Vec<_> = std::thread::scope(|s| {
            let program = &program;
            let share = suite.cases.len().div_ceil(width).max(1);
            let workers: Vec<_> = suite.cases.chunks(share).map(|part| s.spawn(move || part.iter().map(|c| c.run(program)).collect::<Vec<_>>())).collect();
            workers.into_iter().flat_map(|w| w.join().expect("a test case panicked")).collect()
        });
        for (case, result) in suite.cases.iter().zip(results) {
            ran += 1;
            match result {
                Ok(o) => println!("ok    {name}: {} ({} CU)", case.name, o.units),
                Err(e) => {
                    failed += 1;
                    println!("FAIL  {name}: {}: {e}", case.name);
                }
            }
        }
    }
    println!("{} on-chain cases, {failed} failed", ran);
    if failed > 0 { Err("on-chain cases failed".into()) } else { Ok(()) }
}

pub fn verify(args: &[String]) -> Result<(), String> {
    let (name, against) = match args {
        [name] => (name, None),
        [name, flag, file] if flag == "--against" => (name, Some(std::path::absolute(file).map_err(|e| e.to_string())?)),
        _ => return Err("usage: blood-solana verify PROGRAM [--against FILE]".into()),
    };
    let root = root()?;
    let (picked, _) = select(&root, std::slice::from_ref(name))?;
    let tools = Toolchain::find()?;
    let mut images = Vec::new();
    for pass in ["verify-1", "verify-2"] {
        let b = build_one(&tools, &root, &picked[0].0, &root.join("build").join(pass), Options::default())?;
        images.push(b);
    }
    if images[0].bytes != images[1].bytes {
        return Err(format!("{name}: two builds of the same source differ"));
    }
    let image = &images[0].image;
    println!("{name}: two builds are identical ({} bytes)", images[0].bytes.len());
    println!("{name}: sBPF v3 image that the Solana loader accepts for deployment, no writable data, largest frame {} of 4096 bytes", images[0].largest_frame);
    println!("{name}: may use {}", if image.syscalls.is_empty() { "no syscalls".to_string() } else { image.syscalls.join(", ") });
    if let Some(file) = against {
        let other = std::fs::read(&file).map_err(|e| format!("{}: {e}", file.display()))?;
        if !same_program(&other, &images[0].bytes) {
            return Err(format!("{} was not built from this source with this toolchain", file.display()));
        }
        println!("{name}: matches {}", file.display());
    }
    Ok(())
}

pub fn deploy(args: &[String]) -> Result<(), String> {
    let (name, url, address) = match args {
        [name, flag, url] if flag == "--url" => (name, url, None),
        [name, flag, url, id, address] if flag == "--url" && id == "--program-id" => (name, url, Some(address)),
        _ => return Err("usage: blood-solana deploy PROGRAM --url URL [--program-id KEYPAIR]".into()),
    };
    if !is_test_network(url) {
        return Err(format!("`{url}` is not localhost, devnet or testnet. This project is pre-alpha and does not deploy to mainnet"));
    }
    verify(std::slice::from_ref(name))?;
    let folder = root()?.join("build/verify-1");
    let program = folder.join(format!("{name}.so"));
    let mut command = solana();
    command.args(["program", "deploy", "--output", "json", "--url", url]);
    if let Some(address) = address {
        command.args(["--program-id", address]);
    }
    // The CLI prints how to resume on stderr, also when nothing is left to resume.
    let out = command.arg(&program).output().map_err(|e| format!("cannot run the Solana CLI: {e}; run scripts/setup.sh --with-solana"))?;
    if !out.status.success() {
        return Err(format!("the Solana CLI did not deploy the program:\n{}", String::from_utf8_lossy(&out.stderr)));
    }
    let answer: serde_json::Value = serde_json::from_slice(&out.stdout).map_err(|e| format!("cannot read the Solana CLI's answer: {e}"))?;
    let id = answer["programId"].as_str().ok_or("the Solana CLI gave no program address")?;

    // Read it back: what counts is what the cluster holds.
    let copy = folder.join(format!("{name}.deployed.so"));
    let out = solana().args(["program", "dump", "--url", url, id]).arg(&copy).output().map_err(|e| format!("cannot run the Solana CLI: {e}"))?;
    if !out.status.success() {
        return Err(format!("deployed as {id}, but it could not be read back:\n{}", String::from_utf8_lossy(&out.stderr)));
    }
    let read = |p: &Path| std::fs::read(p).map_err(|e| format!("{}: {e}", p.display()));
    if !same_program(&read(&copy)?, &read(&program)?) {
        return Err(format!("deployed as {id}, but the cluster holds other bytes than this build"));
    }
    println!("{name}: deployed as {id}, and the cluster holds exactly this build");
    Ok(())
}

/// The Solana CLI that `setup.sh --with-solana` installed, or the one on the path.
fn solana() -> Command {
    let pinned = sbpf_build::toolchain::home().join("solana/bin/solana");
    Command::new(if pinned.is_file() { pinned } else { "solana".into() })
}

/// Whether an account holds `built`. The loader pads a program account with zeroes past the image.
fn same_program(held: &[u8], built: &[u8]) -> bool {
    held.strip_prefix(built).is_some_and(|rest| rest.iter().all(|b| *b == 0))
}

/// An allow-list: an unknown address could be a mainnet node. A URL with any part that could make
/// another program read a different host out of it is refused too.
fn is_test_network(url: &str) -> bool {
    if matches!(url, "localhost" | "devnet" | "testnet" | "l" | "d" | "t") {
        return true;
    }
    let Some(rest) = url.strip_prefix("https://").or_else(|| url.strip_prefix("http://")) else { return false };
    if !rest.chars().all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '-' | ':' | '/')) {
        return false;
    }
    let authority = rest.split('/').next().unwrap_or("");
    let (host, port) = authority.split_once(':').unwrap_or((authority, "80"));
    port.parse::<u16>().is_ok() && matches!(host, "localhost" | "127.0.0.1" | "api.devnet.solana.com" | "api.testnet.solana.com")
}

#[cfg(test)]
mod tests {
    use super::is_test_network;

    #[test]
    fn only_test_networks_are_deployed_to() {
        for url in ["localhost", "d", "http://localhost:8899", "http://127.0.0.1:8899/", "https://api.devnet.solana.com", "https://api.testnet.solana.com/x"] {
            assert!(is_test_network(url), "{url}");
        }
        for url in [
            "mainnet-beta",
            "m",
            "",
            "https://api.mainnet-beta.solana.com",
            "http://localhost:x@api.mainnet-beta.solana.com",
            "http://localhost@api.mainnet-beta.solana.com",
            "https://api.devnet.solana.com.example.com",
            "https://api.mainnet-beta.solana.com/?://localhost",
            "https://api.mainnet-beta.solana.com#://localhost",
            "http://localhost\\@api.mainnet-beta.solana.com",
            "http://localhost:99999",
            "ftp://localhost",
            "localhost:8899",
        ] {
            assert!(!is_test_network(url), "{url}");
        }
    }
}
