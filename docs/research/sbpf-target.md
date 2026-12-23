# sBPF as a Blood compilation target

Status: research, verified 2026-12-23. Every claim is from source (`file:line`) or from an experiment that was run.
Path shorthands: `CR/` = `/root/w/exp-sbpf/crates/` (crates.io sources at the exact versions LiteSVM locks), `EX/` = `/root/w/exp-sbpf/`, `B` = `/root/w/pt/x/llvm/bin`, `LL/` = `/root/w/llvm-sbf/` (anza llvm-project `f8f60e9`, the commit platform-tools v1.59 clang reports).
Experiments are run with `EX/target/release/harness prog.so [ixdata-hex] [acct:LEN[:r][:foreign]] [dup] [--payer] [--nofeat]` (source `EX/harness/src/main.rs`; LiteSVM 0.18.5 from `/root/w/litesvm`).

**Version trap.** `/root/w/sbpf` is `solana-sbpf` 0.32.0 (git main, 28af9bd). LiteSVM 0.18.5 / agave 4.3.2 use **0.23.0** (`litesvm/Cargo.lock`). `program.rs` predicates are equivalent for v0..v4, but line numbers and some checks differ; loader/VM citations below are 0.23.0 unless marked.

## 0. Decisions this forces on Blood

1. **Emit v3 as the primary target; keep v0 for baseline comparison.** LiteSVM's mainnet feature list (dated 2026-12-13) has `disable_sbpf_v0_v1_v2_deployment` active (`litesvm/crates/litesvm/src/features.rs:591`): new v0-v2 deployments are rejected on mainnet by that list. LiteSVM `add_program` does not apply this gate, so a v0 `.so` passing in LiteSVM says nothing about deployability.
2. **Always link v3 with `--no-undefined`.** Otherwise an unresolved extern silently becomes `call -1` = a call to itself (§4.4).
3. **Do not ship lld full-LTO output directly for v3**: it has the wrong `e_machine` and is refused. Use the two-step path (§5).
4. **Never access memory across the header / account-data boundary** and never read past `data_len` (§3.4).
5. **Grep compiler stderr for `overflows the maximum allowed frame space`**: clang exits 0 on stack-frame overflow (§6.6).
6. Lowering must remove TLS, writable globals, varargs, dynamic alloca, `tailcc`/`coldcc`/`preserve_*` (§4.6).

## 1. sBPF versions

### 1.1 Differences

Source: predicates `CR/solana-sbpf-0.23.0/src/program.rs:14-100`; semantics `/root/w/sbpf/doc/bytecode.md`.

| | v0 | v1 (SIMD-0166) | v2 (0173, 0174) | v3 (0178, 0189, 0377) | v4 (0177) |
|---|---|---|---|---|---|
| ELF `e_flags` | 0 | 1 | 2 | 3 | 4 |
| `e_machine` accepted | BPF 247 or SBPF 263 | same | same | **BPF 247 only** | 247 only |
| Stack | fixed 4096-byte frames, VM bumps r10 | program does `add64 r10, imm` (imm multiple of 64) | as v1 | fixed 4096-byte frames, no gaps | as v3 |
| 64-bit immediate | `lddw` | `lddw` | `mov32`+`hor64` (`lddw` banned) | `lddw` | `lddw` |
| mul/div/mod | old opcodes, unsigned only | same | PQR class: `lmul/uhmul/shmul/udiv/urem/sdiv/srem` | **old opcodes again** | old |
| `neg`, `le` | yes | yes | banned | yes | yes |
| `sub reg, imm` | reg-imm | reg-imm | **imm-reg** | reg-imm | reg-imm |
| load/store opcodes | classic | classic | moved to ALU32/64 classes | classic | classic |
| 32-bit add/sub/mul result | sign-extended | sign-extended | zero-extended | sign-extended | sign-extended |
| JMP32 class | no | no | no | yes | yes |
| `callx` register in | imm | imm | src | dst | dst |
| syscall | `call -1` + `R_SBF_64_32` + dynsym | same | same | `call hash`, src=0; no relocation | same |
| internal call | relative, rewritten to hash at load | same | same | relative, src=1 | same |
| ELF loader | lenient, relocates | lenient | lenient | strict, **no relocations** | strict |
| rodata vaddr | merged at 0x1_0000_0000 | same | same | 0x0_0000_0000, text at 0x1_0000_0000 | same |

v3 is *not* a superset of v2. There is no high-multiply and no signed division instruction outside v2.

Codegen consequences, compiled and disassembled (`EX/c/lib.c`, `var.ll`):
- `u64*u64→hi` or `llvm.umul.with.overflow.i64` calls `__multi3` in v0/v3; it is one `uhmul64` in v2. Signed `sdiv i64` calls `__divdi3` in v0/v3. `u128/u128` calls `__udivti3` everywhere. `f64` calls `__muldf3`, `__adddf3`.
- `uadd.with.overflow.i64` is an add plus one unsigned compare-and-branch; cheap everywhere.
- `icmp ult i32` costs 4 extra instructions (`lsh/rsh 32` on both operands) in v0 *and* v3: v3 enables `jmp-32` but not `alu32` (`LL/llvm/lib/Target/SBF/SBFTargetFeatures.td:68-80`). Prefer `u64` in hot paths.
- `cttz` is a multiply plus a rodata table lookup.

