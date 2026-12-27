# Architecture

How Blood source becomes a Solana program, why it is done this way, and what each part must guarantee.
Everything here is built unless a heading says **proposed**. Evidence is in `research/`.

## The choice

Blood 0.0.19 has one release backend. It writes LLVM IR as text and hands it to clang. Solana's own
LLVM (Anza platform-tools) has an sBPF backend. So the question is only how to join the two.

| Option | What it gives | What it costs | Verdict |
|---|---|---|---|
| 1. A dedicated `sbpf` target in Blood, on its LLVM emitter | A thin entrypoint, no hosted runtime, traps and frame limits the compiler knows about | A compiler change of about 1,500 lines to carry or upstream | **Recommended.** Built as a local patch |
| 2. A freestanding IR export mode in Blood | The same IR, linked by our tool | Most of option 1, without its last step | Contained in option 1 |
| 3. Rewriting the IR Blood already emits | Works with the released compiler | Depends on one Blood version's text; must be re-checked for each release | **Default today** |
| 4. A direct sBPF backend | Control over instruction selection | A second backend for over 100 operations, without LLVM's optimizer | Not justified |

Options 1 and 3 are both built, and the counter and no-op of that time came out with identical code bytes from
each. That is the reason to start with 3 and move to 1: the programs stay as they are when the pipeline under them
changes. The SDK has since come to use small helpers of our linking step (`__bls_slot*`) that the patch does not have, so
programs that derive addresses or call others need those added to the patch first. It was not tried again since. Option 3 is the default because it runs on the compiler
everyone can download. `patches/blood-0.0.19-sbpf-target.patch` is option 1.

## Pipeline

```
programs/blood/NAME/*.blood + sdk/*.blood
  | blood build --release --target linux-arm64
LLVM IR shards for aarch64
  | tools/sbpf: retarget.blood, then merge.blood with runtime.blood
one module of sBPF IR, with what `entrypoint` reaches and nothing else
  | clang to bitcode, then ld.lld, link-time optimization, stopped at bitcode
one optimized module
  | clang -mcpu=v3, then ld.lld with libcalls.o and a linker script
NAME.so
  | elf.blood packs and checks, shorten.blood, then the Solana loader and verifier
build/NAME.so
```

**Why aarch64 as the source.** Its layout matches sBPF's for every type Blood has: 64-bit
little-endian, the same alignments. Only `i128` differs, and Blood has no such type.

**What `retarget.blood` changes.** Each rewrite is on a whole line or token that Blood's emitter writes.
Text inside string constants is never touched. What it does not recognise it leaves alone, and then
clang, the linker or the image check refuses it.

- Data layout, triple and host-only attributes; the stack-frame limit becomes 4096 bytes.
- A call of `sol_*` becomes a call of its murmur3 hash, which is how sBPF v3 calls syscalls. A name
  mainnet does not register is an error. A test compares the list with agave's.
- The C wrapper around an `@export` saves host thread state. On chain there is none, so its reads
  point at zeroes and the optimizer removes them. Of the `entrypoint`'s own, `merge.blood` takes only the call in it.
- `u64` and `i64` overflow checks use short sequences of our own. For multiplication LLVM would call a 128-bit
  helper, and for sums and differences it makes a number of each check before it tests it. Counting leading zeros, 40
  instructions, is one function that all share.
- A function that returns a `bool` promises, at its definition and at its calls, that the whole register is 0 or 1.
- A layout's `read` is always copied into its caller, where what is not used falls away. It is known by its body as well as its name, so an author's own function
  called `read` keeps its size.
- Two functions of the SDK get other bodies, because Blood has no way to say it. `builtin`, the end of every failure, is marked cold, which
  keeps failures off the usual way. `fits` hides its quotient, in which LLVM would see an overflow check and compute 128 bits.
- The high half of a `u64` product uses four 32-bit products inline, for the same reason.
- Comparing slices of more than 64 bytes uses `sol_memcmp_`. Blood's version is vector code that the
  sBPF backend cannot compile.
