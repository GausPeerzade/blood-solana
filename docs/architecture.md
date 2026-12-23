# Architecture

How Blood source becomes a Solana program, why it is done this way, and what each part must guarantee.
Everything here is built unless a heading says **proposed**. Evidence is in `research/`.

## The choice

Blood 0.0.19 has one release backend. It writes LLVM IR as text and hands it to clang. Solana's own
LLVM (Anza platform-tools) has an sBPF backend. So the question is only how to join the two.

| Option | What it gives | What it costs | Verdict |
|---|---|---|---|
| 1. A dedicated `sbpf` target in Blood, on its LLVM emitter | A thin entrypoint, no hosted runtime, traps and frame limits the compiler knows about | A compiler change of about 1,500 lines to carry or upstream | **Recommended.** Built as a local patch |
| 2. A freestanding IR export mode in Blood | The same IR, linked by our tool | Most of option 1, without its last step | Contained in option 1 |
| 3. Rewriting the IR Blood already emits | Works with the released compiler | Depends on one Blood version's text; must be re-checked for each release | **Default today** |
| 4. A direct sBPF backend | Control over instruction selection | A second backend for over 100 operations, without LLVM's optimizer | Not justified |

Options 1 and 3 are both built, and the counter and no-op come out with identical code bytes from
each. That is the reason to start with 3 and move to 1: nothing in the SDK, the tests or the programs
changes when the pipeline under them does. Option 3 is the default because it runs on the compiler
everyone can download. `patches/blood-0.0.19-sbpf-target.patch` is option 1.

## Pipeline

```
programs/blood/NAME/*.blood + sdk/*.blood
  | blood build --release --emit ir --target linux-arm64
LLVM IR shards for aarch64
  | sbpf-build: retarget.rs, then clang to bitcode
sBPF bitcode + runtime.ll
  | ld.lld, link-time optimization from `entrypoint`, stopped at bitcode
one optimized module
  | clang -mcpu=v3, then ld.lld with libcalls.o and a linker script
NAME.so
  | elf.rs checks, then the Solana loader and verifier
build/NAME.so
```

**Why aarch64 as the source.** Its layout matches sBPF's for every type Blood has: 64-bit
little-endian, the same alignments. Only `i128` differs, and Blood has no such type.

**What `retarget.rs` changes.** Each rewrite is on a whole line or token that Blood's emitter writes.
Text inside string constants is never touched. What it does not recognise it leaves alone, and then
clang, the linker or the image check refuses it.

- Data layout, triple and host-only attributes; the stack-frame limit becomes 4096 bytes.
- A call of `sol_*` becomes a call of its murmur3 hash, which is how sBPF v3 calls syscalls. A name
  mainnet does not register is an error. A test compares the list with agave's.
- The C wrapper around an `@export` saves host thread state. On chain there is none, so its reads
  point at zeroes and the optimizer removes them.
- `u64` overflow checks on multiplication use a short sequence of our own. LLVM would call a 128-bit
  helper.
- The high half of a `u64` product uses four 32-bit products inline, for the same reason.
- Comparing slices of more than 64 bytes uses `sol_memcmp_`. Blood's version is vector code that the
  sBPF backend cannot compile.
- `std.ffi.Ptr`'s null check is dropped, unless `--null-checks` is given. It cost 31 of the counter's
  60 units. Nothing the SDK reads is at address 0. LLVM is told that address 0 is readable, so a wrong
  pointer reads constants and is not undefined behaviour.

**What is linked in.** `runtime.rs` holds the traps, which log `blood trap: KIND` and abort, and the few
helpers the backend calls. Blood's own runtime is not linked. There is no allocator: a program that
allocates fails to build, with a message that says so.

**Why link in two steps.** LLD's own link-time output for v3 has a machine number that the loader
refuses. So it stops at bitcode and clang writes the object. `--no-undefined` matters: an undefined
symbol would otherwise become a call of the instruction itself.

**What is left out.** The finished file is the ELF header, two program headers, the constants and the code.
The linker's section headers and names go: the v3 loader ignores them (SIMD-0189) and rent is paid for
them. Tools that read sections, such as `llvm-objdump -d` and a loader with register tracing on, need them.
`elf::with_sections` puts a minimal table back, and the benchmark's tracing uses it.