### 1.2 Triples, `-mcpu`, features

- `sbpf-solana-solana` = `sbpfv0-solana-solana` = **v0**: rustc's spec has no `cpu`; clang uses `generic`; `e_flags=0`.
- `-mcpu` accepts `generic, v1, v2, v3, v4` (`B/llc -march=sbf -mcpu=help`). **`v0` is rejected** by clang ("unknown target CPU 'v0'"); use `generic` or omit.
- LLVM arch name is `sbf`; `sbf`, `sbpf`, `sbpfv0..4` all parse to it (`LL/llvm/lib/TargetParser/Triple.cpp:450-454, 890-894`).
- Feature sets: v1 `dynamic-frames,no-stack-gaps`; v2 adds `no-lddw,mem-encoding,callx-reg-src,pqr-instr,explicit-sext,no-neg,reverse-sub,alu32`; v3 = v4 = `static-syscalls,reloc-abs64,jmp-32,callx-reg-dst,no-stack-gaps,stack-grows-up`.
- `target-cpu`/`target-features` *function attributes* in foreign IR do not select the subtarget: IR carrying Blood's `"target-cpu"="generic" "target-features"="+v8.2a,+dotprod,+lse"` compiled with `-mcpu=v3` produced correct v3 code (`callx` in dst encoding, `e_flags` 3) and ran (`EX/c/at.ll`).
- rustc v3/v4 specs also set `+static-syscalls`, which selects the hash form of `define_syscall!`; v4 adds `+abi-v2` (no-op in LLVM).

### 1.3 What LiteSVM / agave 4.3.2 run

`CR/solana-syscalls-4.3.2/src/lib.rs:334-340`: max is always **V3**; min is V0 unless `disable_sbpf_v0_execution` is active without `reenable_...`. Neither is in the mainnet list, so v0, v1, v2 and v3 all execute. Verified: `noop` built as v0/v1/v2/v3 each load and cost 2 CU. A v4 ELF fails: "Detected sbpf_version required by the executable which are not enabled".
Deployment instructions narrow the range to V3 when `disable_sbpf_v0_v1_v2_deployment` is on (`CR/solana-program-runtime-4.3.2/src/deploy.rs:25-32`).

`LiteSVM::new()` activates the mainnet feature list (`litesvm/crates/litesvm/src/lib.rs:525-540, 706`); `LiteSVM::default()` has **no** features. Relevant entries that are ON with `new()`:

| Feature | effect | features.rs |
|---|---|---|
| `virtual_address_space_adjustments` (SIMD-0460) | separate memory region per account | 425 |
| `account_data_direct_mapping` | account data mapped, not copied | 429 |
| `syscall_parameter_address_restrictions` (0459) | pointer rules for CPI and sysvars | 421 |
| `provide_instruction_data_offset_in_vm_r2` (0321) | r2 | 665 |
| `direct_account_pointers_in_program_input` (0449) | account pointer table | 742 |
| `increase_cpi_account_info_limit` (0339) | 255 infos | 680 |
| `disable_sbpf_v0_v1_v2_deployment` (0500) | see §0 | 591 |

OFF: `raise_cpi_nesting_limit_to_8` (instruction stack depth stays 5).

### 1.4 Data layouts

| Target | LLVM datalayout |
|---|---|
| sbf / sbpf / sbpfv0..v4 | `e-m:e-p:64:64-i64:64-n32:64-S128` |
| upstream bpfel (this clang) | `e-m:e-p:64:64-i64:64-i128:128-n32:64-S128` |
| Blood linux-arm64 | `e-m:e-i8:8:32-i16:16:32-i64:64-i128:128-n32:64-S128` |

Identical for all sbpf versions (`rustc --print target-spec-json`; hardcoded at `LL/llvm/lib/Target/SBF/SBFTargetMachine.cpp:54`).

**Not identical to aarch64: `i128` ABI alignment is 8 on sBPF, 16 on aarch64.** Everything else that affects struct layout matches; `i8:8:32`/`i16:16:32` change only *preferred* alignment. Measured (`EX/c/dl_*.ll`):

| type | sBPF | aarch64 |
|---|---|---|
| `{i64, i128}` size / offset of field 1 | 24 / 8 | 32 / 16 |
| `{i8, i128, i8}` | 32 | 48 |
| `{i8,i16,i32,i64,double,ptr}` | 32 | 32 |
| `{i8,{i8,i64}}` | 24 | 24 |

`clang -target sbpf-solana-solana -x ir` **silently replaces** both triple (warning `-Woverride-module`) and datalayout (no warning) before optimizing. GEPs through named struct types are therefore re-laid out, but any size, offset or `align` constant the Blood frontend already folded is not. Aarch64-flavoured IR is safe only if no `i128` sits in an aggregate or in shared memory. A real target profile must say align(i128)=8.

## 2. Compute units

