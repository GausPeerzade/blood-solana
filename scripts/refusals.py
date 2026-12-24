#!/usr/bin/env python3
"""Checks that wrong declarations stop the build, each with the message that explains it.

Every declaration below goes into one throwaway package, `blood check` runs once, and each must be
refused for its own reason. Uses the `blood` in BLOOD, or the one that scripts/setup.sh installed, or the one on the path."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SET_UP = Path(os.environ.get("BLOOD_SOLANA_HOME", Path.home() / ".cache/blood-solana")) / "blood/bin/blood"
BLOOD = os.environ.get("BLOOD") or (str(SET_UP) if SET_UP.exists() else shutil.which("blood")) or sys.exit("refusals: run scripts/setup.sh first")

GOOD = """
@derive(solana.Layout)
pub struct Pool { @solana.Layout(kind: 1) kind: u8, vault: solana.AddressRef, seed: u64, bump: u8 }

@derive(solana.Check)
pub struct Fine {
    @solana.Check(signer, writable) who: solana.Account
    @solana.Check(writable, seeds: "'pool', pool.seed", bump: "pool.bump") pool: solana.State<Pool>
    @solana.Check(of: "pool") seeds: solana.Seeds
    amount: u64
}

// An account can be named before its own place.
@derive(solana.Check)
pub struct Later {
    @solana.Check(owner: "who") held: solana.Account
    who: solana.Account
}

