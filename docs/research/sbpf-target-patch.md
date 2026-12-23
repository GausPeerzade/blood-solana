# Blood 0.0.19: a native `sbpf-solana-solana` target

Patch: `blood-0.0.19-sbpf-target.patch` (three commits on tag `v0.0.19`; `git apply --check` passes on a clean tree).
It is not part of Blood, and was not offered to it.

## Use

```sh
# build the patched compiler with released 0.0.19, then its own std store
blood build --dev blood.drive.main -o blood-sbpf          # 3.5 min here
blood-sbpf build --std-store STD                          # 1.5 min here
# in the program's workspace
BLOOD_STD_STORE=STD blood-sbpf build --release --emit ir --target solana counter -o out
CC=/path/to/platform-tools/llvm/bin/clang sh out/bootstrap.sh    # writes out/program.so
```

`--target sbpf-solana-solana` means the same. No text pass runs on the IR.

## What it does

| Area | Change |
|---|---|
| Target row | `LlvmTarget.SbpfSolana`, `TargetArch.Sbpf`, `TargetOsKind.Solana`, short name `solana`, layout `e-m:e-p:64:64-i64:64-n32:64-S128`, `-mcpu=v3` |
| Predicates | New `target_is_freestanding` (wasm or sBPF) answers for threads, signals and a host process. `target_is_wasm` now means only 32-bit words and the module format |
| C ABI | `CAbi.Sbpf`: every non-empty record goes through memory (`byval` / `sret`) |
| Syscalls | A foreign call to `abort` or `sol_*` is a call to its murmur3 constant. An unlisted `sol_*` name, or taking a syscall's address, is a compile error |
| Runtime unit | Traps log `blood trap: <kind>` and abort. Adds the checked `u64` multiply, `memcpy`, `memmove`, `memset`, `memcmp`, `abort`, `__multi3`, `__divdi3`, `__moddi3`. No thread-local or writable global |
| Exports | The `@export` wrapper is one call: no enter/leave, thread-local, volatile or firewall |
| Roots | The package's `@export` functions are the roots; no `main` is needed |
| Frames | `warn-stack-size` is 4096, and `bootstrap.sh` turns the warning into a failure |
| Dropped check | `std.ffi.ffi_ptr_nonnull`'s `requires` is removed on this target. Address 0 is mapped in sBPF v3, so it proves nothing and costs units on each access |
| Link | `--emit ir` also writes `bootstrap.sh`, `program.ld`, `exports.map`. Without `--emit ir`, a Solana build is refused with a message naming them |

## Measured

LiteSVM harness `$WORK/exp-sbpf`, platform-tools clang 22.1.2, sBPF v3, compiler built from this tree.

| Program | Result | Current text-pass pipeline |
|---|---|---|
| `counter.main` | 29 CU, account becomes 1, 1,392-byte `.so` | 29 CU, 1,472-byte `.so`, `.text` byte-identical |
| `noop.main` | 2 CU, 544-byte `.so` | 2 CU, 624-byte `.so`, `.text` byte-identical |
| `probe` (41 cases) | 41 of 41 match independently computed results | clang crashed on it; cause not determined |

- The probe covers checked add/sub/mul, signed and unsigned division, bounds, asserts, `requires`, shifts, a 7-argument call, a 320-byte record by value, and four syscalls (`sol_log_`, `sol_log_64_`, `sol_sha256`, `sol_get_stack_height`). It lives in `$WORK/exp-target-ws/programs/blood/probe`, not in the patch.
- Building by package name (`counter`, `--target solana`) gives 29 CU too. A program with no `main` builds and runs.
- Refused as intended: a 6,016-byte frame, `sol_not_a_syscall`, a program that grows a `Vec`, and a Solana build without `--emit ir`.

## Tests

Run with released 0.0.19 on the modified tree and on an untouched `v0.0.19` tree.

| Set | Untouched | Modified |
|---|---|---|
| `compiler/llvm` | 1,111 pass, 442 fail | 1,118 pass, 443 fail |
| `compiler/codegen`, `emit`, `drive_core`, `bir` | 1,953 pass, 15 fail | 1,954 pass, 15 fail |
| `compiler/asm`, `comptime`, CLI parse, interpreter | 590 pass, 12 fail | 590 pass, 12 fail |
| `compiler/drive/build`, `profile`, `qv2/staged`, two doc-drift files | 229 pass, 3 fail | 229 pass, 3 fail |

- The one extra failure was a hard-coded target count of 18. It is fixed, and that file was rerun: its 5 remaining failures are among the untouched tree's.
- Otherwise the failing sets are the same by name in both trees.
- Most `compiler/llvm` failures come from this machine having no clang 23, which those tests require. To compare them anyway, both trees were also run with a wrapper that makes platform-tools' clang 22 report version 23: 97 failures in each, same names. That shows no difference between the trees; it is not a pass. **Run the suite with a real clang 23 before relying on it.**
- New: `compiler/llvm/llvm_sbpf_tests.blood` (8 tests, all pass), one `emit_ir` test, one link-refusal test, and new assertions in the existing target, CLI and cc-flag tests.
- `blood lint` reports the same findings as before on the changed non-test files, and none on the new source files.
- Not run: the full `blood check` (killed for memory on this 15 GB machine) and the rest of `compiler/drive`.

## Not done

1. **Hosted runtime units are still emitted.** 8 of the 31 shards hold `std.rt` code with `thread_local`. The link drops them when nothing reaches them. Leaving them out needs the closure's runtime table split from the one compile-time evaluation uses.
2. **No allocator.** Anything that reaches the heap fails at the link step, with the function named.
3. **`std.os.target()` answers `.Wasm`.** Solana shares WASM's tag 3, so `@target(os: "wasm")` code is visible on it. A tag of its own needs two releases, because the pinned compiler checks that `std.os.Os` has exactly four variants.
4. **Traps carry no source location.** `ld.lld` applies the site records' relocations wrongly on this machine type, so sites are stripped.
5. **sBPF v3 only.** Earlier versions need syscall relocations.
6. **`bootstrap.sh` links, not `blood`.** The entry symbol is fixed to `entrypoint`.
7. **Untested on sBPF:** `std.simd`, `std` crypto, 128-bit helpers beyond what the probe reaches, CPI and PDA syscalls.
8. **The syscall table is a fixed list** (37 names, Agave 4.3). Some are feature-gated: LiteSVM refused `sol_remaining_compute_units`.
9. **The project's CLI does not use this yet.** `blood-solana build` still runs its text pass on 0.0.19 output.
10. **Bootstrapping from the pinned 0.0.18 seed was not tried**, and the first two commits were not built on their own.

## Bugs found in the `blood-solana` pipeline of that time

Both were fixed the same day, in the Rust pipeline that `tools/sbpf` has replaced since.

1. `crates/sbpf-build/src/runtime.rs`: `__multi3` compiles to a call to itself. LLVM recognises the 128-bit multiply and lowers it back to `__multi3`; `build/counter.main.work/libcalls.o` shows the relocation. Any program that reaches it recurses until it fails. The patch hides one partial product behind an empty `asm`.
2. The linker script gives `.text` no `SUBALIGN(8)`. Blood puts `align 64` on functions with loops, and the zero padding decodes as an invalid instruction. The native target hit this as `unknown eBPF opcode 0x0`; it was not reproduced on the text-pass pipeline.
