//! Runs every implementation of each program through the same cases and records what it cost.
//! A number is only written here if it was just measured; an implementation that fails a case
//! fails the whole run.

use crate::{commands, scenario, trace};
use sbpf_build::{elf, retarget::Options, toolchain::Toolchain};
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::Instant;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Suite {
    group: Vec<Group>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Group {
    name: String,
    cases: PathBuf,
    implementation: Vec<Implementation>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Implementation {
    label: String,
    /// A Blood program of this workspace.
    blood: Option<String>,
    /// Or a Cargo package, with the library name it builds.
    cargo: Option<PathBuf>,
    #[serde(default)]
    features: Vec<String>,
    /// `sbpfv3-solana-solana` unless given.
    target: Option<String>,
    /// A script to run first.
    before: Option<PathBuf>,
    /// Cases this implementation answers differently, with the reason. They are reported, not hidden.
    #[serde(default)]
    differs: Vec<Difference>,
}

#[derive(Deserialize, Serialize, Clone)]
#[serde(deny_unknown_fields)]
struct Difference {
    case: String,
    why: String,
}

#[derive(Serialize)]
struct Row {
    group: String,
    label: String,
    version: u32,
    file_bytes: usize,
    instructions: usize,
    /// Wall time to rebuild after the program's own source changed, dependencies already built.
    rebuild_ms: u128,
    cases_passed: usize,
    differs: Vec<Difference>,
    measured: Vec<Measured>,
}

#[derive(Serialize)]
struct Measured {
    case: String,
    units: u64,
    stack_bytes: u64,
    heap_bytes: u64,
}

pub fn benchmark(args: &[String]) -> Result<(), String> {
    let root = commands::root()?;
    let tools = Toolchain::find()?;
    let file = root.join("bench/suite.toml");
    let text = std::fs::read_to_string(&file).map_err(|e| format!("{}: {e}", file.display()))?;
    let suite: Suite = toml::from_str(&text).map_err(|e| format!("{}: {e}", file.display()))?;
    if let Some(unknown) = args.iter().find(|a| !suite.group.iter().any(|g| g.name == **a)) {
        return Err(format!("no group named `{unknown}` in bench/suite.toml"));
    }
    let mut rows = Vec::new();
    for group in suite.group.iter().filter(|g| args.is_empty() || args.contains(&g.name)) {
        let cases = scenario::load(&root.join(&group.cases))?;
        for implementation in &group.implementation {
            let row = measure(&tools, &root, group, implementation, &cases).map_err(|e| format!("{} ({}): {e}", group.name, implementation.label))?;
            for m in &row.measured {
                println!("{:<12} {:<22} {:<22} {:>6} CU {:>7} bytes {:>6} stack {:>5} heap", group.name, implementation.label, m.case, m.units, row.file_bytes, m.stack_bytes, m.heap_bytes);
            }
            rows.push(row);
        }
    }
    // A partial run must not replace the published table.
    if args.is_empty() {
        let out = root.join("bench/results");
        std::fs::create_dir_all(&out).map_err(|e| e.to_string())?;
        let json = serde_json::to_string_pretty(&rows).map_err(|e| e.to_string())?;
        std::fs::write(out.join("results.json"), json + "\n").map_err(|e| e.to_string())?;
        std::fs::write(out.join("RESULTS.md"), table(&rows)).map_err(|e| e.to_string())?;
        println!("wrote bench/results/results.json and RESULTS.md");
    }
    Ok(())
}

fn measure(tools: &Toolchain, root: &Path, group: &Group, i: &Implementation, cases: &scenario::Suite) -> Result<Row, String> {
    if let Some(script) = &i.before {
        let status = Command::new(root.join(script)).current_dir(root).status().map_err(|e| format!("{}: {e}", script.display()))?;
        if !status.success() {
            return Err(format!("{} failed", script.display()));
        }
    }
    let (program, rebuild_ms) = match (&i.blood, &i.cargo) {
        (Some(name), None) => {
            let build = || commands::build_one(tools, root, name, &root.join("build"), Options::default());
            build()?;
            let source = root.join("programs/blood").join(name).join(format!("{name}.blood"));
            let (ms, built) = timed_rebuild(&source, || build().map(|b| b.program))?;
            (built, ms)
        }
        (None, Some(dir)) => {
            let build = || cargo(tools, &root.join(dir), i);
            build()?;
            let (ms, built) = timed_rebuild(&root.join(dir).join("src/lib.rs"), build)?;
            (built, ms)
        }
        _ => return Err("give either `blood` or `cargo`".into()),
    };
    let bytes = std::fs::read(&program).map_err(|e| format!("{}: {e}", program.display()))?;
    let mut measured = Vec::new();
    let mut passed = 0;
    for case in &cases.cases {
        if i.differs.iter().any(|d| d.case == case.name) {
            continue;
        }
        let outcome = case.run(&bytes).map_err(|e| format!("case `{}`: {e}", case.name))?;
        passed += 1;
        if case.bench {
            let memory = trace::memory(case, &bytes)?;
            measured.push(Measured { case: case.name.clone(), units: outcome.units, stack_bytes: memory.stack, heap_bytes: memory.heap });
        }
    }
    Ok(Row {
        group: group.name.clone(),
        label: i.label.clone(),
        version: elf::version(&bytes).map_err(|e| e.to_string())?,
        file_bytes: bytes.len(),
        instructions: elf::count_instructions(&bytes).map_err(|e| e.to_string())?,
        rebuild_ms,
        cases_passed: passed,
        differs: i.differs.clone(),
        measured,
    })
}

/// Appends a comment to `source`, times `build`, and restores the file whatever happens.
fn timed_rebuild(source: &Path, build: impl Fn() -> Result<PathBuf, String>) -> Result<(u128, PathBuf), String> {
    let original = std::fs::read(source).map_err(|e| format!("{}: {e}", source.display()))?;
    let mut changed = original.clone();
    changed.extend(format!("\n// {:?}\n", std::time::SystemTime::now()).bytes());
    std::fs::write(source, changed).map_err(|e| e.to_string())?;
    let started = Instant::now();
    let built = build();
    let ms = started.elapsed().as_millis();
    std::fs::write(source, original).map_err(|e| e.to_string())?;
    // Leave the artifact of the real source behind.
    built?;
    Ok((ms, build()?))
}

fn cargo(tools: &Toolchain, dir: &Path, i: &Implementation) -> Result<PathBuf, String> {
    let target = i.target.as_deref().unwrap_or("sbpfv3-solana-solana");
    let out = Command::new("cargo")
        .current_dir(dir)
        .env("RUSTC", tools.rust.join("rustc"))
        .env_remove("RUSTUP_TOOLCHAIN")
        .env_remove("CARGO")
        .args(["build", "--release", "--locked", "--target", target, "--features", &i.features.join(",")])
        .output()
        .map_err(|e| format!("cannot run cargo: {e}"))?;
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).into_owned());
    }
    let folder = dir.join("target").join(target).join("release");
    let mut found: Vec<PathBuf> = std::fs::read_dir(&folder)
        .map_err(|e| format!("{}: {e}", folder.display()))?
        .flatten()
        .map(|e| e.path())
        .filter(|p| p.extension().is_some_and(|e| e == "so"))
        .collect();
    match (found.pop(), found.is_empty()) {
        (Some(one), true) => Ok(one),
        _ => Err(format!("expected one .so in {}", folder.display())),
    }
}

fn table(rows: &[Row]) -> String {
    let mut out = String::from(
        "# Benchmark results\n\nWritten by `blood-solana benchmark`; every number was measured in that run. See `../README.md` for the method.\n",
    );
    let mut group = "";
    for row in rows {
        if row.group != group {
            group = &row.group;
            out += &format!("\n## {group}\n\n");
            out += "| Implementation | Case | CU | Stack bytes written | Heap bytes written | Program bytes | Instructions | sBPF | Rebuild ms |\n|---|---|--:|--:|--:|--:|--:|--:|--:|\n";
        }
        for m in &row.measured {
            out += &format!(
                "| {} | {} | {} | {} | {} | {} | {} | v{} | {} |\n",
                row.label, m.case, m.units, m.stack_bytes, m.heap_bytes, row.file_bytes, row.instructions, row.version, row.rebuild_ms
            );
        }
    }
    let mut notes = String::new();
    for row in rows {
        for d in &row.differs {
            notes += &format!("- {} / {}, `{}`: {}\n", row.group, row.label, d.case, d.why);
        }
    }
    if !notes.is_empty() {
        out += &format!("\n## Cases an implementation answers differently\n\n{notes}");
    }
    out
}