- Metering is one unit per executed instruction. `lddw` occupies two slots but costs **1** (interpreter `CR/solana-sbpf-0.23.0/src/interpreter.rs:191, 205-210`; JIT profiles to `pc+2`, `jit.rs:455-457`). Measured: `lddw; mov; call sol_log_; mov; exit` = 105 = 5 + 100.
- v2's replacement for `lddw` is two instructions = 2 CU: the same `hello.c` costs 214 in v0/v1 and 216 in v2.
- A syscall costs 1 (the `call`) + its table cost. `exit` costs 1. An internal call costs 1 + the callee including its `exit`.
- VM faults consume the whole remaining budget (`deplete_cu_meter_on_vm_failure`, `CR/solana-program-runtime-4.3.2/src/vm.rs:368-383`); syscall errors and non-zero returns do not.
- Default limits: 200,000 CU per instruction, 1.4M per transaction. Heap: 32 KiB free, then 8 CU per extra 32 KiB page (`execution_budget.rs`, `vm.rs:34-46`).

Costs, agave **4.3.2** (`CR/solana-program-runtime-4.3.2/src/execution_budget.rs`, `impl Default for SVMTransactionExecutionCost`; formulas in `CR/solana-syscalls-4.3.2/src/`):

| Syscall | CU |
|---|---|
| `sol_log_` | max(100, len) |
| `sol_log_64_`, `sol_log_pubkey`, `sol_log_compute_units_` | 100 |
| `sol_log_data` | 100 + 100·fields + total bytes |
| `sol_sha256`, `sol_keccak256`, `sol_blake3`, `sol_sha512` | 85 + Σ per slice max(10, len/2) |
| `sol_create_program_address` | 1500 |
| `sol_try_find_program_address` | 1500 · (attempts), attempts = 256 − bump |
| `sol_invoke_signed_{c,rust}` | 946 + data/250 + 34·metas/250 + 80·infos/250 + Σ data_len/250 per account, + callee |
| `sol_memcpy_/memmove_/memset_/memcmp_` | max(10, n/250) |
| `sol_get_clock_sysvar` / `rent` / `epoch_schedule` | 100 + sizeof: 140 / 124 / 140 |
| `sol_get_sysvar` | 100 + 32/250 (=0) + max(len/250, 10) = **110** |
| `sol_set_return_data` | 100 + len/250 |
| `sol_get_return_data` | 100 + (len+32)/250 if len>0 |
| `sol_get_stack_height`, `sol_remaining_compute_units`, sibling instruction | 100 |
| `sol_secp256k1_recover` | 25,000 |
| curve25519 edwards validate/add/sub/mul | 159 / 473 / 475 / 2,177 |
| ristretto validate/add/sub/mul | 169 / 521 / 519 / 2,208 |
| alt_bn128 G1 add / mul, pairing | 334 / 3,840, 36,364 + 12,121 per extra pair |
| `sol_poseidon` | 61·n² + 542 |

Measured (`EX/c/cpi.c`): system-transfer CPI about 1,111 total (946 + 150 system builtin + setup); `try_find` with bump 254 ≈ 3,017; `create_program_address` ≈ 1,500; recomputing the same address with `sol_sha256(seeds, bump, program_id, "ProgramDerivedAddress")` ≈ 145 and byte-identical. The hash form skips the off-curve check, so use it only to compare against an address whose bump was validated earlier.

LLVM's thresholds are tuned to these costs (`LL/.../SBFISelLowering.cpp:157-175`): memcpy/memmove expand inline up to 5 stores, memset up to 10, memcmp-equality up to 4 loads. Measured: **memcpy ≤40 bytes inline, ≥48 becomes a call to `memcpy`**; the same at align 1 because the VM allows unaligned access.

## 3. Entrypoint input buffer (ABI v1, loaders v2/v3)

`CR/solana-program-runtime-4.3.2/src/serialization.rs:490-620`. r1 = `0x4_0000_0000`. Little-endian, 8-aligned.

```
+0   u64 num_accounts
per account, non-duplicate:
  +0    u8  0xFF (NON_DUP_MARKER)
  +1    u8  is_signer        +2 u8 is_writable     +3 u8 executable
  +4    u32 zero             (legacy original_data_len; runtime writes 0, pinocchio reuses it)
  +8    [32] key
  +40   [32] owner
  +72   u64 lamports
  +80   u64 data_len
  +88   [data_len] data
  +88+data_len            10240 bytes realloc area (MAX_PERMITTED_DATA_INCREASE)
  ...                     pad to 8 (BPF_ALIGN_OF_U128 = 8)
  +N    u64 rent_epoch    always u64::MAX (serialization.rs:571)
  size = 88 + align8(data_len) + 10240 + 8 = 10336 + align8(data_len)
per account, duplicate:
  +0    u8  index of the first occurrence, +1 [7] zero           (8 bytes)
then:
  u64 ix_data_len ; [ix_data_len] ix_data ; [32] program_id      (program_id may be UNALIGNED)
SIMD-0449 (active): pad to 8 ; u64 account_ptr[num_accounts]     (duplicates point at the original)
```

First account: header at input+8; signer +9, writable +10, key +16, owner +48, lamports +80, data_len +88, **data +96**.

Loader-v1 (deprecated, ABI v0) is unaligned and unpadded with no realloc area; not worth supporting.

### 3.1 r2
`vm.registers[2] = instruction_data_offset` is **unconditional** in 4.3.2 (`vm.rs:312-313`); it held even with an empty feature set (`probe.c --nofeat`). r2 points at the ix data itself, so `len = *(r2-8)` and `program_id = r2+len`. Entry signature: `entrypoint(ptr input, ptr ix_data) -> i64`.

