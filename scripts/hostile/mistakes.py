#!/usr/bin/env python3
"""Says whether run.py would notice a mistake: puts one at a time into a copy of the programs, builds it, and runs the search on it.

    mistakes.py [NUMBER,NUMBER.. [OPTIONS OF run.py]]

Without options each gets --singles, then --pairs, until one sees it. Three of the mistakes do no harm that this search could see, and the
list says why."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
E, A, L = "escrow_app", "amm_app", "lending_app"
BUGS = [
 (E, 'writable, address: "escrow.maker") maker: solana.Account\n    @solana.Check(writable, seeds', 'writable) maker: solana.Account\n    @solana.Check(writable, seeds'),
 (E, 'mint: "escrow.wanted_mint", authority: "maker"', 'mint: "escrow.wanted_mint"'),
 (E, 'mint: "escrow.wanted_mint", authority: "maker"', 'authority: "maker"'),
 (E, 'writable, distinct: "maker_wanted"', 'writable'),
 (E, '@solana.Check(writable, address: "escrow.vault") vault: solana.TokenAccount\n    /// Where the taker', '@solana.Check(writable) vault: solana.TokenAccount\n    /// Where the taker'),
 (E, '@solana.Check(signer, writable, address: "escrow.maker") maker', '@solana.Check(writable, address: "escrow.maker") maker'),
 (A, 'writable, address: "pool.vault_a") vault_a: solana.TokenAccount\n    @solana.Check(writable, address: "pool.vault_b") vault_b: solana.TokenAccount\n    /// The user', 'writable) vault_a: solana.TokenAccount\n    @solana.Check(writable, address: "pool.vault_b") vault_b: solana.TokenAccount\n    /// The user'),
 (A, 'writable, address: "pool.shares") shares: solana.Mint\n    /// The user\'s accounts. The token program checks their mints, and', 'writable) shares: solana.Mint\n    /// The user\'s accounts. The token program checks their mints, and'),
 (A, '@solana.Check(distinct: "mint_a") mint_b', 'mint_b'),
 (L, 'address: "market.loans") loans: solana.Account\n    token: solana.TokenProgram\n    shares', 'writable) loans: solana.Account\n    token: solana.TokenProgram\n    shares'),
 (L, '@solana.Check(signer, address: "position.owner") owner: solana.Account\n    @solana.Check(writable, address: "position.market") market: solana.State<Market>\n    @solana.Check(writable) position: solana.State<Position>\n    @solana.Check(writable, address: "market.loan_vault") loan_vault: solana.Account\n    @solana.Check(writable) owner_loan: solana.Account\n    @solana.Check(address', '@solana.Check(signer) owner: solana.Account\n    @solana.Check(writable, address: "position.market") market: solana.State<Market>\n    @solana.Check(writable) position: solana.State<Position>\n    @solana.Check(writable, address: "market.loan_vault") loan_vault: solana.Account\n    @solana.Check(writable) owner_loan: solana.Account\n    @solana.Check(address'),
 (L, 'signer) payer: solana.Account\n    @solana.Check(writable, address: "position.market") market', 'signer) payer: solana.Account\n    @solana.Check(writable) market'),
 (L, 'signer) liquidator: solana.Account\n    @solana.Check(writable, address: "position.market") market: solana.State<Market>\n    @solana.Check(writable) position: solana.State<Position>\n    @solana.Check(writable, address: "market.loan_vault") loan_vault: solana.Account', 'signer) liquidator: solana.Account\n    @solana.Check(writable, address: "position.market") market: solana.State<Market>\n    @solana.Check(writable) position: solana.State<Position>\n    @solana.Check(writable) loan_vault: solana.Account'),
 (L, 'if !p.feed.same(feed) { fail .Custom(ERROR_OTHER_FEED) }', ''),
 (L, 'signer, writable, address: "position.owner") owner', 'signer, writable) owner'),
]
HARMLESS = {
    0: "the seeds of the escrow name the maker too",
    3: "it takes a maker who made the taker a delegate, and nobody here has one",
    8: "another mint is another pool, whose address is not in this world. A case in cases.toml covers it",
}


def search(so, program, options):
    r = subprocess.run([sys.executable, "-B", REPO / "scripts/hostile/run.py", program, *options, "--so", so], capture_output=True, text=True)
    if r.returncode not in (0, 1) or r.stderr: sys.exit(r.stderr)
    return r.stdout.splitlines()


def main():
    chosen = [int(n) for n in sys.argv[1].split(",")] if sys.argv[1:] else range(len(BUGS))
    options = [sys.argv[2:]] if sys.argv[2:] else [["--singles"], ["--pairs"]]
    wrong = 0
    with tempfile.TemporaryDirectory() as top:
        top = Path(top)
        for part in ("sdk", "baseline/blood", "programs/blood"): shutil.copytree(REPO / part, top / part)
        shutil.copy(REPO / "workspace.blood", top)
        for i in chosen:
            program, old, new = BUGS[i]
            file = top / f"programs/blood/{program}/{program}.blood"
            text = file.read_text()
            assert text.count(old) >= 1, f"mistake {i} no longer fits {program}"
            file.write_text(text.replace(old, new, 1))
            built = subprocess.run([REPO / "build/bin/blood-solana", "build", program], cwd=top, capture_output=True, text=True)
            file.write_text(text)
            if built.returncode: sys.exit(f"mistake {i} does not build:\n{built.stderr}")
            found = None
            for o in options:
                lines = search(top / f"build/{program}.so", program, o)
                if lines[0].startswith("WRONG"):
                    found = f"seen with {' '.join(o)}: {lines[0][lines[0].rindex('['):][:200]}"
                    break
            wrong += (found is None) != (i in HARMLESS)
            print(f"{i:2} {program}: {found or 'not seen: ' + HARMLESS.get(i, 'AND IT SHOULD BE')}", flush=True)
    sys.exit(bool(wrong))


if __name__ == "__main__":
    main()