// Kinds tell layouts of one size apart, and so do sizes.
@derive(solana.Layout) pub struct Plain33 { a: u8, owner: solana.AddressRef }
@derive(solana.Layout) pub struct Other33 { owner: solana.AddressRef, a: u8 }
@derive(solana.Layout) pub struct Kind33 { @solana.Layout(kind: 1) kind: u8, owner: solana.AddressRef }
@derive(solana.Layout) pub struct Same33 { @solana.Layout(kind: 1) kind: u8, other: solana.AddressRef }
@derive(solana.Layout) pub struct Two33 { @solana.Layout(kind: 2) kind: u8, other: solana.AddressRef }
@derive(solana.Layout) pub struct Wide33 { @solana.Layout(kind: 257) kind: u16, a: u8, b: u8, c: u8, d: u32, e: u64, f: u64, g: u64 }
@derive(solana.Layout) pub struct Plain34 { a: u8, owner: solana.AddressRef, b: u8 }
@derive(solana.Check)
pub struct Apart { one: solana.State<Kind33>, two: solana.State<Two33>, more: solana.State<Plain34>, again: solana.State<Kind33> }
@derive(solana.Check)
pub struct TakesPlain { a: solana.State<Plain33> }
@derive(solana.Check)
pub struct MakesOther { @solana.Check(writable, seeds: "'x'") a: solana.New<Other33> }
@derive(solana.Check)
pub enum Either { A(Apart), B(Fine) }
"""

ACCOUNT, POOL, TOKENS = "solana.Account", "solana.State<Pool>", "solana.TokenAccount"


def check(says, name="a", ty=ACCOUNT):
    return f"@solana.Check({says}) {name}: {ty}"


# What is wrong, the struct's fields or a whole item, and words the message must have.
WRONG = [
    ("a name that is no field", [check('address: "b"')], "`address` names `b`, which is no field here (a)"),
    ("a misspelled program", [check('owner: "THIS_PROGRAMM"')], "`owner` names `THIS_PROGRAMM`"),
    ("a misspelled address", [check('owner: "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DB0"')], "`owner` names"),
    ("something unreadable", [check('address: "a+b"')], "cannot read `a+b`"),
    ("an empty text", [check('owner: ""')], "`owner` is empty"),
    ("a field the layout lacks", ["pool: " + POOL, check('address: "pool.volt"')], "Pool has no field `volt`"),
    ("a stored field that is no address", ["pool: " + POOL, check('address: "pool.seed"')], "needs an address, and `pool.seed` is 8 bytes, not 32"),
    ("a data field that is no address", [check('address: "n"'), "n: u64"], "needs an address, and `n` is a u64"),
    ("a named field of a plain account", ["b: " + ACCOUNT, check('address: "b.vault"')], "`b` has no named fields"),
    ("bytes of an account whose owner is unknown", [check("len: 40", "b"), check('address: "b[0..32]"')], "`b` must say its `owner`"),
    ("bytes of an account whose owner is another account", ["c: " + ACCOUNT, check('owner: "c", len: 40', "b"), check('address: "b[8..40]"')], "`c` is whatever the caller gives"),
    ("bytes of an account whose owner is instruction data", [check('owner: "o", len: 40', "b"), check('address: "b[8..40]"'), "o: solana.AddressRef"], "`o` is whatever the caller gives"),
    ("a seed from an account whose owner is another account", ["c: " + ACCOUNT, check('owner: "c", len: 40', "b"), check('seeds: "b[8..40]"')], "`c` is whatever the caller gives"),
    ("a bump from an account whose owner is instruction data", [check('owner: "o", len: 1', "b"), check('seeds: "\'x\'", bump: "b[0]"'), "o: solana.AddressRef"], "`o` is whatever the caller gives"),
    ("bytes of an account whose length is unknown", [check('owner: "THIS_PROGRAM"', "b"), check('address: "b[0..32]"')], "`b` must say its `len`"),
    ("bytes past the end", [check('owner: "THIS_PROGRAM", len: 40', "b"), check('address: "b[9..41]"')], "`b` has only 40 bytes"),
    ("a backwards range", [check('owner: "THIS_PROGRAM", len: 40', "b"), check('address: "b[32..0]"')], "is empty or backwards"),
    ("a range without its end", [check('owner: "THIS_PROGRAM", len: 40', "b"), check('address: "b[0..32"')], "misses a `]`"),
    ("a range of words", [check('owner: "THIS_PROGRAM", len: 40', "b"), check('address: "b[x..y]"')], "needs numbers"),
    ("a state's bytes by position", ["pool: " + POOL, check('address: "pool[1..33]"')], "name the field instead"),
    ("bytes of an account that does not exist yet", [check("writable, seeds: \"'pool'\"", "pool", "solana.New<Pool>"), check('address: "pool.vault"')], "`pool` does not exist yet"),
    ("an owner read from stored bytes", ["pool: " + POOL, check('owner: "pool.vault"')], "`owner` is checked before stored bytes can be trusted"),
    ("itself as its address", [check('address: "a"')], "`address` names the field itself"),
    ("itself as distinct", [check('distinct: "a"')], "`distinct` names the field itself"),
    ("the same account and a distinct one", ["b: " + ACCOUNT, check('address: "b", distinct: "b"')], "`address` and `distinct` both name `b`"),
    ("two places for one account", [check('seeds: "\'x\'", address: "THIS_PROGRAM"')], "both say where the account is"),
    ("this program as an address", [check('address: "THIS_PROGRAM"')], "`address` cannot be THIS_PROGRAM"),
    ("this program as `program`", [check('program: "THIS_PROGRAM"')], "`program` takes SYSTEM_PROGRAM, TOKEN_PROGRAM or a base58 address"),
    ("a program that signs", [check('program: "SYSTEM_PROGRAM", signer')], "a program neither signs nor changes"),
    ("a check on a program's type", [check("writable", ty="solana.SystemProgram")], "the type already says which program this is"),
    ("an owner on a state", [check('owner: "THIS_PROGRAM"', ty=POOL)], "`owner` contradicts the field's type"),
    ("a length on a token account", [check("len: 165", ty=TOKENS)], "`len` contradicts the field's type"),
    ("a mint on a plain account", [check('mint: "b"'), ], "`mint` is for a solana.TokenAccount"),
    ("an authority on a plain account", [check('authority: "a"')], "`authority` is for a solana.TokenAccount or a solana.Mint"),
    ("an exclusive plain account", [check("exclusive")], "`exclusive` is for a solana.TokenAccount"),
    ("an exclusive mint", [check("exclusive", ty="solana.Mint")], "`exclusive` is for a solana.TokenAccount"),
    ("an exclusive program", [check("exclusive", ty="solana.TokenProgram")], "the type already says which program this is"),
    ("a constant authority", [check('authority: "SYSTEM_PROGRAM"', ty=TOKENS)], "`authority` cannot be a constant"),
    ("a new account that is read-only", [check("init")], "must be `writable`"),
    ("a `New` that is read-only", ["a: solana.New<Pool>"], "must be `writable`"),
    ("a new account that could be anywhere", [check("init, writable")], "nothing fixes where this account must be"),
    ("a `New` that could be anywhere", [check("writable", ty="solana.New<Pool>")], "nothing fixes where this account must be"),
    ("a `New` at an address from the instruction's data", [check('writable, address: "to"', ty="solana.New<Pool>"), "to: solana.AddressRef"], "nothing fixes where this account must be"),
    ("a new account with a key of its own", [check("init, writable, signer")], "nothing fixes where this account must be"),
    ("a new account with an owner", [check('init, writable, owner: "THIS_PROGRAM"')], "has no `owner` or `len`"),
    ("a new account with a chosen bump", [check('init, writable, seeds: "\'x\'", bump: "bump"'), "bump: u8"], "leave `bump` out"),
    ("a bump without seeds", [check('bump: "bump"'), "bump: u8"], "`bump` needs `seeds`"),
    ("a bump of eight bytes", [check('seeds: "\'x\'", bump: "bump"'), "bump: u64"], "`bump` needs one stored byte"),
    ("a derived address that signs", [check('signer, seeds: "\'x\'"')], "it cannot be a `signer`"),
    ("a seed without its quotes", [check('seeds: "vault"')], "`seeds` names `vault`"),
    ("a quote that never ends", [check('seeds: "\'vault"')], "opens a quote that it does not close"),
    ("two seeds without a comma", [check('seeds: "\'vault\' \'user\'"')], "has a quote inside a seed"),
    ("an empty seed", [check('seeds: "\'\'"')], "a seed is 1 to 32 bytes"),
    ("a missing seed", [check('seeds: "\'x\',,\'y\'"')], "has an empty item"),
    ("a seed of 33 bytes", [check(f'seeds: "\'{"x" * 33}\'"')], "a seed is 1 to 32 bytes"),
    ("16 seeds", [check('seeds: "' + ", ".join(["'x'"] * 16) + '"')], "at most 15 seeds and a bump"),
    ("a constant address as a seed", [check('seeds: "TOKEN_PROGRAM"')], "`seeds` cannot hold the constant"),
    ("seeds of an account that has none", ["a: " + ACCOUNT, check('of: "a"', "s", "solana.Seeds")], "`a`, which has no `seeds`"),
    ("seeds of nobody", ["a: " + ACCOUNT, "s: solana.Seeds"], "say which account's this is"),
    ("a bump of an account that has none", ["a: " + ACCOUNT, check('of: "a"', "s", "solana.Bump")], "`a`, which has no `seeds`"),
    ("two sets of seeds", [check('seeds: "\'x\'"'), check('of: "a"', "s", "solana.Seeds"), check('of: "a"', "t", "solana.Seeds")], "only one field can be solana.Seeds"),
    ("`of` on an account", [check('of: "a"')], "`of` is for a solana.Seeds or solana.Bump field"),
    ("a check on instruction data", ["a: " + ACCOUNT, "@solana.Check(signer) n: u64"], "this field is instruction data"),
    ("an account after instruction data", ["n: u64", "a: " + ACCOUNT], "move this field above `n`"),
    ("a type that is neither", ["a: " + ACCOUNT, "n: str"], "neither an account nor instruction data"),
    ("a tag on a field", [check("tag: 1")], "`tag` is for a variant"),
    ("two variants with one tag", "@derive(solana.Check) pub enum NAME { @solana.Check(tag: 1) A, B }", "`A` has the tag 1 too"),
    ("a tag that is no byte", "@derive(solana.Check) pub enum NAME { @solana.Check(tag: 256) A }", "`tag` is one byte"),
    ("a check on a variant", "@derive(solana.Check) pub enum NAME { @solana.Check(signer) A }", "a variant takes only `tag`"),
    ("a check on a whole struct", "@derive(solana.Check) @solana.Check(signer) pub struct NAME { a: solana.Account }", "checks belong on the struct's fields, so `signer` would do nothing here"),
    ("a tag on a whole enum", "@derive(solana.Check) @solana.Check(tag: 1) pub enum NAME { A }", "`tag` belongs on a variant"),
    ("a kind on an account", ["@solana.Layout(kind: 1) a: " + ACCOUNT], "`kind` is for a field of a solana.Layout"),
    ("a kind on instruction data", ["a: " + ACCOUNT, "@solana.Layout(kind: 1) n: u8"], "`kind` is for a field of a solana.Layout"),
    ("a kind on a whole struct", "@derive(solana.Check) @solana.Layout(kind: 1) pub struct NAME { a: solana.Account }", "`kind` is for a field of a solana.Layout"),
    ("a kind on a variant", "@derive(solana.Check) pub enum NAME { @solana.Layout(kind: 1) A }", "`kind` is for a field of a solana.Layout"),
    ("two layouts of one size without kinds", ["a: solana.State<Plain33>", "b: solana.State<Other33>"], "`Plain33` and `Other33` are both 33 bytes and nothing tells them apart"),
    ("two layouts of one size with one kind", ["a: solana.State<Kind33>", "b: solana.State<Same33>"], "`Kind33` and `Same33` are both 33 bytes and nothing tells them apart"),
    ("a layout with a kind and one of its size without", ["a: solana.State<Kind33>", "b: solana.State<Plain33>"], "nothing tells them apart"),
    ("kinds of two widths that start the same", ["a: solana.State<Kind33>", "b: solana.State<Wide33>"], "nothing tells them apart"),
    ("two instructions whose layouts look the same", "@derive(solana.Check) pub enum NAME { A(TakesPlain), B(MakesOther) }", "`Plain33` and `Other33` are both 33 bytes and nothing tells them apart"),
    ("a variant without a struct", "@derive(solana.Check) pub enum NAME { A(u64) }", "a variant holds one struct"),
    ("a variant with named fields", "@derive(solana.Check) pub enum NAME { A { x: Fine } }", "a variant holds one struct"),
    ("a variant whose struct is not declared", "@derive(solana.Check) pub enum NAME { A(Pool) }", "a variant holds one struct"),
    ("a layout with a slice", "@derive(solana.Layout) pub struct NAME { a: str }", "a layout's field must be"),
    ("a layout without fields", "@derive(solana.Layout) pub struct NAME {}", "at least one field"),
    ("a kind of zero", "@derive(solana.Layout) pub struct NAME { @solana.Layout(kind: 0) k: u8 }", "`kind` cannot be 0"),
    ("a kind that does not fit", "@derive(solana.Layout) pub struct NAME { @solana.Layout(kind: 256) k: u8 }", "does not fit in u8"),
    ("two kinds", "@derive(solana.Layout) pub struct NAME { @solana.Layout(kind: 1) k: u8, @solana.Layout(kind: 1) l: u8 }", "a layout has one `kind`"),
    ("a kind after another field", "@derive(solana.Layout) pub struct NAME { id: u64, @solana.Layout(kind: 1) k: u8 }", "`kind` is for the first field"),
    ("a kind on a whole layout", "@derive(solana.Layout) @solana.Layout(kind: 1) pub struct NAME { k: u8 }", "`kind` belongs on the layout's first field"),
    ("a check on a layout's field", "@derive(solana.Layout) pub struct NAME { @solana.Check(signer) who: solana.AddressRef }", "a layout's field has no checks, so `signer` would do nothing"),
    ("a check on a whole layout", "@derive(solana.Layout) @solana.Check(writable) pub struct NAME { a: u8 }", "a layout has no checks, so `writable` would do nothing"),
    ("a kind that is an address", "@derive(solana.Layout) pub struct NAME { @solana.Layout(kind: 1) k: solana.AddressRef }", "`kind` is for an unsigned integer"),
]


def run(body):
    """What `blood check` says about a package that holds `body`."""
    with tempfile.TemporaryDirectory() as top:
        top = Path(top)
        shutil.copytree(ROOT / "sdk", top / "sdk")
        (top / "p").mkdir()
        version = re.search(r'toolchain: "([^"]+)"', (ROOT / "workspace.blood").read_text())[1]
        (top / "workspace.blood").write_text(f'Workspace {{ members: ["sdk", "p"], toolchain: "{version}" }}\n')
        (top / "p/package.blood").write_text('Package { name: "p", src: ".", caps: [], deps: [Dep { name: "solana", allow_ffi: true }] }\n')
        (top / "p/p.blood").write_text("namespace p\n" + GOOD + body)
        out = subprocess.run([BLOOD, "check", "--all-errors"], cwd=top, env={**os.environ, "BLOOD_TOOLCHAIN": "local"}, capture_output=True, text=True)
        return out.returncode, out.stdout + out.stderr


def main():
    code, text = run("")
    if code:
        sys.exit(f"the correct declarations were refused:\n{text}")
    items = []
    for i, (_, what, _) in enumerate(WRONG):
        items.append(what.replace("NAME", f"W{i}") if isinstance(what, str) else
                     f"@derive(solana.Check)\npub struct W{i} {{\n    " + "\n    ".join(what) + "\n}")
    code, text = run("\n\n".join(items))
    # A refusal ends with the definition it is about, on the hint line after it.
    said = {}
    for block in text.split("[expand] ")[1:]:
        if about := re.search(r"on `p\.(W\d+)`", block):
            said[about[1]] = block.splitlines()[0]
    bad = 0
    for i, (name, _, want) in enumerate(WRONG):
        got = said.get(f"W{i}", "it was accepted")
        ok = want in got
        bad += not ok
        print(f"{'ok   ' if ok else 'FAIL '} {name}" + ("" if ok else f"\n      wanted: {want}\n      got:    {got}"))
    print(f"{len(WRONG)} wrong declarations, {bad} not refused as they should be")
    # A key that does not exist is the compiler's own refusal, and it stops the rest.
    code, text = run("@derive(solana.Check)\npub struct Typo { @solana.Check(writeable) a: solana.Account }")
    if not code or "unknown attribute key writeable" not in text:
        bad += 1
        print(f"FAIL  a misspelled key:\n{text}")
    else:
        print("ok    a misspelled key")
    sys.exit(bool(bad))


if __name__ == "__main__":
    main()
