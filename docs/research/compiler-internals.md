# Blood compiler internals, read for an sBPF backend

Source: `anomalyco/blood` tag `v0.0.19`, commit `2d107f13` (2026-12-22). All paths are relative to that tree unless absolute.

How to read the claims:

- Plain statements with a `path:line` were read in the source.
- **[measured]** was checked by running platform-tools clang 22.1.2 (`--target=sbpf-solana-solana`) on hand-written IR or on IR that Blood 0.0.19 emitted.
- **[inferred]** was neither read directly nor run.
- **[estimate]** is a size guess.

Nothing here has been executed in an SVM. The measured checks stop at compile and link.

## 0. Short answer

- Blood's only release backend writes **textual LLVM IR** and hands it to clang. sBPF needs no new code generator. It needs a new *target*: profile, runtime unit, export wrapper mode, trap mode and link step.
- The template is `wasm32-unknown`, which already has a freestanding runtime. It cannot be reused by adding `|| sbpf` to `target_is_wasm`, because that predicate also means "32-bit pointers".
- The hard blockers are thread-local storage, writable globals, the 4096-byte frame and trap-site relocations. Arithmetic, control flow, aggregates and `fails` lower cleanly.
- As a stopgap, a text post-pass over `--emit ir` compiled 28 of 31 shards of a real program **[measured]**. It leaves dead TLS traffic in the entrypoint and a `.bss` section the loader rejects.

## 1. Pipeline

| Stage | Input → output | Where |
| --- | --- | --- |
| Parse | text → `Surface` AST | `compiler/syntax/parse.blood:369` `parse_scoped` |
| Resolve | item → draft with settled names, no types | `compiler/resolve/resolve.blood` (header) |
| Check | draft → typed, sealed definition | `compiler/check/check.blood:149` `state_for`, `compiler/check/seal.blood` |
| CFG | typed core → `Cfg` | `compiler/cfg/cfg.blood:307` |
| Own | `Cfg` → ownership plan | `compiler/own/check.blood:50`, `compiler/own/plan.blood:625` `plan_cfg` |
| BIR | planned `Cfg` → `BirFunction` | `compiler/cfg/lower_bir.blood:8`, `compiler/cfg/emit_bir/blocks.blood:283` |
| Unit planning | instance + type args → unit | `compiler/link/plan_unit.blood:501` `plan_unit` |
| Prove | BIR → BIR with proved bounds and no-wrap facts | `compiler/prove/verify_bir.blood:150` `infer_and_verify_unit` |
| Close | root set → `ClosedBundle` | `compiler/query/close.blood:2129` `stage_link` |
| Verify | unit → `VerifiedUnit`, the only type emission accepts | `compiler/prove/verify_bir.blood:300`, called at `compiler/emit/direct/bucket.blood:148` |
| Emit | units → LLVM IR text shards | `compiler/emit/direct.blood:691` `emit_closed_shards` |
| cc | shard → object | `compiler/emit/cc.blood`, `compiler/emit/cc/stage.blood:70` |
| Link | objects → image | `compiler/drive_core/link_policy.blood:1519`, `compiler/drive_core/toolchain/link_exec.blood` |

There is a second emission path, `compiler/asm/` with `compiler/dev_x64` and `compiler/dev_arm64`. It writes machine code directly for `--dev` builds and is not relevant to sBPF.

### 1.1 The two IRs

**CFG** (`compiler/cfg/cfg.blood`) is the ownership checker's IR. `enum Op` (`:88`) holds place-level operations: Read, Fill, Bind, Make, Call, Intrinsic, Pure, Closure, Assert, arena Enter/Leave, ScopeEnd. `enum Term` (`:138`) includes `Fallible`, `Raise` and `Trap { kind }`, so `fails` and traps are still explicit here. `@inline` bodies are spliced at this level (`compiler/cfg/expand_cfg.blood:130`).

**BIR** (`compiler/bir/types.blood`) is the backend IR:

- `BirFunction` (`:349`): params, `slots` (memory), `reg_types` (SSA registers), blocks, and flags the emitter reads: `uses_arena`, `fails`, `budget`, `overflow`, `export_name`, `target_mask`, `signal_safe`, `always_inline`, `cold`.
- `BirInst` (`:308`) carries an op, an ownership record and an `origin` used for blame.
- `BirTerminator` (`:238`): Jump, Branch, Switch, Return, Trap, Interrupt.
- `BirTrapKind` (`:248`) names the trap kinds. The runtime trap table has 21 rows.
- `Bounds` (`:196`) is `Checked | Proved | IndexMax`. This is where the prover's result reaches codegen.
- `BirOp` (`compiler/bir/bir_ops_gen.blood:69`) has over 100 variants, and the LLVM dispatch over it is exhaustive (`compiler/llvm/llvm_body.blood:97` `push_core_op`).
- `BirScalar` has U8–U64, I8–I64, F16, F32, F64. **There is no 128-bit integer.** Token and AMM maths needs two-word multiply/divide in the SDK.

