//! Rewrites one IR shard Blood emitted for `aarch64-unknown-linux-gnu` so clang can compile it for
//! sBPF. aarch64 is the source target because its layout matches sBPF's for every type Blood has:
//! 64-bit little-endian, the same alignments up to 8 bytes, and no 128-bit scalar in the language.
//!
//! Every rewrite is on a whole line or token Blood's emitter writes. Anything unexpected is left
//! alone and then fails in clang or at link, never silently: thread-local globals, for example,
//! stay thread-local, and the sBPF backend refuses them if the program still reaches one.

use crate::syscalls;
use std::fmt;

pub const DATALAYOUT: &str = "e-m:e-p:64:64-i64:64-n32:64-S128";
pub const TRIPLE: &str = "sbpf-solana-solana";
const SOURCE_DATALAYOUT: &str =
    "target datalayout = \"e-m:e-i8:8:32-i16:16:32-i64:64-i128:128-n32:64-S128\"";
const SOURCE_TRIPLE: &str = "target triple = \"aarch64-unknown-linux-gnu\"";

/// Function attributes that name an aarch64 feature or a host-only behaviour.
const DROPPED_ATTRIBUTES: &[&str] = &[
    "target-cpu",
    "target-features",
    "probe-stack",
    "stack-probe-size",
    "frame-pointer",
    "less-precise-fpmad",
    "no-infs-fp-math",
    "no-nans-fp-math",
    "unsafe-fp-math",
];

const TLS_ADDRESS: &str = "call ptr @llvm.threadlocal.address.p0(ptr @";
const ZERO_TLS: &str = "getelementptr i8, ptr @__bls_zero_tls, i64 0";
const UMULO: &str = "@llvm.umul.with.overflow.i64(";
/// The two ways Blood multiplies two `u64`s widened to 128 bits: `mul_hi` and `mul_wide`.
const WIDE_PRODUCTS: &[(&str, &str)] = &[(" = mul i128 %mh_l_", "%mh_r_"), (" = mul nuw i128 %mw_l_", "%mw_r_")];

#[derive(Debug, PartialEq, Eq)]
pub enum Error {
    /// The shard was not emitted for the target this rewrite understands.
    WrongSource(&'static str),
    /// The program calls something that looks like a syscall but is not one agave registers.
    UnknownSyscall(String),
    /// The program defines or takes the address of a syscall instead of calling it.
    SyscallNotCalled(String),
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Error::WrongSource(what) => write!(f, "unexpected {what}: this build understands only the IR Blood 0.0.19 emits for linux-arm64"),
            Error::UnknownSyscall(name) => write!(f, "`{name}` is not a syscall that programs on mainnet can call"),
            Error::SyscallNotCalled(name) => write!(f, "syscall `{name}` is used as a value; it can only be called"),
        }
    }
}

impl std::error::Error for Error {}

#[derive(Clone, Copy, Default)]
pub struct Options {
    /// Keep `std.ffi.Ptr`'s null check on every access. Nothing the SDK reads is ever at 0, so the
    /// check costs units and catches only a program's own `std.Unsafe` mistakes. In sBPF v3 address 0
    /// is mapped, read-only constants: without the check a load there reads them instead of
    /// trapping. LLVM is told so too (`null_pointer_is_valid`), or it would treat such a load as
    /// proof that the code around it never runs.
    pub null_checks: bool,
}

/// Where the current line is.
#[derive(PartialEq)]
enum Scope {
    Module,
    Body,
    /// The C wrapper of an `@export`: the only code that saves and restores host thread state.
    ExportWrapper,
    /// The rest of a body this rewrite replaced.
    Skip,
}

