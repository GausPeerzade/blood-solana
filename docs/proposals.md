# Proposals

**Nothing on this page is built**, unless a line says so. It records what was looked at and what a first
version should be.

## Interface description (IDL) and TypeScript clients

Built, as `tools/idl` and `clients/`; [architecture.md](architecture.md#idl-and-clients) says how. Not built: comments on
fields of a layout and on data in the description, and names for the errors of the example applications, which
need `ERROR_..` constants. Programs that check by hand have nothing to derive an interface from.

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

Built for pure functions: `mul_div`, the swap's product, split swaps and the interest curve. Proposed:
random sequences of instructions against the on-chain program in LiteSVM, checking that token and
lamport totals never change.

## Formal verification of financial invariants

Blood has `requires` and `ensures`, and its prover removes checks it can prove. It is not a tool for
nonlinear 128-bit arithmetic. For `mul_div`, `swap_output` and the interest curve, an SMT model of the
specification plus the tests above is a realistic first step. It would verify the formula and not the
compiled program, and should say so.