BIR has no target field. The target enters through the OS tag that `prune_target_blocks` folds (`compiler/llvm/unit/prune.blood:34`) and through layout and ABI queries.

### 1.2 How the IR text is written

`emit_fn_unit_in_shard` (`compiler/llvm/llvm_unit.blood:127`) emits one unit as rows (definitions, declarations, constants, metadata). Rows are deduplicated, sorted and joined per shard, then `shard_finish` (`compiler/llvm/ir.blood:621`) adds the datalayout, triple and `source_filename = "blood"`.

- Shard kinds: function shards, constant shards, glue shards (clone and drop helpers, `weak_odr`/`linkonce_odr`), one entry shard and one `rt` shard. A small program produced 31.
- Internal functions are `fastcc`. An `@export` produces an extra `ccc` wrapper that calls the `fastcc` body.
- Slots become entry allocas, which LLVM promotes.

`blood build --release --emit ir` (`compiler/emit/emit_ir.blood:228`) writes the shards plus `MANIFEST.txt` and `bootstrap.sh`. Two traps for anyone building on it:

- It refuses `--strip-blame`, `--lto`, `--pgo` and `--opt` (`compiler/drive/cli_parse.blood:595`).
- In a program build only exports **reachable from `main`** are emitted. A library build roots every `@export` (`compiler/drive/build/targets.blood:120` `qv2_scope_exports`).

### 1.3 Store and query engine

Results live in a content-addressed store of immutable pages with a write-ahead log and one writer (`compiler/store_v2/store.blood`). `compiler/query/schema.blood` lists the stage domains (expand, contract, check, access, emit, bake, instance, link, tests). Each definition has separately keyed facets, so a body edit does not recheck callers. `PinnedQuery` (`compiler/query/wave/engine.blood`) runs stages in waves against a pinned snapshot. For a new target the point that matters is that object receipts key on IR digest plus cc flags, so sBPF objects will not collide with host objects as long as the triple reaches both.

## 2. Type and ownership checking

**Type checking** sees only callee signatures, never bodies (`compiler/check/check.blood` header). Generics are monomorphised at unit planning. Effects are in the signature: `needs` for capabilities, `fails` for error sets.

**Ownership** is a flow analysis over the CFG: modes, then flow, then liveness, then rules (`compiler/own/flow.blood:410`, `compiler/own/live/solve.blood:563`, `compiler/own/check.blood:50`). `docs/features/ownership-spec.md` lists 16 rules. Rules 1–14 and 16 are built and rule 15 is design only. The guarantees are one writer or many readers, no use after move, no escape of second-class closures, and no hidden reference counts. There is no lifetime syntax.

**BIR verification** is a separate fail-closed gate with no `assume` operation and no bypass flag (`compiler/prove/README.md`).

Known gaps, from `.github/SECURITY.md`:

- The project is early pre-alpha, and the ownership checker "still accepts some unsafe programs".
- `requires` and `ensures` are run-time checks, not proofs.
- `std.Unsafe` is limited to `std`, the compiler and **local** packages that declare `ffi`. Downloaded packages cannot use it, even with `allow_ffi`.

The last rule shapes SDK distribution. An SDK that reads the input buffer through raw pointers must be a local package that declares `ffi`, or part of `std`. A downloaded package cannot do it.

## 3. Target profiles, layout and C ABI

### 3.1 Profiles

`TargetProfile` (`compiler/codegen/target_profile.blood:296`) has twelve fields: target, arch, os, ptr_width, c_abi, c_narrow_int_ext, c_bool_ext, obj_format, weak_strategy, blame_section, errno, endian. There are 18 rows in `TARGET_PROFILES` (`:342`), indexed by an exhaustive match (`:365`). Names and triples come from `target_names` (`:394`), and triples are parsed by `parse_triple`, `triple_arch_named` (`:588`) and `triple_os_named` (`:623`).

`os_tag` (`:456`) collapses the OS to four values: 0 Linux/Android, 1 Darwin, 2 Windows, 3 Wasm. `std` branches on this number, not on the target.

Proposed row:

| Field | sBPF value | Reason |
| --- | --- | --- |
| arch / os | new `Sbpf` / new `Solana` | see section 10 |
| ptr_width / endian | `B64` / `Little` | |
| c_abi | new `Sbpf` | section 3.3 |
| narrow int / bool ext | `SignZeroExt` / `ZeroExt` | clang emits `zeroext i8`, `zeroext i1`, `signext i16` **[measured]** |
| obj_format | `Elf` | |
| weak_strategy | `ElfComdat` | backend emits `.group`; linking COMDATs is untested |
| blame_section | `Omitted` | section 7.2 |

Datalayout from clang: `e-m:e-p:64:64-i64:64-n32:64-S128` **[measured]**. `shard_layout` falls through to `""` for an unknown target (`compiler/llvm/ir.blood:600`), so forgetting this one compiles silently.

