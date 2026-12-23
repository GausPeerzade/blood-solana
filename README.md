# Blood Solana

Solana programs written entirely in [Blood](https://github.com/anomalyco/blood): no Rust on chain, no
allocations, and compute costs near those of hand-tuned
[Pinocchio](https://github.com/anza-xyz/pinocchio).

**Status: pre-alpha.** It runs in LiteSVM and on a local Solana 4.3.2 validator. It was never deployed to a
public network and is not audited. Do not use it with real funds. [PROGRESS.md](PROGRESS.md) says what is finished and [ROADMAP.md](ROADMAP.md) what is not.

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
pub struct Escrow { maker: solana.AddressRef, mint: solana.AddressRef, amount: u64, bump: u8 }

@derive(Copy, solana.Check)
pub struct Cancel {
    @solana.Check(signer, writable) maker: solana.Account
    @solana.Check(writable, seeds: "'escrow', maker", bump: "escrow.bump") escrow: solana.State<Escrow>
    @solana.Check(writable, mint: "escrow.mint", authority: "escrow") vault: solana.TokenAccount
    token: solana.TokenProgram
}

@derive(Copy, solana.Check)
pub enum Instruction { Cancel(Cancel) }
```

`Instruction.load(context)?` then reads the tag and the accounts and runs every check. Where both were
measured, this costs no more than writing the checks by hand: the counter takes the same 29 units, and the
escrow 5,214 against the hand-written 5,290 in the table below. A declaration that is misspelled, contradicts itself or trusts
unchecked bytes stops the build. [sdk/check.blood](sdk/check.blood) lists what can be declared.

## Results

Compute units for one successful instruction, measured in LiteSVM 0.18.5 with the same accounts and the
same test cases for every implementation. All rows, sizes, memory and build times are in
[bench/results/RESULTS.md](bench/results/RESULTS.md), and the method and its limits in
[bench/README.md](bench/README.md).

| Program | Case | Blood | Pinocchio | Native Rust | Anchor | Blood vs Pinocchio |
|---|---|--:|--:|--:|--:|--:|
| noop | does nothing | 2 | 2 | 236 | 364 | +0.0% |
| counter | adds one | 29 | 27 | 283 | 1,039 | +7.4% |
| arithmetic | ten rounds | 205 | 190 | 718 | 860 | +7.9% |
| arithmetic | a thousand rounds | 8,125 | 7,120 | 57,148 | 57,290 | +14.1% |
| accounts | five accounts | 192 | 181 | 1,234 | 1,370 | +6.1% |
| accounts | eleven accounts | 291 | 259 | 2,527 | 2,652 | +12.4% |
| pda | finds the bump | 1,586 | 1,545 | 1,993 | 2,151 | +2.7% |
| pda | checks a known bump | 1,596 | 1,547 | 1,992 | 2,170 | +3.2% |
| cpi | transfers | 1,192 | 1,171 | 2,178 | 2,203 | +1.8% |
| token | transfers | 1,144 | 1,119 | 2,454 | 3,904 | +2.2% |
| vault | deposits | 2,796 | 2,709 | 3,740 | 3,852 | +3.2% |
| vault | withdraws | 2,801 | 2,712 | 3,749 | 3,884 | +3.3% |
| escrow | settles | 5,290 | 5,037 | 8,922 | 13,177 | +5.0% |
| amm | small swap | 4,038 | 3,895 | 7,003 | 10,836 | +3.7% |
| amm | large reserves | 4,229 | 4,059 | 7,381 | 11,214 | +4.2% |
| lending | a day below the kink | 910 | 748 | 3,051 | 3,288 | +21.7% |
| lending | a week above the kink | 920 | 752 | 3,216 | 3,454 | +22.3% |

Against hand-tuned Pinocchio, Blood ties on the no-op and costs more everywhere else: 2 to 14% in most
rows and 22% in lending. Its programs are also larger, and they take longer to rebuild than Pinocchio's
or native Rust's. Against ordinary native Rust and Anchor it costs less in every row, from a fifth less
for a PDA, where the runtime's own price dominates, to many times less for a counter.

## Try it

On Linux x86-64, with [rustup](https://rustup.rs):

```sh
scripts/setup.sh                     # the pinned Blood and Solana compilers, into ~/.cache/blood-solana
cargo install --locked --path crates/cli
blood-solana init tally
cd tally
blood-solana test
```

To deploy to a validator on your own machine, call the programs there and compare the costs, run
`scripts/setup.sh --with-solana` and then `scripts/localnet.sh`.

| Command | What it does |
|---|---|
| `blood-solana init NAME` | Starts a workspace with the SDK and one program |
| `blood-solana build [PROGRAM]...` | Compiles to `build/PROGRAM.so` and checks it with the Solana loader |
| `blood-solana test [PROGRAM]...` | Runs Blood's tests, then every case in `cases.toml` in LiteSVM |
| `blood-solana benchmark [GROUP]...` | Measures every implementation in `bench/suite.toml` |
| `blood-solana benchmark --check` | Fails if a Blood program's compute units or size differ from the published results |
| `blood-solana verify PROGRAM` | Builds twice and compares bytes, or compares with a file you give |
| `blood-solana deploy PROGRAM --url URL` | Deploys with the Solana CLI, reads the program back and compares it. Refuses anything but a test network |

## Layout

- `sdk/`: the Blood SDK
- `crates/sbpf-build/`: Blood's LLVM IR to an sBPF v3 program
- `crates/cli/`: the command-line tool, test runner and benchmark runner
- `programs/blood/`: example programs, with `guards`, `declared` and `probe` as regression tests, and
  `declared_counter` and `declared_escrow` to compare declared accounts with hand-written checks
- `programs/blood/{escrow_app,amm_app,lending_app}/`: an escrow, a pool and a reserve that can be set up and used
  from start to finish, built on the programs above
- `programs/{pinocchio,native,anchor}/`: the same programs for comparison
- `baseline/`: one scalar Blood function inside a Pinocchio program, kept as a regression test
- `patches/`: a native sBPF target for the Blood compiler
- `docs/`: [architecture](docs/architecture.md), [proposals](docs/proposals.md) and [research notes](docs/research/)

## License

MIT. The compilers that `setup.sh` downloads have their own licenses.
