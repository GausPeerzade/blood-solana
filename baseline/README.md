# Scalar baseline

The first step of this project, kept for regression testing: one scalar Blood function linked into a
Pinocchio program whose account handling is Rust.

This is a **reconstruction**. The code of the experiment that started this project was not kept, so it was rewritten
from its description: Blood 0.0.19 IR, platform-tools v1.59 clang, `sbpf-solana-solana` (sBPF v0),
Pinocchio 0.12.0, LiteSVM. The original reported 49 CU inline, 50 CU external Rust and 50 CU external
Blood. Its account handler is not known, so those figures cannot be compared with the ones here. What
can be checked is the shape: here inline Rust costs 43 CU and an external call 50, whichever language
it is written in, because the Rust and Blood versions are the same machine code.

- `blood/scalar.blood`: `counter_next(value, delta)`
- `rust/scalar.rs`: the same function in Rust
- `extract.py`: cuts that one function out of Blood's IR and compiles it
- `handler/`: the Pinocchio program, with features `inline`, `external_rust` and `external_blood`

Run it with `blood-solana benchmark baseline`.
