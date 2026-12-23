#!/usr/bin/env python3
"""Writes cases.toml for the programs whose answers need arithmetic. The answers come from Python's
unbounded integers and the specification in each program's header, never from a program's output."""
import json
import random
from fractions import Fraction
from math import isqrt
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOP = 2**64 - 1
ONE, INDEX_ONE, YEAR = 10**9, 10**12, 31_536_000


def ceil_div(a, b):
    return -(-a // b)


def value(v):
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {value(x)}" for k, x in v.items()) + " }"
    if isinstance(v, list):
        return "[" + ", ".join(value(x) for x in v) + "]"
    return json.dumps(v)


def case(name, **fields):
    after = fields.pop("after", {})
    lines = ["[[case]]", f"name = {value(name)}"]
    for key, v in fields.items():
        if key == "accounts":
            lines += ["accounts = ["] + [f"  {value(a)}," for a in v] + ["]"]
        else:
            lines.append(f"{key} = {value(v)}")
    lines += [f"after.{k} = {value(v)}" for k, v in after.items()]
    return "\n".join(lines) + "\n"


def write(program, cases):
    text = "# Written by programs/blood/gen_cases.py. Do not edit.\n\n" + "\n".join(cases)
    (HERE / program / "cases.toml").write_text(text)


def u64s(*values):
    return [f"u64:{v}" for v in values]


def arithmetic():
    def run(x, factor, rounds):
        for i in range(rounds):
            x = (x % 1_000_003) * factor + i
            if x > TOP:
                return None
        return x

    out = []
    for name, x, f, n, bench in [("ten rounds", 12345, 678, 10, True), ("a thousand rounds", 7, 9999991, 1000, True),
                                 ("no rounds", 99, 1, 0, False), ("zero factor", 5, 0, 3, False), ("overflows", 999_999, TOP, 1, False)]:
        want = run(x, f, n)
        result = {"return_data": u64s(want)} if want is not None else {"expect": "ArithmeticOverflow"}
        out.append(case(name, data=u64s(x, f, n), bench=bench, **result))
    out.append(case("too many rounds", data=u64s(1, 1, 1001), expect="InvalidArgument"))
    out.append(case("short data", data=u64s(1, 1), expect="InvalidInstructionData"))
    out.append(case("long data", data=u64s(1, 1, 1) + ["u8:0"], expect="InvalidInstructionData"))
    write("arithmetic", out)


def accounts():
    def digest(accs):
        named, total = {}, 0
        for a in accs:
            if a.get("again"):
                a = {**named[a["name"]]}
            else:
                named[a["name"]] = a
            size = sum(int(d.split(":")[1]) for d in a.get("data", []))
            flags = [x for x in accs if x["name"] == a["name"]]
            total += a["lamports"] + size + any(x.get("signer") for x in flags) + 2 * any(x.get("writable") for x in flags)
        return total

    def acc(name, size, **more):
        return {"name": name, "lamports": 10_000_000 + size, "data": [f"zero:{size}"], **more}

    sets = {
        "one account": [acc("a", 8)],
        "five accounts": [acc("a", 0, signer=True, writable=True), acc("b", 1), acc("c", 7, writable=True), acc("d", 8), acc("e", 165)],
        "duplicates": [acc("a", 3), acc("b", 200, writable=True), {"name": "a", "again": True}, {"name": "b", "again": True, "writable": True}, acc("c", 9)],
        "eleven accounts": [acc(chr(97 + i), i * 13, writable=i % 2 == 0) for i in range(11)],
        "no accounts": [],
    }
    # A signer with data cannot pay fees but can sign, which is all this needs.
    write("accounts", [case(n, accounts=s, return_data=u64s(digest(s)), bench=n in ("five accounts", "eleven accounts")) for n, s in sets.items()])


TOKEN = {"name": "token"}
RENT = 5_000_000


def rent(size):
    """What an account of `size` bytes needs to be rent-exempt with mainnet's features (SIMD-0437)."""
    return (size + 128) * 2_575


def tokens(name, mint, owner, amount, **more):
    return {"name": name, "owner": "token", "lamports": RENT, "data": [f"tokens:{mint},{owner},{amount}"], "writable": True, **more}


def amm():
    def output(rin, rout, paid_in, fee):
        paid = paid_in * (10_000 - fee) // 10_000
        return rout * paid // (rin + paid)

    def accs(rin, rout, have, fee, flip=False, **change):
        a, b = ("mint_b", "mint_a") if flip else ("mint_a", "mint_b")
        vin, vout = ("vault_b", "vault_a") if flip else ("vault_a", "vault_b")
        hidden = [{"name": m, "owner": "token", "data": ["mint:6"], "hidden": True} for m in ("mint_a", "mint_b")]
        state = {"name": "pool", "pda": ["str:pool"], "owner": "program", "data": ["key:vault_a", "key:vault_b", f"u16:{fee}", "bump:pool"]}
        rows = {
            "user": {"name": "user", "signer": True, "lamports": RENT},
            "pool": state,
            "vin": tokens(vin, a, "pool", rin),
            "vout": tokens(vout, b, "pool", rout),
            "uin": tokens("user_in", a, "user", have),
            "uout": tokens("user_out", b, "user", 0),
            "token": TOKEN,
        }
        for key, patch in change.items():
            rows[key] = patch if patch.get("again") else {**rows[key], **patch}
        return hidden + list(rows.values())

    out = []
    grid = [("small swap", 1_000_000, 2_000_000, 10_000, 30, False, True), ("large reserves", 9 * 10**18, 8 * 10**18, 10**18, 30, False, True),
            ("other direction", 5_000_000, 777_777, 12_345, 100, True, False), ("no fee", 10**12, 10**12, 10**9, 0, False, False)]
    rng = random.Random(7)
    for i in range(12):
        grid.append((f"random {i}", rng.getrandbits(rng.randint(20, 63)) + 1, rng.getrandbits(rng.randint(20, 63)) + 10**6, rng.getrandbits(rng.randint(12, 50)) + 5000, rng.randint(0, 1000), bool(i % 2), False))
    for name, rin, rout, paid, fee, flip, bench in grid:
        want = output(rin, rout, paid, fee)
        vin, vout = ("vault_b", "vault_a") if flip else ("vault_a", "vault_b")
        common = dict(data=u64s(paid, want), accounts=accs(rin, rout, paid + 1, fee, flip))
        if want == 0:
            out.append(case(name, **common, expect="Custom(1)"))
            continue
        out.append(case(name, bench=bench, **common, after={vin: {"tokens": rin + paid}, vout: {"tokens": rout - want}, "user_in": {"tokens": 1}, "user_out": {"tokens": want}}))
    base = (10**6, 10**6, 1000, 30)
    good = output(10**6, 10**6, 500, 30)

    def bad(name, expect, data=None, **change):
        out.append(case(name, data=data or u64s(500, 0), expect=expect, accounts=accs(*base, **change)))

    bad("refuses a worse price than asked", "Custom(1)", data=u64s(500, good + 1))
    bad("refuses an output of zero", "Custom(1)", data=u64s(1, 0))
    bad("refuses a zero input", "InvalidArgument", data=u64s(0, 0))
    bad("refuses more than the user holds", "Custom(1)", data=u64s(1001, 0))
    bad("refuses an unsigned user", "MissingRequiredSignature", user={"signer": False})
    bad("refuses a forged pool", "InvalidAccountOwner", pool={"owner": "system"})
    bad("refuses a pool at another address", "InvalidSeeds", pool={"pda": ["str:poof"]})
    bad("refuses a fee of 100%", "InvalidAccountData", pool={"data": ["key:vault_a", "key:vault_b", "u16:10000", "bump:pool"]})
    bad("refuses a vault of another pool", "InvalidAccountData", vin={"name": "vault_x"}, pool={"data": ["key:pool", "key:vault_b", "u16:30", "bump:pool"]})
    bad("refuses a fake token program", "IncorrectProgramId", token={"name": "fake", "lamports": RENT})
    bad("refuses to trade against an empty vault", "InsufficientFunds", vin=tokens("vault_a", "mint_a", "pool", 0))
    bad("refuses short data", "InvalidInstructionData", data=u64s(500))
    bad("refuses long data", "InvalidInstructionData", data=u64s(500, 0, 0))
    bad("refuses a vault the token program does not own", "InvalidAccountOwner", vin={"owner": "program"})
    write("amm", [c for c in out])


