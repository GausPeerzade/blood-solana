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

impl Implementation {
    fn triple(&self) -> &str {
        self.target.as_deref().unwrap_or("sbpfv3-solana-solana")
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Difference {
    case: String,
    why: String,
}

#[derive(Serialize)]
struct Differs {
    case: String,
    /// What the program answered in this run.
    result: String,
    why: String,
}

#[derive(Serialize)]
struct Row {
    group: String,
    label: String,
    version: u32,
    file_bytes: usize,
    instructions: usize,
    /// Median wall time of three rebuilds, each after a change to the program's own source, with
    /// dependencies already built.
    rebuild_ms: u128,
    cases_passed: usize,
    differs: Vec<Differs>,
    measured: Vec<Measured>,
}

#[derive(Serialize)]
struct Measured {
    case: String,
    units: u64,
    /// Of those, instructions the program itself ran. The rest is the runtime's price for syscalls and
    /// what callees used.
    own_units: u64,
    stack_bytes: u64,
    heap_bytes: u64,
}

pub fn benchmark(args: &[String]) -> Result<(), String> {
    let root = commands::root()?;
    let tools = Toolchain::find()?;
    let file = root.join("bench/suite.toml");
    let text = std::fs::read_to_string(&file).map_err(|e| format!("{}: {e}", file.display()))?;
    let suite: Suite = toml::from_str(&text).map_err(|e| format!("{}: {e}", file.display()))?;
    if args == ["--check"] {
        return check(&tools, &root, &suite);
    }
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

/// Fails unless the published results still hold for every Blood program: the same units for every
/// case and the same size. Building the other implementations takes long and they do not change.
fn check(tools: &Toolchain, root: &Path, suite: &Suite) -> Result<(), String> {
    let file = root.join("bench/results/results.json");
    let text = std::fs::read_to_string(&file).map_err(|e| format!("{}: {e}", file.display()))?;
    let published: Vec<serde_json::Value> = serde_json::from_str(&text).map_err(|e| format!("{}: {e}", file.display()))?;
    // Groups are independent. Each build already runs several compilers, so a few at a time are enough.
    let queue = std::sync::Mutex::new(suite.group.iter().enumerate());
    let done = std::sync::Mutex::new(std::collections::BTreeMap::new());
    std::thread::scope(|s| {
        for _ in 0..3 {
            s.spawn(|| loop {
                let Some((n, group)) = queue.lock().unwrap().next() else { return };
                let result = check_group(tools, root, group, &published);
                done.lock().unwrap().insert(n, result);
            });
        }
    });
    let mut stale = Vec::new();
    for result in done.into_inner().unwrap().into_values() {
        let (report, old) = result?;
        print!("{report}");
        stale.extend(old);
    }
    if stale.is_empty() {
        return Ok(());
    }
    Err(format!("bench/results no longer describes this source ({}). If the change is meant, run `blood-solana benchmark` and commit the results", stale.join(", ")))
}

/// The report of one group, and what no longer matches.
fn check_group(tools: &Toolchain, root: &Path, group: &Group, published: &[serde_json::Value]) -> Result<(String, Vec<String>), String> {
    let (mut report, mut stale) = (String::new(), Vec::new());
    let cases = scenario::load(&root.join(&group.cases))?;
    for i in &group.implementation {
        let Some(name) = &i.blood else { continue };
        let bytes = commands::build_one(tools, root, name, &root.join("build"), Options::default())?.bytes;
        let row = published.iter().find(|r| r["group"] == *group.name && r["label"] == *i.label);
        let mut compare = |what: &str, now: u64, then: Option<u64>| {
            let same = then == Some(now);
            report += &format!("{} {:<12} {what}: {now}{}\n", if same { "ok  " } else { "FAIL" }, group.name, if same { String::new() } else { format!(", published {then:?}") });
            if !same {
                stale.push(format!("{} {what}", group.name));
            }
        };
        compare("bytes", bytes.len() as u64, row.and_then(|r| r["file_bytes"].as_u64()));
        for case in cases.cases.iter().filter(|c| c.bench) {
            let units = case.run(&bytes).map_err(|e| format!("{}, case `{}`: {e}", group.name, case.name))?.units;
            let then = row.and_then(|r| r["measured"].as_array()?.iter().find(|m| m["case"] == *case.name)?["units"].as_u64());
            compare(&case.name, units, then);
        }
    }
    Ok((report, stale))
}

fn measure(tools: &Toolchain, root: &Path, group: &Group, i: &Implementation, cases: &scenario::Suite) -> Result<Row, String> {
    if let Some(script) = &i.before {
        let status = Command::new(root.join(script)).current_dir(root).status().map_err(|e| format!("{}: {e}", script.display()))?;
        if !status.success() {
            return Err(format!("{} failed", script.display()));
        }
    }
    let bytes = match (&i.blood, &i.cargo) {
        (Some(name), None) => commands::build_one(tools, root, name, &root.join("build"), Options::default())?.bytes,
        (None, Some(dir)) => {
            let target = root.join(dir).join("target");
            cargo(tools, &root.join(dir), i, &target)?;
            stripped(tools, &library(&target, i)?, root)?
        },
        _ => return Err("give either `blood` or `cargo`".into()),
    };
    let mut measured = Vec::new();
    let mut passed = 0;
    let mut differs = Vec::new();
    if let Some(d) = i.differs.iter().find(|d| !cases.cases.iter().any(|c| c.name == d.case)) {
        return Err(format!("`differs` names `{}`, which is not a case", d.case));
    }
    for case in &cases.cases {
        if let Some(d) = i.differs.iter().find(|d| d.case == case.name) {
            // Run it too, so a note cannot outlive the difference it describes.
            let (outcome, wrong) = case.attempt(&bytes, litesvm::LiteSVM::new())?;
            if wrong.is_none() {
                return Err(format!("case `{}` passes, but `differs` says: {}", case.name, d.why));
            }
            differs.push(Differs { case: case.name.clone(), result: outcome.result, why: d.why.clone() });
            continue;
        }
        let outcome = case.run(&bytes).map_err(|e| format!("case `{}`: {e}", case.name))?;
        passed += 1;
        if case.bench {
            let memory = trace::memory(case, &bytes)?;
            measured.push(Measured { case: case.name.clone(), units: outcome.units, own_units: memory.own_units, stack_bytes: memory.stack, heap_bytes: memory.heap });
        }
    }
    let rebuild_ms = match &i.blood {
        Some(name) => rebuild_blood(tools, root, name)?,
        None => rebuild_cargo(tools, root, &root.join(i.cargo.as_ref().unwrap()), i)?,
    };
    Ok(Row {
        group: group.name.clone(),
        label: i.label.clone(),
        version: elf::version(&bytes).map_err(|e| e.to_string())?,
        file_bytes: bytes.len(),
        instructions: elf::count_instructions(&bytes).map_err(|e| e.to_string())?,
        rebuild_ms,
        cases_passed: passed,
        differs,
        measured,
    })
}

const REBUILDS: usize = 3;

/// A copy that is removed when dropped, so a timed edit never touches the real source.
struct Copy(PathBuf);

impl Copy {
    /// Copies the source files of `from` to `to`, a folder that this run owns.
    fn new(from: &Path, to: PathBuf) -> Result<Copy, String> {
        fn copy(from: &Path, to: &Path) -> std::io::Result<()> {
            std::fs::create_dir_all(to)?;
            for entry in std::fs::read_dir(from)? {
                let entry = entry?;
                let name = entry.file_name();
                if matches!(name.to_str(), Some("target" | "build" | ".blood")) {
                    continue;
                }
                if entry.file_type()?.is_dir() {
                    copy(&entry.path(), &to.join(name))?;
                } else {
                    std::fs::copy(entry.path(), to.join(name))?;
                }
            }
            Ok(())
        }
        let made = Copy(to);
        copy(from, &made.0).map_err(|e| format!("cannot copy {}: {e}", from.display()))?;
        Ok(made)
    }
}

impl Drop for Copy {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

/// Builds once to fill the caches, then times rebuilds after appending a new comment to `source`.
fn median_rebuild(source: &Path, build: impl Fn() -> Result<(), String>) -> Result<u128, String> {
    build()?;
    let mut text = std::fs::read_to_string(source).map_err(|e| format!("{}: {e}", source.display()))?;
    let mut times = Vec::new();
    for turn in 0..REBUILDS {
        text += &format!("\n// rebuild {turn}\n");
        std::fs::write(source, &text).map_err(|e| e.to_string())?;
        let started = Instant::now();
        build()?;
        times.push(started.elapsed().as_millis());
    }
    times.sort_unstable();
    Ok(times[REBUILDS / 2])
}

fn rebuild_blood(tools: &Toolchain, root: &Path, name: &str) -> Result<u128, String> {
    let space = Copy::new(&root.join("programs/blood").join(name), root.join("build").join(format!("rebuild-{}", std::process::id())).join("programs").join(name))?;
    let top = Copy(space.0.ancestors().nth(2).unwrap().to_path_buf());
    let _sdk = Copy::new(&root.join("sdk"), top.0.join("sdk"))?;
    let workspace = format!("Workspace {{ members: [\"sdk\", \"programs/{name}\"], toolchain: \"{}\" }}\n", sbpf_build::toolchain::BLOOD_VERSION);
    std::fs::write(top.0.join("workspace.blood"), workspace).map_err(|e| e.to_string())?;
    median_rebuild(&space.0.join(format!("{name}.blood")), || commands::build_one(tools, &top.0, name, &top.0.join("build"), Options::default()).map(|_| ()))
}

fn rebuild_cargo(tools: &Toolchain, root: &Path, dir: &Path, i: &Implementation) -> Result<u128, String> {
    // Beside the original, so its relative paths still hold.
    let name = dir.file_name().unwrap_or_default().to_string_lossy();
    let copy = Copy::new(dir, dir.with_file_name(format!(".rebuild-{}-{name}", std::process::id())))?;
    // Shared by every package: the dependencies are the slow part, and their time is not measured.
    let target = root.join("build/rebuild-target");
    median_rebuild(&copy.0.join("src/lib.rs"), || cargo(tools, &copy.0, i, &target))
}

/// The program without symbols and section headers, as this project's builds leave it.
fn stripped(tools: &Toolchain, program: &Path, root: &Path) -> Result<Vec<u8>, String> {
    let out = root.join("build").join(format!("stripped-{}.so", std::process::id()));
    std::fs::create_dir_all(root.join("build")).map_err(|e| e.to_string())?;
    let run = Command::new(tools.clang.with_file_name("llvm-objcopy")).arg("--strip-all").arg(program).arg(&out).output().map_err(|e| format!("cannot run llvm-objcopy: {e}"))?;
    if !run.status.success() {
        return Err(String::from_utf8_lossy(&run.stderr).into_owned());
    }
    let bytes = std::fs::read(&out).map_err(|e| e.to_string());
    let _ = std::fs::remove_file(&out);
    let bytes = bytes?;
    // Blood's builds drop section headers. The same is done here, so that sizes compare code and data. The
    // loader needs them in versions before v3.
    if elf::version(&bytes).map_err(|e| e.to_string())? < 3 {
        return Ok(bytes);
    }
    elf::pack(&bytes).map_err(|e| e.to_string())
}

fn cargo(tools: &Toolchain, dir: &Path, i: &Implementation, target: &Path) -> Result<(), String> {
    let out = Command::new("cargo")
        .current_dir(dir)
        .env("RUSTC", tools.rust.join("rustc"))
        .env_remove("RUSTUP_TOOLCHAIN")
        .env_remove("CARGO")
        .env("CARGO_TARGET_DIR", target)
        .args(["build", "--release", "--locked", "--target", i.triple(), "--features", &i.features.join(",")])
        .output()
        .map_err(|e| format!("cannot run cargo: {e}"))?;
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).into_owned());
    }
    Ok(())
}

/// The one shared library a package built.
fn library(target: &Path, i: &Implementation) -> Result<PathBuf, String> {
    let folder = target.join(i.triple()).join("release");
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
            out += "| Implementation | Case | CU | Own instructions | Memory written (stack + heap) | Program bytes | Instructions | sBPF | Rebuild ms |\n|---|---|--:|--:|--:|--:|--:|--:|--:|\n";
        }
        for m in &row.measured {
            out += &format!(
                "| {} | {} | {} | {} | {} ({} + {}) | {} | {} | v{} | {} |\n",
                row.label, m.case, m.units, m.own_units, m.stack_bytes + m.heap_bytes, m.stack_bytes, m.heap_bytes, row.file_bytes, row.instructions, row.version, row.rebuild_ms
            );
        }
    }
    let mut notes = String::new();
    for row in rows {
        for d in &row.differs {
            notes += &format!("- {} / {}, `{}`: answered `{}`. {}\n", row.group, row.label, d.case, d.result, d.why);
        }
    }
    if !notes.is_empty() {
        out += &format!("\n## Cases an implementation answers differently\n\n{notes}");
    }
    out
}