### 3.2 Account pointer table
Address = `align8(r2 + ix_len + 32)`. Verified by `probe.c` with a duplicate: entries 1 and 2 were both `0x400002870`. It exists only when the feature is active: with `--nofeat` the read faults. It gives O(1) access to account *i* without walking.

### 3.3 Permitted mutations
lamports, data (if writable and owned), `data_len` (up to original + 10240), owner. Writing data past the end without storing the new `data_len` succeeds but the growth is dropped. Storing only `data_len` grows with zeroes. Both measured.

### 3.4 Direct mapping changes what is legal
With current mainnet features each account's data is its own region between header regions (`serialization.rs:146-207`); virtual addresses are unchanged. Measured, LiteSVM `new()` against `--nofeat`:

| Operation | mainnet features | none |
|---|---|---|
| 8-byte load crossing header→data (input+92) | fault | ok |
| `sol_memcpy_` spanning header and data | fault | ok |
| load past `data_len` in the realloc area, writable account | `InvalidRealloc`, all CU burned | ok |
| store to a read-only or foreign account's data, *even the same value* | fault at the store (`ReadonlyDataModified` / `ExternalAccountDataModified`), all CU burned | same value: ok; else error at exit |
| unaligned load inside one region | ok | ok |

Do not speculatively load account data before checking `data_len`; do not coalesce header and data copies.

## 4. Linking

### 4.1 What rustc does
`rustc --target T --print target-spec-json -Z unstable-options` (`RUSTC_BOOTSTRAP=1`). Linker `rust-lld`, `only-cdylib`, `panic=abort`, plus:
- v0-v2: `--threads=1 -z notext --Bdynamic -z max-page-size=4096`, script saved as `EX/min/v0.ld`
- v3/v4: `--threads=1 -z notext --Bdynamic -Bsymbolic`, script saved as `EX/min/v3.ld`

```ld
/* v0.ld */
PHDRS { text PT_LOAD ; rodata PT_LOAD ; data PT_LOAD ; dynamic PT_DYNAMIC ; }
SECTIONS {
  . = SIZEOF_HEADERS;
  .text : { *(.text*) } :text
  .rodata : { *(.rodata*) } :rodata
  .data.rel.ro : { *(.data.rel.ro*) } :rodata
  .dynamic : { *(.dynamic) } :dynamic
  .dynsym : { *(.dynsym) } :data
  .dynstr : { *(.dynstr) } :data
  .rel.dyn : { *(.rel.dyn) } :data
  /DISCARD/ : { *(.eh_frame*) *(.gnu.hash*) *(.hash*) }
}
/* v3.ld */
SECTIONS {
  .rodata 0x000000000 : SUBALIGN(8) { BYTE(0); *(.rodata*) *(.data.rel.ro*) . = ALIGN(8); } :rodata
  .text 0x100000000 : { *(.text*) } :text
  /DISCARD/ : { *(.comment*) *(.eh_frame*) *(*hash*) *(.bss*) *(.data*) *(.rel.dyn*) *(.dynamic) *(.dynsym) *(.dynstr) }
}
PHDRS { rodata PT_LOAD FLAGS(4); text PT_LOAD FLAGS(1); other PT_NULL FLAGS(0); }
```
`BYTE(0)` keeps every rodata object off address 0. A null load in v3 does **not** fault when rodata is non-empty (measured: returns rodata bytes), so null checks must be explicit.

### 4.2 Exact working commands (run in `EX/min/`)
```sh
printf '{\n  global: entrypoint;\n  local: *;\n};\n' > exports.map
# v3
$B/clang -target sbpf-solana-solana -mcpu=v3 -O3 -ffunction-sections -fdata-sections -x ir -c p3.ll -o p3.o
$B/ld.lld -shared -z notext --Bdynamic -Bsymbolic --no-undefined --gc-sections \
   --version-script=exports.map -T v3.ld -e entrypoint -s -o p3.so p3.o
# v0
$B/clang -target sbpf-solana-solana -O3 -ffunction-sections -fdata-sections -x ir -c p0.ll -o p0.o
$B/ld.lld -shared -z notext --Bdynamic -z max-page-size=4096 --gc-sections \
   --version-script=exports.map -T v0.ld -e entrypoint -s -o p0.so p0.o
```
Both log "hi" and cost 105 CU; 584 and 1400 bytes. The strict minimum is `ld.lld -shared -z notext -T vN.ld -e entrypoint`; without `-z notext`, rodata references fail with "R_SBF_64_64 cannot be used ... recompile with -fPIC". `-s` is safe for both. v0 cannot use `--no-undefined`, because syscalls are undefined symbols there.

### 4.3 What the loader accepts
Version is chosen by `e_flags` (`CR/solana-sbpf-0.23.0/src/elf.rs:474`).

**Lenient (v0-v2)**: ELF64 LE, `ET_DYN`, exactly one `.text`, entry inside it. Rejects any `.bss*` and any *writable* `.data*` except `.data.rel*` (`elf.rs:841`): measured "Found writable section (.data) in ELF, read-write data not supported". Merges only `.text`, `.rodata`, `.data.rel.ro`, `.eh_frame` (exact names) into the read-only region; hence the script folds `.rodata.*`. Relocations: `R_SBF_64_64` (1), `R_SBF_64_RELATIVE` (8), `R_SBF_64_32` (10); others fail (`elf.rs:1237`).