pub fn retarget(ir: &str, options: Options) -> Result<String, Error> {
    let mut out = String::with_capacity(ir.len() + 256);
    let mut scope = Scope::Module;
    let (mut saw_layout, mut saw_triple) = (false, false);
    for line in ir.lines() {
        if scope == Scope::Skip {
            if line == "}" {
                out.push_str("}\n");
                scope = Scope::Module;
            }
            continue;
        }
        if line.starts_with("target datalayout") {
            if line != SOURCE_DATALAYOUT {
                return Err(Error::WrongSource("datalayout"));
            }
            saw_layout = true;
            out.push_str(&format!("target datalayout = \"{DATALAYOUT}\"\n"));
            continue;
        }
        if line.starts_with("target triple") {
            if line != SOURCE_TRIPLE {
                return Err(Error::WrongSource("target triple"));
            }
            saw_triple = true;
            out.push_str(&format!("target triple = \"{TRIPLE}\"\n"));
            continue;
        }
        if line.starts_with("attributes #") {
            out.push_str(&attributes(line));
            out.push('\n');
            continue;
        }
        if declared(line).is_some_and(is_syscall_name) {
            continue; // v3 calls a syscall by hash, so nothing refers to the declaration.
        }
        if line.starts_with("define ") {
            out.push_str(line);
            out.push('\n');
            if let Some(body) = replacement(line, options) {
                out.push_str(body);
                scope = Scope::Skip;
            } else if line.starts_with("define ccc ") {
                scope = Scope::ExportWrapper;
            } else {
                scope = Scope::Body;
            }
            continue;
        }
        if line == "}" {
            scope = Scope::Module;
        }
        // A global's text can spell anything, so only its references are looked at.
        if line.starts_with('@') {
            references(line)?;
            out.push_str(line);
            out.push('\n');
            continue;
        }
        let mut line = wide_product(&line.replace(UMULO, "@__bls_umulo("));
        if scope == Scope::ExportWrapper {
            line = host_state_is_zero(&line).replace("store volatile", "store").replace("load volatile", "load");
        }
        out.push_str(&calls(&line)?);
        out.push('\n');
    }
    if !saw_layout || !saw_triple {
        return Err(Error::WrongSource("module header"));
    }
    out.push_str("@__bls_zero_tls = external hidden constant [512 x i8], align 16\ndeclare i32 @__bls_memcmp(ptr, ptr, i64)\ndeclare i128 @__bls_mul_wide(i128, i128)\n");
    Ok(out)
}

/// A product of two widened `u64`s as a call of the runtime's, which inlines. The backend has only a
/// function for 128 bits by 128, at more than twice the units.
fn wide_product(line: &str) -> String {
    for (start, right) in WIDE_PRODUCTS {
        if let Some((name, operands)) = line.split_once(start) {
            if let Some((left, rest)) = operands.split_once(", ").filter(|(_, r)| r.starts_with(right)) {
                let prefix = start.rsplit(' ').next().unwrap();
                return format!("{name} = call i128 @__bls_mul_wide(i128 {prefix}{left}, i128 {rest})");
            }
        }
    }
    line.to_string()
}

/// A body to use instead of the one Blood emitted, by the function's `define` line.
fn replacement(define: &str, options: Options) -> Option<&'static str> {
    if !options.null_checks && define.contains("@blood$std.ffi.ffi_ptr_nonnull$") {
        return Some("  ret i8 0\n");
    }
    // Blood compares long slices with NEON-shaped vector code that the sBPF backend cannot lower.
    if define.contains("@blood$std.eq_long$") {
        return Some(
            "  %fits = icmp ule i64 %arg_0_len, %arg_1_len\n  \
               br i1 %fits, label %compare, label %differ\n\
             compare:\n  \
               %r = call i32 @__bls_memcmp(ptr %arg_0_ptr, ptr %arg_1_ptr, i64 %arg_0_len)\n  \
               %same = icmp eq i32 %r, 0\n  \
               ret i1 %same\n\
             differ:\n  \
               ret i1 false\n",
        );
    }
    if define.contains("@blood$std.common_prefix_len_long$") {
        return Some(
            "  %short = icmp ult i64 %arg_0_len, %arg_1_len\n  \
               %n = select i1 %short, i64 %arg_0_len, i64 %arg_1_len\n  \
               br label %next\n\
             next:\n  \
               %i = phi i64 [ 0, %0 ], [ %j, %same ]\n  \
               %end = icmp eq i64 %i, %n\n  \
               br i1 %end, label %done, label %byte\n\
             byte:\n  \
               %pa = getelementptr i8, ptr %arg_0_ptr, i64 %i\n  \
               %pb = getelementptr i8, ptr %arg_1_ptr, i64 %i\n  \
               %a = load i8, ptr %pa, align 1\n  \
               %b = load i8, ptr %pb, align 1\n  \
               %eq = icmp eq i8 %a, %b\n  \
               br i1 %eq, label %same, label %done\n\
             same:\n  \
               %j = add nuw i64 %i, 1\n  \
               br label %next\n\
             done:\n  \
               ret i64 %i\n",
        );
    }
    None
}