- `std.ffi.Ptr`'s null check is dropped, unless `--null-checks` is given. It cost 31 of the 60 units
  that the counter took then. Nothing the SDK reads is at address 0. LLVM is told that address 0 is readable, so a wrong
  pointer reads constants, or faults in a program that has none, and is not undefined behaviour.

**What `merge.blood` does.** Blood writes about 3 MB of IR for any program, nearly all of it parts of its library. The merge keeps
what the program reaches, in the order in which it does, under names made from that order. So the module does not depend on how Blood cut the
shards, and builds that got there in different ways give the same bytes. A line that it does not know is an error.

**What is linked in.** `runtime.blood` holds the traps, which log `blood trap: KIND` and abort, and the few
helpers the backend calls. Blood's own runtime is not linked. There is no allocator: a program that
allocates fails to build, with a message that says so.

**Why link in two steps.** LLD's own link-time output for v3 has a machine number that the loader
refuses. So it stops at bitcode and clang writes the object. `--no-undefined` matters: an undefined
symbol would otherwise become a call of the instruction itself.

**What LLVM is told.** `build.blood` turns off two passes of the backend, `-disable-machine-licm` and `-disable-machine-cse`. They
take a division for harmless and moved one out of its loop, past the check of its divisor. On sBPF a division by 0 ends the program. A case of
`programs/blood/probe` fails with them on. A program whose module is longer than 220 KiB, which makes a program of 10 KB or more, gets low limits for
copying functions into callers and is optimized for size. Below that a call costs too large a part of the whole.

**What is shortened.** Only the linker knows addresses, so every one is loaded with 16 bytes. `shorten.blood` turns those that fit into 8
bytes, all addresses of constants, and jumps to `exit` into `exit`. It changes no register and no order, and leaves
a program that calls through registers alone.

**What is left out.** The finished file is the ELF header, two program headers, the constants and the code. A program without
constants has one program header.
The linker's section headers and names go: the v3 loader ignores them (SIMD-0189) and rent is paid for
them. Tools that read sections, such as `llvm-objdump -d` and a loader with register tracing on, need them.
`sbpf.elf.with_sections` puts a minimal table back, and the benchmark's tracing uses it.

**Target version.** Only sBPF v3. Mainnet's active features refuse to deploy v0 to v2, by the feature
list that LiteSVM 0.18.5 carries (dated 2026-12-13).

## Building no more than needed

Four fifths of a build from nothing is Blood reading and checking the program and the SDK. The command saves that where it can, and all ways give
the same bytes (`scripts/reproduce.sh`):

| When | What happens |
|---|---|
| Nothing changed | `build/.NAME.made-from` has digests of the workspace's packages, the compilers, the options and the program. If all are the same, the program is kept |
| One program is wanted | Blood uses the store in `build/.blood`, where it left what it knows from the last time. It does that only when it makes an executable, so `as_clang.blood` stands in for clang and hands the IR over |
| Several are | `together.blood` has Blood compile all as one library, from a copy of the workspace in which each `entrypoint` has a name of its own. The merge takes each program out of it. The SDK is read once |
| `verify`, or something is unusual | Each program from nothing, in a store of its own |

- **What counts as changed:** anything in any package of the workspace. Blood lets a program use a package that it does not name, so the command
  cannot tell which ones matter. If the module is the same after all, the linker is not run again.
- **A change during a build:** the files are read again afterwards. If one was written since, nothing is noted, and the program is built again next time.
- **When a quick way fails,** because another build took the store, it is damaged, or a program is written in an unusual way, the command builds from nothing. An error
  is always that of such a build or names your own files.
- `scripts/rebuilds.sh` tries to get something stale or wrong out of all this.

## The tools

The command is Blood, and what must be Solana's own code is one small Rust program beside it.