**Strict (v3+)** (`elf.rs:488+`): `e_machine` = 247, `e_phoff` = 64, first PT_LOAD `PF_R` at vaddr 0 (optional), next `PF_X` at 0x1_0000_0000, contiguous file offsets, sizes multiple of 8, `filesz==memsz`. Section headers and relocations are ignored. Text is execute-only: loading from 0x1_0000_0000 faults (measured).
A writable global under the v3 script is a *link* error: "relocation refers to a symbol in a discarded section".

Function pointers in constant tables work in both (`EX/c/fp.c`, 12 CU, `callx`).

### 4.4 Syscalls
**v0-v2**: `declare` the symbol and call it. Object has `call -1` + `R_SBF_64_32`; the loader writes murmur3_32(name, seed 0) into `imm` (`elf.rs:1187+`). Calling a constant address instead fails to load: "Relative jump out of bounds at instruction #3".

**v3**: call a constant function pointer equal to the hash. LLVM emits `call 0x207559bd` with src=0.
```llvm
call void inttoptr (i64 u0x207559BD to ptr)(ptr @m, i64 2)    ; sol_log_
```
Hashes with the top bit set work as zero-extended `i64` (`abort` = 0xb6fc1a11 encodes correctly).

**v3 hazard.** `declare void @sol_log_` compiles and, without `--no-undefined`, links. The unresolved `call -1` has src=1, i.e. jump to self. Observed failure: "exceeded max BPF to BPF call depth" after 67 CU. A wrong hash is not caught at load either: the 0.23.0 verifier accepts any `CALL_IMM` (`verifier.rs:401`), despite `/root/w/sbpf/doc/syscalls.md` saying otherwise. Generate hashes from names; unit-test the table. `EX/mm3.py NAME...` prints them.

So Blood needs one syscall intrinsic with two lowerings, selected by version.

### 4.5 Runtime symbols LLVM may call
`memcpy memset memmove memcmp __multi3 __udivti3 __umodti3 __divti3 __modti3 __divdi3 __moddi3 __ashlti3` (and presumably the other 128-bit shifts), soft-float (`__adddf3`, ...), and `abort` (from `llvm.trap`/`unreachable`). platform-tools ships **no compiler-rt for C**; Rust gets these from `compiler_builtins`. Blood must supply them. `EX/c/rt.c` is a working seed for memcpy, memset and abort. Compile it with `-fno-builtin` or memcpy becomes self-recursive.
`__multi3` ABI: args r1..r4 (lo,hi,lo,hi), result **r0 = lo, r2 = hi** (`SBFCallingConv.td`, `RetCC_SBF64`).

### 4.6 Backend limits (each compiled with `-mcpu=v3`)

| IR | Result |
|---|---|
| `thread_local` globals | fatal "Cannot select GlobalTLSAddress" |
| dynamic `alloca` | fatal "Unsupported dynamic stack allocation" |
| `tailcc`, `coldcc`, `preserve_mostcc` | fatal "Unsupported calling convention" |
| `llvm.frameaddress` | backend crash |
| varargs definition | unsupported (`SBFISelLowering.cpp:438`) |
| `fastcc`, vectors, i256 mul, 3-word aggregate return, >5 args, atomics, empty inline asm | ok |

Args 1-5 in r1-r5; with more than 5, r5 carries the caller frame pointer and the rest are stored on the stack. Two i64 return in r0,r2; larger returns go through a hidden pointer. Atomics lower to plain load/store sequences (single-threaded VM).

Blood check: compiling the shards in `/root/w/exp/c1/m_linux-arm64.ll/` unmodified fails for `0021-rt.ll` and shards 0, 240, 242-245, 254, 255 on TLS (`__blood_rt_tls`, `__blood_arena_base`, `__blood_active_scope`, `__blood_heap_deadline`), and shard 241 on a result-splitting error. The runtime, not user code, is the obstacle.

## 5. LTO with platform-tools only

platform-tools has no `opt`, `llvm-link`, `llvm-as` or `llvm-dis`. `clang -x ir` and `ld.lld` cover the need.

| Route | v0 | v3 |
|---|---|---|
| `clang -x ir -O3 one.ll` (single merged module) | works | works |
| `clang -flto` (or `-flto=thin`) + `ld.lld --lto-O3 --plugin-opt=mcpu=V` | **works, loads, runs** | inlines, but **`e_machine`=263, rejected** "invalid file header" |
| same, then patch bytes 18-19 to `f7 00` | n/a | works |
| `ld.lld --lto-emit-llvm` → `clang -x ir` → `ld.lld` | works | **works (recommended)** |
| `ld.lld --lto-obj-path=x.o` → relink `x.o` | works | works |
| `ld.lld -r` first | - | still 263 |
| mix native `.o` + bitcode | ok | "incompatible" error |

Cause: lld maps `Triple::sbf` bitcode to `EM_SBF` (`LL/lld/ELF/InputFiles.cpp:1794-1797`) while v3 objects are `EM_BPF` (`SBFELFObjectWriter.cpp:50`), and the output machine comes from the first input.

