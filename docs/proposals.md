# Proposals

What was considered for this project beyond its first version. Each part says what is built by now and **what is not**.

## Interface description (IDL) and TypeScript clients

Built, as `tools/idl` and `clients/`; [architecture.md](architecture.md#idl-and-clients) says how. Not built: comments on
fields of a layout and on data in the description. Programs that check by hand have nothing to derive an interface from.

## Declarative account constraints

Built, as `@derive(solana.Check)`. An earlier version of this page said that Blood 0.0.19 has no user
macros. That was wrong: a trait can name its own `@deriver`, a function that the compiler runs on the
type's fields and attributes, and that returns code or a refusal. Not built: optional accounts, a list of
accounts of unknown length, and creating accounts from the declaration alone.

## Typed effects

The SDK already uses them for syscalls (built), and has types for state, token accounts, mints and programs
that were checked (built). The next step is to give writable and signer accounts their own types, so that
`set_lamports` cannot be called on an account whose flag was not checked. An experiment should first measure
whether the wrappers cost units.

## Property-based tests

Built for pure functions: `mul_div`, the swap's product, split swaps and the interest curve. Built for single random
instructions: `blood-solana compare` runs them on every implementation of a program. Built for random uses of the three applications:
`scripts/stories.sh` runs them in LiteSVM, and a model of the specification says what each step must leave and that nothing is made or lost.
Built for single instructions with an attacker's accounts:
`scripts/hostile.sh`. Proposed: several such instructions in a row, and in one transaction.

## Formal verification of financial invariants

Blood has `requires` and `ensures`, and its prover removes checks it can prove. It is not a tool for
nonlinear 128-bit arithmetic. Built: an SMT model of the division, the swap, pool shares, debt and liquidation
(`scripts/prove.py`). It proves the formulas and not the compiled programs: [verification.md](verification.md) says what that leaves
open. Not modelled: the interest curve, which the random tests cover, and sums over more than two loans.
