#!/usr/bin/env python3
"""Hostile accounts for escrow_app, amm_app and lending_app.

    run.py PROGRAM [--singles | --pairs [--part K --of N] | --runs N --seed N] [--so FILE] [--show N]

Each application has a world (worlds.py): several escrows, pools or markets, people with tokens, and what an attacker could prepare, such as
look-alike token accounts, forged state, and prices that are fake, old or uncertain. Honest instructions in it are changed:

    --singles   every account of the world in every place, every two swapped, every flag turned around
    --pairs     every two accounts of the right kind in every two places (with --part and --of, of every Nth honest instruction)
    --runs N    N random instructions with 1 to 4 changes each, also to the numbers in their data

Everything that succeeds is judged by worlds.py: what did each person who did not sign lose, and do the books of every escrow, pool and
market still agree. It prints what is wrong and exits with 1 if anything is. --show N lists the kinds of changed instructions that succeeded.
Needs scripts/install.sh, and the programs built: `blood-solana build escrow_app amm_app lending_app`."""
import argparse
import collections
import random
import sys
import time
from worlds import *

def shape(slots, base, data, base_data):
    """What differs from the honest instruction, for the summary."""
    out = [f"{len(slots) - len(base):+d} accounts"] if len(slots) != len(base) else []
    for i, (x, y) in enumerate(zip(slots, base)):
        if x[0] != y[0]: out.append(f"{y[0]} <- {x[0]}")
        if x[1] != y[1]: out.append(f"{x[0]} {'signs' if x[1] else 'unsigned'}")
        if x[2] != y[2]: out.append(f"{x[0]} {'writable' if x[2] else 'read-only'}")
    if data != base_data: out.append("data")
    return tuple(out)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("program", choices=ALL)
    for flag in ("--singles", "--pairs"): p.add_argument(flag, action="store_true")
    for flag, usual in (("--part", 0), ("--of", 1), ("--runs", 5000), ("--seed", 1), ("--show", 0)): p.add_argument(flag, type=int, default=usual)
    p.add_argument("--so")
    a = p.parse_args()
    w, vm, rng = ALL[a.program](), Vm(), random.Random(a.seed)
    so = open(a.so or REPO / f"build/{a.program}.so", "rb").read()
    names = list(w.at)
    signs = lambda n: n in PEOPLE
    def fix(slots):  # only people have keys here
        return [(n, int(bool(s) and signs(n)), wr) for n, s, wr in slots]
    def singles():
        for name, slots, data in w.templates:
            for i in range(len(slots)):
                for n in names:
                    if n == slots[i][0]: continue
                    s = list(slots); s[i] = (n, slots[i][1], slots[i][2])
                    yield name, fix(s), slots, data, data
                for other in range(len(slots)):
                    if other != i:  # swapped
                        s = list(slots); s[i], s[other] = (slots[other][0], *slots[i][1:]), (slots[i][0], *slots[other][1:])
                        yield name, fix(s), slots, data, data
                for k in (1, 2):
                    s = [list(x) for x in slots]; s[i][k] = 1 - s[i][k]
                    yield name, fix(s), slots, data, data
    def pairs():
        """Every two accounts of the right kind in every two places: what is wrong only together, such as a mint and an account of it."""
        for name, slots, data in w.templates[a.part::a.of]:
            for i in range(len(slots)):
                for j in range(i):
                    if kind(slots[i][0])[1] == 0 or kind(slots[j][0])[1] == 0: continue
                    for x in alike[kind(slots[i][0])]:
                        for y in alike[kind(slots[j][0])]:
                            if x == slots[i][0] or y == slots[j][0]: continue
                            s = list(slots); s[i], s[j] = (x, *slots[i][1:]), (y, *slots[j][1:])
                            yield name, fix(s), slots, data, data
    # Names of one kind take each other's places more often, or nearly everything is refused.
    kind = lambda n: (w.accounts.get(w.at[n], (b"", 0, b""))[0], len(w.accounts.get(w.at[n], (b"", 0, b""))[2]))
    alike = collections.defaultdict(list)
    for n in names: alike[kind(n)].append(n)
    def randoms():
        for _ in range(a.runs):
            name, slots, data = rng.choice(w.templates)
            s, d = list(slots), data
            for _ in range(rng.choice((1, 2, 2, 3, 4))):
                i, what = rng.randrange(len(s)), rng.random()
                pick = lambda i: rng.choice(names if rng.random() < 0.15 else alike[kind(s[i][0])])
                if what < 0.55: s[i] = (pick(i), *s[i][1:])
                elif what < 0.65:
                    j = rng.randrange(len(s)); s[i], s[j] = (s[j][0], *s[i][1:]), (s[i][0], *s[j][1:])
                elif what < 0.75: s[i] = (rng.choice(s)[0], *s[i][1:])
                elif what < 0.77 and len(s) > 1: s.pop(i)
                elif what < 0.80: s.insert(i if rng.random() < .3 else len(s), (rng.choice(names), 0, 1))
                elif what < 0.84: s[i] = (s[i][0], 1 - s[i][1], s[i][2])
                elif what < 0.86: s[i] = (s[i][0], s[i][1], 1 - s[i][2])
                elif len(d) > 1:
                    at = 1 + 8 * rng.randrange(max(1, (len(d) - 1) // 8))
                    if len(d) >= at + 8:
                        n = rd(d, at); n = rng.choice((0, 1, 2, n - 1, n + 1, n * 2, n // 2, 10**9, 10**12, 2**63, 2**64 - 1, rng.getrandbits(rng.randint(1, 64))))
                        d = d[:at] + u64(n) + d[at + 8:]
                    else: d = d[:-1] + bytes([rng.randrange(256)])
            if s != slots or d != data: yield name, fix(s), slots, d, data
    total, results, good, wrong, ok = 0, collections.Counter(), collections.Counter(), 0, 0
    todo, began = singles() if a.singles else pairs() if a.pairs else randoms(), time.time()
    while True:
        batch = [x for _, x in zip(range(1000), todo) if x[1] != x[2] or x[3] != x[4]]
        if not batch: break
        cases = []
        for name, slots, _, data, _ in batch:
            metas = [(w.at[n], s, wr) for n, s, wr in slots]
            used = dict.fromkeys(m[0] for m in metas)
            cases.append((w.now, {x: w.accounts[x] for x in used if x in w.accounts}, list(dict.fromkeys(n for n, s, _ in slots if s)), metas, data, list(used)))
        for (name, slots, base, data, base_data), (res, logs, after) in zip(batch, vm.run(so, cases)):
            total += 1; results[res.split(" #")[0]] += 1
            if res != "ok": continue
            ok += 1
            signers = {n for n, s, _ in slots if s}
            for x in w.ghosts: after.pop(w.at[x], None)
            faults = w.check(signers, after, name, data)
            what = shape(slots, base, data, base_data)
            good[(name, what)] += 1
            if faults:
                wrong += 1
                if wrong <= 12: print("WRONG", name, what, sorted(signers), data.hex(), faults)
    print(f"{a.program}: {total} instructions, {ok} succeeded, {wrong} of them wrong, {time.time() - began:.0f}s; refusals: {dict(results.most_common(8))}")
    if a.show:
        single = collections.Counter()
        for (n, what), c in good.items(): single[(n, what)] += c
        for (n, what), c in single.most_common(a.show): print(f"  {c:5} {n}: {'; '.join(what)}")
    return bool(wrong)
sys.exit(main())
