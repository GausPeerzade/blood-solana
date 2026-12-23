"""Speaks to blood-solana-vm directly (crates/vm/src/wire.rs), and makes addresses as tools/cli/address.blood does."""
import hashlib
import os
import struct
import subprocess
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
P = 2**255 - 19
D = -121665 * pow(121666, P - 2, P) % P
ALPHA = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
PROGRAM = bytes([7]) * 32
SYSTEM = bytes(32)

def b58(text):
    n = 0
    for c in text: n = n * 58 + ALPHA.index(c)
    return n.to_bytes(32, "big")
TOKEN = b58("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA")

def secret(name):
    seed = [0] * 32
    for i, c in enumerate(name.encode()): seed[i % 32] = (seed[i % 32] * 31 + c) % 256
    return bytes(seed)

@lru_cache(None)
def key(name):
    """The public key of `secret(name)`: RFC 8032, 5.1.5. Slow and not for real keys."""
    h = int.from_bytes(hashlib.sha512(secret(name)).digest()[:32], "little") & (2**254 - 8) | 2**254
    def add(p, q):
        (x1, y1, z1, t1), (x2, y2, z2, t2) = p, q
        a, b, c, d = (y1 - x1) * (y2 - x2) % P, (y1 + x1) * (y2 + x2) % P, 2 * D * t1 * t2 % P, 2 * z1 * z2 % P
        e, f, g, k = b - a, d - c, d + c, b + a
        return e * f % P, g * k % P, f * g % P, e * k % P
    by = 4 * pow(5, P - 2, P) % P
    xx = (by * by - 1) * pow(D * by * by + 1, P - 2, P) % P
    bx = pow(xx, (P + 3) // 8, P)
    if (bx * bx - xx) % P: bx = bx * pow(2, (P - 1) // 4, P) % P
    if bx % 2: bx = P - bx
    r, q = (0, 1, 1, 0), (bx, by, 1, bx * by % P)
    while h:
        if h & 1: r = add(r, q)
        q, h = add(q, q), h >> 1
    z = pow(r[2], P - 2, P)
    x, y = r[0] * z % P, r[1] * z % P
    return (y | (x & 1) << 255).to_bytes(32, "little")

def on_curve(b):
    y = int.from_bytes(b, "little") & (2**255 - 1)
    yy = y * y % P
    x2 = (yy - 1) * pow(D * yy + 1, P - 2, P) % P
    return x2 == 0 or pow(x2, (P - 1) // 2, P) == 1

@lru_cache(None)
def pda(*seeds, program=PROGRAM):
    for bump in range(255, -1, -1):
        h = hashlib.sha256(b"".join(seeds) + bytes([bump]) + program + b"ProgramDerivedAddress").digest()
        if not on_curve(h): return h, bump
    raise ValueError

u32 = lambda n: struct.pack("<I", n)
u64 = lambda n: struct.pack("<Q", n % 2**64)
blob = lambda b: u32(len(b)) + b

def helper():
    """The one built in this repository, or else the installed one."""
    home = Path(os.environ.get("BLOOD_SOLANA_HOME", Path.home() / ".cache/blood-solana"))
    for f in (REPO / "build/bin/blood-solana-vm", home / "bin/blood-solana-vm"):
        if f.exists(): return f
    raise SystemExit("hostile: run scripts/install.sh first")

class Vm:
    def __init__(self):
        self.p = subprocess.Popen([helper(), "--serve", "2"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    def ask(self, body):
        self.p.stdin.write(u32(len(body)) + body); self.p.stdin.flush()
        n = struct.unpack("<I", self.p.stdout.read(4))[0]
        return self.p.stdout.read(n)
    def run(self, program, cases):
        """cases: (now, {address: (owner, lamports, data)}, signer names, [(address, signer, writable)], data, [wanted addresses])"""
        b = [bytes([2]), blob(program), b"\0", u32(len(cases))]
        for now, accounts, signers, metas, data, wanted in cases:
            b += [PROGRAM, b"\0" if now is None else b"\1" + struct.pack("<q", now), u32(len(accounts))]
            for a, (owner, lamports, d) in accounts.items(): b += [a, b"\1", u64(lamports), owner, blob(d)]
            b += [u32(1 + len(signers)), secret("fee payer")] + [secret(s) for s in signers]
            b.append(u32(len(metas)))
            for a, s, w in metas: b += [a, bytes([s, w])]
            b += [blob(data), u32(len(wanted)), *wanted]
        r = self.ask(b"".join(b))
        at = 0
        def take(n):
            nonlocal at
            at += n
            return r[at - n:at]
        n32 = lambda: struct.unpack("<I", take(4))[0]
        n64 = lambda: struct.unpack("<Q", take(8))[0]
        out = []
        for c in cases:
            if take(1) == b"\0":
                i = n32(); out.append(("refused: " + take(n32()).decode() + f" #{i}", [], {})); continue
            result = take(n32()).decode(); n64()
            logs = [take(n32()).decode() for _ in range(n32())]
            take(n32())
            after = {}
            for w in c[5]:
                after[w] = None
                if take(1) == b"\1":
                    lam = n64(); owner = take(32); after[w] = (owner, lam, take(n32()))
            out.append((result, logs, after))
        assert at == len(r)
        return out
