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
| Pinocchio | 0.12.0 | Hand-tuned: `program_entrypoint_with_r2!`, no allocator, unsafe zero-copy reads |
| Native Rust | `solana-program` 6.0.0 | Ordinary: the standard entrypoint, checked parsing, `invoke` |
| Anchor | 1.2.2 | Ordinary: constraints in `#[derive(Accounts)]`, no type tags so that data is the same |

All use release builds with fat link-time optimization for sBPF v3. `baseline` is the exception: it
repeats the first proof of concept, on sBPF v0.

## What is measured

- **CU:** what the whole transaction consumed. The runtime is deterministic, so one run is enough.
- **Memory written:** bytes of stack and heap that the program's own instructions write, in whole words,
  from a register trace. Compare the sums only: the Blood SDK keeps call records in fixed heap places
  where Rust uses the stack. What a syscall writes is not counted, and neither is a frame's unused part.
- **Program bytes:** the file without symbols.
- **Instructions:** instructions in the code section.
- **Rebuild:** the median of three rebuilds after an edit to the program's source, with dependencies
  built. It is wall time on one machine, so read it as a rough size.

## Reading it fairly

- Pinocchio is ahead of Blood on every program but the no-op. Its versions were tuned by hand and read
  account data through unsafe casts. Blood's checks each access and each reuse of a CPI record.
- Native Rust and Anchor are written the usual way. Someone could tune them closer to Pinocchio.
- `arithmetic` depends on one trick. sBPF v3 has no instruction for the high half of a product, so an
  ordinary `checked_mul` calls a 128-bit helper. Blood's `solana.checked_mul` and the first Pinocchio row
  test for small factors first. The row "plain checked_mul" shows Pinocchio without the trick. Native
  Rust and Anchor use the ordinary `checked_mul`, which is nearly all of their distance in this group.
- `pda` with a known bump could cost about 145 units instead of 1,500 by hashing directly. That skips the
  check that the address is off the curve, so no implementation here does it.
- Most of `cpi`, `token`, `vault`, `escrow` and `amm` is the runtime's own price for a call and what the
  callee uses, the same for all. The difference between rows is the program.
- Pinocchio's versions were written by the same author as Blood's, and reviewed only here. Corrections
  from people who know these frameworks well are welcome.