| Part | Language | What it does |
|---|---|---|
| `tools/sbpf` | Blood | The pipeline above. No dependencies, because it decides what goes on chain |
| `tools/cli` | Blood | `blood-solana`: programs, `cases.toml`, addresses, expectations, reports, benchmarks, deployment |
| `tools/idl`, `tools/localnet` | Blood | The IDL of a program; the client that `scripts/localnet.sh` uses |
| `crates/vm` | Rust | `blood-solana-vm`: LiteSVM, agave's loader and verifier, register traces |

**Why a helper process and not a library.** Blood can call a C interface, so the helper could have been linked in.
As a process it cannot damage the command's memory, starts only when a command needs it, runs cases on all processors
without the command knowing threads, and needs no linker settings for each system. It answers many requests, so a run pays
for one start. The price is a second file to install, and accounts copied through a pipe. The two speak a small binary format
(`tools/cli/vm.blood`, `crates/vm/src/wire.rs`) with a version, so that two that do not match say so.

**What stays Rust.** The VM and the loader are the point of a test: a copy in Blood would test the copy. The helper knows
nothing of test files. It gets accounts, an instruction and a clock, and says what happened.

**A VM for each case.** LiteSVM compiles seven programs for a new VM, which takes about 10 ms. A case takes about 0.1 ms. So the helper
makes one VM, loads each program once, and gives every case a copy. The payer's lamports are put into its account instead of
sent, and since nobody else could send a transaction, the VM checks no signatures. The helper checks that there is a key for each signer.

**Installing it.** 333 crates are compiled for it: Solana's VM, and every curve and hash that a syscall offers. `scripts/install.sh` builds it for size and
removes what the build leaves, 550 MB, unless there is a `target` folder or `CARGO_TARGET_DIR`. The crates' sources stay where cargo keeps them.

**Keys.** The command derives addresses and makes the keys that names in `cases.toml` stand for with Blood's own SHA-256 and
ed25519, which are new and unaudited. A file of answers from Solana's code checks them (`crates/vm/examples/vectors.rs`). No real
key goes near them: `deploy` runs the Solana CLI.

**The SDK inside the command.** `init` writes the SDK into a new workspace. Blood cannot read a file into a constant, so
`scripts/embed.sh` writes the files as Blood source before the build, and `scripts/install.sh` runs it.

[bench/tools/RESULTS.md](../bench/tools/RESULTS.md) compares this with the Rust tool it replaced.

## SDK

An account is one pointer to the header the loader wrote. Nothing is parsed, copied or allocated.

- **Entry.** `r1` is the input and `r2` is the instruction data (SIMD-0321). The accounts are read from
  the pointer table after the program's address (SIMD-0449). An earlier version walked the accounts by
  adding up their lengths. A review found that resizing one account then made an attacker's bytes read
  as the next account, signature flag included. `programs/blood/guards` repeats that attack.
- **Fixed places.** Seeds, CPI records and call data live at fixed addresses in the first 8 KiB of the
  heap. A counter there moves with every start and addition. `Seeds` and `Invoke` remember where it stood,
  so one that a newer one, or a clone, has overwritten traps. The SDK reaches these places by offset from
  one pointer (`__bls_slot*` in `runtime.blood`), so that LLVM can tell them apart. It then keeps the start in
  one register and removes the checks it can prove.
- **Constant instructions.** For the calls that the SDK itself makes, the record that `sol_invoke_signed_c` reads is a constant of the
  program: which program, how many accounts, how much data, and the fixed places of both (`__bls_instruction`). So is the
  record of signer seeds. The program's address in it is the known one, which the account was compared with before. Only `Invoke`, for
  other programs, writes a record. A call cost 11 to 14 units less with that when it was added.
- **Known addresses.** `Seeds.require` has the runtime derive the address, 1,500 units.
  `Seeds.require_owned_or_signed` hashes the seeds, about 145, and does not learn whether the address is on
  the curve. That is enough only for an account this program owns, or signs for later in the same
  instruction. For a deposit to a system account it is not: the lamports could be lost. The vault program
  uses one for each direction, and its cases try an address on the curve.
- **Effects.** `Vm`, `Log`, `Pda`, `Cpi`, `Sysvar` and `Output` are Blood services. A function's `needs`
  says which of them it can reach, so a function without `Cpi` cannot call another program. They are
  resolved at compile time and cost no units.