**Target version.** Only sBPF v3. Mainnet's active features refuse to deploy v0 to v2, by the feature
list that LiteSVM 0.18.5 carries (dated 2026-12-13).

## SDK

An account is one pointer to the header the loader wrote. Nothing is parsed, copied or allocated.

- **Entry.** `r1` is the input and `r2` is the instruction data (SIMD-0321). The accounts are read from
  the pointer table after the program's address (SIMD-0449). An earlier version walked the accounts by
  adding up their lengths. A review found that resizing one account then made an attacker's bytes read
  as the next account, signature flag included. `programs/blood/guards` repeats that attack.
- **Fixed places.** Seeds, CPI records and call data live at fixed addresses in the first 8 KiB of the
  heap. A counter there moves with every start and addition. `Seeds` and `Invoke` remember where it stood,
  so one that a newer one, or a clone, has overwritten traps. The SDK reaches these places by offset from
  one pointer (`__bls_slot*` in `runtime.rs`), so that LLVM can tell them apart. It then keeps the start in
  one register and removes the checks it can prove.
- **Known addresses.** `Seeds.require` has the runtime derive the address, 1,500 units.
  `Seeds.require_owned_or_signed` hashes the seeds, about 145, and does not learn whether the address is on
  the curve. That is enough only for an account this program owns, or signs for later in the same
  instruction. For a deposit to a system account it is not: the lamports could be lost. The vault program
  uses one for each direction, and its cases try an address on the curve.
- **Effects.** `Vm`, `Log`, `Pda`, `Cpi`, `Sysvar` and `Output` are Blood services. A function's `needs`
  says which of them it can reach, so a function without `Cpi` cannot call another program. They are
  resolved at compile time and cost no units.
- **Errors.** `fails { ProgramError }` in Blood, the runtime's status codes outside.
- **Bounds.** `Data` checks every access against the account's length. With `data_exact` the length is a
  constant and checks at constant offsets disappear.
- **Money.** `mul_div` keeps the full 128-bit product and says which way it rounds. `mul_div_by` does the same for a
  constant divisor, for less.

### What the SDK does not do for you

- It does not know which kind of account it is given. Store and check a tag when a program has several
  kinds of the same length.
- It accepts one account listed twice. Use `require_distinct` where two writes must not meet.
- It cannot check that `require_owned_or_signed` is used where it is safe.
- A bump from instruction data may be one of several valid ones. Store the one `find` gave.
- It needs the features above, which mainnet has. On a cluster without the pointer table a program
  faults on its first account.

## Checks on every build

1. clang and the linker must say nothing. clang reports an oversized stack frame and still exits 0.
2. `elf.rs`: ELF header, v3 flag, segments, entry point, no writable data, every syscall known, every
   call to a real instruction, largest frame at most 4096 bytes.
3. agave 4.3's own loader and verifier, with mainnet's features, in the mode used for new deployments.

`blood-solana verify` builds twice and compares bytes. Two builds of the same source with the pinned
tools were identical in every comparison made, also from another folder.

## Tests

`cases.toml` holds one instruction per case, its accounts, and what must be true afterwards. Every
implementation of a program runs the same file. Where an answer needs arithmetic, `gen_cases.py`
computes it from the specification with Python's unbounded integers, never from a program's output.
Blood's own `test` blocks check pure functions with random inputs. `programs/blood/guards` holds misuse
and hostile accounts, and `probe` the operations the pipeline must translate.

`scripts/localnet.sh` deploys through the real loader to a validator on this machine, with mainnet's
active features, calls the programs whose accounts a client can create, and requires the same results and
compute units as LiteSVM.

## Known limits

- Tested in LiteSVM 0.18.5 and on a local Solana 4.3.2 validator, on Linux x86-64. Never on a public
  network, and not audited.
- One Blood version. The rewrite refuses IR with another data layout or triple, but a new release could
  change the text in ways it does not see. The tests are what would catch that.
- Blood's ownership checker is not a security boundary, by its own documentation.
- Traps log the kind of failure and not the source line.
- `std.simd` and the `std` functions built on it do not compile for sBPF, apart from slice comparison.
- The SDK has no Token-2022, Associated Token Account or Metaplex support.
