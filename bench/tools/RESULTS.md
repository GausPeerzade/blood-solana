# The tools in Blood, compared with the Rust ones they replaced

The command `blood-solana` and its build pipeline were Rust until 2026-12-23. This compares the last Rust version
(commit `d301dce`) with the Blood one (commit `b1271d3`). It is about the tools only. The programs they make
are the same, byte for byte, so nothing here changes a compute unit or a byte on chain.

**This is history.** Builds work in another way since 2026-12-24 and are several times faster: [../weight/README.md](../weight/README.md) has the numbers of today.

**In short.** Building all programs takes 14 s and not 33 to 37 s, and testing them 16 s and not 36 s. That is in a checkout
where `blood test` has run, as it usually has. A fresh checkout suits Rust better: 27 s, against 12 s for Blood, in the separate runs of the second table. Why Blood
took 12 s there and 14 s in the first was not looked into. Almost all of the difference comes from doing the work in a
better order, which Rust could have done too. The language itself made no measurable difference to speed.
The command alone is a fifth of the size, but it needs a Rust helper beside it, so an installation is 6.5% **larger**, takes 20%
**longer** to compile, and has about half as much code again.

## Time and memory

Medians. The command has gained `idl` and more checks since these were taken, and is about 13% larger for it. Both versions ran every job in the same checkout of 19 programs, in the order Rust, Blood, Rust, Blood, so each has two columns.

| Job | Rust | Blood | Rust, peak memory | Blood, peak memory |
|---|---:|---:|---:|---:|
| start (`help`) | 1.5 / 1.7 ms | 1.4 / 1.3 ms | 3.6 / 3.5 MB | 3.1 / 3.0 MB |
| `build counter` | 1.27 / 1.37 s | 0.87 / 0.91 s | 289 / 289 MB | 153 / 154 MB |
| `build lending` | 1.30 / 1.66 s | 1.00 / 1.00 s | 296 / 305 MB | 169 / 170 MB |
| `build`, all 19 | 32.7 / 37.4 s | 14.4 / 14.4 s | 414 / 416 MB | 298 / 308 MB |
| `test counter` | 1.42 / 1.33 s | 0.95 / 0.93 s | 288 / 289 MB | 154 / 154 MB |
| `test lending` | 1.56 / 1.62 s | 1.15 / 1.11 s | 295 / 306 MB | 169 / 170 MB |
| `test`, all 19 (917 cases) | 36.8 / 35.7 s | 16.2 / 15.7 s | 412 / 404 MB | 303 / 312 MB |
| `verify counter` | 3.07 / 2.65 s | 1.95 / 1.82 s | 290 / 289 MB | 154 / 153 MB |

Peak memory is that of the largest single process, which is always a compiler. Blood builds several programs at once, so **all its
processes together can use more than Rust's did**. That total was not measured.

`benchmark --check`, three runs each in turn: Rust 6.9 s, Blood 4.5 s.

### Where the difference comes from

Building all 19 programs, median of three:

| | Time |
|---|---:|
| Rust, in a checkout where `blood test` has run (as above) | 32.7 / 37.4 s |
| Rust, in a checkout where it has not | 26.7 s |
| Blood, one program after another | 24.9 s |
| Blood, as it is | 12.3 s |

- **A compiler store for each build.** `blood` keeps a store in the workspace. After `blood test` it holds the tests too, and a
  release build from it takes longer and twice the memory. The Blood tool gives each build a store of its own.
- **Several programs at once.** The Rust tool built them one after another, and one build does not fill four processors.
- **The language.** What is left is 26.7 s against 24.9 s, and that includes one more change of order: a small file that was compiled
  alone now compiles beside others.

### The tool without the compilers

Most of a build is Blood, clang and the linker. With those replaced by a program that hands back recorded files (`replay.c`), what is
left is the tool, its helper and the start of all those processes. 50 runs each:

| Job | Rust | Blood | Rust, CPU | Blood, CPU |
|---|---:|---:|---:|---:|
| `build counter` | 58 / 56 ms | 32 / 33 ms | 79 / 76 ms | 55 / 56 ms |
| `build lending` | 72 / 59 ms | 31 / 31 ms | 95 / 79 ms | 55 / 53 ms |
| `test counter` | 114 / 96 ms | 70 / 66 ms | 219 / 194 ms | 176 / 167 ms |
| `test lending` | 166 / 151 ms | 114 / 116 ms | 401 / 376 ms | 359 / 357 ms |
| `verify counter` | 121 / 118 ms | 58 / 59 ms | 163 / 157 ms | 102 / 104 ms |