### 3.2 Layout

`compiler/codegen/layout.blood`: `type_layout` (`:504`), `struct_plan` (`:894`), `enum_layout` (`:1346`, tagged, niche, fieldless or uninhabited). Pointer width is a parameter, so `B64` works unchanged. `str` and `buf<T>` are 24 bytes `{ptr, len, cap}`, and `str` stores up to 23 bytes inline.

Blood layout is not C layout by default. Zero-copy account structs need the C-compatible form, or explicit loads at offsets.

`MAX_STACK_FRAME_BYTES` is 16 MiB (`:238`). It feeds the frame check (`compiler/llvm/body/fn_emit.blood:473`) and the `warn-stack-size` attribute (`compiler/llvm/runtime/sigs.blood:374`). It has to become per-target, with 4096 for sBPF.

### 3.3 C ABI

`CAbi` is `Aapcs64 | SysV64 | Win64 | Wasm32` (`compiler/codegen/abi.blood:7`). Aggregates are classified per ABI in `compiler/codegen/cabi.blood` (`sysv_classify` `:67`, `win64_record` `:905`) and dispatched at `compiler/llvm/ffi/caggregate.blood:57`.

sBPF is the simplest case. Clang passes **every** struct as `ptr byval(T)`, even an 8-byte one, and returns every struct through `sret` **[measured, 4 to 24 bytes]**. The new arm is therefore "always memory".

Internal `fastcc` calls return up to three registers (`REG_AGGREGATE_BYTES = 24`, `abi.blood:278`) and unpack slices into two arguments, so more than five arguments is common. The SBF backend handles this **[measured]**:

- More than five arguments go through the stack.
- `{i64, i64}` returns in two registers.
- `{i64, i64, i64}` is demoted to a hidden return pointer.

It compiles but costs CU. Lowering `REG_AGGREGATE_BYTES` to 16 for sBPF is worth benchmarking.

## 4. C ABI exports

### 4.1 The wrapper rule

The decision is in `emit_export_wrapper_plan_at` (`compiler/llvm/unit/export.blood:1177`, predicates at `:1196`):

```
lean_uncounted = need is Lean && steps is Off
is_framed      = no bare_hook && !signal_safe && !pure_leaf && !lean_uncounted
```

So a wrapper is **thin** exactly when one of these holds:

1. it is `signal_safe`, or
2. it is a pure leaf, or
3. its frame need is `Lean` and no step budget is active, or
4. it is one of the runtime's own hooks (not available to user code).

Parameter types do not decide it directly. `fn(u64, u64) -> u64` is thin because its *body* is clean, and the same signature with a syscall in the body is framed.

**Frame need** (`unit_export_need`, `:555`):

| Need | Condition |
| --- | --- |
| `Full` | the unit is in the arena cone |
| `FrameOnly` | it is in the frame cone, or a step budget is on |
| `Lean` | otherwise |

**Cones** are seeded per unit (`compiler/link/prepare.blood:261`) and spread through calls (`compiler/link/prepare/alloc_cone.blood:621`):

- Any **`extern` call**, closure call or arena operation puts the unit in the arena cone, giving `Full`. Every syscall does this.
- Any **struct or enum** in a parameter, return, slot or register puts it in the frame cone (`cone_type_owns_frame`, `prepare.blood:218`). The check is conservative and does not look at the fields. `std.ffi.MutPtr` is a struct, so it counts.

**Pure leaf** (`export_is_pure_leaf` `:249`, `export_fn_is_pure_rec` `:211`) can still rescue a unit in the frame cone. It requires:

- no arena, budget, step count or `fails`;
- no owning type (`str`, `buf`, closures, cells) in params, return, slots or registers;
- only operations on the whitelist at `:19`, which allows arithmetic (including checked), casts, places, bounds checks, slices and raw loads, and excludes `CCall`, `CellLoad`/`CellStore`, `LoadConstDef` and all `buf` operations;
- callees that are pure too, within 16 levels and 64 nodes.

### 4.2 What the framed wrapper does

`export_framed_wrapper` (`:976`) emits, in order:

1. a 96-byte frame (`[12 x i64]`) and null checks on pointer parameters;
2. `call @__blood_export_enter`;
3. a TLS save and clear of the continuation state in `@__blood_rt_tls`;
4. the body call;
5. the TLS restore and `call @__blood_export_leave`. `Full` also saves and restores the arena base and watermark.

In `RtMode.Program`, `enter` and `leave` are empty (`compiler/llvm/runtime/export_frame.blood:13`), but the wrapper's **own** TLS accesses remain.

### 4.3 Library mode is worse

`cdylib_firewall` (`compiler/llvm/ffi/cdylib_embed.blood:49`) is `mode is Library && !target_is_wasm(target)`. In a native cdylib or staticlib even a thin export gets either a `_setjmp` guard or, if provably trap-free, a call to `@__blood_trap_guard_reset`. A Solana program is naturally a library build, so sBPF must be excluded here explicitly.

