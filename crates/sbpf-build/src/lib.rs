//! Blood source to a Solana program: `blood build --emit ir`, retarget each shard, link-time
//! optimize them together from `entrypoint`, then check the image.
//!
//! `docs/architecture.md` explains why the pipeline has this shape.

pub mod elf;
pub mod retarget;
pub mod runtime;
pub mod syscalls;
pub mod toolchain;

use std::collections::BTreeMap;
use std::ffi::OsStr;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::time::{Duration, Instant};
use toolchain::Toolchain;

const CPU: &str = "v3";
/// The VM gives every call a frame of this size and does not guard its end.
const MAX_FRAME: u64 = 4096;

pub struct Build {
    pub program: PathBuf,
    pub image: elf::Image,
    pub largest_frame: u64,
    /// Time in Blood's own compiler, and in the sBPF half.
    pub blood_time: Duration,
    pub sbpf_time: Duration,
}

/// Builds `entry` (such as `counter.main`) of the workspace at `root`.
pub fn build(tools: &Toolchain, root: &Path, entry: &str, out: &Path, options: retarget::Options) -> Result<Build, String> {
    let work = out.join(format!("{entry}.work"));
    let ir = work.join("blood-ir");
    // Only ever this build's own directory: `--emit ir` leaves shards of an earlier run behind.
    if work.exists() {
        std::fs::remove_dir_all(&work).map_err(io(&work))?;
    }
    std::fs::create_dir_all(&work).map_err(io(&work))?;
    let work = work.canonicalize().map_err(io(&work))?;
    let ir = work.join(ir.file_name().unwrap());

    let started = Instant::now();
    let compiled = Command::new(&tools.blood)
        .current_dir(root)
        .env("BLOOD_TOOLCHAIN", "local")
        .args(["build", "--release", "--emit", "ir", "--target", "linux-arm64", "-o"])
        .arg(&ir)
        .arg(entry)
        .output()
        .map_err(|e| format!("cannot run blood: {e}"))?;
    if !compiled.status.success() || !ir.is_dir() {
        return Err(format!("blood refused `{entry}`:\n{}{}", String::from_utf8_lossy(&compiled.stdout), String::from_utf8_lossy(&compiled.stderr)));
    }
    let blood_time = started.elapsed();

    let started = Instant::now();
    let program = out.join(format!("{}.so", entry.trim_end_matches(".main").replace('.', "_")));
    let object = link(tools, &ir, &work, &program, options)?;
    let sbpf_time = started.elapsed();

    let image = elf::inspect(&std::fs::read(&program).map_err(io(&program))?).map_err(|e| e.to_string())?;
    let largest_frame = elf::largest_frame(&std::fs::read(&object).map_err(io(&object))?).map_err(|e| e.to_string())?;
    if largest_frame > MAX_FRAME {
        return Err(format!("a function needs a {largest_frame}-byte stack frame; the VM gives {MAX_FRAME}"));
    }
    Ok(Build { program, image, largest_frame, blood_time, sbpf_time })
}

fn io(path: &Path) -> impl Fn(std::io::Error) -> String + '_ {
    move |e| format!("{}: {e}", path.display())
}

