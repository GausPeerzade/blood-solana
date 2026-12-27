# What is checked, and what that shows

None of this is an audit. Each check below finds one kind of mistake, and the last column says which it cannot find.
CI runs all of them for every push to `main` and every pull request. Set up as in [CONTRIBUTING.md](../CONTRIBUTING.md) first.

| Check | Command | What it shows | What it does not |
|---|---|---|---|
| Cases | `blood-solana test` | One instruction, its accounts, and exactly what must be true afterwards, on Solana's VM. Expected numbers come from Python's integers, never from a program | Anything that nobody wrote a case for |
| Random uses | `scripts/stories.sh` | New long uses of `escrow_app`, `amm_app` and `lending_app`, in which every step leaves what a model of the specification says, and nothing is made, lost or taken from someone else | Accounts that an attacker would swap in, and a mistake that the model shares |
| Hostile accounts | `scripts/hostile.sh` | No account of a prepared world, in any place of an instruction of the three applications, takes something from someone who did not sign or breaks the books | What that world does not hold: delegates, vaults of native SOL, several instructions in one transaction |
| Comparison | `blood-solana compare` | Random instructions give the same error, return data and accounts in every implementation | A mistake that all implementations share. The same author wrote them, from one contract |
| Proofs of formulas | `scripts/prove.py` | No whole numbers break the claims about rounding, reserves and shares | That the compiled program computes the formula |
| Layouts | `cargo test` | Every offset in `sdk/abi.blood` is where Solana's own code puts the thing | What the network does with features that are not active on mainnet yet |
| Bytes | `scripts/reproduce.sh` | The source gives the committed bytes, on Linux. On a Mac it last did on December 23, 2026 | That the compilers, which are downloaded, are honest |
| Costs | `blood-solana benchmark --check` | The published units and sizes are those of this source | The other implementations, which are not measured again, and rebuild times and memory |
| Refusals | `scripts/refusals.py` | Wrong account declarations stop the build, each with its own message | A wrong declaration that nobody thought of |

## Comparison

Every instruction starts from a real case and gets up to three changes: to a number, a flag, an owner, the order or number of
accounts, one account in the place of another, the time, or any byte. Each implementation runs it on a VM of its own.
When two differ, the changes that are not needed are taken away, and the rest is printed. A seed always gives the
same instructions, so a failure can be repeated:

```sh
blood-solana compare                              # every group, 400 instructions each: what CI runs
blood-solana compare amm --seed 7 --runs 20000    # a longer search
```

- An implementation with entries under `differs` in `bench/suite.toml` is left out. Anchor is, in most groups. So is one with `not_compared`: the declared
  escrow, which checks more and in another order.
- Accounts of the token program keep valid tags. Only that program writes them, and it never writes others. Without this rule
  the native versions refuse bytes that the others never look at, which no network can hold.
- Many random instructions are refused, by every implementation alike. The numbers that each group prints say how many
  succeeded, and a group in which none does fails.
- It does not cover `escrow_app`, `amm_app` and `lending_app`: there is only one implementation of them.

To see whether it finds anything, twelve mistakes were put into the Blood programs, one at a time, such as a check of a signer
or an owner left out, a debt rounded down, or a price before its fee. With 1,500 instructions it found all twelve.

## Hostile accounts

For those three `scripts/hostile/worlds.py` has a world for each: several escrows, pools or markets, people with tokens, and what an attacker
could prepare, such as look-alike token accounts and mints, forged or zeroed state, and prices that are fake, old, uncertain or half verified.
`run.py` changes honest instructions in it, and judges whatever still succeeds by rules of its own: what each person who did not sign has afterwards, whether
vaults hold what the books say, and what a share is worth. `run.py PROGRAM --pairs` also tries every two accounts of the right kind in every two places.

To see whether it finds anything, `scripts/hostile/mistakes.py` puts fifteen mistakes into the programs, one at a time, such as a check of a vault, a mint or an
owner left out, which takes some ten minutes. It finds twelve. The list says why the other three do no harm that it could see.

## Proofs of formulas

`scripts/prove.py` asks [Z3](https://github.com/Z3Prover/z3) for whole numbers that break a claim, and Z3 answers that there are
none. Among the claims:

- **Division:** the digit that `wide_div` estimates is never too small and at most 2 too large, and its correction ends at the right
  one. Its scaled divisor fits in 64 bits and has the first digit that the algorithm needs. The shorter ways, for products that fit, for
  factors below 2^44 and for constant divisors, are the exact floor and ceiling too, and nothing in them overflows. `mul_sqrt` stops at the root and nowhere else.
- **Pools:** a swap never lowers the product of the reserves or empties one. Neither a deposit nor a withdrawal lowers what a
  share is worth, and whoever adds and leaves at once gets no more than they paid.
- **Loans:** debt never falls as time passes, a loan owes at least what was lent, a repayment pays for its shares in
  full, a lender's deposit or withdrawal takes nothing from the others, also when bad loans have lost something that no liquidation has booked, and
  liquidating a part leaves some collateral.

For every group Z3 must also find numbers that meet the assumptions, and must refute claims that are false on purpose. A
claim that it cannot decide counts as failed. The formulas are written a second time for this, in Z3's language, so a mistake
in copying is possible: the cases and random tests tie the programs to the same formulas. Not modelled: the order in
which a program does things, sums over more than two loans, and prices that are wrong.

## Layouts

Blood sees an account as numbers at an address, so nothing in the language would notice a wrong offset. `sdk/abi.blood` names every
one that the SDK relies on. The tests in `crates/vm/src/abi.rs` compare them with the input that Solana's runtime serializes, the clock
and rent it serves, and the accounts that the token program itself writes, and fail if a name is not compared. Changing any
of the 32 numbers fails a test. The records of a call are built in `tools/sbpf/runtime.blood`. The runtime
checks those itself, and every case that calls another program depends on them. The layout of a Pyth price (`sdk/pyth.blood`) is
Pyth's and not Solana's, and these tests do not compare it.

## Bytes

`programs/blood/SHA256SUMS` has the sum of every program. The compilers are pinned by their own SHA-256 in
`scripts/setup.sh`. After a change that is meant, run `scripts/reproduce.sh --update` and commit the file.

There are three ways to build a program: with others at once, after an edit, and from nothing, which `verify` does. `scripts/reproduce.sh` requires the same bytes from
all. `scripts/rebuilds.sh` damages, interrupts and races the first two, and looks for programs that are stale or that a build from nothing would refuse. Neither proves that there
is no other way to get one: before a program is deployed, `verify` is the build to trust, and `deploy` runs it.

For a program that is deployed, `blood-solana verify PROGRAM --against FILE` compares it with a build of the source.
