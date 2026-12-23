# Benchmarks

`blood-solana benchmark` builds every implementation listed in `suite.toml`, runs all of a group's cases
on it, and writes `results/results.json` and `results/RESULTS.md`. An implementation that fails a case
stops the run. No number is written that was not measured in that run.

## What is compared

Each group has one contract: accounts, data, checks, order of checks and error codes, in the header of
the Blood program. All implementations run the same `cases.toml`, failures included. Anchor cannot give
some of the error codes, or accepts extra bytes. Those cases are listed under `differs`. They run too,
the table's notes show what the program really answered, and the run fails if one stops differing.

| Implementation | Version | Style |
|---|---|---|
| Blood | 0.0.19 | This repository's SDK, as the examples use it |
| Bare Rust | `solana-define-syscall` 5.4.0 | A control: no framework, only syscalls and pointers. The formulas are the same file as Pinocchio's |
| Pinocchio | 0.12.0 | Optimized: `program_entrypoint_with_r2!`, no allocator, unsafe zero-copy reads |
| Native Rust | `solana-program` 6.0.0 | Ordinary: the standard entrypoint, checked parsing, `invoke` |
| Anchor | 1.2.2 | Ordinary: constraints in `#[derive(Accounts)]`, no type tags so that data is the same |

All use release builds with fat link-time optimization for sBPF v3. `baseline` is the exception: it
repeats the first proof of concept, on sBPF v0.

## What is measured

- **CU:** what the whole transaction consumed. The runtime is deterministic, so one run is enough.
- **Memory written:** bytes of stack and heap that the program's own instructions write, in whole words,
  from a register trace. Compare the sums only: the Blood SDK keeps call records in fixed heap places
  where Rust uses the stack. What a syscall writes is not counted, and neither is a frame's unused part.
- **Own instructions:** the part of CU that is the program's own code, one unit each, from the trace. The
  rest is the runtime's price for syscalls and what callees use, which no SDK or compiler can lower.
- **Program bytes:** the file without symbols and section headers. The v3 loader ignores both, and rent is
  paid for every byte. Blood's builds drop them. `cargo build-sbf` keeps the headers, so the benchmark
  drops them from the Rust programs too, or Blood would look a few hundred bytes better than its code is.
  The v0 rows of `baseline` keep theirs.
  Rust programs also hold the path of a source file for each panic. The benchmark cuts off the folders of this repository and
  of cargo, or a size would depend on where they are. (Sizes published before Dec 23, 2026 had them, which made some 8 to 40 bytes larger.)
- **Instructions:** instructions in the code section.
- **Rebuild:** the median of three rebuilds after an edit to the program's source, with dependencies
  built. It is wall time on one machine, so read it as a rough size.

## Reading it fairly

- All versions, in every language, were written by the same AI agents, and nobody who knows Pinocchio or Anchor well has looked at them yet.
- Pinocchio is ahead of Blood in most rows. Its versions were optimized with care and read account data through
  unsafe casts. Blood's checks each access and each reuse of a CPI record.
- Native Rust and Anchor are written the usual way. Someone could tune them closer to Pinocchio.
- `arithmetic` depends on one trick. sBPF v3 has no instruction for the high half of a product, so an
  ordinary `checked_mul` calls a 128-bit helper. Blood's `solana.checked_mul` and the first Pinocchio row
  test for small factors first. The row "plain checked_mul" shows Pinocchio without the trick. Native
  Rust and Anchor use the ordinary `checked_mul`, which is nearly all of their distance in this group.
- `escrow`, `amm` and vault withdrawals check a known bump by hashing, for about 145 units instead of
  1,500, in the Blood and Pinocchio versions. That skips the check that the address is off the curve, which
  is safe there and not everywhere: see `Seeds.require_owned_or_signed`. Vault deposits and `pda` use the
  runtime's own check. Native Rust and Anchor use it everywhere, as their users do, so about 1,350 units of
  their distance in those three groups is this choice and not the language.
- Most of `cpi`, `token`, `vault`, `escrow` and `amm` is the runtime's own price for a call and what the
  callee uses, the same for all. The difference between rows is the program.
- Bare Rust shows how much of a difference is Pinocchio and not Rust: nearly none in units. It is behind Blood in the three groups
  that make one plain call, because the SDK writes the records of a call in an order chosen for sBPF. Rust could do that too.
- Corrections from people who know these frameworks well are welcome.