- **Errors.** `fails { ProgramError }` in Blood, the runtime's status codes outside.
- **Bounds.** `Data` checks every access against the account's length. With `data_exact` the length is a
  constant and checks at constant offsets disappear.
- **Money.** `mul_div` keeps the full 128-bit product and says which way it rounds. `mul_div_by` does the same for a
  constant divisor, for less.

### Declared accounts

`@derive(solana.Check)` on a struct writes `T.load(context, data)`: it takes the accounts and data that the
fields name, runs the checks that the attributes name, and gives the struct. On an enum it dispatches on
the first data byte. `@derive(solana.Layout)` describes the data of an account, so that checks can name a
stored field, as in `address: "escrow.maker"`. `sdk/check.blood` lists every check, its error and the fixed
order.

- **How.** Both are ordinary Blood derivers that run in the compiler and emit calls of the public SDK. A
  trait's function cannot have effects in Blood, so each writes a free function (`T.load`, `T.read`,
  `T.write`) next to its trait. The deriver of an enum writes the checks of each struct again, because it
  cannot name a function that another derive wrote.
- **Cost.** `declared_counter` and `declared_escrow` are `counter` and `escrow` with declarations, and run the
  same cases. The counter takes 26 units and 416 bytes both ways. The escrow takes 3,621 units against 3,614 and
  3,656 bytes against 3,624, and also checks six `writable` flags. The enum disappears: the optimizer jumps from
  the tag to the code of its variant.
- **What can still cost.** A `seeds` without `bump` searches, at 1,500 units a try. With `bump`, a `State` takes about
  145 units, because this program owns it, and any other account 1,500. `of` naming another account
  than the last one with `seeds` builds the seeds twice. A field that is not used costs nothing, but its
  checks run.
- **Refusals.** What contradicts itself or cannot be trusted stops the build: bytes of an account whose owner
  is not checked, or is chosen by the caller; a chosen bump for an account that is created; a name that is no
  field; an attribute where nothing reads it. `scripts/refusals.py` holds one wrong declaration for each.
- **Kinds of accounts.** A layout's `kind` is its first field. All layouts that one derive sees must differ in
  size or `kind`, or it is refused, so an enum of all instructions covers a program. Two enums, a hand-written
  check, or a plain `Account` with `owner` and `len` are not compared with the rest.
- **Two derives in one.** A Blood deriver is shown the attributes of one trait. So `Check` is `Checked`, which writes the
  code, and `Distinct`, which sees `@solana.Layout` and only refuses. `Layout` is `Record` and `Unchecked` in the same
  way. An attribute on a struct that derives neither is still ignored in silence, because no deriver runs.
- **Tests.** `programs/blood/declared` has one case for each check that fails when only that check is removed.

`T.describe()` gives the same declaration to tools as JSON. It runs on the host only: nothing on chain calls
it, so it is not in the image. A program shows its own as `pub fn describe() -> str` in its namespace. To
read it, a tool needs a small hosted Blood program that depends on the package and prints
`NAME.describe()`, in a workspace that holds copies of both (Blood refuses symbolic links).

```
{ "docs"?: [str], "instructions": [ {
    "name": "take",                      snake case, from the variant, or from a struct used alone
    "discriminator": [1],                the first data byte; empty for a struct used alone
    "docs"?: [str],                      the struct's comment, or the variant's when it has no struct
    "accounts": [ {
        "name", "docs"?, "writable": bool, "signer": bool,
        "address"?: base58,              a constant address
        "pda"?: { "seeds": [ SEED ] },   without the bump
        "relations"?: [name],            as in Anchor: these accounts store this one's address under its name
        "checks": {                      everything declared, for tools that want more than Anchor's format has
            "kind": "account" | "state" | "token_account" | "mint" | "program",
            "type"?: layout name, "init"?: true, "exclusive"?: true, "len"?: int, "distinct"?: [name],
            "program"?, "owner"?, "address"?, "mint"?, "authority"?, "bump"?: the text as declared
        } } ],
    "args": [ { "name", "type": "u8" | "u16" | "u32" | "u64" | "i64" | "pubkey" } ],
    "types": [ { "name", "docs"?, "fields": [ { "name", "type" } ] } ]   layouts of its state accounts
} ] }

SEED = { "kind": "const", "value": [bytes] }
     | { "kind": "account", "path": "maker" }
     | { "kind": "account", "path": "escrow.maker", "account": "Escrow" }     or "account": "TokenAccount"
     | { "kind": "arg", "path": "id" }
     | { "kind": "program" }                                                  this program's address
     | { "kind": "bytes", "path": "other", "offset": 8, "len": 32 }           bytes of a plain account
```