/// Refuses a global whose initializer takes the address of a syscall.
fn references(line: &str) -> Result<(), Error> {
    let code: String = line.split('"').step_by(2).collect();
    for name in code.split('@').skip(1) {
        let name = name.split(|c: char| !(c.is_ascii_alphanumeric() || matches!(c, '_' | '.' | '$'))).next().unwrap_or("");
        if is_syscall_name(name) {
            return Err(Error::SyscallNotCalled(name.to_string()));
        }
    }
    Ok(())
}

/// Points an export wrapper's reads of host thread state (arena base, unwind frame) at zeroes, so
/// its save and restore code is dead. A body that really opens an arena still names the
/// thread-local itself, and the backend refuses it.
fn host_state_is_zero(line: &str) -> String {
    match line.split_once(TLS_ADDRESS) {
        Some((before, rest)) => match rest.split_once(')') {
            Some((_, after)) => format!("{before}{ZERO_TLS}{after}"),
            None => line.to_string(),
        },
        None => line.to_string(),
    }
}

/// The name a `declare` line declares.
fn declared(line: &str) -> Option<&str> {
    let rest = line.strip_prefix("declare ")?;
    let at = rest.find('@')? + 1;
    rest[at..].split('(').next()
}

fn is_syscall_name(name: &str) -> bool {
    name == "abort" || name.starts_with("sol_")
}

/// Rewrites `@sol_x(` to a call of the constant function pointer holding its hash.
fn calls(line: &str) -> Result<String, Error> {
    if !line.contains("@sol_") && !line.contains("@abort") {
        return Ok(line.to_string());
    }
    let mut out = String::with_capacity(line.len() + 32);
    let mut rest = line;
    while let Some(at) = rest.find('@') {
        let (before, name_on) = rest.split_at(at);
        out.push_str(before);
        let end = name_on[1..]
            .find(|c: char| !(c.is_ascii_alphanumeric() || matches!(c, '_' | '.' | '$')))
            .map_or(name_on.len(), |n| n + 1);
        let name = &name_on[1..end];
        rest = &name_on[end..];
        if !is_syscall_name(name) {
            out.push_str(&name_on[..end]);
            continue;
        }
        if syscalls::NAMES.binary_search(&name).is_err() {
            return Err(Error::UnknownSyscall(name.to_string()));
        }
        if !rest.starts_with('(') || !before.contains("call ") {
            return Err(Error::SyscallNotCalled(name.to_string()));
        }
        out.push_str(&format!("inttoptr (i64 u0x{:08X} to ptr)", syscalls::hash(name)));
    }
    out.push_str(rest);
    Ok(out)
}

fn attributes(line: &str) -> String {
    let mut out = line.to_string();
    for key in DROPPED_ATTRIBUTES {
        while let Some(start) = out.find(&format!(" \"{key}\"=\"")) {
            let value = start + key.len() + 5;
            let Some(len) = out[value..].find('"') else { break };
            out.replace_range(start..value + len + 1, "");
        }
    }
    let out = out.replace("\"warn-stack-size\"=\"16777216\"", "\"warn-stack-size\"=\"4096\"");
    out.replacen("= { ", "= { null_pointer_is_valid ", 1)
}