```sh
$B/clang -target sbpf-solana-solana -mcpu=v3 -O2 -flto -x ir -c a.ll -o a.bc        # per module
$B/ld.lld -shared -z notext --Bdynamic --lto-emit-llvm --lto-O3 --plugin-opt=mcpu=v3 \
   -T v3.ld -e entrypoint --version-script=exports.map -o m.bc a.bc b.bc rt.bc
$B/clang -target sbpf-solana-solana -mcpu=v3 -O3 -ffunction-sections -x ir -c m.bc -o m.o
$B/ld.lld -shared -z notext --Bdynamic -Bsymbolic --no-undefined --gc-sections \
   --version-script=exports.map -T v3.ld -e entrypoint -s -o m.so m.o
```
- `--plugin-opt=mcpu=v3` is mandatory. Omitting it yields `e_flags=0` with a v3 layout, which fails to load ("Offset or value is out of bounds").
- Codegen-time libcalls such as `abort` are dead-stripped during LTO; mark them `llvm.used` (`__attribute__((used))`). `memcpy` survived without it.
- Unused functions are removed: a two-module call folded to 2 instructions.
- `ld.lld` takes bitcode, not textual `.ll`.

**Ubuntu LLVM 18.** Yes, compatibility is one-directional.
- 18 → 22: works (bitcode from `llvm-link-18` compiled by clang 22, linked, ran at 2 CU).
- 22 → 18: fails to parse (`captures(none)`, `initializes(...)`, `nuw` GEPs).
- `opt-18` does not know the triple ("unrecognized architecture 'sbpf'"), so it runs without SBF cost models: pre-optimization there can produce shapes that are bad for sBPF. Use 18 at most for inspection. Keep the whole pipeline on platform-tools clang.
- Blood 0.0.19 IR parses in clang 22 (failures above are backend, not syntax).

## 6. Runtime ABI

### 6.1 CPI C structs
`CR/solana-program-runtime-4.3.2/src/cpi.rs:73-105`; sizes asserted in `EX/c/cpi.c`, which performs a working signed transfer.
```c
struct SolInstruction { const u8 *program_id; SolAccountMeta *accounts; u64 accounts_len; const u8 *data; u64 data_len; };  // 40
struct SolAccountMeta { const u8 *pubkey; bool is_writable; bool is_signer; };                                             // 16  writable FIRST
struct SolAccountInfo { const u8 *key; u64 *lamports; u64 data_len; u8 *data; const u8 *owner; u64 rent_epoch;
                        bool is_signer; bool is_writable; bool executable; };                                              // 56  signer FIRST
struct SolSignerSeed  { const u8 *addr; u64 len; };                                                                        // 16
struct SolSignerSeeds { const SolSignerSeed *addr; u64 len; };                                                             // 16
```
The flag order differs between Meta and Info. Struct pointers must be 8-aligned; bools must be 0 or 1.

Limits: 16 signers, 16 seeds of ≤32 bytes, 255 metas, 255 infos, 10,240 data bytes, 64 instructions per transaction trace.

Pointer rules with SIMD-0459 (active): `key`, `owner`, `lamports`, `data` must be **exactly** the addresses inside the input buffer (`check_account_info_pointer`, `cpi.rs:109`), so copying a key to the stack and pointing at it fails (measured: "Invalid account info pointer `key'", `EX/c/pda.c`). The `SolAccountInfo` array itself must be below `0x4_0000_0000` (stack or heap). Metas, ix data and seeds may live anywhere readable.
`data_len` in the Info is read *and written back* after the call; for a duplicate or re-used view, reload `data_len` from the input buffer after CPI.
A failing callee aborts the caller; `sol_invoke_signed_*` only ever returns 0. Every *non-duplicate* callee account must appear in infos (matched by key), including the callee's program account only if it is itself a meta.

