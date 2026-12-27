<p align="center">
  <img src="docs/logo.png" alt="Blood Solana logo" width="280">
</p>

# Blood Solana

[![ci](https://github.com/GausPeerzade/blood-solana/actions/workflows/ci.yml/badge.svg)](https://github.com/GausPeerzade/blood-solana/actions/workflows/ci.yml)

Solana programs written entirely in [Blood](https://github.com/anomalyco/blood). You declare accounts and their checks, as in
[Anchor](https://github.com/solana-foundation/anchor). In compute units, Blood matches or beats our own optimized
[Pinocchio](https://github.com/anza-xyz/pinocchio) versions in [10 of 12 benchmarks](#results). There is no Rust on chain, and nothing is allocated.

```blood
/// Adds `amount` to one's own counter.
@derive(Copy, solana.Check)
pub struct Add {
    @solana.Check(signer) user: solana.Account
    @solana.Check(writable, seeds: "'counter', user", bump: "counter.bump") counter: solana.State<Counter>
    amount: u64
}

fn add(a: Add) needs { solana.Vm } fails { solana.ProgramError } {
    if a.amount == 0 { fail .Custom(ERROR_NOTHING_TO_ADD) }
    let counter = Counter.read(a.counter.data())
    let count = counter.count.checked_add(a.amount) ?? fail .ArithmeticOverflow
    Counter.write(a.counter.data(), Counter { count, ..counter })
}
```

- **Checks are declared.** Every check that a struct names runs before your code. A declaration that is misspelled, contradicts itself or
  trusts unchecked bytes stops the build.
- **Effects are typed.** `needs` lists what a function can reach. `add` can change accounts, and could not call another program without saying so.
- **Costs are measured.** Each of the twelve benchmark programs is also written in bare Rust, Pinocchio, native Rust and Anchor, and runs the
  same tests, but for a few error codes that Anchor cannot give.
- **The tools are Blood too:** the build pipeline, the command, the test runner and the IDL generator. Only the helper that runs Solana's own VM is Rust.

## Status: pre-alpha, do not use it with real funds

- It runs in LiteSVM and on a local Solana 4.3.2 validator, on Linux. On macOS only building and testing in LiteSVM were tried, last on December 23, 2026. The shorter setup and
  the faster builds since then have not run there yet. **It was never deployed to a public network**, devnet included.
- **It is not audited.** Most of the code, the Rust versions that Blood is compared with included, was written by AI agents under the direction of
  the repository's owner. [PROGRESS.md](PROGRESS.md) lists eight reviews and what they found, and those reviewers were AI agents too.
- [docs/verification.md](docs/verification.md) says what each check in this repository shows, and what it cannot.
- It works with exactly one version of Blood, 0.0.19, which is itself young.
- `blood-solana deploy` refuses mainnet.

PROGRESS.md also says what is finished, and [ROADMAP.md](ROADMAP.md) what is not.

## Try it

On Linux x86-64 or macOS on Apple silicon, with git, curl, bzip2, [rustup](https://rustup.rs) and clang 16 or later. A Mac needs macOS 15 or
later, and Solana's compiler is built for macOS 26.5, so it may not run on an older one:

```sh
git clone https://github.com/GausPeerzade/blood-solana && cd blood-solana
scripts/setup.sh                     # the pinned Blood and Solana compilers, about 240 MB, into ~/.cache/blood-solana
scripts/install.sh                   # builds blood-solana and its helper, into ~/.cache/blood-solana/bin
export PATH="$HOME/.cache/blood-solana/bin:$PATH"
cd ..
blood-solana init tally              # a counter for each person, with its tests
cd tally
blood-solana test
```

**[docs/guide.md](docs/guide.md) goes on from there:** what the program says, how to write tests, how to run it on a validator on your machine, and how
to call it from TypeScript.

## Results

The declared checks cost about the same as checks that are written out, where both were measured: a counter takes 26 units both ways, and the
escrow 3,621 against 3,614, with six more checks. The rows below are the versions with checks written out.

Compute units for one successful instruction, measured in LiteSVM 0.18.5 with the same accounts and the
same test cases for every implementation. All rows, sizes, memory and build times are in
[bench/results/RESULTS.md](bench/results/RESULTS.md), and the method and its limits in
[bench/README.md](bench/README.md).

| Program | Case | Blood | Bare Rust | Pinocchio | Native Rust | Anchor | Blood vs Pinocchio | Blood bytes | Bare Rust bytes | Pinocchio bytes |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| noop | does nothing | 2 | 2 | 2 | 236 | 364 | +0.0% | 136 | 136 | 136 |
| counter | adds one | 26 | 27 | 27 | 283 | 1,039 | -3.7% | 416 | 440 | 440 |
| arithmetic | ten rounds | 194 | 190 | 190 | 718 | 860 | +2.1% | 576 | 936 | 936 |
| arithmetic | a thousand rounds | 7,124 | 7,120 | 7,120 | 57,148 | 57,290 | +0.1% | 576 | 936 | 936 |
| accounts | five accounts | 179 | 181 | 181 | 1,234 | 1,370 | -1.1% | 376 | 360 | 360 |
| accounts | eleven accounts | 259 | 259 | 259 | 2,527 | 2,652 | +0.0% | 376 | 360 | 360 |
| pda | finds the bump | 1,550 | 1,544 | 1,545 | 1,993 | 2,151 | +0.3% | 768 | 896 | 912 |
| pda | checks a known bump | 1,556 | 1,554 | 1,547 | 1,992 | 2,170 | +0.6% | 768 | 896 | 912 |
| cpi | transfers | 1,150 | 1,174 | 1,171 | 2,178 | 2,203 | -1.8% | 776 | 824 | 800 |
| token | transfers | 1,093 | 1,122 | 1,119 | 2,454 | 3,904 | -2.3% | 944 | 1,032 | 1,008 |
| token_checked | transfers | 1,138 | 1,198 | 1,177 | 2,814 | 4,433 | -3.3% | 1,064 | 1,400 | 1,232 |
| vault | deposits | 2,700 | 2,711 | 2,711 | 3,740 | 3,852 | -0.4% | 1,928 | 2,024 | 1,912 |
| vault | withdraws | 1,351 | 1,362 | 1,360 | 3,749 | 3,884 | -0.7% | 1,928 | 2,024 | 1,912 |
| escrow | settles | 3,614 | 3,692 | 3,688 | 8,922 | 13,177 | -2.0% | 3,624 | 4,088 | 4,112 |
| amm | small swap | 2,462 | 2,535 | 2,530 | 7,003 | 10,836 | -2.7% | 4,720 | 5,392 | 6,096 |
| amm | large reserves | 2,595 | 2,699 | 2,694 | 7,381 | 11,214 | -3.7% | 4,720 | 5,392 | 6,096 |
| lending | a day below the kink | 592 | 745 | 748 | 3,051 | 3,288 | -20.9% | 4,944 | 6,488 | 6,576 |
| lending | a week above the kink | 657 | 751 | 752 | 3,216 | 3,454 | -12.6% | 4,944 | 6,488 | 6,576 |

Against optimized Pinocchio, Blood costs 0.4 to 3.7% less wherever a program calls another, 13 to 21% less in lending, and 0.1 to 2.1% more in
`arithmetic` and `pda`. Two of the twelve programs are larger than Pinocchio's, by 4% and 1%. The others are the same size or up to 38% smaller. After
a small edit they build again in 0.2 to 0.3 seconds, or 0.7 with declared checks, and Pinocchio's in 0.1 to 0.2. Against ordinary native Rust and Anchor it costs less in every row.

"Bare Rust" is a control: the same programs with no framework, only the syscalls, by the author of the other
versions. It costs about what Pinocchio does, so Pinocchio is a fair measure of what these Rust versions reach. It is not the least that Rust can reach: where
Blood is ahead, the reason is how the SDK writes a call's records, how it tests large products, and a build step that shortens the finished program. Rust could copy all of that.

[bench/weight/README.md](bench/weight/README.md) says what setup, builds and tests take, in time, memory and disk.

Read two things with the table. Most of what a program that makes calls costs is the runtime's fixed
price: a vault deposit runs 104 instructions of its own out of 2,700 units, and Pinocchio's 115. Counting only those, Blood takes from 31% fewer
(`token_checked`) to 19% more (`pda`) than Pinocchio. And `escrow`, `amm` and vault
withdrawals check an address by its hash in the Blood and Pinocchio versions, which saves about 1,350 units
that the native and Anchor versions still pay. [bench/README.md](bench/README.md) says when that is safe.

## Commands

| Command | What it does |
|---|---|
| `blood-solana init NAME` | Starts a workspace with the SDK, one program and its tests |
| `blood-solana build [PROGRAM]...` | Compiles to `build/PROGRAM.so` what changed, and checks it with the Solana loader |
| `blood-solana test [PROGRAM]...` | Runs Blood's tests, then every case in `cases.toml` in LiteSVM |
| `blood-solana benchmark [GROUP]...` | Measures every implementation in `bench/suite.toml`. This and `compare` are for this repository, and need `scripts/setup.sh --with-rust` |
| `blood-solana benchmark --check` | Fails if a Blood program's compute units or size differ from the published results |
| `blood-solana compare [GROUP]...` | Runs random instructions on every implementation of a program, and fails if two differ |
| `blood-solana verify PROGRAM` | Builds twice and compares bytes, or compares with a file you give |
| `blood-solana idl PROGRAM` | Writes the interface of a program with declared accounts, for clients |
| `blood-solana deploy PROGRAM --url URL` | Deploys with the Solana CLI, reads the program back and compares it. Refuses anything but a test network |

Scripts in this repository do the larger checks:

| Script | What it does |
|---|---|
| `scripts/localnet.sh` | Deploys programs to a validator on this machine, calls the seven whose accounts a client can make, and compares the costs. Needs `scripts/setup.sh --with-solana` |
| `scripts/clients.sh` | Uses every instruction of the three applications from TypeScript, on such a validator. Needs Node too |
| `scripts/stories.sh` | Runs new random uses of the three applications, step by step, against their specification. Needs Python 3 |
| `scripts/reproduce.sh` | Builds every program in each way there is, and fails if one has other bytes than those that were committed |
| `scripts/rebuilds.sh` | Tries to get a stale or a wrong program out of the quick ways to build |
| `scripts/hostile.sh` | Looks for accounts that the three applications should not accept: what succeeds must take nothing from anyone who did not sign. Needs Python 3 |
| `scripts/devnet.sh` | Tries the lending market on devnet with real prices of Pyth's |

**Nobody has run `scripts/devnet.sh` on devnet yet.** It was rehearsed on a local validator with Pyth's own two programs, built from their
source, and prices signed by test guardians. It uses a key of its own and never your wallets, says what it needs (an API key of Pyth's, and
about 0.7 devnet SOL), and `scripts/devnet.sh --clean` closes the program and gives most of the SOL back.

## TypeScript clients

A program with declared accounts can say what they are, if it has this in its namespace:

```blood
/// The price is above the most the taker agreed to.
pub const ERROR_PRICE_TOO_HIGH: u32 = 6000   // optional: `fail .Custom(ERROR_PRICE_TOO_HIGH)` gets a name in clients

pub fn describe() -> str { Instruction.describe() }
```

`blood-solana idl` writes that as an Anchor IDL, and [Codama](https://github.com/codama-idl/codama) makes a client for
[`@solana/kit`](https://github.com/anza-xyz/kit) from it. With `$REPO` as the path of this repository, and Node 22.18 or later:

```sh
$REPO/scripts/clients.sh tool                                      # once: installs Codama
blood-solana idl PROGRAM --address ADDRESS --out PROGRAM.json      # anywhere in your workspace
node $REPO/clients/generate.ts PROGRAM.json src/clients            # writes src/clients/PROGRAM/
```

```ts
import * as escrow from "./clients/escrow_app/index.ts";

const make = await escrow.getMakeInstructionAsync({ maker, offeredMint, wantedMint, makerOffered, offered: 500, wanted: 70 });
const [place] = await escrow.findEscrowPda({ maker: maker.address });      // the client derives what the program checks
const { data } = await escrow.fetchEscrow(rpc, place);
```

The same file works in `@coral-xyz/anchor`'s `Program`. Without `--address`, pass `{ programAddress }` to each call.
Node runs the generated code as it is; `tsc` needs `allowImportingTsExtensions`.
`scripts/clients.sh` does all of this for the three applications and uses every instruction through its client on a
private validator. [docs/architecture.md](docs/architecture.md#idl-and-clients) says how declarations map to an IDL and what
is lost.

## Layout

- `sdk/`: the Blood SDK
- `tools/sbpf/`: Blood's LLVM IR to an sBPF v3 program, written in Blood
- `tools/cli/`: `blood-solana`, the command, test runner and benchmark runner, written in Blood
- `crates/vm/`: `blood-solana-vm`, the only Rust the tools need: LiteSVM and Solana's own loader, which the command
  starts as a child process
- `tools/idl/`: writes a program's interface as an Anchor IDL
- `clients/`: the applications' IDLs, the generator of TypeScript clients, and their tests
- `programs/blood/`: programs in Blood. `starter` is what `init` gives, and twelve are the ones in the table above. `declared_counter` and
  `declared_escrow` compare declared accounts with checks that are written out. `guards`, `declared`, `probe` and `fake_pyth` are for tests only
- `programs/blood/{escrow_app,amm_app,lending_app}/`: an escrow, a pool and a lending market that can be set up and used
  from start to finish, built on the programs above
- `programs/{bare,pinocchio,native,anchor}/`: the same programs for comparison
- `bench/`: what is measured, how, and the results
- `scripts/`: setup and the larger checks
- `baseline/`: one scalar Blood function inside a Pinocchio program, kept as a regression test
- `patches/`: a native sBPF target for the Blood compiler
- `docs/`: [guide](docs/guide.md), [architecture](docs/architecture.md), [what is checked and what that shows](docs/verification.md), [proposals](docs/proposals.md) and [research notes](docs/research/)

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md) says how to build, test and change things here. Please report a security problem in private, as
[SECURITY.md](SECURITY.md) says. Corrections to the Pinocchio, native and Anchor versions are as welcome as those to Blood's: the comparison is
only worth something if they are good.

## License

[MIT](LICENSE). [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) names what comes from others. The compilers that `setup.sh` downloads have
their own licenses. This project is not affiliated with Blood, Anza, the Solana Foundation or Pyth.
