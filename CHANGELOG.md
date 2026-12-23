# Changelog

Versions follow [semantic versioning](https://semver.org). Before 1.0, a minor version can change anything. The SDK is copied into a project by
`blood-solana init`, so an update of this repository does not change a project that exists.

## 0.1.0, not released yet

The first version. **Pre-alpha, not audited, never deployed to a public network.** For Blood 0.0.19, platform-tools v1.59 and Solana 4.3.2, on Linux x86-64 and
macOS on Apple silicon.

- **SDK in Blood:** accounts, instruction data, errors, logs, derived addresses, calls of other programs, SPL Token, the System Program, clock, rent,
  exact 128-bit arithmetic, and prices from Pyth. Nothing is allocated, and what a function can reach is in its type.
- **Declared accounts:** `@derive(solana.Check)` and `@derive(solana.Layout)` write the checks, the dispatch and a description for tools. A
  declaration that contradicts itself stops the build.
- **`blood-solana`:** `init`, `build`, `test`, `benchmark`, `compare`, `verify`, `idl` and `deploy`, written in Blood. Only the helper that runs Solana's VM is Rust.
- **Clients:** an Anchor IDL from the declarations, and TypeScript clients from that with Codama.
- **Benchmarks:** twelve programs, each also in bare Rust, Pinocchio, native Rust and Anchor, on the same tests.
- **Searches for mistakes:** random uses of the applications against a model of their specification, hostile accounts, random instructions on every
  implementation of a program, and proofs of the money formulas with Z3.
- **Applications:** an escrow, a pool and a lending market with prices from Pyth, from their first instruction to their last.
- **A native sBPF target for the Blood compiler,** as a patch that is not part of Blood. It cannot yet build programs that derive
  addresses or call others.

Known limits are in [docs/architecture.md](docs/architecture.md#known-limits), and what is missing in [ROADMAP.md](ROADMAP.md).