/// Compiles and links the shards in `ir`; returns the optimized object.
fn link(tools: &Toolchain, ir: &Path, work: &Path, program: &Path, options: retarget::Options) -> Result<PathBuf, String> {
    let mut shards: Vec<PathBuf> = std::fs::read_dir(ir)
        .map_err(io(ir))?
        .map(|e| e.map(|e| e.path()).map_err(io(ir)))
        .collect::<Result<_, _>>()?;
    // The host `main` and the hosted runtime have no place in a program.
    shards.retain(|p| {
        let name = p.file_name().unwrap_or_default().to_string_lossy();
        name.ends_with(".ll") && !name.ends_with("-entry.ll") && !name.ends_with("-rt.ll")
    });
    shards.sort();

    let mut traps = BTreeMap::new();
    let mut units = Vec::new();
    for shard in &shards {
        let text = std::fs::read_to_string(shard).map_err(io(shard))?;
        traps.extend(retarget::declared_traps(&text));
        let text = retarget::retarget(&text, options).map_err(|e| e.to_string())?;
        units.push(write(work, &shard.file_name().unwrap().to_string_lossy(), &text)?);
    }
    units.push(write(work, "runtime.ll", &runtime::inlined(&traps))?);
    let libcalls = write(work, "libcalls.ll", &runtime::libcalls())?;
    let script = write(work, "v3.ld", runtime::LINKER_SCRIPT)?;
    let exports = write(work, "exports.map", runtime::EXPORTS)?;

    let bitcode: Vec<PathBuf> = units.iter().map(|u| u.with_extension("bc")).collect();
    in_parallel(units.iter().zip(&bitcode).collect(), |(unit, bc)| {
        clang(tools, &["-flto", "-Xclang", "-disable-llvm-passes"], unit, bc)
    })?;

    let image_args = |out: &Path| -> Vec<std::ffi::OsString> {
        let mut a: Vec<std::ffi::OsString> = ["-shared", "-z", "notext", "--Bdynamic", "-e", "entrypoint", "-T"].map(Into::into).into();
        a.push(script.clone().into());
        a.push(format!("--version-script={}", exports.display()).into());
        a.push("-o".into());
        a.push(out.into());
        a
    };
    // LLD's own LTO output for v3 has a machine number the loader refuses, so stop at bitcode and
    // let clang write the object.
    let merged = work.join("program.bc");
    run(Command::new(&tools.lld)
        .args(image_args(&merged))
        .args(["--lto-emit-llvm", "--lto-O3", &format!("--plugin-opt=mcpu={CPU}")])
        .args(&bitcode))?;
    let object = work.join("program.o");
    let support = work.join("libcalls.o");
    clang(tools, &["-ffunction-sections", "-fdata-sections", "-fstack-size-section"], &merged, &object).map_err(explain)?;
    clang(tools, &["-ffunction-sections"], &libcalls, &support)?;
    run(Command::new(&tools.lld)
        .args(image_args(program))
        .args(["-Bsymbolic", "--no-undefined", "--gc-sections", "-s"])
        .args([&object, &support]))
    .map_err(explain)?;
    Ok(object)
}

/// Names the usual cause behind the two ways a program that reaches Blood's hosted runtime fails:
/// thread-local storage in the backend, or an undefined symbol at link.
fn explain(log: String) -> String {
    if !log.contains("GlobalTLSAddress") && !log.contains("undefined") {
        return log;
    }
    // The backend prints its own stack after the first two lines.
    let short: Vec<&str> = log.lines().take_while(|l| !l.starts_with("PLEASE submit")).collect();
    format!("the program reaches Blood's hosted runtime, which does not exist on chain. The usual cause is an owned `str`, `Vec`, `Map` or string formatting: on-chain code must not allocate.\n{}", short.join("\n"))
}

fn write(dir: &Path, name: &str, text: &str) -> Result<PathBuf, String> {
    let path = dir.join(name);
    std::fs::write(&path, text).map_err(io(&path))?;
    Ok(path)
}

fn clang(tools: &Toolchain, extra: &[&str], input: &Path, output: &Path) -> Result<(), String> {
    run(Command::new(&tools.clang)
        .args(["-target", retarget::TRIPLE, &format!("-mcpu={CPU}"), "-O3"])
        .args(extra)
        .args([OsStr::new("-x"), OsStr::new("ir"), OsStr::new("-c")])
        .arg(input)
        .arg("-o")
        .arg(output))
}

/// Runs a tool that must succeed silently. clang reports a stack frame that is too large on stderr
/// and still exits 0, so any output is a failure.
fn run(command: &mut Command) -> Result<(), String> {
    let out = command.output().map_err(|e| format!("cannot run {}: {e}", command.get_program().to_string_lossy()))?;
    let log = String::from_utf8_lossy(&out.stderr);
    if out.status.success() && log.trim().is_empty() {
        return Ok(());
    }
    let tool = Path::new(command.get_program()).file_name().unwrap_or_default().to_string_lossy().into_owned();
    let shown: String = log.lines().take(40).collect::<Vec<_>>().join("\n");
    Err(format!("{tool} failed ({}):\n{shown}", out.status))
}

fn in_parallel<T: Send>(jobs: Vec<T>, work: impl Fn(T) -> Result<(), String> + Sync) -> Result<(), String> {
    let width = std::thread::available_parallelism().map_or(4, usize::from);
    let queue = std::sync::Mutex::new(jobs.into_iter());
    std::thread::scope(|s| {
        let workers: Vec<_> = (0..width)
            .map(|_| {
                s.spawn(|| loop {
                    let Some(job) = queue.lock().unwrap().next() else { return Ok(()) };
                    work(job)?;
                })
            })
            .collect();
        workers.into_iter().map(|w| w.join().unwrap()).collect()
    })
}