Names, flags, `address`, `relations` and the first four kinds of seed are written as an Anchor IDL writes
them. The last two kinds have no Anchor form: leave out the `pda` there. The same layout can appear under
several instructions.

### IDL and clients

`blood-solana idl` (`tools/idl`) does what the last paragraphs describe, and converts the answer to an Anchor IDL, specification 0.1.0. It
copies the program and the packages it needs to a temporary workspace, because only the compiler knows what the derives
wrote. `idl.generate(root, program, address)` is the library, and `idl` the command.

- **Discriminators.** An instruction's is its tag, one byte, and nothing for a struct used alone. An account's is the
  `kind` of its layout, which is then no field of the type. A layout without `kind` has an empty one. Anchor's 8
  bytes appear nowhere, and readers of specification 0.1.0 do not expect them.
- **Errors.** `u32` constants named `ERROR_..` in the program's namespace, with their comments as messages. The errors
  that the runtime names are not listed.
- **Left out:** `checks`, apart from what `address`, `relations` and `pda` say. A PDA with a seed of kind `program` or `bytes`.
  Comments on data and on the fields of a layout, which the description does not hold.
- **No address.** Without `--address` the IDL's address is empty, which no client accepts, and not a placeholder that
  could be called by mistake.

`clients/generate.ts` has Codama render the client. It adds one fact that the IDL cannot hold: an account has exactly the
length of its layout, so `identify..Account` checks that and the kind. `decode..` and `fetch..` check neither, as in every
Codama client. Codama derives no address from stored fields, such as `pool.mint_a`: pass that account, or find it with the client's
`find..Pda`, which exists when some instruction names the address by accounts and arguments alone.

The IDLs in `clients/idl/` are committed, so a change of an interface shows in review. The clients are not: they are about 10,000
lines that follow from the IDLs and the lockfile. `scripts/clients.sh check` fails when an IDL is not what its program says
today, and generates the clients anew each time, so neither can be stale.

### What the SDK does not do for you

- Hand-written checks do not know which kind of account they are given. Give each `Layout` a `kind`, or store and
  check a tag, when a program has several kinds of the same length.
- `authority` on a `TokenAccount` compares its owner and nothing else. Someone else can have a right to it: a
  delegate, who may move tokens, or a close authority, who may close it while it is empty. When an account is
  handed to a new owner the token program ends the delegate's right and keeps the close authority's. `exclusive`
  requires that there is neither. An account the program created with the SDK has none, and gets none unless the
  program signs for it.
- It accepts one account listed twice. Use `distinct`, or `require_distinct`, where two writes must not meet.
- Anyone can create an account that your program owns, of any length and full of zeroes. Give each layout a `kind`, which is never 0, or
  check the account's address.
- Creating an account signs with seeds, and does not check that the account is at the address they give. Declared accounts must have `seeds`; code that is written out has to call `Seeds.require_found`.
- It cannot check that `require_owned_or_signed` is used where it is safe.
- A bump from instruction data may be one of several valid ones. Store the one `find` gave.
- It needs the features above, which mainnet has. On a cluster without the pointer table a program
  faults on its first account.

## From benchmark to application

`escrow`, `amm` and `lending` measure one instruction each, on state that the test runner writes. Three more
programs add the instructions that create and end that state, dispatch on one byte, and declare every account:

| Program | Instructions | Taken from the benchmark program | Left out |
|---|---|---|---|
| `escrow_app` | make, take, cancel | `declared_escrow.settle`, which moves the money and closes the accounts | Several escrows for one maker |
| `amm_app` | create, add liquidity, swap, remove liquidity | `amm.swap_output`, the price | Fees for others than the holders of shares, closing a pool |
| `lending_app` | create market, refresh price, open and close position, deposit, withdraw, add and remove collateral, borrow, repay, liquidate | `lending.borrow_rate`, the rate | Fees for others than the lenders, several collaterals for a loan, closing a market, other oracles than Pyth |

None of them supports Token-2022. The package of a benchmark program is used as a library, and its own
entrypoint is not emitted, because nothing the application's `main` reaches calls it.

What the instructions of `lending_app` cost in LiteSVM, calls of the token and system programs included. The market is in use,
a day after interest was last added, unless there is none to add:

| Instruction | CU | Instruction | CU |
|---|---:|---|---:|
| create market | 19,627 | add collateral | 1,592 |
| refresh price | 498 | remove collateral | 2,477 |
| open position | 4,511 | borrow | 2,758 |
| deposit | 2,718 | repay | 2,519 |
| withdraw | 2,626 | liquidate | 3,962 |
| | | close position | 107 |

Creating an account searches for its address, so those two depend on the keys. There is no such program in Pinocchio to
compare with, so these are not benchmarks; the program is 34,280 bytes.

What they do about hostile input, each with a case that fails without it:

- **An address that was sent lamports first** is topped up, allocated and assigned, not refused.
- **Initializing twice** fails with `AccountAlreadyInitialized`, for every account that is created.
- **Look-alikes.** The state stores the addresses of its vaults and mint of shares. An account of the same mint
  and owner at another address is refused; in an escrow it would strand what the real vault holds.
- **Terms that change under way.** The taker of an escrow gives the least to get and the most to pay, because a
  maker can cancel and make it again at another price. Withdrawals and swaps have limits too. A deposit says the most and
  the least to pay of each token, and so accepts a range of prices: a stranger can always deposit or swap just before it.
- **Rounding** goes against the caller: deposits pay up, and withdrawals, shares and swaps get down. An
  output that rounds to 0 is refused. A withdrawal that rounds to 0 on one side only is not, or a deposit with
  a tiny amount of one token could never be taken back.
- **Tokens sent to a pool's vaults** to make later deposits round to nothing: 1,000 shares belong to nobody,
  so nearly all of it would go to them. Sent before anyone has a share, they set no price: the first
  deposit pays what it offers, for `sqrt(a * b) - 1,000` shares, and what was there becomes the pool's.
- **Numbers that would stop a pool for good.** A deposit is refused when the shares would no longer fit in 64 bits.
- **Tokens sent to a market's vaults** change nothing: a market counts its own cash. A deposit takes only what its whole
  shares cost, so rounding never costs a lender more than one unit.
- **Interest asked for every second.** A loan is a number of shares of one index, so its amount is never rounded and
  stored again. Only the index is, by at most two parts in 1e12 each time. Adding to the amount each time, as `lending`
  does, was 0.36% an hour on 1,000,000 units for whoever wanted to do it.
- **Numbers that would stop a market for good.** No market owes its lenders more than 2^63 units: a deposit beyond that is
  refused, and interest stops there, or where the index no longer fits. Everyone can still repay and leave.
- **A price that is too old** stops loans, liquidations, taking out collateral while something is owed, and, while anyone owes,
  withdrawals. Loans can still be repaid. After a week without any price, withdrawals go by the last one, or a feed that ended would lock
  the lenders in.
- **Prices that the caller picks.** Anyone can hand over any price that Pyth ever signed. `sdk/pyth.blood` takes only accounts of
  Pyth's receiver program, verified in full. The market takes only its two feeds, only when Pyth is certain enough, and never an
  older pair than it has. The two must be of the same second, or two real prices could make one that never was. Within `price_lasts` seconds a borrower can still use the last price that someone brought, though a newer one exists.