### 4.4 What this means for the entrypoint

The proof of concept's counter export was thin because it was pure `u64` arithmetic. **A native `entrypoint` that reads its input through `std.ffi` pointers, or makes any syscall, is framed under the current rules.** `MutPtr.read` lowers to `CellLoad`, and an `extern` call forces `Full`. The raw `rt_load_u64` operations that would stay pure are private to `std.rt` (`std/rt/mem.blood:970`).

There is nothing for the frame to protect on sBPF. One invocation is one call on one thread, and a trap ends the program. The right fix is a third term in the predicate:

```
no_frame  = target_is_freestanding(target)   // new predicate
is_framed = ... && !no_frame
```

Two more things to know about `@export`:

- The signature check (`compiler/check/sig/node/export.blood:300`) forbids generics, `fails`, and `needs` other than `extern` services. Error-to-`u64` conversion therefore has to happen inside the entrypoint body.
- `signal_safe: true` gives a bare wrapper today and turns its own traps into `@llvm.trap`. It is not a shortcut: outside `--emit ir` it cannot be a library root (`compiler/drive/build/targets.blood:168`), it refuses arenas (`export.blood:557`), and traps in *callees* still go through `@__blood_trap_*`.

## 5. Runtime dependencies

### 5.1 The rt unit

`write_unit_runtime` (`compiler/llvm/llvm_unit_rt.blood:297`) writes the `rt` shard. At `:301` it branches to the freestanding runtime for `Wasm32Unknown`. Everything else gets the hosted runtime, which uses stdio, signals, `setjmp` and an unwinder. **This one line is where an sBPF runtime plugs in.**

### 5.2 How a unit's needs are computed

`needed_unit_rt_syms` (`compiler/llvm/runtime/needs.blood:591`) runs one scan over a unit's operations, types and terminators (`scan_unit_rt_needs`, `:376`), sets bits, and decodes them into symbol names in a fixed order. Examples:

- A checked add needs `__blood_trap_integer_overflow` and `__blood_trap_overflow_among`.
- An `extern` call needs the assertion, UTF-8, empty-buffer and allocation traps.
- Types holding recursive enums or buffers need drop and allocation symbols.

`select_unit_rt_decls` (`:7`) turns the names into declarations from `RT_SIGS` (`compiler/llvm/runtime/sigs.blood:557`, 104 rows) and fails the build if a row is missing.

This selects **declarations only**. The rt unit always defines everything, and `--gc-sections` removes what is unused. Declarations are a superset of real references.

### 5.3 What a program actually needs

A real entrypoint shard linked with a stub defining ten symbols: export enter/leave, blame, the traps it used, and the `@__blood_rt_tls` global **[measured]**. With wrappers, TLS and blame removed for sBPF, what remains is:

| Group | Symbols | sBPF source |
| --- | --- | --- |
| Traps | `__blood_trap_*`, `__blood_trap_bounds`, `__blood_trap_overflow_among` | new rt unit |
| Memory | `memcpy`, `memmove`, `memset`, `memcmp` | syscall wrappers in the rt unit |
| Heap | `malloc`, `free`, `posix_memalign`, `realloc`, `calloc` | bump allocator, only if used |
| Integer helpers | `__multi3`, `__divdi3`, `__moddi3` | compiler_builtins or the rt unit |
| Float helpers | `__muldf3` and others | compiler_builtins, only if floats are used |

Prebuilt compiler_builtins archives exist per CPU version under `/root/w/pt/x/rust/lib/rustlib/sbpf*-solana-solana/lib/`. Linking them puts Rust-compiled code in the image, so a strict "no Rust on chain" goal needs these few helpers written in the rt unit. The wasm runtime already defines `__multi3` in IR (`compiler/llvm/runtime/wasm.blood:358`).

### 5.4 The freestanding wasm runtime

`compiler/llvm/runtime/wasm.blood` (716 lines) plus `wasm_math.blood` (574 lines). Entry point `wasm_rt_ir` (`:46`), then one function per area:

| Lines | Area | Reuse for sBPF |
| --- | --- | --- |
| 120 | globals | no: writable |
| 170–339 | segregated-fit allocator | no: use a bump allocator |
| 357 | libc primitives | names yes, bodies become syscalls |
| 444–514 | libc and OS stubs | mostly unreachable; keep only what fails to link |
| 515 | traps | structure yes; replace the writable trap record |
| 570 | cells and arena | only if arenas are supported |
| 672 | unwinding and job stubs | stub or omit |

The bodies use `i32` sizes and pointers, so this is a model to copy, not code to parameterise.

## 6. Memory management

**Types.** `str` and `buf<T>` are the owning primitives, and `Vec` is built on `buf`. Drops are inserted from the ownership plan, not by a collector.

