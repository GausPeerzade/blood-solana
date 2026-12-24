# Lighter, smaller and faster: before and after

The goal was 50% lighter, 50% smaller and 50% faster, with every feature, check and test kept. This says what was reached and what was not. "Before" is
commit `aa5e672`, "after" is the version that this file came with. Both were measured on 2026-12-24 with `measure.py` on the same machine, each in a new clone with an empty home folder.
All numbers are in `before.json` and `after.json`.

**In short.** Setup, rebuilds, and builds and tests of many programs reached 50%, most of them by far. Installing the tools, memory, the size of the programs and what
they cost on chain did not, and the last cannot: most of it is Solana's own price. The first test of a new project takes as long as before, and a project's folder grew.

## Weight

| | Before | After | Change | 50%? |
|---|--:|--:|--:|---|
| Setup: download | 658 MB | 236 MB | -64% | yes |
| Setup: on disk | 1,972 MB | 479 MB | -76% | yes |
| Installing the tools: crates downloaded | 33 MB | 33 MB | 0% | no |
| Installing the tools: left on disk, crates included | 1,106 MB | 342 MB | -69% | yes |
| The two installed programs | 10.6 MB | 8.7 MB | -18% | no |
| A project, with what builds and tests leave in it | 37 MB | 72 MB | +94% | no |
| The repository, without its history | 7.9 MB | 8.1 MB | +2% | no |
| All programs for the chain, without `probe` | 166,504 bytes | 118,608 bytes | -29% | no |

- **Setup** downloads the first quarter of Solana's compiler release, because that has LLVM's clang and lld, and nothing else of it is used for building. Its SHA-256 is pinned like the whole one's. The
  rest is Rust for Solana, which only `benchmark` and `compare` need: `scripts/setup.sh --with-rust` gets all of it, and is as heavy as before.
- **The installed programs** are smaller by the helper, which is built for size. Most of it is LiteSVM and Solana's runtime. The command itself grew by 8%, for the code that decides what to build.
- **A project** got heavier: the store that makes a build after an edit quick is Blood's own, and holds two sets of answers, one for tests and one for programs. `rm -r build` empties it.
- **Programs** were made smaller one by one, from 9% (`pda`) to 43% (`lending_app`). `probe`, which only tests the pipeline, is left out because it got two more tests.

## Time

| | Before | After | Change | 50%? |
|---|--:|--:|--:|---|
| Setup, download included | 108.60 s | 29.37 s | -73% | yes |
| Installing the tools | 115.23 s | 79.46 s | -31% | no |
| New project: first test | 5.58 s | 5.58 s | 0% | no |
| New project: build after an edit | 2.27 s | 861 ms | -62% | yes |
| New project: test after an edit | 2.95 s | 1.48 s | -49.8% | no |
| New project: build, nothing changed | 2.27 s | 14 ms | -99.4% | yes |
| New project: test, nothing changed | 2.40 s | 38 ms | -98% | yes |
| New project: `verify` | 4.35 s | 2.20 s | -49.4% | no |
| `lending_app`, the largest: build after an edit | 3.39 s | 1.88 s | -45% | no |
| `lending_app`: test after an edit | 4.23 s | 2.71 s | -36% | no |
| All 22 programs: build from nothing | 18.92 s | 5.00 s | -74% | yes |
| All 22: build after an edit of one | 19.00 s | 2.67 s | -86% | yes |
| All 22: build, nothing changed | 19.88 s | 23 ms | -99.9% | yes |
| All 22: test, nothing changed | 20.53 s | 394 ms | -98% | yes |

Medians. An edit adds a line that changes what the program does.

- **What limits the rest is Blood's own check** of the program and the SDK. From nothing it takes 1 to 1.5 seconds a program and is one step, so the first build and test of a project are what they were.
  With several programs it is done once for all, and after an edit Blood repeats only a part.
- **`lending_app`** takes longer after an edit because the linker optimizes all of it again.
- **Installing** is mostly compiling Solana's VM, 333 crates that cannot be left out without testing against something else.
- A cost that is not in the table: building from nothing is still what `verify` does, twice, but now at the same time.

## Memory

| | Before | After | Change | 50%? |
|---|--:|--:|--:|---|
| Installing the tools (largest process) | 638 MB | 539 MB | -16% | no |
| New project: first test | 456 MB | 455 MB | 0% | no |
| New project: build after an edit | 283 MB | 256 MB | -9% | no |
| New project: test after an edit | 280 MB | 251 MB | -10% | no |
| New project: build, nothing changed | 279 MB | 32 MB | -89% | yes |
| New project: test, nothing changed | 282 MB | 32 MB | -89% | yes |
| New project: `verify` | 282 MB | 496 MB | +75% | no |
| `lending_app`, the largest: build after an edit | 311 MB | 262 MB | -16% | no |
| `lending_app`: test after an edit | 326 MB | 260 MB | -20% | no |
| All 22 programs: build from nothing | 595 MB | 377 MB | -37% | no |
| All 22: build after an edit of one | 592 MB | 357 MB | -40% | no |
| All 22: build, nothing changed | 621 MB | 32 MB | -95% | yes |
| All 22: test, nothing changed | 659 MB | 132 MB | -80% | yes |

The most that the processes of a command had at once, looked at every 20 ms. For installing it is the largest process alone. Compiling one program needs what Blood needs, about 250 MB. `verify` takes more
than before, because it builds twice at the same time.

## On chain

[../results/RESULTS.md](../results/RESULTS.md) has every benchmark. Over all their successful cases, without the one that repeats a sum a thousand times, Blood's programs

- run **25% fewer instructions of their own** (4,243 before, 3,176 after), from 7% for the counter to 34% in lending,
- and cost **4% fewer units** (25,832 before, 24,765 after), because the rest is what Solana charges for calls, hashes and addresses, the same for every language.

The programs above 10 KB share more code since. They are smaller by 10 to 43%, and cost about the same: over the cases in their tests, `amm_app` and `lending_app` 1% less, `escrow_app` and `declared` 0.4% more, and
`guards` 11% more. Single instructions moved by up to 194 units in either direction, and by 677 in one test of `guards`, which passes 32 accounts to a call.

## That nothing was lost

- No command, option, platform, test or check was removed. `benchmark` and `compare` need one more option at setup.
- Every way to build a program gives the same bytes: `scripts/reproduce.sh`, in CI. `scripts/rebuilds.sh` tries to get a stale or a wrong program out of the quick ways.
- 1,810 cases on chain (1,804 before), 93 wrong declarations that must be refused, random instructions against the other implementations, random uses against a model, hostile accounts, and the proofs of the formulas all pass.
- Old and new programs gave the same answers to over 150,000 random instructions, but for one mistake that every version had until now: LLVM moved a division out of a loop, in front of the check of its divisor, and the program
  aborted. That is fixed.
- Four reviewers who had not written it looked for mistakes in three rounds. [PROGRESS.md](../../PROGRESS.md) lists what they found.

## How it was measured

Intel Xeon at 2.10 GHz, 4 processors, 15 GB, Linux, a virtual machine. Differences of a few percent mean nothing: the same version differed by up to 16% between two runs. macOS was not measured.

```sh
git clone . /somewhere/new
bench/weight/measure.py /somewhere/new /somewhere/empty >after.json
```
