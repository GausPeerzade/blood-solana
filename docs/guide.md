# Your first program

From nothing to a program that a TypeScript client calls on a validator on your machine. `scripts/guide.sh` does the same, except for the
installation and `npm install`, and was run on Linux.

You need Linux on x86-64 or a Mac with Apple silicon, git, curl, bzip2, [rustup](https://rustup.rs) for the test helper, and clang 16 or later. For the
last section also Node 22.18 or later. On a Mac, sections 5 and 6 were not tried yet, and the others not since December 23, 2026.

## 1. Install

```sh
git clone https://github.com/GausPeerzade/blood-solana
cd blood-solana
scripts/setup.sh --with-solana     # Blood, Solana's compiler and Solana's command-line tools, into ~/.cache/blood-solana
scripts/install.sh                 # builds blood-solana, into ~/.cache/blood-solana/bin
export PATH="$HOME/.cache/blood-solana/bin:$HOME/.cache/blood-solana/solana/bin:$PATH"
export REPO=$PWD
```

The downloads are about 320 MB and take about 740 MB once unpacked, all in that one folder. Building the test helper takes one or two minutes the first time and
some 550 MB more while it runs, which `install.sh` then removes. About 340 MB stay, most of it the sources that cargo downloads.

## 2. Start a project

Anywhere outside the repository:

```sh
blood-solana init tally
cd tally
blood-solana test
```

This makes:

| File | What it is |
|---|---|
| `programs/tally/tally.blood` | The program: a counter for each person |
| `programs/tally/cases.toml` | Its tests on Solana's VM |
| `programs/tally/package.blood` | Its name, entry point and dependencies |
| `sdk/` | The SDK, as source. Blood lets only a workspace's own packages touch raw memory, so each project has a copy |
| `workspace.blood` | The packages, and the version of Blood |

`test` compiles the program, runs each case in LiteSVM, and prints the compute units it took.

## 3. Read the program

An account's data is a layout. The first field can be a constant, so that no other kind of account is taken for it:

```blood
@derive(Copy, solana.Layout)
pub struct Counter {
    @solana.Layout(kind: 1) kind: u8
    bump: u8
    count: u64
}
```

An instruction is a struct: first its accounts, in order, then its data. What must be true of an account stands next to it:

```blood
@derive(Copy, solana.Check)
pub struct Add {
    @solana.Check(signer) user: solana.Account
    @solana.Check(writable, seeds: "'counter', user", bump: "counter.bump") counter: solana.State<Counter>
    amount: u64
}
```

`State<Counter>` means that this program owns the account, and that it holds exactly one `Counter`. `seeds` means that it is at the address derived
from those seeds, so it is this user's. All of it is checked before your code runs, and a declaration that contradicts itself stops the build.
[sdk/check.blood](../sdk/check.blood) lists everything that can be declared, the error of each check, and their order.

An enum holds the program's instructions. The first byte of the data picks one:

```blood
@derive(solana.Check)
pub enum Instruction { Create(Create), Add(Add) }
```

What is left is the logic:

```blood
fn add(a: Add) needs { solana.Vm } fails { solana.ProgramError } {
    if a.amount == 0 { fail .Custom(ERROR_NOTHING_TO_ADD) }
    let counter = Counter.read(a.counter.data())
    let count = counter.count.checked_add(a.amount) ?? fail .ArithmeticOverflow
    Counter.write(a.counter.data(), Counter { count, ..counter })
}
```

`needs` lists what a function can reach. This one reads and writes accounts. It could not call another program, because that
needs `solana.Cpi`, and the compiler would say so. `fails` says which errors it can give.

## 4. Test it

A case is one instruction, the accounts it gets, and what must be true afterwards:

```toml
[[case]]
name = "add: counts"
data = ["u8:1", "u64:5"]
accounts = [
  { name = "user", signer = true },
  { name = "counter", writable = true, owner = "program", data = ["u8:1", "bump:counter", "u64:37"], pda = ["str:counter", "key:user"] },
]
after.counter = { data = ["u8:1", "bump:counter", "u64:42"] }
```

A name stands for an address, the same one wherever it appears in the case. `system`, `token` and `program` are the System Program, the SPL Token program
and yours. A key that is misspelled or can have no effect is an error, so a case cannot quietly test nothing.

| In a case | Meaning |
|---|---|
| `data` | The instruction's data, field by field |
| `accounts` | What the instruction gets, in order |
| `expect` | The error it must fail with, such as `"InvalidSeeds"` or `"Custom(6000)"`. Without it, it must succeed |
| `after.NAME` | What must hold for that account: `data`, `lamports`, `tokens`, `owner`, `exists` |
| `log`, `return_data` | A part of a log line, and what the program returns |
| `now` | The clock's time, in seconds since 1970 |

| In an account | Meaning |
|---|---|
| `signer`, `writable` | Its flags. Without them it is neither |
| `owner`, `lamports`, `data` | What it is before the instruction |
| `pda` | The seeds of its address under your program |
| `missing` | It does not exist yet |
| `again` | An account that is already listed, once more |
| `hidden` | It only lends its name to the others. The instruction does not get it |

| In data and seeds | Meaning |
|---|---|
| `u8:` `u16:` `u32:` `u64:` `i64:` | A number, little-endian |
| `str:text`, `0xc0ffee`, `zero:32` | Text, bytes, and that many zeros |
| `key:NAME`, `bump:NAME` | The address of an account, and the bump of its `pda` |
| `mint:6`, `tokens:MINT,OWNER,500` | A mint with 6 decimals, and a token account that holds 500, for accounts of `token` |

Write a case for each way in which someone could misuse an instruction. The ones for `tally` show the usual ones: no signature, someone else's account,
the wrong program's, the wrong kind, and a number that does not fit.

Functions that touch no account can also have Blood's own `test` and `prop` blocks, which `blood-solana test` runs first.

## 5. Run it on a validator

First a key that pays, if you have none yet. The validator gives SOL to the key that it finds when it starts for the first
time:

```sh
solana-keygen new
```

In another terminal, a validator on your machine. It keeps its ledger in `test-ledger/`, in the folder where
you start it, and with `--reset` begins again. Its ports can be reached from outside your machine too, so mind your firewall:

```sh
export PATH="$HOME/.cache/blood-solana/solana/bin:$PATH"
solana-test-validator
```

And in the project:

```sh
solana airdrop 10 --url localhost              # only if the validator's ledger is older than your key
blood-solana deploy tally --url localhost      # prints the program's address
```

`deploy` builds twice, compares the two, runs Solana's own checks, deploys, reads the program back and compares it again. Each time it takes a new address. To
upgrade a program, make its key first with `solana-keygen new --outfile tally-key.json` and add `--program-id tally-key.json` each time. It
refuses mainnet, by address and by asking the node: this project is pre-alpha.

## 6. Call it from TypeScript

```sh
$REPO/scripts/clients.sh tool                                  # once: what the generator needs
blood-solana idl tally --address ADDRESS --out tally.json      # the address that deploy printed
node $REPO/clients/generate.ts tally.json clients              # writes clients/tally/
npm init -y && npm pkg set type=module                         # a package.json, if the project has none
npm install @solana/kit@8.7.0                                  # the version that the generator is tested with
```

The client knows the accounts, derives the counter's address, and gives your errors their names. In `count.ts`:

```ts
import {
  airdropFactory, appendTransactionMessageInstructions, assertIsTransactionWithBlockhashLifetime, createSolanaRpc, createSolanaRpcSubscriptions,
  createTransactionMessage, generateKeyPairSigner, lamports, pipe, sendAndConfirmTransactionFactory, setTransactionMessageFeePayerSigner,
  setTransactionMessageLifetimeUsingBlockhash, signTransactionMessageWithSigners,
} from "@solana/kit";
import * as tally from "./clients/tally/index.ts";

const rpc = createSolanaRpc("http://127.0.0.1:8899");
const rpcSubscriptions = createSolanaRpcSubscriptions("ws://127.0.0.1:8900");
const user = await generateKeyPairSigner();
await airdropFactory({ rpc, rpcSubscriptions })({ recipientAddress: user.address, lamports: lamports(1_000_000_000n), commitment: "confirmed" });

const instructions = [await tally.getCreateInstructionAsync({ user }), await tally.getAddInstructionAsync({ user, amount: 5 })];

const { value: blockhash } = await rpc.getLatestBlockhash().send();
const transaction = await pipe(
  createTransactionMessage({ version: 0 }),
  (m) => setTransactionMessageFeePayerSigner(user, m),
  (m) => setTransactionMessageLifetimeUsingBlockhash(blockhash, m),
  (m) => appendTransactionMessageInstructions(instructions, m),
  signTransactionMessageWithSigners,
);
assertIsTransactionWithBlockhashLifetime(transaction);
await sendAndConfirmTransactionFactory({ rpc, rpcSubscriptions })(transaction, { commitment: "confirmed" });

const [counter] = await tally.findCounterPda({ user: user.address });
console.log("count:", (await tally.fetchCounter(rpc, counter)).data.count);
```

```sh
node count.ts      # count: 5n
```

## Where to go from here

- [programs/blood/escrow_app](../programs/blood/escrow_app/escrow_app.blood): tokens, accounts that the program signs for, and closing them
- [programs/blood/amm_app](../programs/blood/amm_app/amm_app.blood): a pool with shares, and exact arithmetic with a chosen rounding
- [programs/blood/lending_app](../programs/blood/lending_app/lending_app.blood): prices from Pyth, interest and liquidations
- [architecture.md](architecture.md): how it works, what the SDK does not do for you, and the known limits

Not in the SDK yet: Token-2022, associated token accounts and approvals. [ROADMAP.md](../ROADMAP.md) has the rest.