**Allocation path.** `Vec.push` → growth in `std/rt/buf.blood` → `rt_alloc` (`:87`) → `rt_alloc_host` (`std/rt/mem.blood:996`, an intrinsic) → `call ptr @malloc(i64)` (`compiler/llvm/llvm_rt_glue.blood:286`). Free mirrors it (`:291`). Alignment above 16 uses `posix_memalign` (`std/rt/buf.blood:66`).

Some lowering calls `@malloc` directly, without going through `std`: clone/drop spill stacks and boxed recursive enums (`compiler/llvm/llvm_type_glue/enums_closures_runtime.blood:104`), closure captures (`compiler/llvm/calls/captures.blood:364`) and C strings (`compiler/llvm/ffi/ccall.blood:153`). An allocator must therefore be provided **at the symbol level**. Overriding `std.rt` is not enough.

**Arenas.** `arena_alloc` (`std/rt/arena.blood:60`) bumps a watermark in TLS. The first use calls `arena_adopt` (`:400`), which reserves the whole capacity. The default is **1 MiB** (`compiler/link/link.blood:750`), and Solana's default heap is 32 KiB.

**On sBPF today** the generic paths touch TLS for caches, budgets and arena state. Many of those branches already fold away when `std.os.target_os() == 3`.

### 6.1 Providing a bump allocator

Define in the rt unit:

- `malloc(n)`: read the position from the first word of the heap at `0x300000000` (zero means uninitialised), align up to 16, check against the heap end, store and return.
- `free`: return.
- `realloc`: allocate and copy. Growing the last block in place is a cheap win for `Vec.push`.
- `posix_memalign`, `calloc`: as above with alignment. The VM zeroes the heap **[inferred]**, so `calloc` need not clear.
- On exhaustion: return null and let Blood's out-of-memory trap run.

The position must live **in the heap**, because writable globals are not allowed. The size should be a constant with a build option, matching `requestHeapFrame`.

`@budget(max_heap_allocs: 0)` is audited at compile time and at run time. An SDK can put it on hot paths to prove they do not allocate. Its *run-time* counter uses TLS state, so only the static form is usable on sBPF.

## 7. Traps and failures

### 7.1 Trap lowering

A failed check branches to a cold block that calls `@__blood_trap_<kind>(ptr site)` and then `unreachable` (`compiler/llvm/body/ops.blood:86` `trap_ir`, `:90` `inst_trap`, `:104` `trap_guard`; terminators at `compiler/llvm/body/terminators.blood:15`). Bounds failures also pass the index and length. Nothing unwinds.

For `signal_safe` bodies `trap_ir` already returns `SIGNAL_TRAP_IR` (`ops.blood:82`), which is `@llvm.trap()` plus `unreachable`. On sBPF `@llvm.trap` becomes `call abort` on every CPU version **[measured]**.

The cheapest useful sBPF design has two modes:

- **Release:** the trap functions keep their names, take no site and call `abort`. Cost is one cold call per check.
- **Diagnostic:** they log the kind and line through `sol_log_` or `sol_panic_` first.

### 7.2 Blame metadata is a correctness hazard

A site record is `{i32 owner_offset, i32 expr}`, where the offset is a **difference of two addresses** (`compiler/llvm/runtime/trap_sites.blood:212`). When the owner string is in a different section, the SBF assembler emits `R_SBF_64_32` and `ld.lld` applies it wrongly, **with no error**. The record came out as `{0, 0xfffffffe}` **[measured]**. The bad second word equals `SITE_LOCATED_EXPR` (`compiler/codegen/sites.blood:16`), so a reader would misinterpret the record, not just print a wrong name.

Blood compiles with `-fdata-sections`, so this is the normal case. sBPF must use one of:

- `LocateMode.Strip` (`compiler/codegen/source_meta.blood:11`), whose anonymous sites need no relocation (`trap_sites.blood:169`);
- the wasm scheme, which passes small integer ids (`compiler/llvm/body/wasm.blood:6` `wasm_compact_traps_on`), decoded off chain from a side file. This is the better long-term option.

### 7.3 Overflow and division

`emit_binary` (`ops.blood:239`) lowers checked add, sub and mul to `llvm.*.with.overflow` with a cold trap branch. If the prover shows there is no overflow it emits plain `add nuw`/`nsw`. `@overflow(wrap)` gives plain operations. Division checks for zero, and signed division also checks `MIN / -1`.

Costs on sBPF **[measured]**:

| Operation | generic (v0) and v3 | v2 |
| --- | --- | --- |
| checked `u64` multiply | `call __multi3` | native `uhmul64` + `lmul64` |
| signed 64-bit divide | `call __divdi3` | native `sdiv64` |
| checked add/sub | inline | inline |

Checked `u64` multiply is therefore the expensive one on v0. A direct lowering in the emitter (for example a division check, or 32-bit halves) should be benchmarked against `__multi3`.

### 7.4 `fails`

