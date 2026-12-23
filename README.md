# Blood Solana

Solana programs written entirely in [Blood](https://github.com/anomalyco/blood): no Rust on chain, no
allocations, and compute costs close to hand-tuned [Pinocchio](https://github.com/anza-xyz/pinocchio).

**Status: pre-alpha.** It runs in LiteSVM only. Nothing here was deployed or audited. Do not use it with
real funds. [PROGRESS.md](PROGRESS.md) says what is finished and [ROADMAP.md](ROADMAP.md) what is not.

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

## Results

Compute units for one successful instruction, measured in LiteSVM 0.18.5 with the same accounts and the
same test cases for every implementation. All rows, sizes, memory and build times are in
[bench/results/RESULTS.md](bench/results/RESULTS.md), and the method and its limits in
[bench/README.md](bench/README.md).

<!-- results -->

Blood is far below native Rust and Anchor in every row. Against hand-tuned Pinocchio it ties on the
no-op and costs more everywhere else.

## Try it

On Linux x86-64, with [rustup](https://rustup.rs):

```sh
scripts/setup.sh                     # the pinned Blood and Solana compilers, into ~/.cache/blood-solana
cargo install --locked --path crates/cli
blood-solana init tally
cd tally
blood-solana test
```

| Command | What it does |
|---|---|
| `blood-solana init NAME` | Starts a workspace with the SDK and one program |
| `blood-solana build [PROGRAM]...` | Compiles to `build/PROGRAM.so` and checks it with the Solana loader |
| `blood-solana test [PROGRAM]...` | Runs Blood's tests, then every case in `cases.toml` in LiteSVM |
| `blood-solana benchmark [GROUP]...` | Measures every implementation in `bench/suite.toml` |
| `blood-solana verify PROGRAM` | Builds twice and compares bytes, or compares with a file you give |
| `blood-solana deploy PROGRAM --url URL` | Hands over to the Solana CLI; refuses anything but a test network. Not tried against a network yet |

## Layout

- `sdk/`: the Blood SDK
- `crates/sbpf-build/`: Blood's LLVM IR to an sBPF v3 program
- `crates/cli/`: the command-line tool, test runner and benchmark runner
- `programs/blood/`: example programs, with `guards` and `probe` as regression tests
- `programs/{pinocchio,native,anchor}/`: the same programs for comparison
- `baseline/`: one scalar Blood function inside a Pinocchio program, kept as a regression test
- `patches/`: a native sBPF target for the Blood compiler
- `docs/`: [architecture](docs/architecture.md), [proposals](docs/proposals.md) and [research notes](docs/research/)

## License

MIT. The compilers that `setup.sh` downloads have their own licenses.