/// The runtime traps a shard declares, as `(name, parameters)`.
pub fn declared_traps(ir: &str) -> Vec<(String, String)> {
    ir.lines()
        .filter_map(|line| {
            let name = declared(line)?;
            name.starts_with("__blood_trap_").then_some(())?;
            let open = line.find('(')?;
            let close = line.find(')')?;
            Some((name.to_string(), line[open + 1..close].to_string()))
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn shard(body: &str) -> String {
        format!("source_filename = \"blood\"\n{SOURCE_DATALAYOUT}\n{SOURCE_TRIPLE}\n{body}\n")
    }

    #[test]
    fn refuses_other_targets() {
        let ir = shard("").replace("aarch64", "x86_64");
        assert_eq!(retarget(&ir, Options::default()), Err(Error::WrongSource("target triple")));
        assert_eq!(retarget("", Options::default()), Err(Error::WrongSource("module header")));
    }

    #[test]
    fn rewrites_syscalls_and_drops_their_declarations() {
        let out = retarget(&shard("declare void @sol_log_(ptr, i64)\n  call void @sol_log_(ptr %a, i64 3) #1"), Options::default()).unwrap();
        assert!(!out.contains("@sol_log_"));
        assert!(out.contains("call void inttoptr (i64 u0x207559BD to ptr)(ptr %a, i64 3) #1"));
    }

    #[test]
    fn refuses_unknown_syscalls_and_syscalls_as_values() {
        assert_eq!(retarget(&shard("  call void @sol_lgo_(i64 1)"), Options::default()), Err(Error::UnknownSyscall("sol_lgo_".into())));
        assert_eq!(retarget(&shard("  store ptr @sol_log_, ptr %a"), Options::default()), Err(Error::SyscallNotCalled("sol_log_".into())));
    }

    #[test]
    fn leaves_lookalike_symbols_alone() {
        let line = "  call void @blood$app.sol_log_$1(i64 1)";
        assert!(retarget(&shard(line), Options::default()).unwrap().contains(line));
    }

    #[test]
    fn only_export_wrappers_lose_thread_state() {
        let wrapper = format!("define ccc i64 @entrypoint(i64 %p0) #0 {{\n  %t = {TLS_ADDRESS}__blood_arena_wm)\n  store volatile i64 0, ptr %s, align 8\n}}");
        let body = format!("define hidden fastcc i64 @f() #0 {{\n  %t = {TLS_ADDRESS}__blood_arena_wm)\n  store volatile i64 0, ptr %s, align 8\n}}");
        let out = retarget(&shard(&format!("{wrapper}\n{body}")), Options::default()).unwrap();
        assert_eq!(out.matches(TLS_ADDRESS).count(), 1);
        assert_eq!(out.matches("store volatile").count(), 1);
    }

    #[test]
    fn null_checks_are_optional() {
        let ir = shard("define internal fastcc i8 @blood$std.ffi.ffi_ptr_nonnull$ab(i64 %arg_0) #0 {\nbb:\n  br label %x\n}\ndefine void @g() {\n  ret void\n}");
        let dropped = retarget(&ir, Options::default()).unwrap();
        assert!(dropped.contains("ret i8 0") && !dropped.contains("br label %x") && dropped.contains("@g()"));
        assert!(retarget(&ir, Options { null_checks: true }).unwrap().contains("br label %x"));
    }

    #[test]
    fn text_that_spells_ir_is_left_alone() {
        let line = "@.str.1 = private constant [44 x i8] c\"call @sol_log_( @llvm.umul.with.overflow.i64(\"";
        assert!(retarget(&shard(line), Options::default()).unwrap().contains(line));
        assert_eq!(retarget(&shard("@t = constant ptr @sol_log_"), Options::default()), Err(Error::SyscallNotCalled("sol_log_".into())));
    }

    #[test]
    fn long_slice_equality_is_a_syscall() {
        let ir = shard("define hidden fastcc noundef i1 @blood$std.eq_long$a6(ptr %arg_0_ptr, i64 %arg_0_len, ptr %arg_1_ptr, i64 %arg_1_len) #0 {\nbb:\n  %v = load <16 x i8>, ptr %arg_0_ptr\n}");
        let out = retarget(&ir, Options::default()).unwrap();
        assert!(out.contains("@__bls_memcmp(ptr %arg_0_ptr") && !out.contains("<16 x i8>"));
    }

    #[test]
    fn strips_host_attributes() {
        let out = attributes("attributes #0 = { nounwind \"frame-pointer\"=\"non-leaf\" \"warn-stack-size\"=\"16777216\" \"target-features\"=\"+v8.2a,+lse\" }");
        assert_eq!(out, "attributes #0 = { null_pointer_is_valid nounwind \"warn-stack-size\"=\"4096\" }");
    }

    #[test]
    fn wide_products_use_the_inlined_function() {
        let out = retarget(&shard("  %mh_p_1 = mul i128 %mh_l_1, %mh_r_1\n  %mw_p_0 = mul nuw i128 %mw_l_0, %mw_r_0\n  %x = mul i128 %a, %b"), Options::default()).unwrap();
        assert!(out.contains("%mh_p_1 = call i128 @__bls_mul_wide(i128 %mh_l_1, i128 %mh_r_1)"));
        assert!(out.contains("%mw_p_0 = call i128 @__bls_mul_wide(i128 %mw_l_0, i128 %mw_r_0)"));
        assert!(out.contains("%x = mul i128 %a, %b"));
    }
}
