# Proposals

**Nothing on this page is built.** It records what was looked at and what a first version should be.

## Interface description (IDL)

Programs here read raw bytes, so there is nothing to derive an interface from. A first version should
add one declarative file per program, listing instructions, accounts, their flags and fields, and check
it against the program's `cases.toml`, which already names all of these. `blood --json show` gives
declarations as data, so deriving the description from a Blood `struct` is possible later. The output
should be the Codama format, so existing generators can use it.

## TypeScript clients

Generate them with Codama from the description above. Writing a generator of our own is not justified.

## Declarative account constraints

Blood 0.0.19 has `@derive` for its own traits, but no user macros. Two routes are open:

1. A `validate` function per instruction that takes `Accounts` and returns a struct of checked accounts.
   It needs no tool and works today; the example programs do it by hand.
2. Generate that function from the interface file.

The second should produce readable Blood that is committed, and must cost no more units than the
hand-written checks. The benchmark suite can prove that.

## Typed effects

The SDK already uses them for syscalls (built). The next step is to give writable and signer accounts
their own types, so that `set_lamports` cannot be called on an account whose flag was not checked. An
experiment should first measure whether the wrappers cost units.

## Property-based tests

Built for pure functions: `mul_div`, the swap's product, split swaps and the interest curve. Proposed:
random sequences of instructions against the on-chain program in LiteSVM, checking that token and
lamport totals never change.

## Formal verification of financial invariants

Blood has `requires` and `ensures`, and its prover removes checks it can prove. It is not a tool for
nonlinear 128-bit arithmetic. For `mul_div`, `swap_output` and the interest curve, an SMT model of the
specification plus the tests above is a realistic first step. It would verify the formula and not the
compiled program, and should say so.
