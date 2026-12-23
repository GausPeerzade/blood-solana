# Blood Solana

Solana programs written entirely in [Blood](https://github.com/anomalyco/blood): no Rust on chain, no
allocations, and compute costs near those of hand-tuned
[Pinocchio](https://github.com/anza-xyz/pinocchio).

**Status: pre-alpha.** It runs in LiteSVM and on a local Solana 4.3.2 validator. It was never deployed to a
public network and is not audited: the reviews listed in [PROGRESS.md](PROGRESS.md) are no outside audit,
and [docs/verification.md](docs/verification.md) says what each check can and cannot show. Do not
use it with real funds. PROGRESS.md also says what is finished, and [ROADMAP.md](ROADMAP.md) what is not.

```blood
fn process(c: solana.Context) needs { solana.Vm } fails { solana.ProgramError } {
    let counter = c.first()?
    counter.require_writable()?
    counter.require_owner(c.program())?
    let data = counter.data_exact(8)?
    let value = data.u64(0)
    if value == std.u64.MAX { fail .ArithmeticOverflow }
    data.set_u64(0, value + 1)
}
```

`needs` lists the effects a function can have. This one can touch account memory, and could not log or
call another program without saying so.

Accounts and checks can also be declared, as in Anchor:

```blood
@derive(Copy, solana.Layout)
pub struct Escrow { maker: solana.AddressRef, vault: solana.AddressRef, amount: u64, bump: u8 }

@derive(Copy, solana.Check)
pub struct Cancel {
    @solana.Check(signer, writable) maker: solana.Account
    @solana.Check(writable, seeds: "'escrow', maker", bump: "escrow.bump") escrow: solana.State<Escrow>
    @solana.Check(writable, address: "escrow.vault") vault: solana.TokenAccount
    token: solana.TokenProgram
}

@derive(Copy, solana.Check)
pub enum Instruction { Cancel(Cancel) }
```

`Instruction.load(context)?` then reads the tag and the accounts and runs every check. Where both were
measured, this costs about the same as writing the checks by hand: the counter takes 29 units against 28, and the
escrow 3,761 against 3,725, with six more checks. A declaration that is misspelled, contradicts itself or trusts
unchecked bytes stops the build. [sdk/check.blood](sdk/check.blood) lists what can be declared.

## Results

Compute units for one successful instruction, measured in LiteSVM 0.18.5 with the same accounts and the
same test cases for every implementation. All rows, sizes, memory and build times are in
[bench/results/RESULTS.md](bench/results/RESULTS.md), and the method and its limits in
[bench/README.md](bench/README.md).

| Program | Case | Blood | Bare Rust | Pinocchio | Native Rust | Anchor | Blood vs Pinocchio | Blood bytes | Bare Rust bytes | Pinocchio bytes |
|---|---|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| noop | does nothing | 2 | 2 | 2 | 236 | 364 | +0.0% | 200 | 200 | 200 |
| counter | adds one | 28 | 27 | 27 | 283 | 1,039 | +3.7% | 496 | 504 | 504 |
| arithmetic | ten rounds | 202 | 190 | 190 | 718 | 860 | +6.3% | 728 | 1,000 | 1,000 |
| arithmetic | a thousand rounds | 8,122 | 7,120 | 7,120 | 57,148 | 57,290 | +14.1% | 728 | 1,000 | 1,000 |
| accounts | five accounts | 193 | 181 | 181 | 1,234 | 1,370 | +6.6% | 456 | 424 | 424 |
| accounts | eleven accounts | 292 | 259 | 259 | 2,527 | 2,652 | +12.7% | 456 | 424 | 424 |
| pda | finds the bump | 1,557 | 1,544 | 1,545 | 1,993 | 2,151 | +0.8% | 840 | 896 | 912 |
| pda | checks a known bump | 1,562 | 1,554 | 1,547 | 1,992 | 2,170 | +1.0% | 840 | 896 | 912 |
| cpi | transfers | 1,171 | 1,174 | 1,171 | 2,178 | 2,203 | +0.0% | 992 | 888 | 864 |
| token | transfers | 1,115 | 1,122 | 1,119 | 2,454 | 3,904 | -0.4% | 1,168 | 1,096 | 1,072 |
| token_checked | transfers | 1,161 | 1,198 | 1,177 | 2,814 | 4,433 | -1.4% | 1,296 | 1,464 | 1,296 |
| vault | deposits | 2,731 | 2,711 | 2,711 | 3,740 | 3,852 | +0.7% | 2,224 | 2,024 | 1,912 |
| vault | withdraws | 1,384 | 1,362 | 1,360 | 3,749 | 3,884 | +1.8% | 2,224 | 2,024 | 1,912 |
| escrow | settles | 3,725 | 3,692 | 3,688 | 8,922 | 13,177 | +1.0% | 4,768 | 4,088 | 4,112 |
| amm | small swap | 2,582 | 2,535 | 2,530 | 7,003 | 10,836 | +2.1% | 5,544 | 5,392 | 6,096 |
| amm | large reserves | 2,757 | 2,699 | 2,694 | 7,381 | 11,214 | +2.3% | 5,544 | 5,392 | 6,096 |
| lending | a day below the kink | 789 | 745 | 748 | 3,051 | 3,288 | +5.5% | 6,376 | 6,488 | 6,576 |
| lending | a week above the kink | 801 | 751 | 752 | 3,216 | 3,454 | +6.5% | 6,376 | 6,488 | 6,576 |

Against hand-tuned Pinocchio, Blood is within 2.5% wherever a program calls another or derives an address,
level on the plain transfer and slightly ahead on the token transfer. It costs 4 to 14% more where the
program's own instructions dominate. Five of the twelve programs are larger than Pinocchio's, by up to 16%,
and seven are the same size or smaller. They take longer to rebuild. Against ordinary native Rust and Anchor
it costs less in every row.

"Bare Rust" is a control: the same programs with no framework, only the syscalls, by the author of the other
versions. It costs about what Pinocchio does, so Pinocchio is a fair measure of what Rust can reach here. Where Blood is
ahead of both, in the token transfers, the reason is how the SDK writes a call's records, which Rust could copy.

Read two things with the table. Most of what a program that makes calls costs is the runtime's fixed
price: a vault deposit runs 135 instructions of its own out of 2,731 units. And `escrow`, `amm` and vault
withdrawals check an address by its hash in the Blood and Pinocchio versions, which saves about 1,350 units
that the native and Anchor versions still pay. [bench/README.md](bench/README.md) says when that is safe.

## Try it

On Linux x86-64 or macOS on Apple silicon, with [rustup](https://rustup.rs) and clang 16 or later:

```sh
scripts/setup.sh                     # the pinned Blood and Solana compilers, into ~/.cache/blood-solana
scripts/install.sh                   # blood-solana and its helper, into ~/.cache/blood-solana/bin
export PATH="$HOME/.cache/blood-solana/bin:$PATH"
blood-solana init tally
cd tally
blood-solana test
```

To deploy to a validator on your own machine, call the programs there and compare the costs, run
`scripts/setup.sh --with-solana` and then `scripts/localnet.sh`.

To try the lending market on devnet with real prices of Pyth's, from a machine of yours:

```sh
scripts/setup.sh --with-solana
scripts/devnet.sh            # says what it needs: an API key of Pyth's, and about 0.7 devnet SOL
scripts/devnet.sh --clean    # closes the program, and gives most of the SOL back
```

It uses a key of its own and never your wallets. **Nobody has run it on devnet yet.** It was rehearsed on a local validator with Pyth's own two
programs, built from their source, and prices signed by test guardians.

| Command | What it does |
|---|---|
| `blood-solana init NAME` | Starts a workspace with the SDK and one program |
| `blood-solana build [PROGRAM]...` | Compiles to `build/PROGRAM.so` and checks it with the Solana loader |
| `blood-solana test [PROGRAM]...` | Runs Blood's tests, then every case in `cases.toml` in LiteSVM |
| `blood-solana benchmark [GROUP]...` | Measures every implementation in `bench/suite.toml` |
| `blood-solana benchmark --check` | Fails if a Blood program's compute units or size differ from the published results |
| `blood-solana compare [GROUP]...` | Runs random instructions on every implementation of a program, and fails if two differ |
| `blood-solana verify PROGRAM` | Builds twice and compares bytes, or compares with a file you give |
| `blood-solana idl PROGRAM` | Writes the interface of a program with declared accounts, for clients |
| `blood-solana deploy PROGRAM --url URL` | Deploys with the Solana CLI, reads the program back and compares it. Refuses anything but a test network |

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
- `programs/blood/`: example programs, with `guards`, `declared` and `probe` as regression tests, `fake_pyth` for tests on a local validator, and
  `declared_counter` and `declared_escrow` to compare declared accounts with hand-written checks
- `programs/blood/{escrow_app,amm_app,lending_app}/`: an escrow, a pool and a lending market that can be set up and used
  from start to finish, built on the programs above
- `programs/{bare,pinocchio,native,anchor}/`: the same programs for comparison
- `baseline/`: one scalar Blood function inside a Pinocchio program, kept as a regression test
- `patches/`: a native sBPF target for the Blood compiler
- `docs/`: [architecture](docs/architecture.md), [what is checked and what that shows](docs/verification.md), [proposals](docs/proposals.md) and [research notes](docs/research/)

## License

MIT. The compilers that `setup.sh` downloads have their own licenses.