- **A market with the wrong feeds.** Nothing on the chain says which feed belongs to a mint, so whoever uses a market has to check.
- **A loan that its collateral no longer pays for** can only be liquidated whole: whoever does it pays for all the collateral, and
  the rest of the debt goes off the books in the same instruction.
- **Leaving before the losses show.** After a crash many loans are worth less than what is owed, and by the books each still counts in full. A
  market therefore keeps the sums of its loans in 639 groups, by debt for each unit of collateral, as a tree in one account of 10,240
  bytes. From at most two walks of ten steps it knows what is lost in all bad loans together, and a withdrawal bears its part, whether anyone has
  liquidated them or not. The sum is exact but for the group in which losses start, where up to a 32nd of the group's debt may not be seen. A
  deposit is refused while such losses are above a 1,000th of the supply. When it was added it cost 350 to 520 units for each
  instruction that uses it. It also costs 0.072 SOL of rent that nobody gets back.

## Checks on every build

1. clang and the linker must say nothing. clang reports an oversized stack frame and still exits 0.
2. `elf.blood`: ELF header, v3 flag, segments, entry point, no writable data, every syscall known, every
   call to a real instruction, largest frame at most 4096 bytes.
3. agave 4.3's own loader and verifier, with mainnet's features, in the mode used for new deployments.

`blood-solana verify` builds twice and compares bytes. Two builds of the same source with the pinned
tools were identical in every comparison made, also from another folder. `scripts/reproduce.sh` compares every program
with the sums in `programs/blood/SHA256SUMS`.

## Tests

`cases.toml` holds one instruction per case, its accounts, and what must be true afterwards. Every
implementation of a program runs the same file. Where an answer needs arithmetic, `gen_cases.py`
computes it from the specification with Python's unbounded integers, never from a program's output. For
the three applications it also writes stories: long random uses in which each case starts from what the one
before it must have left, while the script checks that nothing is made, lost or taken from someone else.
Blood's own `test` blocks check pure functions with random inputs. `programs/blood/guards` holds misuse
and hostile accounts, and `probe` the operations the pipeline must translate.

`scripts/stories.sh` makes new stories, and `scripts/hostile.sh` swaps in accounts that an attacker would.
`blood-solana compare` runs random instructions on every implementation, `scripts/prove.py` proves claims about the money
formulas, and a test compares the offsets in `sdk/abi.blood` with Solana's own code. [verification.md](verification.md) says what each
shows and what it does not.

`scripts/localnet.sh` deploys through the real loader to a validator on this machine, with mainnet's
active features, calls the programs whose accounts a client can create, and requires the same results and
compute units as LiteSVM. `scripts/clients.sh` does the same for `escrow_app`, `amm_app` and `lending_app`, from their first
instruction to their last, on accounts that only their own instructions made.

## Known limits

- Pyth's prices were tested with accounts that the tests made: one in the bytes that Pyth's own Rust library writes, and on a local
  validator from a program that stands in for Pyth's (`programs/blood/fake_pyth`). `scripts/devnet.sh` was rehearsed with Pyth's own programs, built from
  their source, and test signatures. Never with an account of a public network.
- "Verified in full" is what Pyth's programs call it. In their source of December 2026 that is more than half of the guardians, 10 of 19, and not
  two thirds.
- Tested in LiteSVM 0.18.5 and on a local Solana 4.3.2 validator, on Linux x86-64. On macOS only building and LiteSVM were tried, last on December 23, 2026. Never on a public
  network, and not audited.
- One Blood version. The rewrite refuses IR with another data layout or triple, but a new release could
  change the text in ways it does not see. The tests are what would catch that.
- Blood's ownership checker is not a security boundary, by its own documentation.
- Traps log the kind of failure and not the source line.
- `std.simd` and the `std` functions built on it do not compile for sBPF, apart from slice comparison.
- The SDK has no Token-2022, Associated Token Account or Metaplex support.