`fails` is a value, not unwinding. `lower_result_for` (`compiler/cfg/lower_bir/failures.blood:154`) builds a synthetic result enum that is returned in registers or by hidden pointer. `TraceFail` emits nothing in LLVM (`compiler/llvm/llvm_body.blood:270`). **Typed program errors therefore work on sBPF with no runtime support.** Small error enums are cheap. Large payloads go through memory.

### 7.5 Null checks in `std.ffi`

`ffi_ptr_nonnull(addr) requires addr != 0` (`std/ffi/ptr.blood:80`) guards each pointer read, write and `add`, and `ffi_ptr_step` (`:84`) checks its multiply and add. After inlining LLVM can merge repeated checks on the same pointer, but an input-buffer walk creates a new pointer at each step and keeps paying. Two ways out: compute `u64` offsets from one checked base, or add an SDK primitive over the raw loads.

### 7.6 Contracts and the optimizer

`requires` lowers to a real branch with a trap, placed in the callee (`compiler/check/contracts/requires.blood:592`). After the branch the fact holds, so both the prover and LLVM use it to remove later bounds and overflow checks. Points to remember:

- It is a check, not an assumption, so it costs a branch. I found no command-line flag that removes it.
- A function with `requires` gets two hidden trailing parameters for caller blame (`checks_requires`, `compiler/codegen/abi.blood:361`). Those push argument lists past five registers, so sBPF should turn `caller_site` off.
- Callers do not get static elision when they can already prove the condition. Inlining usually recovers that.

## 8. Compile-time optimization

| Mechanism | Where | On sBPF |
| --- | --- | --- |
| Comptime evaluation | BIR VM `compiler/eval/interp.blood`, folder `compiler/comptime/fold.blood`, native library `compiler/comptime/pipeline.blood` | runs on the host; needs a guest-target mapping for a new OS tag (`compiler/comptime/prep/purity.blood:5`) |
| `@inline`, `(always)`, `(never)` | CFG splice, then `inlinehint`, `alwaysinline`, `noinline` (`compiler/llvm/body/function.blood:165`) | works |
| Cross-unit inlining | callee bodies attached as `available_externally` leaves: depth 5, 48 per unit, 1024 ops (`compiler/link/prepare_direct/leaves.blood:11`) | works without LTO |
| Bounds-check elimination | `compiler/prove/` upgrades `Bounds.Checked` to `Proved` and arithmetic to no-wrap | target-independent |
| OS branch folding | `prune_target_blocks` | works from the OS tag |
| Reciprocal division | `loop_divisions` (`compiler/llvm/body/division.blood:250`), already off for wasm (`function.blood:198`) | **turn off**: uses high multiply |
| Loop idioms, SIMD | `compiler/llvm/loop_idioms.blood`, `compiler/llvm/simd/` | **scalar only** |
| `inline_opt`, `quick_opt` | `compiler/emit/` | `--dev` native backend only; no effect here |

Comptime is well suited to discriminators, PDA bump constants and event hashes.

**cc.** Release uses `-O3`. `--opt` accepts 0–3, `s` and `z`. The base flags (`compiler/emit/cc.blood:44`) include `-ffunction-sections -fdata-sections` and `-Werror=frame-larger-than`. LTO is off by default except ThinLTO for release cdylibs on ELF/Mach-O (`compiler/drive_core/link_policy.blood:234`) and for wasm (`compiler/emit/cc/flags.blood:276`). A row with `ObjFormat.Elf` would turn ThinLTO on, so sBPF should opt out until it has been tested.

Blood can also compile in process through libLLVM (`compiler/emit/libllvm.blood`). A stock libLLVM lacks the SBF target **[inferred]**, so the sBPF path must force the clang child process from platform-tools.

**Frame overflow.** On a frame over 4096 bytes, clang prints an error and **exits 0**. With `"warn-stack-size"="4096"` and Blood's existing `-Werror=frame-larger-than` it exits 1 **[measured]**. The attribute is what makes this safe.

## 9. Wasm and freestanding paths as the template

"Wasm" in the compiler means three things at once: no libc or OS, one thread, and 32-bit pointers. sBPF shares the first two. **Every site must be sorted by which one it tests.** `target_is_wasm` is at `compiler/codegen/target_profile.blood:499`.

**A. Freestanding or single-threaded: sBPF should follow wasm**

| Site | Behaviour |
| --- | --- |
| `llvm/llvm_unit_rt.blood:301` | own runtime |
| `llvm/ffi/cdylib_embed.blood:49` | no `setjmp` firewall |
| `llvm/runtime/sigs.blood:391` | no stack-probe attributes. **But** the same branch also drops `warn-stack-size`, which sBPF must keep at 4096 |
| `llvm/body/function.blood:198` | no reciprocal division |
| `llvm/body/wasm.blood:6`, `llvm/llvm_unit.blood:286` | compact trap ids |
| `llvm/llvm_crash_unwind.blood:74,97,597` | no crash unwinder |
| `llvm/runtime/export_frame.blood:211,267,314` | no signal masks |
| `emit/cc/flags.blood:278,325` | no PGO; separate LTO policy |
| `std` `target_os() == 3` branches | no thread caches, slabs or environment reads |