### 6.2 Syscall signatures
`CR/solana-define-syscall-5.4.0/src/definitions.rs`. Hashes: murmur3_32, seed 0.
```
abort() -> !                                                              b6fc1a11
sol_panic_(file*, len, line, col) -> !                                    686093bb
sol_log_(msg*, len)                                                       207559bd
sol_log_64_(u64 x5)                                                       5c2a3178
sol_log_pubkey(key*)                                                      7ef088ca
sol_log_compute_units_()                                                  52ba5096
sol_log_data(slices*, n)                                                  7317b434
sol_sha256(slices*, n, out32*) -> u64                                     11f49d86
sol_keccak256(slices*, n, out32*) -> u64                                  d7793abb
sol_blake3(slices*, n, out32*) -> u64                                     174c5122
sol_create_program_address(seeds*, n, program_id*, out32*) -> u64         9377323c
sol_try_find_program_address(seeds*, n, program_id*, out32*, bump*) -> u64 48504a38
sol_invoke_signed_c(ix*, infos*, n_infos, signers*, n_signers) -> u64     a22b9c85
sol_invoke_signed_rust(same shape, Rust layouts) -> u64                   d7449092
sol_memcpy_(dst*, src*, n)                                                717cc4a3
sol_memmove_(dst*, src*, n)                                               434371f8
sol_memset_(dst*, u8, n)                                                  3770fb22
sol_memcmp_(a*, b*, n, i32 *result)                                       5fdcde31
sol_get_sysvar(id*, out*, offset, len) -> u64                             13c1b505
sol_get_clock_sysvar(out*) -> u64                                         d56b5fe9
sol_get_rent_sysvar(out*) -> u64                                          bf7188f6
sol_get_epoch_schedule_sysvar(out*) -> u64                                23a29a61
sol_get_epoch_rewards_sysvar(out*) -> u64                                 fdba2b3b
sol_get_last_restart_slot(out*) -> u64                                    188a0031
sol_set_return_data(data*, len)                 (max 1024)                a226d3eb
sol_get_return_data(out*, len, program_id*) -> u64 actual_len             5d2245e4
sol_get_stack_height() -> u64                                             85532d94
sol_remaining_compute_units() -> u64            (feature-gated)           edef5aee
sol_get_processed_sibling_instruction(i, meta*, pid*, data*, accts*) -> u64 adb8efc8
sol_secp256k1_recover(hash*, recid, sig*, out*) -> u64                    17e40350
sol_curve_validate_point(curve, pt*, out*) -> u64                         aa2607ca
sol_curve_group_op(curve, op, l*, r*, out*) -> u64                        dd1c41a6
sol_curve_multiscalar_mul(curve, scalars*, pts*, n, out*) -> u64          60a40880
sol_alt_bn128_group_op(op, in*, len, out*) -> u64                         ae0c318b
sol_poseidon(params, endian, vals*, n, out*) -> u64                       c4947c21
```
A "slice" is `{ptr, u64 len}`, the same layout as SolSignerSeed. `sol_memcpy_` aborts on overlap. Hash and PDA outputs may be written into account data; **sysvar outputs may not** (6.3). Not registered in 4.3.2: `sol_keccak_p1600`, `sol_get_leader`. `sol_alloc_free_` is refused at deployment; write a bump allocator.

Returns: 0 = success. PDA syscalls return 1 for no valid address and **abort** on too many or too-long seeds. `sol_get_sysvar`: 1 = range past end, 2 = sysvar absent.

### 6.3 Sysvars
```
Clock          40: u64 slot, i64 epoch_start_timestamp, u64 epoch, u64 leader_schedule_epoch, i64 unix_timestamp
Rent           24: u64 lamports_per_byte, f64 exemption_threshold, u8 burn_percent, [7]   (sol_get_sysvar image: 17 bytes)
EpochSchedule  40: u64 slots_per_epoch, u64 leader_schedule_slot_offset, bool warmup, [7], u64 first_normal_epoch, u64 first_normal_slot
EpochRewards   96: u64, u64, [32], u128, u64, u64, bool, [15]   (align 16 on host)
LastRestartSlot 8: u64
```
The `sol_get_*_sysvar` family is deprecated in favour of `sol_get_sysvar`, which is also cheaper (110 against 140 for a full Clock) and allows partial reads.
Rent changed: LiteSVM mainnet features give `lamports_per_byte = 2575`, threshold `1.0` (measured). Minimum balance = `(128 + len) * lamports_per_byte`. A hardcoded 6960 lamports/byte is wrong now, and further reductions are feature-gated; read it from the sysvar.
Destination pointers ≥ `0x4_0000_0000` are rejected: "Invalid pointer" (measured).

### 6.4 Return codes
r0 = 0 success. `CR/solana-instruction-error-2.5.0/src/lib.rs` (`From<T>`):
- value < 2³² → `Custom(value)`
- `n << 32` for n in 1..=26 → builtin; `1<<32` = `Custom(0)`
- other values with high bits → `InvalidError` (measured with `(1<<32)|5`)

n: 1 CustomZero, 2 InvalidArgument, 3 InvalidInstructionData, 4 InvalidAccountData, 5 AccountDataTooSmall, 6 InsufficientFunds, 7 IncorrectProgramId, 8 MissingRequiredSignature, 9 AccountAlreadyInitialized, 10 UninitializedAccount, 11 NotEnoughAccountKeys, 12 AccountBorrowFailed, 13 MaxSeedLengthExceeded, 14 InvalidSeeds, 15 BorshIoError, 16 AccountNotRentExempt, 17 UnsupportedSysvar, 18 IllegalOwner, 19 MaxAccountsDataAllocationsExceeded, 20 InvalidRealloc, 21 MaxInstructionTraceLengthExceeded, 22 BuiltinProgramsMustConsumeComputeUnits, 23 InvalidAccountOwner, 24 ArithmeticOverflow, 25 Immutable, 26 IncorrectAuthority (`CR/solana-program-error-3.0.1/src/lib.rs:22-47`).

### 6.5 Memory map

| Address | Region | Access |
|---|---|---|
| 0x0_0000_0000 | rodata (v3) | R |
| 0x1_0000_0000 | v0-v2: rodata + text, R; v3: text | v3: X only |
| 0x2_0000_0000 | stack, 64 × 4096 | RW |
| 0x3_0000_0000 | heap 32 KiB (up to 256 KiB on request), zeroed | RW |
| 0x4_0000_0000 | input | per region |

### 6.6 Stack and calls
4096-byte frames, max call depth 64 including the entrypoint: 64 nested frames ran, 65 failed with "exceeded max BPF to BPF call depth" (measured). v0's guard gaps are off once `virtual_address_space_adjustments` is active (`CR/solana-syscalls-4.3.2/src/lib.rs:347`), so **an overflowing frame silently corrupts the next one**.
A 5000-byte local printed "Error: Function entrypoint overflows the maximum allowed frame space...", clang still returned **exit 0**, and the program ran. Treat that stderr text as fatal. Inlining makes this worse: keep large handlers `noinline`.
r6-r9 and r10 are saved by the VM at no cost.

