# Progress

Updated 2026-12-24. A box is ticked only if the thing was built and its check was run.

## Phase 1: compiler research

- [x] Blood 0.0.19 from source to IR, and sBPF from ELF to compute units (`docs/research/`)
- [x] Four strategies compared and one recommended (`docs/architecture.md`)
- [x] Default pipeline on the released compiler: rewrites its IR, links, checks the image
- [x] Native sBPF target as a patch to the compiler: the code of the counter of that time was byte-identical to the default
      pipeline's. The SDK has since come to need helpers that the patch lacks (ROADMAP.md). Its test suite was only run partly, and not with clang 23

## Phase 2: native programs

- [x] First milestone: a counter with no Rust on chain, running in LiteSVM, at 28 CU then and 26 now
- [x] Entrypoint, account access, owner, writable and signer checks, checked arithmetic, errors
- [x] Scalar baseline kept as a regression test. It is a reconstruction: 43 CU inline and 50 external
      here, 49 and 50 in the experiment that started this project, whose account handler was not kept

## Phase 3: SDK

- [x] Addresses, accounts, instruction data, errors, logs, syscalls, PDAs, CPI, SPL Token transfer and
      close, system calls, clock and rent, zero-copy data, exact 128-bit `mul_div`
- [x] No allocation anywhere
- [x] Declared accounts and layouts (`@derive(solana.Check)`, `@derive(solana.Layout)`), dispatch on an enum, and
      a description of both for tools. The counter costs 26 CU, as by hand, and the escrow 3,621
      against 3,614, with six more checks. When they were built it was 29 against 28, and 3,751 against 3,725. 94 on-chain cases: removing any one of the declared checks fails a case or stops the build. 94 wrong
      declarations are refused (`scripts/refusals.py`)

## Applications

- [x] `escrow_app` (make, take, cancel), `amm_app` (create, add and remove liquidity with a mint of shares, swap),
      with declared accounts. docs/architecture.md says what is left out
- [x] `lending_app` with real tokens: markets, positions, deposits, withdrawals, collateral, loans, repayments and liquidations
      that take a loss off the books. It replaces the version that only kept books. 906 on-chain cases, of which 400 are
      steps of eight long random uses and 63 of four crashes, and random tests of who gains and loses
- [x] A withdrawal bears its part of the losses of all bad loans, before anyone liquidates them. It cost 350 to 520 CU for each instruction that uses the sums when it was added
- [x] Its prices come from Pyth (`sdk/pyth.blood`): the owner, the feed, full verification, age, spread, two prices of one moment, and never backwards. A
      refresh of the market from two feeds costs 498 CU. It replaces the one key that reported the price. Tested with accounts that the
      tests made, and never with one of a public network