**B. 32-bit or wasm format: sBPF must *not* follow**

| Site | Behaviour |
| --- | --- |
| `codegen/abi.blood:21` | `B32` pointers |
| `llvm/runtime/sigs.blood:211` | 32-bit libc signatures |
| `llvm/llvm_rt_glue.blood:284` | truncates allocation size to `i32` |
| `emit/cc/flags.blood:40-49` | `-msimd128` |
| `drive_core/link_policy.blood:1643-1690` | wasm-ld arguments |
| `llvm/llvm_unit.blood:297` | `llvm.used` export pinning |
| `emit/cdylib_header.blood` | JS and wasm glue |

**C. Wasm is wrong for both reasons**

- `llvm/runtime/sigs.blood:682` keeps `thread_local`, because wasm-ld supports it. The SBF backend **crashes** on TLS on every CPU version, and `-femulated-tls` does not help **[measured]**. Dropping the keyword is not enough either: `@llvm.threadlocal.address` requires a thread-local operand and fails IR verification otherwise. That intrinsic is written in 23 non-test files under `compiler/llvm`.
- `llvm/unit/export.blood:1266` *forces* arena tracking on wasm.
- The wasm runtime keeps its state in writable globals. The Solana loader rejects `.bss` and writable `.data` (`/root/w/sbpf/src/elf.rs:874`).

## 10. Adding an `sbpf` target

### 10.1 First decision: the OS tag

| Option | For | Against |
| --- | --- | --- |
| **Reuse tag 3 (Wasm)** | 42 `@target(os: "wasm")` lines and all `== 3u8` branches in `std` work at once | tag 3 implies 32-bit in the comptime guest mapping (`compiler/comptime/prep/purity.blood:10`); user code cannot tell Solana from the web |
| **New tag 4 (Solana)** | correct pointer width; `@target(os: "solana")` for syscalls | touches `std/os.blood:34`, `compiler/def.blood:91` (`TARGET_OS_WORDS`), `purity.blood`, `compiler/drive/std_sysroot/runtime.blood:24`, plus the `std` branches |

Recommendation: **new tag 4**, with one `std` helper such as `is_freestanding(tag)` replacing the `== 3u8` tests that belong to group A. `os_from_tag` currently maps every unknown tag to Wasm (`std/os.blood:39`), so a missed site fails quietly as wasm rather than loudly.

### 10.2 Match sites the compiler will flag

These matches are exhaustive, so a new variant is a compile error until each has an arm.

| Enum | Sites |
| --- | --- |
| `LlvmTarget` | `codegen/target_profile.blood:365,394`; `comptime/emit_lib.blood:130`; `llvm/llvm_crash_unwind.blood:29`; `llvm/runtime/export_frame.blood:255`; `llvm/crypto/sha256.blood:134`; `llvm/simd/movemask.blood:58` |
| `TargetArch` | `codegen/target_profile.blood:198`; `asm/native/gap.blood:254`; `llvm/llvm_crash_unwind.blood:95`; `llvm/loop_idioms.blood:172`; `llvm/ir/unit_consts.blood:135`; `drive/profile/static.blood:172`; `emit/cc/probe.blood:268`; `drive_core/toolchain/win_lld.blood:294` |
| `TargetOsKind` | `codegen/target_profile.blood:55,81` |
| `CAbi` | `codegen/abi.blood:24`; `llvm/ffi/caggregate.blood:57` |

`TARGET_PROFILES` also changes length, from 18 to 19.

### 10.3 Sites that will compile and be wrong

These have a wildcard arm or an `if`. Review each by hand.

| Site | Silent default |
| --- | --- |
| `llvm/ir.blood:603` | empty datalayout |
| `codegen/target_profile.blood:456` | `os_tag` falls through to **Darwin** (1) |
| `codegen/target_profile.blood:588,623,691,700` | triple not recognised |
| `codegen/simd_target.blood:731` | generic SIMD; must be none |
| `llvm/runtime/sigs.blood:425` | native `setjmp` |
| `drive/std_sysroot/runtime.blood:24` | no sysroot |
| `emit/cc.blood:162`, `emit/std_archive/build.blood:197` | host flags |
| `llvm/crypto/{sha256:270, sha512:54, crc32:91, aes_gcm:451}` | software path; acceptable |
| `codegen/abi.blood:21` | `B64`; correct by luck |

Matches on `ObjFormat` need no new arm if the row uses `Elf`, but the ELF arms then assume a hosted Linux link: `drive_core/link_policy.blood:223, 526, 561-623, 1331, 1555-1591`, `drive_core/toolchain/direct_ld.blood:48`, `drive_core/toolchain/link_exec.blood:187`. A dedicated `link_sbpf_argv`, chosen early as `link_wasm_argv` is (`link_policy.blood:1663`), avoids editing each one.