## 7. Solang

`/root/w/solang` a683077.
- Backend: inkwell on a patched **LLVM 16** (`Cargo.toml:31`), triple `sbf-unknown-unknown`, features `+solana` (`src/emit/mod.rs:322-350`). It is **v0 only**; nothing sets a CPU or static syscalls.
- Runtime library: C files (`stdlib/{solana,bigint,format,stdlib,ripemd160,heap}.c`) precompiled with `clang --target=sbf -emit-llvm -O3 -ffreestanding -fno-builtin` (`stdlib/Makefile`), embedded with `include_bytes!`, linked in memory into the contract module (`src/emit/binary.rs:1300-1350`).
- Then `internalize` with an allow-list of `entrypoint` + syscalls (`src/emit/solana/mod.rs:73-86`), a short legacy pass list (mem2reg, inline, globaldce, constmerge; `binary.rs:209-217`), one object, and lld with the same script as rustc v0 and `-z notext -shared --Bdynamic` (`src/linker/bpf.rs`).
- Entrypoint is **C** (`stdlib/solana.c:29-60`): `sol_deserialize` into a fixed `SolParameters`, scan accounts for sysvars, init a free-list heap, call `solang_dispatch`.
- Syscalls are plain externs; some integer args are declared `i32` for `u64` parameters (`sol_invoke_signed_c` lengths).

Lessons:
1. Merge-then-internalize-then-one-object is a proven shape; §5 reproduces it without `llvm-link`.
2. A small precompiled bitcode runtime is the right home for libcalls. Build it per sBPF version.
3. Do not copy the eager deserialization, account scan and heap init: that cost is paid on every call. Parse lazily and make the heap opt-in.
4. Do not embed LLVM: being pinned to a patched LLVM 16 is why it has no v3. Driving platform-tools binaries avoids that.
5. Declare syscall lengths as `i64`.

## 8. How Pinocchio gets low CU

Sources: `/root/w/pinocchio/sdk/src/entrypoint/{mod,lazy}.rs`, 0.12.0 in `CR/pinocchio-0.12.0`.

- **`AccountView` is one pointer into the input buffer** (`RuntimeAccount`, `repr(C)`, the 88-byte header of §3). No `AccountInfo`, `Rc`, `RefCell` or copies. Borrow state is stored in place of the 0xFF marker byte.
- `program_entrypoint!(f, MAX)`: walks accounts into an uninitialized stack array. First account skips the duplicate test, two-account case is special-cased, the rest unrolled by 5; duplicates are `cold`; alignment is integer arithmetic, not `align_offset`.
- `lazy_program_entrypoint!`: no array; `next_account()` on demand; ix data through r2.
- `program_entrypoint_with_r2!`: ix data through r2 and the **SIMD-0449 pointer table reinterpreted as `&mut [AccountView]`**: zero parsing. Requires that feature.
- `no_allocator!` turns any allocation into a panic; `nostd_panic_handler!` drops formatting. These save size, not CU.
- Errors: `Err(e) => { cold_path(); e.into() }` is inlined at the entrypoint so each error folds to one `lddw`.
- 32-byte address equality is four u64 compares: up to **12 CU** (2 loads + branch each). Largest fixed cost in a counter.
- Everything relies on `opt-level=3`, fat LTO, one codegen unit, `panic=abort`.

Measured counter (one account; checks writable, owner == program id, data_len == 8, checked +1; `EX/pino/src/lib.rs`, C twin `EX/c/ctr.c`). v0 and v3 CU are identical for every row:

| Program | CU | v0 / v3 bytes |
|---|---|---|
| Pinocchio 0.12.0 `program_entrypoint` | 38 | 4008 / 3384 |
| `program_entrypoint`, MAX=1 | 37 | 1880 / 1256 |
| `lazy_program_entrypoint` | **31** | 2360 / 1336 |
| `program_entrypoint_with_r2` | 33 | 1752 / 1128 |
| C, constant offsets | 36 | - |
| C, r2 | 34 | - |

This is **not** the project's 49 CU proof-of-concept, whose source I did not have; its checks may differ, so 49 and 38 must not be compared directly. It does show the 49 baseline is not a floor for owner-checked counters.
Not verified: which checks account for the remaining CU in the 49 CU program.

Tricks open to Blood: lazy or table-based account access; r2 for ix data; check `data_len` first so later offsets are constant; hoist error `lddw`s out of the success path (the C version pays 3 on it); u64 word compares for keys; avoid i32 arithmetic; avoid `umul.with.overflow` where a bound is known; `noalias`/`dereferenceable` on header pointers.

## 9. Not verified

- Real-cluster deployment: everything ran in LiteSVM; the v0-v2 deployment ban is read from its feature list and `deploy.rs`, not observed.
- JIT against interpreter CU equality was read from source, not compared at run time.
- v1/v2 beyond no-op and logging.
- `sol_invoke_signed_c` *with* PDA signer seeds: layout from source; the executed CPI had a wallet signer.
