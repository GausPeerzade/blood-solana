# Contributing

Bug reports, corrections and changes are welcome. For a large change, please open an issue first, so that nobody writes something that cannot be
taken. Report a security problem in private: see [SECURITY.md](SECURITY.md).

## Set up

```sh
scripts/setup.sh                  # the pinned compilers. Add --with-solana for the checks on a validator, --with-rust for `benchmark` and `compare`
scripts/install.sh build/bin      # blood-solana and its helper, from this source
export PATH="$PWD/build/bin:$HOME/.cache/blood-solana/blood/bin:$PATH" BLOOD_TOOLCHAIN=local
```

`mkdir target` first if you work on `crates/vm`: `scripts/install.sh` then keeps what it compiled for the next time.

Also needed: rustup, clang 16 or later, Python 3, and for the clients Node 22.18 or later. [docs/architecture.md](docs/architecture.md) says how the parts
fit together.

## Check a change

| Changed | Run |
|---|---|
| Anything | `blood check` and `blood-solana test` |
| `sdk/` | also `scripts/refusals.py`, `cargo test --release`, `blood-solana compare` and `blood-solana benchmark --check` |
| `tools/` | also `(cd tools && blood check && blood test)`, `scripts/rebuilds.sh` and `scripts/reproduce.sh`: the pipeline must give the same bytes unless that is the point |
| `sdk/math.blood` or a formula | also `scripts/prove.py`, which needs Z3 4.15.3 in `Z3` or on the path |
| `escrow_app`, `amm_app`, `lending_app` | also `scripts/stories.sh`, `scripts/hostile.sh` and `scripts/clients.sh`. A new instruction needs its honest use in `scripts/hostile/worlds.py` |
| `starter` or `docs/guide.md` | also `scripts/guide.sh` |

CI runs all of these for every push to `main` and every pull request, apart from the parts that need a validator (`scripts/clients.sh all`, `scripts/guide.sh all`, `scripts/localnet.sh`). Say in the
pull request if you ran those.

## What a change needs

- **A test that fails without it.** For a program that is a case in its `cases.toml`. Expected numbers come from the specification, never from what the
  program answered. For programs that need arithmetic, `programs/blood/gen_cases.py` writes the file: change that, not its output.
- **Numbers that were measured.** No compute units, sizes or times in the documentation that a run did not print. If a program's cost or size changes, run
  `blood-solana benchmark` and commit `bench/results/`, and if its bytes change, `scripts/reproduce.sh --update`.
- **The same contract everywhere.** The versions of a benchmark program do the same checks in the same order. A change to one is a change to all.
- **No allocation on chain**, and no new `unsafe` reads outside `sdk/`. Every access to an account goes through a length that was checked.
- **Pinned versions.** Compilers by checksum in `scripts/setup.sh`, packages by exact version and lockfile.
- **Words that say what is so.** What was not tried is not "supported". [docs/verification.md](docs/verification.md) and the known limits in
  architecture.md are part of a change that affects them.

Small commits with one purpose are easier to review. By contributing you agree that your work is under the [MIT license](LICENSE).
