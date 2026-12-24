#!/usr/bin/env python3
"""Writes cases.toml: expected answers come from Python's integers, not from any compiler here."""
import hashlib
import random
from pathlib import Path

M = 2**64
TOP = M - 1
EDGES = [0, 1, 2, 7, 10, 2**31, 2**32 - 1, 2**32, 2**63 - 1, 2**63, 2**63 + 1, TOP - 1, TOP]
OVERFLOW, DIVIDE, SHIFT = "integer overflow", "division by zero", "shift out of bounds"


def signed(x):
    return x - M if x >= 2**63 else x


def checked(v):
    return v if 0 <= v < M else OVERFLOW


def checked_signed(v):
    return v % M if -(2**63) <= v < 2**63 else OVERFLOW


def divide(x, y, rem):
    a, b = signed(x), signed(y)
    if b == 0:
        return DIVIDE
    q = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
    if not -(2**63) <= q < 2**63:
        return OVERFLOW
    return (a - q * b if rem else q) % M


OPS = {
    "checked multiply": (0, lambda x, y: checked(x * y)),
    "checked add": (1, lambda x, y: checked(x + y)),
    "checked subtract": (2, lambda x, y: checked(x - y)),
    "multiply by a constant": (3, lambda x, y: checked(x * 48271)),
    "signed divide": (4, lambda x, y: divide(x, y, False)),
    "signed remainder": (5, lambda x, y: divide(x, y, True)),
    "divide": (6, lambda x, y: x // y if y else DIVIDE),
    "signed multiply": (15, lambda x, y: checked_signed(signed(x) * signed(y))),
    "shift left": (16, lambda x, y: (x << y) % M if y < 64 else SHIFT),
    "high half of a product": (18, lambda x, y: (x * y) >> 64),
    "remainder": (19, lambda x, y: x % y if y else DIVIDE),
    "shift right": (20, lambda x, y: x >> y if y < 64 else SHIFT),
}


def case(name, op, x, y, want):
    lines = ["[[case]]", f'name = "{name} {x:#x} {y:#x}"', f'data = ["u8:{op}", "u64:{x}", "u64:{y}"]']
    if isinstance(want, int):
        lines.append(f'log = "Program log: {op:#x}, {x:#x}, {y:#x}, {want:#x}, 0x0"')
    else:
        lines += ['expect = "ProgramFailedToComplete"', f'log = "Program log: blood trap: {want}"']
    return "\n".join(lines) + "\n"


def main():
    rng = random.Random(19)
    out = ["# Written by gen_cases.py. Do not edit.\n"]
    for name, (op, answer) in OPS.items():
        pairs = {(rng.choice(EDGES), rng.choice(EDGES)) for _ in range(14)}
        pairs |= {(rng.getrandbits(rng.randint(1, 64)), rng.getrandbits(rng.randint(1, 64))) for _ in range(6)}
        if "shift" in name:
            pairs = {(x, y % 66) for x, y in pairs} | {(5, 63), (5, 64)}
        if name == "signed divide" or name == "signed remainder":
            pairs |= {(2**63, TOP), (TOP, 2**63), (7, 0)}
        for x, y in sorted(pairs):
            out.append(case(name, op, x, y, answer(x, y)))
    for i, want in [(0, 9), (1, 3), (2, 9 ^ 3), (3, 7), (4, "bounds"), (TOP, "bounds")]:
        out.append(case("array index", 7, 9, i, {0: 9, 1: i, 2: 9 ^ i, 3: 7}.get(i, want)))
    for i in [0, 39, 40]:
        out.append(case("large record by value", 8, 0x55, i, (99 ^ 0x55) if i < 40 else "bounds"))
        out.append(case("copied array", 21, 0x55, i, (5 if i < 9 else None) if i < 9 else "bounds"))
    out.append(case("seven arguments", 9, 100, 200, 100 + 400 + 9 + 16 + 25 + 36 + 49))
    out.append(case("requires holds", 10, 11, 0, 1))
    out.append(case("requires fails", 10, 10, 0, "requires violation"))
    out.append(case("assert holds", 14, 5, 5, 1))
    out.append(case("assert fails", 14, 5, 6, "assertion failed"))
    digest = int.from_bytes(hashlib.sha256(bytes([13])).digest()[:8], "little")
    out.append(case("sha256 syscall", 13, 0, 0, digest))
    out.append(case("stack height syscall", 17, 0, 0, 1))
    # The backend moved such a division out of its loop, where it ran for a divisor of 0 too.
    for y in (0, 3, 7):
        s = 1
        for i in range(5):
            s = (s * 31 + i) % M
            if i < y:
                s ^= 0xFFFFFFFFFFFF // y
        out.append(case("a division in a loop, only where the divisor is not 0", 22, 5, y, s))
    out.append('[[case]]\nname = "log syscall"\ndata = ["u8:12", "u64:0", "u64:0"]\nlog = "Program log: hello from blood"\n')
    Path(__file__).with_name("cases.toml").write_text("\n".join(out))


if __name__ == "__main__":
    main()
