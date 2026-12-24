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

Since the first complete state of 2026-12-23, for those who had it:

- **Fixed: a wrong abort.** `if d != 0 { n / d }` in a loop could end the program when `d` was 0, because LLVM moved the division. Build programs again that divide in a loop.
- Programs are 9 to 43% smaller, and those that are not mostly runtime calls cost less. The largest became smaller but not cheaper.
- `build` and `test` do only what a change made necessary, and all of a workspace's programs are compiled at once.
- `scripts/setup.sh` downloads 236 MB and not 658 MB. `benchmark` and `compare` need Solana's Rust, which `scripts/setup.sh --with-rust` adds.
- `solana.ProgramError` has nine more variants, one for each of the runtime's own errors that had none. A `match` that lists all of them needs those too, or a `_`.
- A program without constants has nothing at address 0, so a read there ends the program.

Known limits are in [docs/architecture.md](docs/architecture.md#known-limits), and what is missing in [ROADMAP.md](ROADMAP.md).