- [x] The three used from start to finish on a local validator (Solana 4.3.2 with mainnet's active features),
      again after the changes of the second review below (`scripts/clients.sh`)
- [x] `scripts/devnet.sh` for a run on devnet with prices that Pyth signed, rehearsed on a local validator with Pyth's receiver and Wormhole
      programs built from source (pyth-crosschain `22d1532`), and updates that 19 test guardians signed. There Pyth's programs refused a changed
      signature, message or price, and the market made of the prices exactly what a second calculation did
- [ ] That run on devnet itself
- [x] New random uses of the three applications on demand (`scripts/stories.sh`), against the model in `gen_cases.py`. 120 of each, with seeds 2000 to 2059 and
      3000 to 3059: 13,167 on-chain cases, none failed. CI runs others each time

## Phase 4: benchmarks

- [x] Twelve programs in Blood, bare Rust, Pinocchio, native Rust and Anchor, on the same cases
- [x] Compute units, size, instructions, memory written, rebuild time

## Phase 5: tools

- [x] Setup on macOS for Apple silicon. Solana's tools for it are pinned too, but nobody has run those yet
- [x] `init`, `build`, `test`, `benchmark`, `verify`
- [x] A program to start from (`programs/blood/starter`) and [a guide](docs/guide.md) from an empty folder to a TypeScript client. `scripts/guide.sh` runs it
- [x] The command and the build pipeline written in Blood (`tools/`), in place of the Rust ones. Compared with them before
      those were removed: identical bytes for all 19 programs of that time, also with `--null-checks`; the same report for all 917 cases;
      the same `init`; the same numbers from a full `benchmark`, apart from rebuild times; and the same words for 98 kinds of
      wrong input. Seven more, all broken TOML, are refused in other words. Solana's VM and loader stay Rust, in a helper
      process (`crates/vm`)
- [x] `deploy` with the Solana CLI, read back and compared; refuses anything but a test network
- [x] Local validator test (`scripts/localnet.sh`, Solana 4.3.2 with mainnet's active features): the eleven
      benchmark programs of that time deployed (not `token_checked`, which is newer) and one upgraded. Seven were called, and every case that is also in the
      results table cost the same units as in LiteSVM. `accounts`, `escrow`, `amm` and `lending` were deployed
      there but not called. Repeated on Dec 23 with programs without section headers: the same
- [x] An Anchor IDL from a program's declarations (`tools/idl`, in Blood), and TypeScript clients from it with Codama
      (`clients/`). `scripts/clients.sh` used every instruction of the three applications, as they are after the second review,
      through its client on a local validator (Solana 4.3.2 with mainnet's active features), and a reserve's
      beginning and end through `@coral-xyz/anchor` too: balances, derived addresses, account data and refusals
- [x] Random instructions on every implementation (`blood-solana compare`), claims about the money formulas proven with Z3
      (`scripts/prove.py`), the SDK's offsets compared with Solana's own code, and the committed bytes of every program built
      again (`scripts/reproduce.sh`). [docs/verification.md](docs/verification.md) says what each shows and what it does not
- [x] Lighter and faster, measured before and after in the same way ([bench/weight/README.md](bench/weight/README.md)): a smaller setup, programs compiled together, with
      what is left of the last time, or not at all when nothing changed, and smaller programs. `scripts/reproduce.sh` and `scripts/rebuilds.sh` check that every way
      to build gives the same
- [ ] Formal verification of the compiled programs: nothing here does that

- [x] A search for hostile accounts that the three applications would accept (`scripts/hostile.sh`). Every account of a prepared world in every
      place, and up to 20,000 random instructions for each program: CI runs that each time. A longer search is in the seventh review below

## Review

All reviewers so far were AI agents that had not written the code they reviewed. No outside firm or person has audited anything here.

Two reviewers who had not written the code tested the SDK and the build pipeline, and a third then
checked the fixes. What they found and what was done:

| Finding | Severity | Now |
|---|---|---|
| After an account was resized, the next one could be read from attacker-written bytes | Critical | Accounts come from the loader's pointer table. `guards` repeats the attack, and the old code fails it |
| A second live `Seeds` or `Invoke` silently replaced the first | High | The older one traps |
| Sending lamports to an address first blocked its creation | High | Topped up, allocated and assigned instead |
| That fix let a fully funded address be created without the payer's signature | High | The payer must sign in every case |
| Setting return data overwrote a call being built, and a clone could share its bytes | Medium | A place of its own, and clones trap |
| Without null checks, LLVM could treat a load from address 0 as impossible | High | Declared as defined behaviour |
| Comparing slices of unknown length crashed the backend | High | Uses `sol_memcmp_` |
| `deploy` could be pointed at mainnet with a crafted URL | High | Stricter parsing, with tests |
| Escrow: the taker had no minimum, and could be made to pay nothing to the maker | Medium | Both refused, in all implementations |
| Lending with an empty reserve, swap with an empty side | Medium | Both refused, in all implementations |
| Benchmark notes were not re-checked; cases could say things that were ignored | Medium | Fixed, with tests |
| Parallel builds shared files | Medium | Each has its own folder. Eight at once were tried by hand; there is no automatic test. Once, Blood itself stopped with "superseded by a newer owner" when two of its commands ran together; running again worked |

The syscall list was also wrong: it offered three syscalls mainnet does not register, and lacked three
that it does. A test now compares it with agave's.

### Second review: declared accounts and the applications

Another agent, who had not written this code, reviewed it on 2026-12-23. That is not an outside audit, and there was none.
Each fix has a case that fails without it, except where the table says "documented".

| Finding | Severity | Now |
|---|---|---|
| Pool: tokens sent to an empty pool, or someone else's deposit just before, set the price a depositor paid | High | A deposit gives the least to pay of each token. The first is priced by its own amounts, `sqrt(a * b) - 1,000` shares |
| Pool: a deposit with a tiny amount of one token could never be taken back | Medium to high | Refused only when both sides round to 0 |
| Pool: a deposit could make the shares too many to count, and stop the pool for good | Medium | That deposit is refused |
| Layouts: a `kind` at different places does not tell accounts apart | Medium | Only on the first field, and layouts of one size must differ in it |
| Checks: bytes were trusted when the caller chose the account's owner | Medium | Only with a constant owner or this program |
| Attributes where nothing reads them were ignored | Low to medium | They stop the build, except on a struct that derives neither `Check` nor `Layout` |
| Two seeds without a comma became one | Low | Refused |
| `authority` of a token account says nothing of a delegate or a close authority | Low | Documented, and `exclusive` requires that there is neither |
| The README's escrow and `declared_escrow` took a look-alike vault | Low | The README stores the vault's address. `declared_escrow` mirrors the benchmark, and says so |
| Reserve: whoever added interest often inflated the borrowed amount by rounding | Low | Fixed in `lending_app`, which counts loans in shares of an index. In `lending`, the benchmark, it stays |
| Reserve: stopped for good once its index no longer fits | Low | Interest now stops before that, and everything else goes on |
| Errors and limits that the documentation left out or got wrong | Low | Corrected |

### Third review: the tools in Blood, and the SDK's faster paths

Two more agents who had not written the code reviewed the build pipeline, the command, the helper and commit `ce5d06a` on
2026-12-23. Again, that is no outside audit. The pipeline gave the same bytes as the Rust original for all 551 shards of the 19
programs, and the SDK's arithmetic agreed with Python's integers in 15,360 random and extreme rows run in the VM. They found nothing
that builds a wrong program. Most of the faults in the command were in the Rust one too.

| Finding | Severity | Now |
|---|---|---|
| `test` passed when a Blood test did not compile | High | It fails. Only a workspace that has no tests may end that way |
| `test` passed when a program without `cases.toml` did not compile | Medium | It fails, also when a named program has no cases |
| Two accounts of a case at one address overwrote each other | Medium | Refused |
| A program whose manifest was spelled otherwise was skipped | Medium | The manifest is read by its words, and another entry is an error |
| `benchmark --check` missed changed rows, instructions and the table people read | Medium | It compares them. Other implementations, memory and rebuild times are not measured again |
| `idl` dropped one of two layouts with the same name in one instruction | Medium | Refused |
| Ctrl-C left folders behind, and compilers running to their end | Medium | The next build removes the folders. The compilers still finish what they do |
| `init package` and three more names made broken projects | Medium | Refused |
| A failed build left the older program in place | Low | It is removed first |
| Cases said things that were ignored or could not be sent to a network | Low | Refused: an empty `log`, `on_curve` without `pda`, times, names of several lines, more than 1,232 bytes |
| `deploy` took the subscription address from the user's Solana configuration | Low | It follows `--url` |
| An object without frame sizes, an answer that is too long, `verify --null-checks` | Low | Refused |

### Fourth review: the lending market with real tokens

Two agents who had not written it reviewed commit `4795b5b` on 2026-12-23: one tried to take money from it, the other changed the program in
236 ways to see whether the tests notice. That is no outside audit either. Neither found a wrong account that is accepted,
or a wrong expected value. Every finding was shown with numbers:

| Finding | Severity | Result |
|---|---|---|
| Liquidating a part of a loan that was already lost kept the loss off the books, and let a lender leave whole with the cash they had just paid in: 500 of 1,000 for one, 3 units for the other | Medium to high | Fixed for one loan: it is liquidated whole or not at all, and its loss shows at once. For several at once see the sixth review |
| Terms could leave no room between the largest loan and a liquidation | Low to medium | At least 1% is required. The header says which price moves cost the lenders money |
| Collateral with few decimals: a liquidator could pay and get nothing | Low | Refused, and the header says to use small units |
| "No more than 1,000% a year" left out that interest compounds | Low | Corrected |
| 14 of the 236 changes went unnoticed, all at the ends of the number range | Tests | A case for each that still applies. 7 more change nothing |
| The random test hardly ever liquidated a loan | Tests | It now does so often, and a test counts that. |

Another agent then attacked the first fix with a model of the formulas in whole numbers, in 1.67 million random sequences.
It held for one loan. With several bad loans at once it does not help enough: of two equal lenders in a market with ten loans that are each worth
80% of their debt, one who liquidates and withdraws in turn keeps 92% and leaves 68% for the other. That was open until the sixth review.

### Fifth review: the prices from Pyth

One agent who had not written it reviewed commit `dcdaecf` on 2026-12-23, with Pyth's own library as the reference. The offsets, the tag and the arithmetic
held: one million random and extreme quotes, none wrong. How the market chose between prices did not:

| Finding | Severity | Result |
|---|---|---|
| Two real prices of different moments could be paired into one that never was. With two tokens that fell 6% together, a liquidator took a loan that was covered | High | The two must be of the same second |
| Whoever owes could bring a new price of the loan with an old one of the collateral, and keep newer pairs out | Medium to high | The pair has one time, and a newer pair always gets in |
| The header's rule for safe terms used the largest loan instead of the liquidation threshold | Medium | Corrected |
| While Pyth is uncertain, the last certain price still counts | Medium | Still so. The longest it can count is now 10 minutes, was a day, and the header says so. An old uncertain price no longer fails |
| Prices ahead of the chain's clock could be replaced by older ones | Low | The time that Pyth signed counts, and a price more than a minute ahead is refused |
| One feed for both tokens, and prices with hardly any digits | Low | Refused when a market is created, and at its first price |
| 4 of 68 changes to the code went unnoticed, all at the ends of a range | Tests | A case for each |

The first fix allowed 10 seconds between the two prices. Another agent showed with a model that this still let someone borrow at a price that was too high and
liquidate at one that was too low, in one transaction: with a loan-to-value of 97% it paid once both tokens fell by 0.53% in 10
seconds. So the two times must now be equal. It also found that an old price could stand in as the first one, which is now refused.

### Sixth review: losses that nobody has booked yet

Two agents who had not written it reviewed commit `2301cb3` on 2026-12-23. In it a withdrawal bears its part of the losses of all bad loans, whether anyone
has liquidated them or not. One tried to take money or leave without a loss, with a model of its own in whole numbers, and the other changed the program in 62
ways. The model and the program gave the same in 2,700 random cases. In 6,194 bank runs with 200 loans and 60 lenders, the fastest gained at most 0.03%, and whoever
stayed lost at most 0.07%.

| Finding | Severity | Result |
|---|---|---|
| With a loan-to-value just below the threshold, a lender could borrow into the one group that is not exact, and hide a loss from their own withdrawal: 125 of 20,498 | Low | `create_market` keeps new loans out of that group |
| The groups reach 500 times the first price, not 1,000 | Low | Corrected |
| At prices with few digits, rounding put the start of the losses one group too far, and good loans hid some | Low | It is computed with all digits |
| "Whoever stays can bring the newer price" is not so when Pyth is uncertain of it | Low | Corrected. That time is at most `price_lasts` |
| Many tiny bad loans can keep deposits out until someone liquidates them | Low | Still so, and the header says it |
| 5 kinds of changes to the code went unnoticed | Tests | A case for each |

In four crashes of the test cases, two lenders who put in the same end with the same, but for units that are rounded. By the rule before, the fast one of them kept 88% and left 47% in the hardest.

### Seventh review: before the first release

Two agents who had not written it reviewed commit `1c3a7f4` on 2026-12-23. One followed the documentation as a stranger and checked its numbers, and the other
attacked the three applications with 1.32 million instructions whose accounts, flags and numbers were changed. 31,731 of those succeeded, and
none took anything from someone who had not signed or broke the books. The search is now `scripts/hostile/`.

| Finding | Severity | Result |
|---|---|---|
| `T.write` stored an address twice when it was given addresses read from the same account, in other places | Medium | All addresses are read before the first write. No application did this. Creating a market costs 58 units more |
| A new account without `seeds` compiled, so the caller could have it created at any address, their own wallet's among them. The comments of `create_signed` promised a check that nobody made | Medium | Refused without `seeds`, and the comments say what is not checked. All applications had them. The first fix also took an `address`, which the caller can choose too: a third agent, who checked the fixes, found that |
| A layout without a `kind` takes a stranger's account full of zeroes | Low to medium | Documented |
| `scripts/devnet.sh` took a URL of another host for a validator on this machine, went on when a balance could not be read, and left Pyth's key in the environment of what it starts | Low to medium | Fixed |
| `deploy` believed the name `localhost`, which can lead to mainnet through a tunnel | Low | It asks the node which network it is |
| `verify --against` could compare a build with itself | Low | It reads the file first |
| The local validators answer from outside the machine, and the scripts said they do not | Low | The scripts and the guide say so. The validator has no option for it |
| Ctrl-C left a validator and temporary files behind | Low | Fixed |
| The guide started the validator before the key that it funds | Documentation | Fixed |
| The declared escrow's cost was out of date, and nothing checked it | Documentation | Corrected, and measured with the others |
| Claims about the compiler patch, macOS and `benchmark --check` said more than was so | Documentation | Corrected |

### Eighth review: smaller programs and quicker builds

Four agents who had not written it reviewed the changes of 2026-12-24 in three rounds, before any of it was pushed: the new build, the SDK and the helper, and then the fixes. They
compared old and new programs on over 150,000 random inputs and 72,000 sums computed elsewhere, and no result differed but where the old one was wrong.

| Finding | Severity | Result |
|---|---|---|
| A division behind a check of its divisor, in a loop, was done before the check, so programs aborted that should not: 470 of 6,000 cases. LLVM's backend takes a division for harmless. **This was in every version until now** | High | The two passes that do it are off. A case in `programs/blood/probe` |
| A quick build kept a program although a package that it uses without naming it had changed, or a file changed during the build and back | High | Any change in the workspace counts, and files are looked at again after a build |
| Programs compiled together could import symbols of each other, and nobody checked their `main`: both are refused by a build of the program alone | High | Such programs are built alone |
| A short loop that Blood asks LLVM to unroll did not build, because the merge mixed up the numbers of its notes | High | Fixed, with a test of the merge and a case |
| A function of an author's called `read_price` was copied into every caller, which made some programs nine times larger and refused others | High | Only what is like a layout's `read` in its body is |
| No program built by itself in a folder with a space in its path, next to another build in a new store, or with a damaged store | Medium | Fixed, or built from nothing instead |
| `setup.sh` and `install.sh` could call an old or broken compiler or helper ready | Medium | They run what is there and compare its bytes or version |
| Nine new variants of `ProgramError` break a `match` that lists all of them | Medium | In the changelog. The numbers on chain are the same |
| Programs above 10 KB became smaller, but not cheaper | Claim | The documentation says so |

`scripts/rebuilds.sh` repeats the attempts that found something stale, in CI.