### 10.4 Work list

All sizes are **[estimate]**.

| # | Change | Files | Lines |
| --- | --- | --- | --- |
| 1 | Profile row, names, triple parsing, `target_is_freestanding` | `codegen/target_profile.blood`, `drive_core/target.blood` | 60 |
| 2 | `CAbi.Sbpf`, always memory | `codegen/abi.blood`, `llvm/ffi/caggregate.blood` | 30 |
| 3 | Exhaustive arms and datalayout | section 10.2, `llvm/ir.blood` | 40 |
| 4 | Per-target frame limit | `codegen/layout.blood`, `llvm/body/fn_emit.blood`, `llvm/runtime/sigs.blood` | 30 |
| 5 | No export frame, no firewall | `llvm/unit/export.blood`, `llvm/ffi/cdylib_embed.blood` | 20 |
| 6 | Remove TLS from emitted code | 23 files, or one address helper | 50–100 |
| 7 | Trap mode without sites; `caller_site` off | `llvm/body/ops.blood`, `llvm/runtime/trap_sites.blood`, `codegen/abi.blood` | 40 |
| 8 | sBPF runtime unit | new `llvm/runtime/sbpf.blood`, branch in `llvm_unit_rt.blood` | 300–500 |
| 9 | Disable SIMD, reciprocal division, ThinLTO | `simd_target`, `function.blood`, `link_policy.blood` | 20 |
| 10 | cc and link: platform-tools discovery, `-mcpu`, `ld.lld` script | `emit/cc*`, `drive_core/link_policy.blood`, `drive_core/toolchain/` | 150–250 |
| 11 | OS tag in `std` and comptime | `std/os.blood`, `compiler/def.blood`, `purity.blood`, `std/rt/*` | 50–100 |
| 12 | Tests, including ones that hard-code 18 targets | `codegen`, `llvm`, `drive` | 300+ |

Total: about 1,100–1,500 lines. Items 1–5 and 7–9 are mechanical. **Items 6 and 10 carry the risk.**

For item 6, wherever the state has no meaning on sBPF (continuations, budgets, clone stack, fail trace), emit nothing. If arena state is wanted, address it as a fixed offset in the heap region.

### 10.5 Risks

| Risk | Status | Response |
| --- | --- | --- |
| TLS crashes the backend | **[measured]**, all CPUs | item 6; gate on "no `thread_local` in any sBPF shard" |
| Writable globals rejected by the loader | read in `elf.rs:874` | no state outside heap and stack; gate on section list |
| Site relocations corrupted silently | **[measured]** | item 7; gate on no `R_SBF_64_32` in objects |
| Frame over 4096 bytes | **[measured]**; one `std` function exceeded it by 128 bytes | item 4; keep the attribute |
| 128-bit and signed-division helpers | **[measured]** | define in rt unit, or link compiler_builtins |
| SIMD in `std` | **[measured]**: a BLAKE3 function failed to compile | item 9 |
| Variadic calls in the hosted rt unit | rt shard failed **[measured]**; cause **[inferred]** | goes away with item 8 |
| Functions without `nounwind` create `.eh_frame`, which fails to link | **[measured]** | Blood marks its functions `nounwind`; hand-written IR must too |
| COMDAT glue linking | not tested | test early; fall back to internal linkage |
| Atomics become plain loads and stores | **[measured]** | correct for one thread |
| CPU version differences | v2 has native multiply-high and signed divide; v3 and generic do not **[measured]** | pick one `-mcpu` per benchmark and record it |
| Ownership checker accepts some unsafe programs | stated upstream | do not present Blood memory safety as a security guarantee for on-chain code |

`-mcpu=v0` is not a valid name in this toolchain. Use `generic`, `v1`, `v2`, `v3` or `v4`.

## 11. Comparing the four strategies

| Strategy | Gets | Costs | Verdict |
| --- | --- | --- | --- |
| 1. Dedicated `sbpf` target using the LLVM emitter | thin entrypoint, correct traps, real frame limit, `blood build --target sbpf` | section 10.4; carrying a compiler patch | **Recommended** |
| 2. Freestanding IR export mode | smaller patch: runtime-free IR, linking done by our CLI | still needs items 1–9; saves only item 10 | good **first cut** of 1 |
| 3. Post-processing today's `--emit ir` | no compiler change; 28 of 31 shards compile **[measured]** | framed entrypoint, dead TLS code, `.bss` to remove, breaks with each release | use for the **first milestone** only |
| 4. Direct sBPF backend | full control of instruction selection | a second backend for over 100 operations, and no LLVM optimizer | not justified |

Suggested order: 3 to get a Blood-only counter running and measured; then 2 as a branch of the compiler; then item 10 to finish 1. A dev-only native backend shows that 4 is possible in this codebase, but it would give up the optimizer that the CU target depends on.
