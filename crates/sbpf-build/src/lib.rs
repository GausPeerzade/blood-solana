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
use std::sync::atomic::{AtomicU32, Ordering};
use std::time::{Duration, Instant};
use toolchain::Toolchain;

const CPU: &str = "v3";
/// The VM gives every call a frame of this size and does not guard its end.
const MAX_FRAME: u64 = 4096;

pub struct Build {
    pub program: PathBuf,
    /// What was written to `program`. Another build may have replaced the file since.
    pub bytes: Vec<u8>,
    pub image: elf::Image,
    pub largest_frame: u64,
    /// Time in Blood's own compiler, and in the sBPF half.
    pub blood_time: Duration,
    pub sbpf_time: Duration,
}

/// Builds `entry` (such as `counter.main`) of the workspace at `root`.
pub fn build(tools: &Toolchain, root: &Path, entry: &str, out: &Path, options: retarget::Options) -> Result<Build, String> {
    // A directory of its own, so builds that run at the same time cannot mix their files.
    static BUILDS: AtomicU32 = AtomicU32::new(0);
    std::fs::create_dir_all(out).map_err(io(out))?;
    let work = loop {
        let work = out.join(format!("{entry}.work.{}.{}", std::process::id(), BUILDS.fetch_add(1, Ordering::Relaxed)));
        match std::fs::create_dir(&work) {
            Ok(()) => break work,
            // Left by a build that was killed: process numbers come back.
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => {}
            Err(e) => return Err(io(&work)(e)),
        }
    };
    let work = work.canonicalize().map_err(io(&work))?;
    let built = build_in(tools, root, entry, out, options, &work);
    if std::env::var_os("BLOOD_SOLANA_KEEP_IR").is_none() {
        let _ = std::fs::remove_dir_all(&work);
    }
    built
}

fn build_in(tools: &Toolchain, root: &Path, entry: &str, out: &Path, options: retarget::Options, work: &Path) -> Result<Build, String> {
    let ir = work.join("blood-ir");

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
    let linked = work.join("program.so");
    let object = link(tools, &ir, work, &linked, options)?;
    let sbpf_time = started.elapsed();

    let bytes = elf::pack(&std::fs::read(&linked).map_err(io(&linked))?).map_err(|e| e.to_string())?;
    std::fs::write(&linked, &bytes).map_err(io(&linked))?;
    let image = elf::inspect(&bytes).map_err(|e| e.to_string())?;
    let largest_frame = elf::largest_frame(&std::fs::read(&object).map_err(io(&object))?).map_err(|e| e.to_string())?;
    if largest_frame > MAX_FRAME {
        return Err(format!("a function needs a {largest_frame}-byte stack frame; the VM gives {MAX_FRAME}"));
    }
    let program = out.join(format!("{}.so", entry.trim_end_matches(".main").replace('.', "_")));
    std::fs::rename(&linked, &program).map_err(io(&program))?;
    Ok(Build { program, bytes, image, largest_frame, blood_time, sbpf_time })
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
    in_parallel(units.iter().zip(&bitcode).collect(), |(unit, bc)| clang(tools, &["-flto", "-Xclang", "-disable-llvm-passes"], unit, bc))?;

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

/// Puts what the author can change in front of the backend's or the linker's words.
fn explain(log: String) -> String {
    // compiler-rt names of floating-point helpers end in the operand type: `__adddf3`, `__gtsf2`.
    let undefined = |suffixes: &[&str]| {
        log.lines().filter_map(|l| l.split("undefined symbol: ").nth(1)).any(|s| s.starts_with("__") && suffixes.iter().any(|x| s.trim().contains(x)))
    };
    let why = if log.contains("maximum allowed frame space") || log.contains("stack frame size") {
        "a function keeps more than 4096 bytes on the stack, the size of a frame on chain. Split it, or keep large arrays in accounts."
    } else if undefined(&["df", "sf", "tf"]) {
        "the program uses floating point, which sBPF has no instructions for. Use integers with a fixed scale."
    } else if log.contains("GlobalTLSAddress") || log.contains("undefined symbol") {
        "the program reaches Blood's hosted runtime, which does not exist on chain. The usual cause is an owned `str`, `Vec`, `Map` or string formatting: on-chain code must not allocate."
    } else if log.contains("error in backend") {
        "the sBPF backend cannot compile an operation this program uses. `std.simd` and the `std` functions built on it are the known ones."
    } else {
        return log;
    };
    format!("{why}\n{log}")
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
    // The backend's own stack trace helps nobody who writes Blood.
    let shown: String = log.lines().take_while(|l| !l.starts_with("PLEASE submit")).take(40).collect::<Vec<_>>().join("\n");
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
