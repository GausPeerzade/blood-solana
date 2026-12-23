# Roadmap

What is done is in [PROGRESS.md](PROGRESS.md). Everything on this page is **not done**. The order is
the order it should happen in.

## 1. Before anyone else relies on it

- [ ] Run on devnet. `scripts/devnet.sh` tries the lending market there with prices that Pyth signed. It was only rehearsed on a local
      validator.
- [ ] A security review by people from outside, starting with `sdk/` and `retarget.blood`.
- [ ] CI on macOS. It was only used by hand there.
- [ ] The checks on a validator (`scripts/clients.sh`, `scripts/guide.sh`, `scripts/localnet.sh`) in CI.
- [ ] Setup for Linux on arm64. Checksums are known for Blood, not yet for platform-tools.

## 2. The compiler target

- [ ] Run Blood's own test suite on the patch with clang 23, which it requires.
- [ ] Offer the patch to the Blood project.
- [ ] Give Solana an OS tag of its own, and leave Blood's hosted runtime out of the output.
- [ ] Make the native target the default and the text rewrite the fallback.
- [ ] Source lines in trap messages.

## 3. The SDK

- [ ] Associated Token Accounts, Token-2022, and approve calls.
- [ ] Instruction sysvar, return data from a callee, and sibling instructions.
- [ ] Separate types for accounts whose writable or signer flag was checked. State, tokens, mints and programs
      have them.
- [ ] Try Blood's `linear` types for `Seeds` and `Invoke`, to refuse stale use at compile time.
- [ ] Close the rest of the gap to Pinocchio: 37 units in the escrow, 52 in a swap, 41 in lending, one in each round of `arithmetic`.

## 4. The applications

- [ ] `lending_app`: when the price is about 500 times higher or lower than the first one, losses are no longer told apart. Moving the
      groups of loans would need an instruction that goes through all positions.
- [ ] `lending_app`: a protocol fee, and closing a market that nobody uses.
- [ ] `amm_app`: a protocol fee.

## 5. Developer experience

- [ ] Comments on data and on fields of layouts in a program's description, for its clients.
- [ ] Declared accounts: optional accounts, lists of unknown length, and creating accounts by declaration.
- [ ] Random sequences of instructions with hostile accounts against the three applications. `scripts/stories.sh` runs random uses of them, in which every
      account is the right one, and `blood-solana compare` changes accounts too, but only for single instructions of programs that have several implementations.

[docs/proposals.md](docs/proposals.md) has the reasoning for most of these.