def lending():
    def run(s, now, collateral, shares):
        available, borrowed, index, last, base, below, above, kink, ltv, price = s
        if now > last and borrowed:
            use = borrowed * ONE // (available + borrowed)
            rate = base + (below * use // kink if use <= kink else below + above * (use - kink) // (ONE - kink))
            growth = ceil_div(rate * 1000 * (now - last), YEAR)
            borrowed += ceil_div(borrowed * growth, INDEX_ONE)
            index += ceil_div(index * growth, INDEX_ONE)
        debt = ceil_div(shares * index, INDEX_ONE)
        limit = collateral * price // ONE * ltv // ONE
        return [available, borrowed, index, now, base, below, above, kink, ltv, price], debt, debt <= limit

    def reserve(s, **more):
        return [{"name": "reserve", "owner": "program", "writable": True, "data": u64s(*s), **more}]

    rates = (20_000_000, 80_000_000, 1_000_000_000, 800_000_000, 750_000_000, 25 * ONE)
    start = 1_700_000_000
    out = []
    table = [
        ("a day below the kink", (6 * 10**11, 4 * 10**11, INDEX_ONE, start) + rates, start + 86_400, 10**10, 10**10, True),
        ("a week above the kink", (10**17, 9 * 10**17, 1_234_567_890_123, start) + rates, start + 604_800, 10**17, 10**15, True),
        ("no time passed", (10**12, 10**12, INDEX_ONE, start) + rates, start, 10**10, 10**10, False),
        ("nothing borrowed", (10**12, 0, INDEX_ONE, start) + rates, start + 99, 0, 0, False),
        ("exactly at the kink", (2 * 10**11, 8 * 10**11, INDEX_ONE, start) + rates, start + 1, 10**10, 10**10, False),
        ("too much debt", (10**12, 10**12, INDEX_ONE, start) + rates, start + 86_400, 10, 10**10, False),
    ]
    rng = random.Random(11)
    for i in range(14):
        s = (rng.getrandbits(rng.randint(1, 60)), rng.getrandbits(rng.randint(1, 60)) + 1, INDEX_ONE + rng.getrandbits(41), start - rng.randint(0, 10**7)) + rates
        table.append((f"random {i}", s, start, rng.getrandbits(50), rng.getrandbits(50), False))
    for name, s, now, collateral, shares, bench in table:
        state, debt, healthy = run(s, now, collateral, shares)
        common = dict(now=now, data=u64s(collateral, shares), accounts=reserve(s))
        if healthy:
            out.append(case(name, bench=bench, **common, return_data=u64s(debt), after={"reserve": {"data": u64s(*state)}}))
        else:
            out.append(case(name, **common, expect="Custom(2)", after={"reserve": {"data": u64s(*s)}}))
    fine = table[0][1]

    def bad(name, expect, s=fine, now=start + 1, data=None, **more):
        out.append(case(name, now=now, expect=expect, data=data or u64s(10**10, 1), accounts=reserve(s, **more)))

    bad("refuses a clock that went back", "InvalidAccountData", now=start - 1)
    bad("refuses a forged reserve", "InvalidAccountOwner", owner="system")
    bad("refuses a read-only reserve", "InvalidArgument", writable=False)
    bad("refuses a reserve that was never set up", "InvalidAccountData", s=(0,) * 10, now=0, data=u64s(0, 10**15))
    bad("refuses an index below 1", "InvalidAccountData", s=fine[:2] + (INDEX_ONE - 1,) + fine[3:], now=start)
    bad("refuses a kink of 100%", "InvalidAccountData", s=fine[:7] + (ONE,) + fine[8:])
    bad("refuses a short reserve", "InvalidAccountData", s=fine[:9])
    bad("refuses totals that overflow", "ArithmeticOverflow", s=(TOP, TOP) + fine[2:])
    bad("refuses short data", "InvalidInstructionData", data=u64s(1))
    write("lending", out)


def vault():
    def accs(held, **change):
        rows = {"owner": {"name": "owner", "signer": True, "writable": True, "lamports": 10**10},
                "vault": {"name": "vault", "pda": ["str:vault", "key:owner"], "writable": True, "lamports": held},
                "system": {"name": "system"}}
        for key, patch in change.items():
            rows[key] = patch if patch.get("again") else {**rows[key], **patch}
        return list(rows.values())

    def data(action, amount):
        return [f"u8:{action}", "bump:vault", f"u64:{amount}"]

    held = 2 * 10**9
    out = [
        case("deposits", bench=True, data=data(0, 10**9), accounts=accs(held), after={"owner": {"lamports": 9 * 10**9}, "vault": {"lamports": 3 * 10**9}}),
        case("withdraws", bench=True, data=data(1, 10**9), accounts=accs(held), after={"owner": {"lamports": 11 * 10**9}, "vault": {"lamports": 10**9}}),
        case("withdraws everything", data=data(1, held), accounts=accs(held), after={"owner": {"lamports": 12 * 10**9}}),
        case("refuses more than it holds", expect="Custom(1)", data=data(1, held + 1), accounts=accs(held)),
        case("refuses an unsigned owner", expect="MissingRequiredSignature", data=data(1, 1), accounts=accs(held, owner={"signer": False})),
        case("refuses another owner's vault", expect="InvalidSeeds", data=data(1, 1), accounts=[{"name": "victim", "hidden": True}] + accs(held, vault={"pda": ["str:vault", "key:victim"]})),
        case("refuses a wrong bump", expect="InvalidSeeds", data=["u8:1", "u8:0", "u64:1"], accounts=accs(held)),
        case("refuses a wrong bump for a deposit", expect="InvalidSeeds", data=["u8:0", "u8:0", "u64:1"], accounts=accs(held)),
        # These seeds and this bump do give this address, but no program can sign for it. A deposit there
        # would be lost. A withdrawal has to be signed, so the runtime refuses it.
        case("refuses to deposit where nobody can withdraw", expect="InvalidSeeds", data=data(0, 1), accounts=accs(held, vault={"on_curve": True})),
        case("cannot withdraw from an address on the curve", expect="ProgramFailedToComplete", log="Provided seeds do not result in a valid address", data=data(1, 1), accounts=accs(held, vault={"on_curve": True})),
        case("refuses zero", expect="InvalidArgument", data=data(0, 0), accounts=accs(held)),
        case("refuses an unknown action", expect="InvalidInstructionData", data=data(2, 1), accounts=accs(held)),
        case("refuses a fake system program", expect="IncorrectProgramId", data=data(0, 1), accounts=accs(held, system={"name": "fake", "lamports": RENT})),
        case("refuses long data", expect="InvalidInstructionData", data=data(0, 1) + ["u8:0"], accounts=accs(held)),
    ]
    write("vault", out)


def escrow():
    def accs(**change):
        rows = {
            "taker": {"name": "taker", "signer": True, "lamports": RENT},
            "maker": {"name": "maker", "writable": True, "lamports": RENT},
            "escrow": {"name": "escrow", "pda": ["str:escrow", "key:maker"], "owner": "program", "writable": True, "lamports": 3 * 10**6,
                       "data": ["key:maker", "key:wanted", "key:offered", "u64:700", "bump:escrow", "zero:8"]},
            "vault": tokens("vault", "offered", "escrow", 900),
            "to": tokens("taker_offered", "offered", "taker", 5),
            "from": tokens("taker_wanted", "wanted", "taker", 1000),
            "paid": tokens("maker_wanted", "wanted", "maker", 0),
            "token": TOKEN,
        }
        for key, patch in change.items():
            rows[key] = patch if patch.get("again") else {**rows[key], **patch}
        hidden = [{"name": m, "owner": "token", "data": ["mint:6"], "hidden": True} for m in ("wanted", "offered", "mallory")]
        return hidden + list(rows.values())

    out = [case("settles", bench=True, data=["u64:900"], accounts=accs(), after={
        "taker_offered": {"tokens": 905}, "taker_wanted": {"tokens": 300}, "maker_wanted": {"tokens": 700},
        "maker": {"lamports": RENT + 3 * 10**6 + RENT}, "escrow": {"exists": False}, "vault": {"exists": False}})]

    def bad(name, expect, data=("u64:900",), **change):
        out.append(case(name, expect=expect, data=list(data), accounts=accs(**change)))

    bad("refuses an unsigned taker", "MissingRequiredSignature", taker={"signer": False})
    bad("refuses a taker without the funds", "Custom(1)", **{"from": tokens("taker_wanted", "wanted", "taker", 699)})
    bad("refuses a forged escrow", "InvalidAccountOwner", escrow={"owner": "system"})
    bad("refuses a payment to someone else", "InvalidAccountOwner", paid=tokens("maker_wanted", "wanted", "mallory", 0))
    bad("refuses a payment in another mint", "InvalidAccountData", paid=tokens("maker_wanted", "mallory", "maker", 0))
    bad("refuses a vault of another escrow", "InvalidAccountOwner", vault=tokens("vault", "offered", "mallory", 900))
    bad("refuses a vault of another mint", "InvalidAccountData", vault=tokens("vault", "mallory", "escrow", 900))
    bad("refuses the wrong maker", "InvalidAccountData", escrow={"data": ["key:mallory", "key:wanted", "key:offered", "u64:700", "bump:escrow", "zero:8"]})
    bad("refuses a wrong bump", "InvalidSeeds", escrow={"data": ["key:maker", "key:wanted", "key:offered", "u64:700", "u8:0", "zero:8"]})
    bad("refuses a fake token program", "IncorrectProgramId", token={"name": "fake", "lamports": RENT})
    bad("refuses no data", "InvalidInstructionData", data=[])
    bad("refuses long data", "InvalidInstructionData", data=["u64:900", "u8:0"])
    bad("refuses a vault that holds less than asked for", "InsufficientFunds", data=["u64:901"])
    bad("refuses an empty vault", "InsufficientFunds", data=["u64:0"], vault=tokens("vault", "offered", "escrow", 0))
    bad("refuses to pay the maker from the maker's account", "InvalidArgument", 
        **{"from": tokens("maker_wanted", "wanted", "maker", 1000)}, paid={"name": "maker_wanted", "again": True, "writable": True})
    write("escrow", out)


def small():
    pda = [{"name": "authority", "lamports": RENT}, {"name": "vault", "pda": ["str:vault", "key:authority"], "lamports": RENT}]
    other = [pda[0], {"name": "vault", "lamports": RENT}]
    write("pda", [
        case("finds the bump", bench=True, data=["u8:0"], accounts=pda),
        case("checks a known bump", bench=True, data=["u8:1", "bump:vault"], accounts=pda),
        case("refuses another address", expect="InvalidSeeds", data=["u8:0"], accounts=other),
        case("refuses a wrong bump", expect="InvalidSeeds", data=["u8:1", "u8:0"], accounts=pda),
        case("refuses an unknown mode", expect="InvalidInstructionData", data=["u8:2"], accounts=pda),
        case("refuses no data", expect="InvalidInstructionData", accounts=pda),
        case("refuses long data", expect="InvalidInstructionData", data=["u8:0", "u8:0"], accounts=pda),
        case("refuses one account", expect="NotEnoughAccountKeys", data=["u8:0"], accounts=pda[:1]),
    ])
    pay = [{"name": "from", "signer": True, "writable": True, "lamports": 10**10}, {"name": "to", "writable": True, "lamports": 10**9}, {"name": "system"}]
    write("cpi", [
        case("transfers", bench=True, data=u64s(5), accounts=pay, after={"from": {"lamports": 10**10 - 5}, "to": {"lamports": 10**9 + 5}}),
        case("refuses an unsigned payer", expect="MissingRequiredSignature", data=u64s(5), accounts=[{**pay[0], "signer": False}] + pay[1:]),
        case("fails when the callee fails", expect="Custom(1)", data=u64s(10**11), accounts=pay),
        case("refuses a fake system program", expect="IncorrectProgramId", data=u64s(5), accounts=pay[:2] + [{"name": "fake", "lamports": RENT}]),
        case("refuses short data", expect="InvalidInstructionData", data=["u8:1"], accounts=pay),
        case("transfers to itself", data=u64s(5), accounts=[pay[0], {"name": "from", "again": True, "writable": True, "signer": True}, pay[2]], after={"from": {"lamports": 10**10}}),
    ])
    hidden = [{"name": "mint", "owner": "token", "data": ["mint:6"], "hidden": True}]
    move = [tokens("source", "mint", "alice", 1000), tokens("target", "mint", "bob", 1), {"name": "alice", "signer": True, "lamports": RENT}, TOKEN]
    names = hidden + [{"name": "bob", "hidden": True, "lamports": RENT}]
    write("token", [
        case("transfers", bench=True, data=u64s(400), accounts=names + move, after={"source": {"tokens": 600}, "target": {"tokens": 401}}),
        case("refuses more than the balance", expect="Custom(1)", data=u64s(1001), accounts=names + move),
        case("refuses an unsigned authority", expect="MissingRequiredSignature", data=u64s(1), accounts=names + move[:2] + [{**move[2], "signer": False}, TOKEN]),
        case("refuses short data", expect="InvalidInstructionData", data=["u8:1"], accounts=names + move),
        case("refuses long data", expect="InvalidInstructionData", data=u64s(1) + ["u8:0"], accounts=names + move),
        case("refuses a fake token program", expect="IncorrectProgramId", data=u64s(1), accounts=names + move[:3] + [{"name": "fake", "lamports": RENT}]),
    ])


def guards():
    payer = {"name": "payer", "signer": True, "writable": True, "lamports": 10**10}
    system = {"name": "system"}
    record = {"name": "record", "pda": ["str:record"], "writable": True}
    make = ["u8:0", "bump:record"]
    # An account header as the loader writes it, for a signer whose address is all 0xad. The first 8
    # bytes are where a walk that adds up lengths lands once the record has grown by 96 bytes.
    forged = "0x" + "00" * 8 + "ff010100" + "00000000" + "ad" * 32 + "00" * 32 + (5).to_bytes(8, "little").hex() + "00" * 8
    note = {"name": "note", "data": [forged]}
    new = {**record, "missing": True}
    trap = "ProgramFailedToComplete"
    out = [
        case("a resized account cannot forge the next one", expect="IncorrectAuthority", data=make, accounts=[payer, system, new, note, {"name": "stranger", "signer": True, "lamports": RENT}]),
        case("a forged header is not a signature", expect="MissingRequiredSignature", data=make, accounts=[payer, system, new, note, {"name": "note", "again": True}]),
        case("creates an account that was sent lamports first", expect="IncorrectAuthority", data=make, accounts=[payer, system, {**record, "lamports": 1_000_000}, note, {"name": "stranger", "signer": True, "lamports": RENT}]),
        case("refuses to create an account that exists", expect="Custom(0)", data=make, accounts=[payer, system, {**record, "lamports": RENT, "data": ["zero:96"], "owner": "program"}, note]),
    ]
    for held in (1, rent(96) - 1, rent(96), 3_000_000):
        out.append(case(f"needs the payer's signature when the account holds {held}", expect="MissingRequiredSignature", data=make, accounts=[
            {**payer, "signer": False}, system, {**record, "lamports": held}, note, {"name": "stranger", "signer": True, "lamports": RENT}]))
    for size in (42, 4096):
        out.append(case(f"finds a repeated account after closing {size} bytes", data=["u8:1"], return_data=u64s(1), accounts=[
            {"name": "own", "owner": "program", "writable": True, "data": [f"zero:{size}"]}, {"name": "to", "writable": True, "lamports": 10**9}, {"name": "to", "again": True, "writable": True}]))
    pay = [payer, system, {"name": "to", "writable": True, "lamports": 10**9}]
    out += [
        case("refuses to run an overwritten call", expect=trap, log="blood trap: assert", data=["u8:2"], accounts=pay),
        case("refuses to add to an overwritten call", expect=trap, log="blood trap: assert", data=["u8:3"], accounts=pay),
        case("refuses overwritten seeds", expect=trap, log="blood trap: assert", data=["u8:4", "bump:user", "bump:boss"], accounts=[
            {"name": "user", "pda": ["str:user"], "hidden": True}, {"name": "boss", "pda": ["str:boss"]}]),
        case("return data does not touch a call being built", data=["u8:13"], accounts=pay, after={"to": {"lamports": 10**9 + 5}}),
        case("refuses to add to a call its clone has written", expect=trap, log="blood trap: assert", data=["u8:14"], accounts=pay),
        case("refuses to add to seeds their clone has written", expect=trap, log="blood trap: assert", data=["u8:15", "bump:user", "u8:0"], accounts=[{"name": "user", "pda": ["str:user"]}]),
        case("hashes 16 seeds as the runtime does", data=["u8:16", "u8:15", "bump:many"], accounts=[{"name": "many", "pda": [f"u8:{i}" for i in range(15)]}]),
        case("hashes no seed but the bump as the runtime does", data=["u8:16", "u8:0", "bump:many"], accounts=[{"name": "many", "pda": []}]),
        case("the hash refuses another bump", expect="InvalidSeeds", data=["u8:16", "u8:15", "u8:0"], accounts=[{"name": "many", "pda": [f"u8:{i}" for i in range(15)]}]),
        case("the hash refuses overwritten seeds", expect=trap, log="blood trap: assert", data=["u8:17", "bump:user", "bump:boss"], accounts=[
            {"name": "user", "pda": ["str:user"], "hidden": True}, {"name": "boss", "pda": ["str:boss"]}]),
        case("refuses a 33rd account in a call", expect=trap, log="blood trap: assert", data=["u8:5", "u8:33"], accounts=[payer, system]),
        case("passes 32 accounts to a call", data=["u8:5", "u8:32"], accounts=[payer, system]),
        case("finds a bump for 15 seeds", data=["u8:6", "u8:15"], accounts=[]),
        case("refuses to find a bump for 16 seeds", expect=trap, log="blood trap: assert", data=["u8:6", "u8:16"], accounts=[]),
        case("refuses a 17th seed", expect=trap, log="blood trap: assert", data=["u8:6", "u8:17"], accounts=[]),
        case("refuses a seed of 33 bytes", expect=trap, log="blood trap: assert", data=["u8:7"], accounts=[]),
    ]
    a, b = [{"name": n, "owner": "program", "writable": True, "data": ["u64:42"]} for n in "ab"]
    out += [
        case("moves between two accounts", data=["u8:8"], accounts=[a, b], after={"a": {"data": ["u64:32"]}, "b": {"data": ["u64:52"]}}),
        case("refuses to move from an account to itself", expect="InvalidArgument", data=["u8:8"], accounts=[a, {"name": "a", "again": True, "writable": True}]),
        case("reads the last of 255 accounts", data=["u8:9"], return_data=u64s(123_456_789), accounts=[{"name": "own", "lamports": 123_456_789}, {"name": "to", "lamports": 10**9}]
             + [{"name": "to", "again": True}] * 252 + [{"name": "own", "again": True}]),
        case("refuses an offset that wraps around", expect=trap, log="blood trap: assert", data=["u8:10"], accounts=[]),
    ]
    good = tokens("t", "mint", "bob", 77)
    raw = "00" * 64 + (77).to_bytes(8, "little").hex()
    names = [{"name": n, "hidden": True, "lamports": RENT} for n in ("mint", "bob")]
    out += [
        case("reads a token account", data=["u8:11"], return_data=u64s(77), accounts=names + [good]),
        case("refuses a token account that is too short", expect="InvalidAccountData", data=["u8:11"], accounts=names + [{**good, "data": ["zero:164"]}]),
        case("refuses a token account that is too long", expect="InvalidAccountData", data=["u8:11"], accounts=names + [{**good, "data": [*good["data"], "zero:1"]}]),
        case("refuses a mint as a token account", expect="InvalidAccountData", data=["u8:11"], accounts=names + [{**good, "data": ["mint:6"]}]),
        case("refuses an uninitialized token account", expect="UninitializedAccount", data=["u8:11"], accounts=names + [{**good, "data": ["0x" + raw, "zero:93"]}]),
    ]
    for n, at in [(0, 0), (3, 2), (3, 3), (32, 31), (48, 47), (63, 70), (64, 63), (65, 64), (65, 65), (80, 0), (80, 79)]:
        out.append(case(f"compares {n} bytes that differ at {at}", data=["u8:12", f"u8:{n}", f"u8:{at}"], return_data=u64s(int(at >= n)), accounts=[]))
    out.append(case("refuses an unknown op", expect="InvalidInstructionData", data=["u8:99"]))
    write("guards", out)


plain = {"lamports": RENT}
fake = {"name": "fake", **plain}


def broken(title, data, rows, good, bad, **always):
    """One case where all is right, then one for each entry of `bad`: what is wrong, the error, and the
    change that makes it so. A change patches rows by name, or replaces the data. A patch that has a name
    or says `again` replaces its row, and `drop` leaves it out. Every case gets the fields in `always`."""
    def accs(patch):
        merged = {k: (patch[k] if patch.get(k, {}).get("again") or patch.get(k, {}).get("name") else {**r, **patch.get(k, {})}) for k, r in rows.items()}
        return [{"name": k, **r} for k, r in merged.items() if not r.pop("drop", False)]

    out = [case(title, data=data, accounts=accs({}), **always, **good)]
    for name, expect, *change in bad:
        patch = next((c for c in change if isinstance(c, dict)), {})
        other = next((c for c in change if isinstance(c, list)), data)
        out.append(case(f"{title}: refuses {name}", data=other, expect=expect, accounts=accs(patch), **always))
    return out


def declared():
    """Every check of `solana.Check`: one case where all hold, then one for each that breaks only it."""
    out = []

    def group(*args):
        out.extend(broken(*args))

    group("flags", ["u8:0"], {"signs": {"signer": True, **plain}, "changes": {"writable": True, **plain}}, {}, [
        ("no signature", "MissingRequiredSignature", {"signs": {"signer": False}}),
        ("a read-only account", "InvalidArgument", {"changes": {"writable": False}}),
        ("too few accounts", "NotEnoughAccountKeys", {"changes": {"drop": True}}),
        ("no accounts", "NotEnoughAccountKeys", {"changes": {"drop": True}, "signs": {"drop": True}}),
    ])
    group("owners", ["u8:1"], {"nobody": plain | {"hidden": True}, "ours": {"owner": "program", "data": ["u64:1"]}, "theirs": {"owner": "token", "data": ["mint:6"]},
                               "holder": plain, "by_account": {"owner": "holder", **plain}}, {}, [
        ("another program's account", "InvalidAccountOwner", {"ours": {"owner": "token"}}),
        ("a short account", "InvalidAccountData", {"ours": {"data": ["zero:7"]}}),
        ("a long account", "InvalidAccountData", {"ours": {"data": ["zero:9"]}}),
        ("an account the token program does not own", "InvalidAccountOwner", {"theirs": {"owner": "program"}}),
        ("an account the system program does not own", "InvalidAccountOwner", {"holder": {"owner": "program"}}),
        ("an account that another account does not own", "InvalidAccountOwner", {"by_account": {"owner": "nobody"}}),
    ])
    group("programs", ["u8:2"], {"system": {}, "token": {}, "text": {"name": "token"}, "fixed": {"name": "system"}}, {}, [
        ("a fake system program", "IncorrectProgramId", {"system": fake}),
        ("a fake token program", "IncorrectProgramId", {"token": fake}),
        ("another program than the one given as text", "IncorrectProgramId", {"text": fake}),
        ("another account than the constant one", "InvalidArgument", {"fixed": fake}),
    ])
    book = {"owner": "program", "data": ["u64:9", "key:stored"]}
    named = ["u8:3", "key:given"]
    group("relations", named, {"stored": plain, "book": book, "other": plain, "same": {"name": "other", "again": True}, "given": plain}, {}, [
        ("an address that is not the stored one", "InvalidAccountData", {"book": {"data": ["u64:9", "key:other"]}}),
        ("a forged account that stores the address", "InvalidAccountOwner", {"book": {"owner": "system"}}),
        ("the first account that must differ", "InvalidArgument", {"other": {"name": "stored", "again": True}, "same": {"name": "stored", "again": True}}),
        ("the second account that must differ", "InvalidArgument", {"other": {"name": "book", "again": True}, "same": {"name": "book", "again": True}}),
        ("two accounts that must be the same", "InvalidArgument", {"same": plain | {"name": "stranger"}}),
        ("an address that is not the given one", "InvalidAccountData", ["u8:3", "key:other"]),
        ("short data", "InvalidInstructionData", ["u8:3", "zero:31"]),
        ("long data", "InvalidInstructionData", ["u8:3", "key:given", "u8:0"]),
    ])
    def note(holder="holder", kind=7, bump="u8:0"):
        return [f"u16:{kind}", f"key:{holder}", "u64:5", bump]

    group("states", ["u8:4"], {"note": {"owner": "program", "data": note()}, "holder": plain}, {"return_data": u64s(5)}, [
        ("another program's account", "InvalidAccountOwner", {"note": {"owner": "token"}}),
        ("a short account", "InvalidAccountData", {"note": {"data": note()[:3]}}),
        ("a long account", "InvalidAccountData", {"note": {"data": note() + ["u8:0"]}}),
        ("another kind of account", "InvalidAccountData", {"note": {"data": note(kind=8)}}),
        ("a kind whose second byte differs", "InvalidAccountData", {"note": {"data": note(kind=7 + 256)}}),
        ("an account that was never set up", "InvalidAccountData", {"note": {"data": ["zero:43"]}}),
        ("another holder", "InvalidAccountData", {"note": {"data": note("note")}}),
    ])

    def mint(authority="who", some=1, ready=1):
        return [f"u32:{some}", f"key:{authority}", "u64:1000", "u8:6", f"u8:{ready}", "zero:36"]

    def held(mint="mint", owner="who"):
        return {"owner": "token", "data": [f"tokens:{mint},{owner},77"]}

    def shared(delegate=0, allowed=0, closer=0):
        """`held` with others who have a right to it, spelled out byte by byte."""
        return {"owner": "token", "data": ["key:mint", "key:who", "u64:77", f"u32:{delegate}", "key:mallory", "u8:1", "zero:12", f"u64:{allowed}", f"u32:{closer}", "key:mallory"]}

    group("tokens", ["u8:5"], {"mallory": plain | {"hidden": True}, "who": plain, "mint": {"owner": "token", "data": mint()}, "held": held(), "more": held(), "again": {"name": "who", "again": True}},
          {"return_data": u64s(1077)}, [
        ("a mint the token program does not own", "InvalidAccountOwner", {"mint": {"owner": "program"}}),
        ("a mint that is too short", "InvalidAccountData", {"mint": {"data": ["zero:81"]}}),
        ("a mint that was never set up", "UninitializedAccount", {"mint": {"data": mint(ready=0)}}),
        ("a mint that someone else controls", "InvalidAccountOwner", {"mint": {"data": mint("mallory")}}),
        ("a mint that nobody controls", "InvalidAccountOwner", {"mint": {"data": mint(some=0)}}),
        ("tokens the token program does not own", "InvalidAccountOwner", {"held": {"owner": "program"}}),
        ("a mint in place of tokens", "InvalidAccountData", {"held": {"data": mint()}}),
        ("tokens that were never set up", "UninitializedAccount", {"held": {"data": ["zero:165"]}}),
        ("tokens of another mint", "InvalidAccountData", {"held": held("mallory"), "more": held("mallory")}),
        ("someone else's tokens", "InvalidAccountOwner", {"held": held(owner="mallory"), "more": held(owner="mallory"), "again": {"name": "mallory", "again": True}}),
        ("tokens of another mint than the first ones", "InvalidAccountData", {"more": held("mallory")}),
        ("tokens of another holder than the first ones", "InvalidAccountOwner", {"more": held(owner="mallory")}),
        ("tokens that a delegate may move", "InvalidAccountOwner", {"more": shared(delegate=1, allowed=77)}),
        ("a delegate who may move nothing yet", "InvalidAccountOwner", {"more": shared(delegate=1)}),
        ("tokens whose account someone else may close", "InvalidAccountOwner", {"more": shared(closer=1)}),
        ("an account that is not the holder", "InvalidAccountData", {"again": plain | {"name": "stranger"}}),
    ])
    # Without `exclusive` the other two are accepted, and so is an address that was left behind by a right that ended.
    rights = {"mallory": plain | {"hidden": True}, "who": plain, "mint": {"owner": "token", "data": mint()}, "held": shared(1, 77, 1), "more": shared(), "again": {"name": "who", "again": True}}
    out.append(case("tokens: `authority` alone allows a delegate and a close authority", data=["u8:5"], accounts=[{"name": k, **r} for k, r in rights.items()], return_data=u64s(1077)))
    pda = {"pda": ["str:note", "key:holder", "u64:5"], "owner": "program", "data": note(bump="bump:note")}
    raw = {"owner": "program", "data": ["u64:5", "bump:note"]}
    twice = {"name": "note", "again": True}
    elsewhere = plain | {"name": "stranger"}
    group("addresses", ["u8:6", "u64:5", "bump:note"], {"holder0": plain | {"name": "holder", "hidden": True}, "note": pda, "holder": {"name": "holder", "again": True}, "given": twice, "raw": raw, "found": twice, "again": twice}, {}, [
        ("an account at another address", "InvalidSeeds", {"note": {"pda": ["str:note", "key:holder", "u64:6"]}}),
        ("a stored bump that is not the account's", "InvalidSeeds", {"note": {"data": note(bump="u8:0")}}),
        ("an address of another holder", "InvalidSeeds", {"holder": elsewhere}),
        ("another account for the given parts", "InvalidSeeds", {"given": elsewhere}),
        ("a given part that differs", "InvalidSeeds", ["u8:6", "u64:6", "bump:note"]),
        ("a given bump that differs", "InvalidSeeds", ["u8:6", "u64:5", "u8:0"]),
        ("another account than the search finds", "InvalidSeeds", {"found": elsewhere}),
        ("another account for the stored parts", "InvalidSeeds", {"again": elsewhere}),
        ("a stored bump at a position that differs", "InvalidSeeds", {"raw": {"data": ["u64:5", "u8:0"]}}),
    ])
    payer = {"signer": True, "writable": True, "lamports": 10**10}
    new = {"pda": ["str:note", "key:payer", "u64:5"], "writable": True, "missing": True}
    other = {"pda": ["str:other", "key:program"], **plain}
    cost = rent(43)
    made = {"data": ["u16:7", "key:payer", "u64:5", "bump:note"], "owner": "program", "lamports": cost}
    rows = {"payer": payer, "note": new, "other": other, "system": {}}
    make = ["u8:7", "u64:5"]
    group("creation", make, rows, {"after": {"note": made, "payer": {"lamports": 10**10 - cost}}}, [
        ("an unsigned payer", "MissingRequiredSignature", {"payer": {"signer": False}}),
        ("a read-only payer", "InvalidArgument", {"payer": {"writable": False}}),
        ("a read-only new account", "InvalidArgument", {"note": {"writable": False}}),
        ("an account that exists", "AccountAlreadyInitialized", {"note": {"missing": False, "owner": "program", "data": note("payer", bump="bump:note")}}),
        ("an empty account that this program owns", "AccountAlreadyInitialized", {"note": {"missing": False, "owner": "program", **plain}}),
        ("a new account at another address", "InvalidSeeds", {"note": {"pda": ["str:note", "key:payer", "u64:6"]}}),
        ("another number than the address is for", "InvalidSeeds", ["u8:7", "u64:6"]),
        ("another account at the second address", "InvalidSeeds", {"other": plain | {"name": "stranger"}}),
        ("a fake system program", "IncorrectProgramId", {"system": fake}),
    ])
    for sent in (1, cost - 1, cost, 10**7):
        sent_rows = rows | {"note": {**new, "missing": False, "lamports": sent}}
        out.append(case(f"creation: works when someone sent {sent} lamports first", data=make, accounts=[{"name": k, **r} for k, r in sent_rows.items()],
                        after={"note": {**made, "lamports": max(sent, cost)}, "payer": {"lamports": 10**10 - max(cost - sent, 0)}}))
    group("vacancy", ["u8:8"], {"new": {"writable": True, "missing": True}}, {}, [
        ("an account with data", "AccountAlreadyInitialized", {"new": {"missing": False, "data": ["u8:0"]}}),
        ("another program's account", "AccountAlreadyInitialized", {"new": {"missing": False, "owner": "token", **plain}}),
        ("a read-only account", "InvalidArgument", {"new": {"writable": False}}),
    ])
    fields = ["u8:200", "u8:255", "u16:65535", "u32:4294967295", "u64:9", "i64:-5", "key:token", "key:token"]
    group("data", fields, {}, {"return_data": u64s(255 + 65535 + 4294967295 + 9)}, [
        ("a short last field", "InvalidInstructionData", fields[:-1] + ["zero:31"]),
        ("one byte too many", "InvalidInstructionData", fields + ["u8:0"]),
        ("fields that differ", "Custom(1)", fields[:-1] + ["key:system"]),
        ("a wrong sign", "Custom(2)", fields[:5] + ["i64:5"] + fields[6:]),
    ])
    out += [
        case("neither accounts nor data", data=["u8:10"], return_data=u64s(1)),
        case("an instruction without data fields ignores what follows its tag", data=["u8:10", "u8:9"], return_data=u64s(1)),
        case("refuses no data", expect="InvalidInstructionData"),
        case("refuses the place of a variant that has its own tag", expect="InvalidInstructionData", data=["u8:9"]),
        case("refuses an unknown tag", expect="InvalidInstructionData", data=["u8:11"]),
        case("allows more accounts than declared", data=["u8:0"], accounts=[{"name": "signs", "signer": True, **plain}, {"name": "changes", "writable": True, **plain}, {"name": "extra", **plain}]),
        case("allows one account to be two of those declared", data=["u8:0"], accounts=[{"name": "signs", "signer": True, "writable": True, **plain}, {"name": "signs", "again": True, "signer": True, "writable": True}]),
    ]
    write("declared", out)
    # The same programs with declared accounts run the same cases.
    for name in ("counter", "escrow"):
        (HERE / f"declared_{name}/cases.toml").write_text((HERE / f"{name}/cases.toml").read_text())


def bag(mint, owner, amount, **more):
    """A token account without its name, for a row."""
    return {k: v for k, v in tokens("", mint, owner, amount, **more).items() if k != "name"}


NEW = {"writable": True, "missing": True}


def escrow_app():
    hidden = {m: {"owner": "token", "data": ["mint:6"], "hidden": True} for m in ("offered", "wanted")} | {"mallory": plain | {"hidden": True}}
    listed = {m: {"owner": "token", "data": ["mint:6"]} for m in ("offered", "wanted")}
    signer = {"signer": True, "writable": True, "lamports": 10**10}
    paid = rent(138) + rent(165)  # the escrow and its vault

    def record(price=700, maker="maker", vault="vault", kind=1, bump="bump:escrow"):
        return [f"u8:{kind}", bump, f"key:{maker}", "key:wanted", "key:offered", f"key:{vault}", f"u64:{price}"]

    program = {"token": {}}
    make = {"mallory": hidden["mallory"], "maker": signer, "escrow": {"pda": ["str:escrow", "key:maker"], **NEW}, "vault": {"pda": ["str:vault", "key:escrow"], **NEW},
            **listed, "maker_offered": bag("offered", "maker", 1000), **program, "system": {}}
    made = {"escrow": {"data": record(), "owner": "program", "lamports": rent(138)}, "vault": {"data": ["tokens:offered,escrow,900"], "owner": "token", "lamports": rent(165)},
            "maker_offered": {"tokens": 100}, "maker": {"lamports": 10**10 - paid}}
    ask = ["u8:0", "u64:900", "u64:700"]
    out = broken("make", ask, make, {"after": made}, [
        ("an unsigned maker", "MissingRequiredSignature", {"maker": {"signer": False}}),
        ("a read-only maker", "InvalidArgument", {"maker": {"writable": False}}),
        ("a read-only escrow", "InvalidArgument", {"escrow": {"writable": False}}),
        ("a read-only vault", "InvalidArgument", {"vault": {"writable": False}}),
        ("a read-only source", "InvalidArgument", {"maker_offered": {"writable": False}}),
        ("a second escrow of the same maker", "AccountAlreadyInitialized", {"escrow": {"missing": False, "owner": "program", "data": record()}}),
        ("a vault that exists", "AccountAlreadyInitialized", {"vault": {"missing": False, **bag("offered", "escrow", 5)}}),
        ("another maker's escrow", "InvalidSeeds", {"escrow": {"pda": ["str:escrow", "key:mallory"]}}),
        ("a vault at another address", "InvalidSeeds", {"vault": {"pda": ["str:vault", "key:maker"]}}),
        ("an offered mint that is none", "InvalidAccountOwner", {"offered": {"owner": "system"}}),
        ("a wanted mint that is none", "InvalidAccountData", {"wanted": {"data": ["zero:165"]}}),
        ("a mint that was never set up", "UninitializedAccount", {"wanted": {"data": ["zero:82"]}}),
        ("one mint for both sides", "InvalidArgument", {"wanted": {"name": "offered", "again": True}}),
        ("a fake token program", "IncorrectProgramId", {"token": fake}),
        ("a fake system program", "IncorrectProgramId", {"system": fake}),
        ("to offer nothing", "InvalidArgument", ["u8:0", "u64:0", "u64:700"]),
        ("a price of nothing", "InvalidArgument", ["u8:0", "u64:900", "u64:0"]),
        ("more than the maker has", "Custom(1)", ["u8:0", "u64:1001", "u64:700"]),
        ("someone else's tokens", "Custom(4)", {"maker_offered": bag("offered", "mallory", 1000)}),
        ("tokens of another mint", "Custom(3)", {"maker_offered": bag("wanted", "maker", 1000)}),
        ("short data", "InvalidInstructionData", ask[:2]),
        ("long data", "InvalidInstructionData", ask + ["u8:0"]),
        ("too few accounts", "NotEnoughAccountKeys", {"system": {"drop": True}}),
    ])
    early = {**make, "escrow": {**make["escrow"], "missing": False, "lamports": 1}, "vault": {**make["vault"], "missing": False, "lamports": 10**7}}
    out.append(case("make: works when a stranger sent lamports to both addresses first", data=ask, accounts=[{"name": k, **r} for k, r in early.items()],
                    after=made | {"vault": {**made["vault"], "lamports": 10**7}, "maker": {"lamports": 10**10 - rent(138) + 1}}))

    held = 5 * 10**6
    state = {"pda": ["str:escrow", "key:maker"], "owner": "program", "writable": True, "lamports": held, "data": record()}
    vault = {"pda": ["str:vault", "key:escrow"], **bag("offered", "escrow", 900)}
    # Anyone can make another token account that belongs to the escrow, and put it in the vault's place.
    dust = {"hidden": True, **bag("offered", "escrow", 900)}
    swapped = {"vault": {"hidden": True}, "dust": {"hidden": False}}
    base = {**hidden, "maker0": {"name": "maker", "hidden": True, **plain}}
    take = {**base, "taker": {"signer": True, **plain}, "maker": {"name": "maker", "again": True, "writable": True}, "escrow": state, "vault": vault, "dust": dust,
            "taker_offered": bag("offered", "taker", 5), "taker_wanted": bag("wanted", "taker", 1000), "maker_wanted": bag("wanted", "maker", 1), **program}
    pay = ["u8:1", "u64:900", "u64:700"]
    stranger = {"name": "stranger", "writable": True, **plain}
    gone = {"escrow": {"exists": False}, "vault": {"exists": False}}
    out += broken("take", pay, take, {"after": gone | {
        "taker_offered": {"tokens": 905}, "taker_wanted": {"tokens": 300}, "maker_wanted": {"tokens": 701}, "maker": {"lamports": RENT + held + RENT}}}, [
        ("an unsigned taker", "MissingRequiredSignature", {"taker": {"signer": False}}),
        ("a read-only maker", "InvalidArgument", {"maker": {"name": "maker", "again": True}}),
        ("a read-only escrow", "InvalidArgument", {"escrow": {"writable": False}}),
        ("a read-only vault", "InvalidArgument", {"vault": {"writable": False}}),
        ("a read-only target", "InvalidArgument", {"taker_offered": {"writable": False}}),
        ("a read-only source", "InvalidArgument", {"taker_wanted": {"writable": False}}),
        ("a read-only account of the maker", "InvalidArgument", {"maker_wanted": {"writable": False}}),
        ("to refund someone else", "InvalidAccountData", {"maker": stranger}),
        ("a forged escrow", "InvalidAccountOwner", {"escrow": {"owner": "system"}}),
        ("a record of another length", "InvalidAccountData", {"escrow": {"data": record() + ["u8:0"]}}),
        ("a record of another kind", "InvalidAccountData", {"escrow": {"data": record(kind=2)}}),
        ("an escrow at another address", "InvalidSeeds", {"escrow": {"pda": ["str:escrow", "key:mallory"]}}),
        ("a bump that is not the escrow's", "InvalidSeeds", {"escrow": {"data": record(bump="u8:0")}}),
        ("another account of the escrow in place of its vault", "InvalidAccountData", swapped),
        ("a vault the token program does not own", "InvalidAccountOwner", {"vault": {"owner": "program"}}),
        ("to pay from the maker's account", "InvalidArgument", {"taker_wanted": {**bag("wanted", "maker", 1000), "name": "maker_wanted"}, "maker_wanted": {"name": "maker_wanted", "again": True, "writable": True}}),
        ("a payment to someone else", "InvalidAccountOwner", {"maker_wanted": bag("wanted", "mallory", 1)}),
        ("a payment in another mint", "InvalidAccountData", {"maker_wanted": bag("offered", "maker", 1)}),
        ("a fake token program", "IncorrectProgramId", {"token": fake}),
        ("a price above the most to pay", "Custom(6000)", ["u8:1", "u64:900", "u64:699"]),
        ("less than the least to get", "InsufficientFunds", ["u8:1", "u64:901", "u64:700"]),
        ("an empty vault", "InsufficientFunds", ["u8:1", "u64:0", "u64:700"], {"vault": bag("offered", "escrow", 0)}),
        ("a taker without the funds", "Custom(1)", {"taker_wanted": bag("wanted", "taker", 699)}),
        ("to pay with someone else's tokens", "Custom(4)", {"taker_wanted": bag("wanted", "mallory", 1000)}),
        ("a payment from another mint", "Custom(3)", {"taker_wanted": bag("offered", "taker", 1000)}),
        ("a target of another mint", "Custom(3)", {"taker_offered": bag("wanted", "taker", 5)}),
        ("short data", "InvalidInstructionData", pay[:2]),
        ("long data", "InvalidInstructionData", pay + ["u8:0"]),
    ])
    cancel = {**hidden, "maker": {"signer": True, "writable": True, **plain}, "escrow": state, "vault": vault, "dust": dust, "maker_offered": bag("offered", "maker", 100), **program}
    out += broken("cancel", ["u8:2"], cancel, {"after": gone | {"maker_offered": {"tokens": 1000}, "maker": {"lamports": RENT + held + RENT}}}, [
        ("an unsigned maker", "MissingRequiredSignature", {"maker": {"signer": False}}),
        ("a read-only maker", "InvalidArgument", {"maker": {"writable": False}}),
        ("a read-only escrow", "InvalidArgument", {"escrow": {"writable": False}}),
        ("a read-only vault", "InvalidArgument", {"vault": {"writable": False}}),
        ("a read-only target", "InvalidArgument", {"maker_offered": {"writable": False}}),
        ("someone else's escrow", "InvalidAccountData", {"escrow": {"data": record(maker="mallory")}}),
        ("a forged escrow", "InvalidAccountOwner", {"escrow": {"owner": "system"}}),
        ("a bump that is not the escrow's", "InvalidSeeds", {"escrow": {"data": record(bump="u8:0")}}),
        ("another account of the escrow in place of its vault", "InvalidAccountData", swapped),
        ("a fake token program", "IncorrectProgramId", {"token": fake}),
        ("a target of another mint", "Custom(3)", {"maker_offered": bag("wanted", "maker", 1)}),
    ])
    out.append(case("cancel: gives back an empty vault", data=["u8:2"], accounts=[{"name": k, **r} for k, r in (cancel | {"vault": {**vault, **bag("offered", "escrow", 0)}}).items()], after=gone | {"maker_offered": {"tokens": 100}}))
    # A story: each case starts from what the one before it must have left, so together they are one long use.
    # The specification alone says what that is, and tokens and lamports must add up in it at every step.
    rng = random.Random(17)
    mine, theirs, lamports = {"offered": 10**6, "wanted": 0}, {"offered": 0, "wanted": 10**6}, 10**10
    rents = rent(138), rent(165)
    deal = None
    for i in range(24):
        have = {"maker_offered": bag("offered", "maker", mine["offered"]), "maker_wanted": bag("wanted", "maker", mine["wanted"]),
                "taker_offered": bag("offered", "taker", theirs["offered"]), "taker_wanted": bag("wanted", "taker", theirs["wanted"])}
        maker, wrong = {"maker": {**signer, "lamports": lamports}}, {}
        if not deal:
            what, deal = "make", (rng.randint(1, mine["offered"] // 3), rng.randint(1, 30_000))
            data, given = ["u8:0", *u64s(*deal)], make | maker
            mine["offered"] -= deal[0]
            lamports -= sum(rents)
        else:
            what = rng.choice(["take", "take", "cancel", "take for less", "take more"])
            given = (cancel | maker if what == "cancel" else take | {"maker0": {"name": "maker", "hidden": True, "lamports": lamports}}) | {
                "escrow": {**state, "data": record(deal[1]), "lamports": rents[0]}, "vault": {**vault, **bag("offered", "escrow", deal[0]), "lamports": rents[1]}}
            data = ["u8:2"] if what == "cancel" else ["u8:1", *u64s(deal[0] + (what == "take more"), deal[1] - (what == "take for less"))]
            wrong = {"take for less": {"expect": "Custom(6000)"}, "take more": {"expect": "InsufficientFunds"}}.get(what, {})
            if not wrong:
                (mine if what == "cancel" else theirs)["offered"] += deal[0]
                if what == "take":
                    mine["wanted"] += deal[1]
                    theirs["wanted"] -= deal[1]
                lamports += sum(rents)
                deal = None
        given = {k: r | have.get(k, {}) for k, r in given.items()}
        held = {"maker_offered": mine["offered"], "maker_wanted": mine["wanted"], "taker_offered": theirs["offered"], "taker_wanted": theirs["wanted"], "vault": deal[0] if deal else 0}
        assert held["maker_offered"] + held["taker_offered"] + held["vault"] == 10**6 == held["maker_wanted"] + held["taker_wanted"]
        assert lamports + (sum(rents) if deal else 0) == 10**10
        ends = {k: {"tokens": n} for k, n in held.items() if k in given and (k != "vault" or deal)} | {"maker": {"lamports": lamports}} | ({} if deal else gone)
        out.append(case(f"story, step {i + 1}: {what}", data=data, accounts=[{"name": k, **r} for k, r in given.items()], after=ends, **wrong))
    out.append(case("refuses an unknown instruction", expect="InvalidInstructionData", data=["u8:3"]))
    out.append(case("refuses no data", expect="InvalidInstructionData"))
    write("escrow_app", out)


def amm_app():
    LOCKED = 1000

    def deposit(ra, rb, supply, a, b):
        every = supply + LOCKED
        if not supply:
            return isqrt(a * b) - LOCKED, a, b
        shares = min(a * every // ra, b * every // rb)
        return shares, ceil_div(shares * ra, every), ceil_div(shares * rb, every)

    hidden = {"mallory": plain | {"hidden": True}, "user0": plain | {"name": "user", "hidden": True}}
    mints = {m: {"owner": "token", "data": ["mint:6"]} for m in ("mint_a", "mint_b")}
    quiet = {m: r | {"hidden": True} for m, r in mints.items()}

    def seeds(fee):
        return ["str:pool", "key:mint_a", "key:mint_b", f"u16:{fee}"]

    def record(fee, kind=1, bump="bump:pool", a="vault_a", b="vault_b", shares="shares"):
        return [f"u8:{kind}", bump, f"u16:{fee}", "key:mint_a", "key:mint_b", f"key:{a}", f"key:{b}", f"key:{shares}"]

    def share_mint(supply, authority="pool"):
        return ["u32:1", f"key:{authority}", f"u64:{supply}", "u8:6", "u8:1", "zero:36"]

    parts = {n: {"pda": [f"str:{n}", "key:pool"]} for n in ("vault_a", "vault_b", "shares")}
    paid = rent(164) + 2 * rent(165) + rent(82)
    create = {**quiet, "mallory": hidden["mallory"], "payer": {"signer": True, "writable": True, "lamports": 10**10}, "pool": {"pda": seeds(30), **NEW},
              "a": {"name": "mint_a", "again": True}, "b": {"name": "mint_b", "again": True}, **{n: {**p, **NEW} for n, p in parts.items()}, "token": {}, "system": {}}
    after = {"pool": {"data": record(30), "owner": "program", "lamports": rent(164)}, "vault_a": {"data": ["tokens:mint_a,pool,0"], "owner": "token", "lamports": rent(165)},
             "vault_b": {"data": ["tokens:mint_b,pool,0"], "owner": "token", "lamports": rent(165)}, "shares": {"data": share_mint(0), "owner": "token", "lamports": rent(82)},
             "payer": {"lamports": 10**10 - paid}}
    exists = {"missing": False, "lamports": RENT}
    out = broken("create", ["u8:0", "u16:30"], create, {"after": after}, [
        ("an unsigned payer", "MissingRequiredSignature", {"payer": {"signer": False}}),
        ("a read-only payer", "InvalidArgument", {"payer": {"writable": False}}),
        ("a read-only pool", "InvalidArgument", {"pool": {"writable": False}}),
        ("a read-only first vault", "InvalidArgument", {"vault_a": {"writable": False}}),
        ("a read-only second vault", "InvalidArgument", {"vault_b": {"writable": False}}),
        ("a read-only mint of shares", "InvalidArgument", {"shares": {"writable": False}}),
        ("a pool that exists", "AccountAlreadyInitialized", {"pool": {**exists, "owner": "program", "data": record(30)}}),
        ("a first vault that exists", "AccountAlreadyInitialized", {"vault_a": {"missing": False, **bag("mint_a", "pool", 0)}}),
        ("a second vault that exists", "AccountAlreadyInitialized", {"vault_b": {"missing": False, **bag("mint_b", "pool", 0)}}),
        ("a mint of shares that exists", "AccountAlreadyInitialized", {"shares": {**exists, "owner": "token", "data": share_mint(0)}}),
        ("the address for another fee", "InvalidSeeds", {"pool": {"pda": seeds(31)}}),
        ("another fee than the address is for", "InvalidSeeds", ["u8:0", "u16:31"]),
        ("a first vault at another address", "InvalidSeeds", {"vault_a": {"pda": ["str:vault_x", "key:pool"]}}),
        ("a second vault at another address", "InvalidSeeds", {"vault_b": {"pda": ["str:vault_x", "key:pool"]}}),
        ("a mint of shares at another address", "InvalidSeeds", {"shares": {"pda": ["str:vault_x", "key:pool"]}}),
        ("a first mint that is none", "InvalidAccountOwner", {"mint_a": {"owner": "system"}}),
        ("a second mint that is none", "InvalidAccountData", {"mint_b": {"data": ["zero:81"]}}),
        ("a pool of one mint", "InvalidArgument", {"b": {"name": "mint_a", "again": True}}),
        ("a fake token program", "IncorrectProgramId", {"token": fake}),
        ("a fake system program", "IncorrectProgramId", {"system": fake}),
        ("a fee of 100%", "InvalidArgument", ["u8:0", "u16:10000"], {"pool": {"pda": seeds(10000)}}),
        ("short data", "InvalidInstructionData", ["u8:0", "u8:30"]),
        ("long data", "InvalidInstructionData", ["u8:0", "u16:30", "u8:0"]),
    ])
    early = {k: (r | {"missing": False, "lamports": 7} if r.get("missing") else r) for k, r in create.items()}
    out.append(case("create: works when a stranger sent lamports to every address first", data=["u8:0", "u16:30"], accounts=[{"name": k, **r} for k, r in early.items()],
                    after=after | {"payer": {"lamports": 10**10 - paid + 28}}))
    out.append(case("create: allows a fee of 99.99%", data=["u8:0", "u16:9999"], accounts=[{"name": k, **r} for k, r in (create | {"pool": {"pda": seeds(9999), **NEW}}).items()], after={"pool": {"data": record(9999)}}))

    def pool(ra, rb, supply, have_a, have_b, have_shares=0, fee=30):
        return {**quiet, **hidden, "user": {"name": "user", "again": True, "signer": True}, "pool": {"pda": seeds(fee), "owner": "program", "data": record(fee)},
                # Another account that the pool owns stands right after each of its own, so that it can take its place.
                "vault_a": {**parts["vault_a"], **bag("mint_a", "pool", ra)}, "other_a": bag("mint_a", "pool", ra, hidden=True),
                "vault_b": {**parts["vault_b"], **bag("mint_b", "pool", rb)}, "other_b": bag("mint_b", "pool", rb, hidden=True),
                "shares": {**parts["shares"], "owner": "token", "writable": True, "data": share_mint(supply)},
                "other_shares": {"owner": "token", "writable": True, "data": share_mint(supply), "hidden": True},
                "user_a": bag("mint_a", "user", have_a), "user_b": bag("mint_b", "user", have_b), "user_shares": bag("shares", "user", have_shares), "token": {}}

    def rows(r):
        return [{"name": k, **v} for k, v in r.items()]

    def instead(name):
        """Another account that belongs to the pool, in the place of its own."""
        return {name: {"hidden": True}, {"vault_a": "other_a", "vault_b": "other_b", "shares": "other_shares"}[name]: {"hidden": False}}

    def common(with_shares):
        named = [("a first vault that is not the pool's", instead("vault_a")), ("a second vault that is not the pool's", instead("vault_b"))]
        read_only = ["vault_a", "vault_b", "user_a", "user_b"]
        if with_shares:
            named.append(("a mint of shares that is not the pool's", instead("shares")))
            read_only += ["shares", "user_shares"]
        return [("an unsigned user", "MissingRequiredSignature", {"user": {"name": "user", "again": True}})] + \
            [(f"a read-only {n}", "InvalidArgument", {n: {"writable": False}}) for n in read_only] + \
            [(what, "InvalidAccountData", patch) for what, patch in named] + [
            ("a forged pool", "InvalidAccountOwner", {"pool": {"owner": "system"}}),
            ("a record of another kind", "InvalidAccountData", {"pool": {"data": record(30, kind=2)}}),
            ("a record of another length", "InvalidAccountData", {"pool": {"data": record(30) + ["u8:0"]}}),
            ("a pool at another address", "InvalidSeeds", {"pool": {"pda": seeds(31)}}),
            ("a bump that is not the pool's", "InvalidSeeds", {"pool": {"data": record(30, bump="u8:0")}}),
            ("a fake token program", "IncorrectProgramId", {"token": fake}),
        ]

    grid = [("add: the first deposit", 0, 0, 0, 5_000_000, 20_000_000), ("add: in proportion", 5_000_000, 20_000_000, 19_999_000, 1_000_000, 4_000_000),
            ("add: more of A than fits", 5_000_000, 20_000_000, 19_999_000, 3_000_000, 4_000_001), ("add: more of B than fits", 5_000_000, 20_000_000, 19_999_000, 1_000_001, 9_000_000),
            ("add: a limit without end", 5_000_000, 20_000_000, 19_999_000, 1_000_001, TOP), ("add: a stranger filled one side of an unused pool", 7, 0, 0, 5000, 4000),
            ("add: a stranger filled both sides of an unused pool, at another price", 1, 99, 0, 10**6, 10**6),
            ("add: a first deposit of the largest amounts", 0, 0, 0, TOP - 10, TOP - 9),
            ("add: every share was given back", 777, 999, 0, 10_000, 10_000)]
    rng = random.Random(13)
    for i in range(8):
        grid.append((f"add: random {i}", *(rng.getrandbits(rng.randint(20, 60)) + 1000 for _ in range(5))))
    for name, ra, rb, supply, a, b in grid:
        shares, pay_a, pay_b = deposit(ra, rb, supply, a, b)
        common_fields = dict(data=["u8:1"] + u64s(a, b, pay_a, pay_b, max(shares, 0)), accounts=rows(pool(ra, rb, supply, pay_a + 3, pay_b + 4, 5)))
        if shares <= 0:
            out.append(case(name, expect="Custom(6001)", **common_fields))
            continue
        assert pay_a <= a and pay_b <= b
        out.append(case(name, **common_fields, after={"vault_a": {"tokens": ra + pay_a}, "vault_b": {"tokens": rb + pay_b}, "user_a": {"tokens": 3}, "user_b": {"tokens": 4},
                                                      "user_shares": {"tokens": 5 + shares}, "shares": {"data": share_mint(supply + shares)}}))
    ra, rb, supply = 5_000_000, 20_000_000, 19_999_000
    shares, *_ = deposit(ra, rb, supply, 1000, 4000)
    out += broken("add", ["u8:1"] + u64s(1000, 4000, 1000, 4000, shares), pool(ra, rb, supply, 10**6, 10**6), {}, common(True) + [
        ("fewer shares than the least", "Custom(6000)", ["u8:1"] + u64s(1000, 4000, 0, 0, shares + 1)),
        ("to pay less A than the least", "Custom(6000)", ["u8:1"] + u64s(2000, 4000, 1001, 0, 0)),
        ("to pay less B than the least", "Custom(6000)", ["u8:1"] + u64s(1000, 8000, 0, 4001, 0)),
        ("a deposit too small for a share", "Custom(6001)", ["u8:1"] + u64s(0, 4000, 0, 0, 0)),
        ("more A than the user has", "Custom(1)", {"user_a": bag("mint_a", "user", 999)}),
        ("more B than the user has", "Custom(1)", {"user_b": bag("mint_b", "user", 3999)}),
        ("someone else's tokens", "Custom(4)", {"user_a": bag("mint_a", "mallory", 10**6)}),
        ("tokens of another mint", "Custom(3)", {"user_a": bag("mint_b", "user", 10**6)}),
        ("shares of another mint", "Custom(3)", {"user_shares": bag("mint_a", "user", 0)}),
        ("short data", "InvalidInstructionData", ["u8:1"] + u64s(1000, 4000, 0, 0)),
        ("long data", "InvalidInstructionData", ["u8:1"] + u64s(1000, 4000, 0, 0, 1) + ["u8:0"]),
    ])
    out.append(case("add: refuses a first deposit no larger than the locked shares", expect="Custom(6001)", data=["u8:1"] + u64s(1000, 1000, 0, 0, 0), accounts=rows(pool(0, 0, 0, 10**6, 10**6))))
    out.append(case("add: refuses a first deposit of A only", expect="Custom(6001)", data=["u8:1"] + u64s(5000, 0, 0, 0, 0), accounts=rows(pool(0, 0, 0, 10**6, 10**6))))
    out.append(case("add: refuses a first deposit of B only", expect="Custom(6001)", data=["u8:1"] + u64s(0, 5000, 0, 0, 0), accounts=rows(pool(0, 0, 0, 10**6, 10**6))))
    # Someone made the pool just before, at a price of their own: 10^9 A for 1001 B, so 10^6 shares are a bargain.
    first, *_ = deposit(0, 0, 0, 10**9, 1001)
    shares, pay_a, pay_b = deposit(10**9, 1001, first, 10**6, 10**6)
    assert pay_b < 10 and shares > 100
    out.append(case("add: refuses a price that someone else chose just before", expect="Custom(6000)", data=["u8:1"] + u64s(10**6, 10**6, 990_000, 990_000, 0), accounts=rows(pool(10**9, 1001, first, 10**6, 10**6))))
    # One more share and `supply + 1,000` would not fit any more: nobody could add or remove again.
    supply = TOP - LOCKED - 4
    ra = rb = (supply + LOCKED) // 2
    assert deposit(ra, rb, supply, 2, 2) == (4, 2, 2) and deposit(ra, rb, supply, 3, 3)[0] == 6
    out.append(case("add: the last shares that fit", data=["u8:1"] + u64s(2, 2, 2, 2, 4), accounts=rows(pool(ra, rb, supply, 3, 3)), after={"shares": {"data": share_mint(TOP - LOCKED)}, "user_a": {"tokens": 1}}))
    out.append(case("add: refuses more shares than fit", expect="ArithmeticOverflow", data=["u8:1"] + u64s(3, 3, 0, 0, 0), accounts=rows(pool(ra, rb, supply, 3, 3))))
    # Someone owns the only share and sent 10^9 of each token to make the next deposit round to nothing.
    ra = rb = 1001 + 10**9
    shares, pay_a, pay_b = deposit(ra, rb, 1, 10**9, 10**9)
    lost = pay_a - (ra + pay_a) * shares // (1 + LOCKED + shares)
    assert shares > 0 and lost <= 1
    out.append(case("add: tokens sent to the vaults do not take a later deposit", data=["u8:1"] + u64s(10**9, 10**9, 0, 0, shares), accounts=rows(pool(ra, rb, 1, 10**9, 10**9)),
                    after={"user_shares": {"tokens": shares}, "user_a": {"tokens": 10**9 - pay_a}}))

    def swapped(rin, rout, paid_in, fee):
        kept = paid_in * (10_000 - fee) // 10_000
        return rout * kept // (rin + kept)

    def trade(*args, **more):
        """What `Swap` lists: no shares."""
        r = pool(*args, **more)
        del r["user_shares"]
        r["shares"] = r["shares"] | {"hidden": True}
        return r

    grid = [("swap: A for B", 1_000_000, 2_000_000, 10_000, 0, 30), ("swap: B for A", 1_000_000, 2_000_000, 10_000, 1, 30), ("swap: without a fee", 10**12, 10**12, 10**9, 0, 0)]
    for i in range(6):
        grid.append((f"swap: random {i}", rng.getrandbits(rng.randint(24, 62)) + 10**6, rng.getrandbits(rng.randint(24, 62)) + 10**6, rng.getrandbits(rng.randint(12, 50)) + 5000, i % 2, rng.randint(0, 9999)))
    for name, ra, rb, amount, way, fee in grid:
        want = swapped(*((rb, ra) if way else (ra, rb)), amount, fee)
        have = (0, amount + 1) if way else (amount + 1, 0)
        common_fields = dict(data=["u8:2"] + u64s(amount, want) + [f"u8:{way}"], accounts=rows(trade(ra, rb, 10**6, *have, fee=fee)))
        if not want:
            out.append(case(name, expect="Custom(6001)", **common_fields))
            continue
        ends = {"vault_a": ra - want, "vault_b": rb + amount, "user_a": want, "user_b": 1} if way else {"vault_a": ra + amount, "vault_b": rb - want, "user_a": 1, "user_b": want}
        out.append(case(name, **common_fields, after={k: {"tokens": v} for k, v in ends.items()}))
    want = swapped(1_000_000, 2_000_000, 500, 30)
    out += broken("swap", ["u8:2"] + u64s(500, want) + ["u8:0"], trade(1_000_000, 2_000_000, 10**6, 1000, 1000), {}, common(False) + [
        ("a worse price than asked", "Custom(6000)", ["u8:2"] + u64s(500, want + 1) + ["u8:0"]),
        ("an output of zero", "Custom(6001)", ["u8:2"] + u64s(1, 0) + ["u8:1"]),
        ("a zero input", "InvalidArgument", ["u8:2"] + u64s(0, 0) + ["u8:0"]),
        ("a third direction", "InvalidArgument", ["u8:2"] + u64s(500, 0) + ["u8:2"]),
        ("a pool without liquidity", "InsufficientFunds", {"vault_a": bag("mint_a", "pool", 0)}),
        ("more than the user has", "Custom(1)", ["u8:2"] + u64s(1001, 0) + ["u8:0"]),
        ("someone else's tokens", "Custom(4)", {"user_a": bag("mint_a", "mallory", 1000)}),
        ("a target of another mint", "Custom(3)", {"user_b": bag("mint_a", "user", 0)}),
        ("short data", "InvalidInstructionData", ["u8:2"] + u64s(500, 0)),
        ("long data", "InvalidInstructionData", ["u8:2"] + u64s(500, 0, 0)),
    ])

    grid = [("remove: a part", 5_000_000, 20_000_000, 19_999_000, 1_000_000), ("remove: every share there is", 5_000_000, 20_000_000, 19_999_000, 19_999_000), ("remove: rounds down", 1_000_003, 7_000_001, 5_000, 777),
            ("remove: too few shares for any A", 5_000_000, 20_000_000, 19_999_000, 3), ("remove: too few shares for any B", 10**9, 100, 10**6, 5),
            ("remove: from the most shares there can be", 10**9, 10**9, TOP - LOCKED, TOP - LOCKED)]
    for i in range(5):
        supply = rng.getrandbits(rng.randint(20, 60)) + 1000
        grid.append((f"remove: random {i}", rng.getrandbits(rng.randint(30, 62)) + 1000, rng.getrandbits(rng.randint(30, 62)) + 1000, supply, rng.randint(1, supply)))
    for name, ra, rb, supply, amount in grid:
        out_a, out_b = ra * amount // (supply + LOCKED), rb * amount // (supply + LOCKED)
        common_fields = dict(data=["u8:3"] + u64s(amount, out_a, out_b), accounts=rows(pool(ra, rb, supply, 1, 2, amount)))
        if not out_a and not out_b:
            out.append(case(name, expect="Custom(6001)", **common_fields))
            continue
        out.append(case(name, **common_fields, after={"vault_a": {"tokens": ra - out_a}, "vault_b": {"tokens": rb - out_b}, "user_a": {"tokens": 1 + out_a}, "user_b": {"tokens": 2 + out_b},
                                                      "user_shares": {"tokens": 0}, "shares": {"data": share_mint(supply - amount)}}))
    ra, rb, supply, amount = 5_000_000, 20_000_000, 19_999_000, 4000
    out_a, out_b = ra * amount // (supply + LOCKED), rb * amount // (supply + LOCKED)
    out += broken("remove", ["u8:3"] + u64s(amount, out_a, out_b), pool(ra, rb, supply, 0, 0, amount), {}, common(True) + [
        ("less A than the least", "Custom(6000)", ["u8:3"] + u64s(amount, out_a + 1, out_b)),
        ("less B than the least", "Custom(6000)", ["u8:3"] + u64s(amount, out_a, out_b + 1)),
        ("no shares", "Custom(6001)", ["u8:3"] + u64s(0, 0, 0)),
        ("more shares than the user has", "Custom(1)", {"user_shares": bag("shares", "user", amount - 1)}),
        ("someone else's shares", "Custom(4)", {"user_shares": bag("shares", "mallory", amount)}),
        ("shares of another mint", "Custom(3)", {"user_shares": bag("mint_a", "user", amount)}),
        ("a target of another mint", "Custom(3)", {"user_a": bag("mint_b", "user", 0)}),
        ("short data", "InvalidInstructionData", ["u8:3"] + u64s(amount, 0)),
        ("long data", "InvalidInstructionData", ["u8:3"] + u64s(amount, 0, 0) + ["u8:0"]),
    ])
    out.append(case("remove: refuses shares too few to be worth anything", expect="Custom(6001)", data=["u8:3"] + u64s(5, 0, 0), accounts=rows(pool(10**5, 10**5, 10**6, 0, 0, 5))))
    # Stories: each case starts from what the one before it must have left, so together they are one long use. The
    # owner makes one deposit in between, and the stranger does anything they like with what they have.
    for seed in range(3):
        rng = random.Random(100 + seed)
        ra, rb, supply, fee = 0, 0, 0, rng.choice([0, 30, 300])
        who = {n: [10**9, 10**9, 0] for n in ("stranger", "owner")}
        ra, rb = rng.randint(0, 5), rng.randint(0, 500)
        who["stranger"][0] -= ra
        who["stranger"][1] -= rb
        deposited = None
        for i in range(24):
            name = "owner" if i == 3 else "stranger"
            has = who[name]
            what = "add" if i in (0, 3) else "remove" if i == 23 else rng.choice(["add", "swap", "swap", "remove", "give"])
            before = pool(ra, rb, supply, *has, fee=fee)
            title, wrong = f"story {seed + 1}, step {i + 1}: {name}, {what}", {}
            if what == "give":  # needs no instruction of the pool
                a, b = rng.randint(0, 10**5), rng.randint(0, 10**5)
                ra, rb, has[0], has[1] = ra + a, rb + b, has[0] - a, has[1] - b
                continue
            if what == "add":
                a = rng.randint(2_000, 10**7)
                b = a * rb // ra + 2 if supply else rng.randint(2_000, 10**7)
                shares, pay_a, pay_b = deposit(ra, rb, supply, a, b)
                ask = ["u8:1"] + u64s(a, b, pay_a, pay_b, max(shares, 0))
                if shares <= 0 or pay_b > has[1]:
                    wrong = {"expect": "Custom(6001)" if shares <= 0 else "Custom(1)"}
                else:
                    ra, rb, supply = ra + pay_a, rb + pay_b, supply + shares
                    who[name] = [has[0] - pay_a, has[1] - pay_b, has[2] + shares]
                    if name == "owner":
                        deposited = Fraction(ra * rb * (shares + LOCKED) ** 2, (supply + LOCKED) ** 2)
            elif what == "swap":
                way, amount = rng.randint(0, 1), rng.randint(1, 10**7)
                amount_out = swapped(*((rb, ra) if way else (ra, rb)), amount, fee) if ra and rb else 0
                ask = ["u8:2"] + u64s(amount, amount_out) + [f"u8:{way}"]
                before = {k: r for k, r in before.items() if k != "user_shares"} | {"shares": before["shares"] | {"hidden": True}}
                if not amount_out:
                    wrong = {"expect": "Custom(6001)"} if ra and rb else {"expect": "InsufficientFunds"}
                else:
                    moved = (-amount_out, amount) if way else (amount, -amount_out)
                    ra, rb, who[name] = ra + moved[0], rb + moved[1], [has[0] - moved[0], has[1] - moved[1], has[2]]
            else:
                amount = has[2] if i == 23 else rng.randint(0, has[2])
                out_a, out_b = ra * amount // (supply + LOCKED), rb * amount // (supply + LOCKED)
                ask = ["u8:3"] + u64s(amount, out_a, out_b)
                if not out_a and not out_b:
                    wrong = {"expect": "Custom(6001)"}
                else:
                    ra, rb, supply = ra - out_a, rb - out_b, supply - amount
                    who[name] = [has[0] + out_a, has[1] + out_b, has[2] - amount]
            ends = {"vault_a": ra, "vault_b": rb, "user_a": who[name][0], "user_b": who[name][1]} | ({"user_shares": who[name][2]} if what != "swap" else {})
            out.append(case(title, data=ask, accounts=rows(before), after={k: {"tokens": v} for k, v in ends.items()} | {"shares": {"data": share_mint(supply)}}, **wrong))
            assert ra + sum(w[0] for w in who.values()) == rb + sum(w[1] for w in who.values()) == 2 * 10**9
            assert not supply or ra * rb >= (supply + LOCKED) ** 2
            # What the owner and the locked shares have of the pool. The stranger may trade one token of it for the
            # other, but the product cannot fall, so they cannot have more of one without less of the other.
            if deposited:
                part = Fraction(ra * rb * (who["owner"][2] + LOCKED) ** 2, (supply + LOCKED) ** 2)
                assert part >= deposited
                deposited = part
        assert deposited and not who["stranger"][2]
    out.append(case("refuses an unknown instruction", expect="InvalidInstructionData", data=["u8:4"]))
    write("amm_app", out)


def lending_app():
    rates = (20_000_000, 80_000_000, 1_000_000_000, 800_000_000)
    start = 1_700_000_000
    size = 1 + 1 + 32 + 3 * 8 + 10 * 8

    def record(available, borrowed, index, updated, reported=None, rates=rates, ltv=750_000_000, price=25 * ONE, kind=1, bump="bump:reserve", authority="authority"):
        """`reported` is the amount and the index of the last report, by default these."""
        return [f"u8:{kind}", bump, f"key:{authority}", "u64:7"] + u64s(*(reported or (borrowed, index)), available, borrowed, index, updated, *rates, ltv, price)

    def interest(available, borrowed, index, seconds, reported=None):
        """The amount is what was reported, grown as the index has since: rounded up once, however often this runs."""
        reported, since = reported or (borrowed, index)
        base, below, above, kink = rates
        if seconds and borrowed:
            use = borrowed * ONE // (available + borrowed)
            rate = base + (below * use // kink if use <= kink else below + above * (use - kink) // (ONE - kink))
            growth = ceil_div(rate * 1000 * seconds, YEAR)
            index += ceil_div(index * growth, INDEX_ONE)
            borrowed = ceil_div(reported * index, since)
        return borrowed, index

    def terms(id=7, available=600, borrowed=400, base=rates[0], below=rates[1], above=rates[2], kink=rates[3], ltv=750_000_000, price=25 * ONE):
        return ["u8:0"] + u64s(id, available, borrowed, base, below, above, kink, ltv, price)

    seeds = ["str:reserve", "key:authority", "u64:7"]
    init = {"mallory": plain | {"hidden": True}, "authority": {"signer": True, "writable": True, "lamports": 10**10}, "reserve": {"pda": seeds, **NEW}, "system": {}}
    after = {"reserve": {"data": record(600, 400, INDEX_ONE, start), "owner": "program", "lamports": rent(size)}, "authority": {"lamports": 10**10 - rent(size)}}
    out = broken("init", terms(), init, {"after": after}, [
        ("an unsigned authority", "MissingRequiredSignature", {"authority": {"signer": False}}),
        ("a read-only authority", "InvalidArgument", {"authority": {"writable": False}}),
        ("a read-only reserve", "InvalidArgument", {"reserve": {"writable": False}}),
        ("a reserve that exists", "AccountAlreadyInitialized", {"reserve": {"missing": False, "owner": "program", "data": record(1, 1, INDEX_ONE, start)}}),
        ("another authority's address", "InvalidSeeds", {"reserve": {"pda": ["str:reserve", "key:mallory", "u64:7"]}}),
        ("another number than the address is for", "InvalidSeeds", terms(id=8)),
        ("a fake system program", "IncorrectProgramId", {"system": fake}),
        ("a kink of 0", "InvalidArgument", terms(kink=0)),
        ("a kink of 100%", "InvalidArgument", terms(kink=ONE)),
        ("a rate above 1,000%", "InvalidArgument", terms(above=10 * ONE - rates[0] - rates[1] + 1)),
        ("rates that overflow", "InvalidArgument", terms(base=TOP)),
        ("to lend more than the collateral", "InvalidArgument", terms(ltv=ONE + 1)),
        ("a price of 0", "InvalidArgument", terms(price=0)),
        ("amounts that overflow", "ArithmeticOverflow", terms(available=TOP, borrowed=1)),
        ("short data", "InvalidInstructionData", terms()[:-1]),
        ("long data", "InvalidInstructionData", terms() + ["u8:0"]),
        ("too few accounts", "NotEnoughAccountKeys", {"system": {"drop": True}}),
    ], now=start)
    limits = dict(above=10 * ONE - rates[0] - rates[1], ltv=ONE, price=1, available=TOP - 1, borrowed=1)
    out.append(case("init: allows every limit", now=start, data=terms(**limits), accounts=[{"name": k, **r} for k, r in init.items()], after={"reserve": {
        "data": record(TOP - 1, 1, INDEX_ONE, start, rates=(*rates[:2], limits["above"], rates[3]), ltv=ONE, price=1)}}))
    sent = init | {"reserve": {"pda": seeds, "writable": True, "lamports": 5}}
    out.append(case("init: works when a stranger sent lamports first", now=start, data=terms(), accounts=[{"name": k, **r} for k, r in sent.items()],
                    after=after | {"authority": {"lamports": 10**10 - rent(size) + 5}}))

    names = {"mallory": plain | {"hidden": True}, "authority0": plain | {"name": "authority", "hidden": True}}

    def reserve(*args, lamports=RENT, **more):
        return {"pda": seeds, "owner": "program", "writable": True, "lamports": lamports, "data": record(*args, **more)}

    wrong_reserve = [
        ("a read-only reserve", "InvalidArgument", {"reserve": {"writable": False}}),
        ("a forged reserve", "InvalidAccountOwner", {"reserve": {"owner": "system"}}),
        ("a record of another kind", "InvalidAccountData", {"reserve": {"data": record(6 * 10**11, 4 * 10**11, INDEX_ONE, start, kind=2)}}),
        ("a record of another length", "InvalidAccountData", {"reserve": {"data": record(6 * 10**11, 4 * 10**11, INDEX_ONE, start) + ["u8:0"]}}),
    ]
    now = start + 86_400
    borrowed, index = interest(6 * 10**11, 4 * 10**11, INDEX_ONE, 86_400)
    debt = ceil_div(10**10 * index, INDEX_ONE)
    loan = {**names, "reserve": reserve(6 * 10**11, 4 * 10**11, INDEX_ONE, start)}
    later = {"reserve": {"data": record(6 * 10**11, borrowed, index, now, (4 * 10**11, INDEX_ONE))}}
    out += broken("assess", ["u8:1"] + u64s(10**10, 10**10), loan, {"return_data": u64s(debt), "after": later}, wrong_reserve + [
        ("a loan that is too large", "Custom(2)", ["u8:1"] + u64s(10, 10**10)),
        ("short data", "InvalidInstructionData", ["u8:1"] + u64s(1)),
        ("long data", "InvalidInstructionData", ["u8:1"] + u64s(1, 1) + ["u8:0"]),
    ], now=now)
    out.append(case("assess: only adds the interest", now=now, data=["u8:1"] + u64s(0, 0), accounts=[{"name": k, **r} for k, r in loan.items()], return_data=u64s(0), after=later))
    out.append(case("assess: refuses a clock that went back", now=start - 1, data=["u8:1"] + u64s(0, 0), accounts=[{"name": k, **r} for k, r in loan.items()], expect="InvalidAccountData"))

    # A million units, and someone who adds the interest every second for an hour.
    first = (10**6, INDEX_ONE)
    slow, slow_index = interest(10**6, *first, 3600)
    amount, at = first
    for second in range(3600):
        before = amount, at
        amount, at = interest(10**6, amount, at, 1, first)
        if second in (0, 1, 3599):
            out.append(case(f"assess: second {second + 1} of an hour in which every second is asked for", now=start + second + 1, data=["u8:1"] + u64s(0, 0), return_data=u64s(0),
                            accounts=[{"name": k, **r} for k, r in (names | {"reserve": reserve(10**6, *before, start + second, first)}).items()],
                            after={"reserve": {"data": record(10**6, amount, at, start + second + 1, first)}}))
    # The growth and the index are both rounded up each time, by at most a part in 1e12.
    assert 0 <= amount - slow <= 1 and 0 <= at - slow_index <= 2 * 3600 + 100
    old, old_index = 777_777_777, 1_111_111_111_111
    grown, grown_index = interest(10**9, 10**9, 1_428_571_428_570, 1000, (old, old_index))
    out.append(case("assess: grows what was last reported, not what is shown", now=now, data=["u8:1"] + u64s(0, 0), return_data=u64s(0),
                    accounts=[{"name": k, **r} for k, r in (names | {"reserve": reserve(10**9, 10**9, 1_428_571_428_570, now - 1000, (old, old_index))}).items()],
                    after={"reserve": {"data": record(10**9, grown, grown_index, now, (old, old_index))}}))

    fresh = {**names, "authority": {"name": "authority", "again": True, "signer": True}, "reserve": reserve(6 * 10**11, borrowed, index, now, (4 * 10**11, INDEX_ONE))}
    ask = ["u8:2"] + u64s(5 * 10**11, 5 * 10**11, 26 * ONE)
    out += broken("update", ask, fresh, {"after": {"reserve": {"data": record(5 * 10**11, 5 * 10**11, index, now, price=26 * ONE)}}}, wrong_reserve + [
        ("an unsigned authority", "MissingRequiredSignature", {"authority": {"name": "authority", "again": True}}),
        ("another authority", "InvalidAccountData", {"authority": {"name": "stranger", "signer": True, **plain}}),
        ("a reserve whose interest is not up to date", "Custom(3)", {"reserve": {"data": record(6 * 10**11, 4 * 10**11, INDEX_ONE, now - 1)}}),
        ("a price of 0", "InvalidArgument", ["u8:2"] + u64s(1, 1, 0)),
        ("amounts that overflow", "ArithmeticOverflow", ["u8:2"] + u64s(TOP, 1, 1)),
        ("short data", "InvalidInstructionData", ask[:-1]),
        ("long data", "InvalidInstructionData", ask + ["u8:0"]),
    ], now=now)
    # The index no longer fits after one more second: nothing else works on this reserve.
    full = {**names, "authority": {"name": "authority", "again": True, "signer": True, "writable": True}, "reserve": reserve(1, 10**9, TOP - 1, start, (10**9, INDEX_ONE), lamports=RENT)}
    out.append(case("assess: fails when the index no longer fits", now=now, expect="ArithmeticOverflow", data=["u8:1"] + u64s(0, 0), accounts=[{"name": k, **r} for k, r in full.items() if k != "authority"]))
    out.append(case("update: fails when the index no longer fits", now=now, expect="Custom(3)", data=ask, accounts=[{"name": k, **r} for k, r in full.items()]))
    out += broken("close", ["u8:3"], full, {"after": {"reserve": {"exists": False}, "authority": {"lamports": 2 * RENT}}}, wrong_reserve + [
        ("an unsigned authority", "MissingRequiredSignature", {"authority": {"name": "authority", "again": True, "writable": True}}),
        ("a read-only authority", "InvalidArgument", {"authority": {"name": "authority", "again": True, "signer": True}}),
        ("another authority", "InvalidAccountData", {"authority": {"name": "stranger", "signer": True, "writable": True, **plain}}),
        ("too few accounts", "NotEnoughAccountKeys", {"reserve": {"drop": True}}),
    ], now=now)
    out.append(case("refuses an unknown instruction", expect="InvalidInstructionData", data=["u8:4"]))
    write("lending_app", out)


if __name__ == "__main__":
    for make in (arithmetic, accounts, amm, lending, vault, escrow, small, guards, declared, escrow_app, amm_app, lending_app):
        make()