The tool's own memory in a build is 6.0 MB in Rust and 5.5 to 5.8 MB in Blood. In a test the largest process is the one with the VM: 40 to 45 MB in both.

Nearly all of the difference is one step, the rewrite of the compiler's output for sBPF. Alone, on the 2.8 MB of `lending`, best of 101 in three runs:

| | Time |
|---|---:|
| Rust, as it was: several passes, a new string for each line | 26 ms |
| Rust, with the new algorithm | 2.5 ms |
| Blood, with the new algorithm: one pass that copies unchanged stretches whole | 2.1 ms |

So this is a gain of the algorithm. Reading and packing the finished program takes 1 to 3 µs in both. Runs disagreed about which is faster.

## Size

| Bytes | As built | Stripped |
|---|---:|---:|
| Rust: `blood-solana` | 9,599,784 | 8,232,056 |
| Blood: `blood-solana` | 1,918,752 | 1,918,744 |
| Rust helper: `blood-solana-vm` | 8,306,224 | 7,182,240 |
| **Now, both** | **10,224,976** | **9,100,984** |

Larger by 6.5%, or 10.6% stripped. Most of either is LiteSVM and Solana's runtime, which the tests need. A build does not start the helper
until it checks the finished program with Solana's loader.

## Compiling the tools

From nothing, with the sources of the dependencies on disk. Median of three:

| | Time | CPU |
|---|---:|---:|
| Rust: `blood-solana` | 87 s | 309 s |
| Rust helper | 88 s | 294 s |
| Blood: `blood-solana` | 17 s | 57 s |
| **Now, both** | **104 s** | **350 s** |

The helper's dependencies are the slow part, so removing the rest from Rust saved nothing there. After a change to the command itself
only the Blood part has to be compiled again.

## Code and dependencies

Lines without blank ones and comments. Generated files are not counted.

| | Code | Tests |
|---|---:|---:|
| Rust: pipeline and command | 2,077 | 262 |
| Blood: pipeline and command | 2,790 | 396 |
| Rust helper | 331 | 44 |
| Scripts that embed the SDK and install | 49 | |
| **Now** | **3,170** | **440** |

More code, for three reasons: the two processes need a protocol, the reports of mistakes in `cases.toml` came with Rust's `serde` and are
written out here, and the addresses are derived here. The small client of `scripts/localnet.sh` is left out: the Rust one (353 lines)
also ran steps that `scripts/clients.sh` has now, so its 298 lines in Blood are not the same work.

| Packages from others | Before | Now |
|---|---:|---:|
| The pipeline, which decides what goes on chain | 0 | 0 |
| Everything, from `Cargo.lock` and `tools/package.lock` | 370 | 365 from crates.io, and Blood's own `toml` |

## What got worse

- An installation is two files, and larger.
- Compiling the tools from nothing takes longer, and needs both languages.
- There is more code, and a step that writes the SDK as Blood source, because Blood cannot read a file into a constant.
- Seven kinds of broken TOML (such as a string without an end) are reported in the words of Blood's `toml` package. Mistakes in valid TOML are reported as before.
- Addresses and test keys use Blood's own cryptography, which is new and unaudited. `crates/vm/examples/vectors.rs` checks it against
  Solana's. Real keys are left to the Solana CLI.

## How it was measured

Intel Xeon at 2.10 GHz, 4 processors, 15 GB, Linux, a virtual machine; Blood 0.0.19, Rust 1.97.1, clang 18.1.3. The load just before the
four rounds was 1.7, 2.6, 4.3 and 1.9; part of it is the round before. The machine was shared, so differences of a few percent mean nothing.
macOS was not measured.

```sh
bench/tools/measure.py path/to/blood-solana      # the first and third tables
```

The first table is 200 runs of `help`, 15 of a build of one program, 7 of a test or `verify`, 5 of the full build and 3 of the full test, each
after one that does not count. The other figures were made by hand: `cargo build --release` with an empty target folder,
`blood build --release` with an empty cache and store, and a small loop around the rewriting step of each version.
