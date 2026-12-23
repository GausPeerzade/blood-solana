#!/usr/bin/env python3
"""Writes cases.toml for the programs whose answers need arithmetic. The answers come from Python's
unbounded integers and the specification in each program's header, never from a program's output.

    gen_cases.py                              writes the cases that are committed
    gen_cases.py --stories SEED COUNT FOLDER  writes COUNT new random uses of each application, from SEED on, to
                                              FOLDER/PROGRAM/cases.toml. scripts/stories.sh runs them"""
import json
import random
import sys
from fractions import Fraction
from math import isqrt
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRESH = None  # the seeds of --stories, and the folder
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
    if FRESH:
        cases = [c for c in cases if c.startswith(('[[case]]\nname = "story ', '[[case]]\nname = "crash '))]
        (FRESH[1] / program).mkdir()
    text = "# Written by programs/blood/gen_cases.py. Do not edit.\n\n" + "\n".join(cases)
    ((FRESH[1] if FRESH else HERE) / program / "cases.toml").write_text(text)


def stories(*usual):
    """The number in a story's title and its seed. The usual ones are committed."""
    return [(seed, seed) for seed in FRESH[0]] if FRESH else list(enumerate(usual, 1))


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
    mint = {"name": "mint", "owner": "token", "data": ["mint:6"]}
    other = {"name": "other", "owner": "token", "data": ["mint:6"]}
    move = [move[0], mint, *move[1:]]
    names = names[1:]

    def ask(amount, decimals=6):
        return u64s(amount) + [f"u8:{decimals}"]

    # The errors with a number are the token program's: 1 too few tokens, 3 another mint, 18 other decimals.
    write("token_checked", [
        case("transfers", bench=True, data=ask(400), accounts=names + move, after={"source": {"tokens": 600}, "target": {"tokens": 401}, "mint": {"data": ["mint:6"]}}),
        case("transfers everything", data=ask(1000), accounts=names + move, after={"source": {"tokens": 0}, "target": {"tokens": 1001}}),
        case("transfers nothing", data=ask(0), accounts=names + move, after={"source": {"tokens": 1000}, "target": {"tokens": 1}}),
        case("transfers without decimals", data=ask(400, 0), accounts=names + [move[0], {**mint, "data": ["mint:0"]}, *move[2:]], after={"source": {"tokens": 600}}),
        case("refuses too many decimals", expect="Custom(18)", data=ask(400, 7), accounts=names + move),
        case("refuses too few decimals", expect="Custom(18)", data=ask(400, 5), accounts=names + move),
        case("refuses another mint", expect="Custom(3)", data=ask(400), accounts=names + [{**mint, "hidden": True}, move[0], other, *move[2:]]),
        case("refuses a target of another mint", expect="Custom(3)", data=ask(400), accounts=names + [{**other, "hidden": True}, *move[:2], tokens("target", "other", "bob", 1), *move[3:]]),
        case("refuses more than the balance", expect="Custom(1)", data=ask(1001), accounts=names + move),
        case("refuses somebody else's tokens", expect="Custom(4)", data=ask(1), accounts=[{"name": "alice", "hidden": True, "lamports": RENT}, *move[:3], {"name": "bob", "signer": True, "lamports": RENT}, TOKEN]),
        case("refuses an unsigned authority", expect="MissingRequiredSignature", data=ask(1), accounts=names + move[:3] + [{**move[3], "signer": False}, TOKEN]),
        case("refuses short data", expect="InvalidInstructionData", data=u64s(1), accounts=names + move),
        case("refuses long data", expect="InvalidInstructionData", data=ask(1) + ["u8:0"], accounts=names + move),
        case("refuses a fake token program", expect="IncorrectProgramId", data=ask(1), accounts=names + move[:4] + [{"name": "fake", "lamports": RENT}]),
        case("refuses four accounts", expect="NotEnoughAccountKeys", data=ask(1), accounts=names + move[:4]),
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
    group("vacancy", ["u8:8"], {"new": {"writable": True, "missing": True, "pda": ["str:vacant"]}}, {}, [
        ("an account with data", "AccountAlreadyInitialized", {"new": {"missing": False, "data": ["u8:0"]}}),
        ("another program's account", "AccountAlreadyInitialized", {"new": {"missing": False, "owner": "token", **plain}}),
        ("a read-only account", "InvalidArgument", {"new": {"writable": False}}),
        ("another address", "InvalidSeeds", {"new": {"pda": ["str:other"]}}),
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
        case("addresses that change places in one write", data=["u8:201"], accounts=[{"name": "ring", "writable": True, "owner": "program", "data": ["u16:9", "key:token", "key:system", "key:program"]}],
             after={"ring": {"data": ["u16:9", "key:system", "key:program", "key:token"]}}),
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
    for number, seed in stories(17):
        rng = random.Random(seed)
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
            out.append(case(f"story {number}, step {i + 1}: {what}", data=data, accounts=[{"name": k, **r} for k, r in given.items()], after=ends, **wrong))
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
    for number, seed in stories(100, 101, 102):
        rng = random.Random(seed)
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
            title, wrong = f"story {number}, step {i + 1}: {name}, {what}", {}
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
        assert FRESH or deposited and not who["stranger"][2]
    out.append(case("refuses an unknown instruction", expect="InvalidInstructionData", data=["u8:4"]))
    write("amm_app", out)


def lending_app():
    """The specification in the program's header, in whole numbers without a limit."""
    MOST = 1 << 63
    start, day = 1_700_000_000, 86_400
    now = start + day
    terms = dict(price_unit=ONE, price_lasts=60, price_spread=20_000_000, base=20_000_000, below=80_000_000, above=ONE, kink=800_000_000, ltv=750_000_000, threshold=800_000_000, bonus=50_000_000)
    market_size, position_size = 2 + 7 * 8 + 1 + 32 + 8 + 8 * 32 + 2 + 10 * 8, 2 + 2 * 32 + 3 * 8
    GROUPS, loans_size = 639, 640 * 16

    # The books: cash, supply shares, debt shares, index, updated, price, and when the two prices it comes from were published. Then the
    # power of two in the first price, as if that had been this price, or the least that is allowed.
    def books(cash=0, supply=0, debt=0, index=INDEX_ONE, updated=now, price=25 * 10**6, priced=now):
        return dict(cash=cash, supply=supply, debt=debt, index=index, updated=updated, price=price, priced=priced, scale=max(16, price.bit_length() - 1) if price else 0)

    # Pyth's two programs, and the ids of two of its feeds, SOL and USDC in dollars.
    PYTH, COMPATIBLE = "at:rec5EKMGg6MxZYaMdyBfgwp4d5rB9T1VQH5pJv5LtFJ", "at:rec2HHDDnjLfj4kE7VyEtFA1HPGQLK33259532cRyHp"
    SOL, USDC = "0xef0d8b6fda2ceba41da15d4095d1da392a0d2f8ed0c6c7bc0f4cfac8c280b56d", "0xeaa020c61cc479712813461ce153894a96a6c00b21ed0cfc2798d1f9a9e9c94a"
    DECIMALS = {"collateral": 9, "loan": 6}

    def quote(feed, price, spread=0, exponent=-8, time=now, level=("u8:1",), tag="0x22f123639d7ef4cd"):
        """The 134 bytes of a price update. They end with the average price and its spread, a slot, and what is left over."""
        body = [tag, "key:mallory", *level, feed, f"i64:{price}", f"u64:{spread}", f"u32:{exponent % 2**32}", f"i64:{time}", f"i64:{max(time - 1, -2**63)}", "i64:7", "u64:7", "u64:7"]
        return body + (["u8:0"] if len(level) == 1 else [])

    def priced_at(collateral, loan, t=terms):
        """What `price_unit` units of collateral are worth in units of the loan, from (price, exponent) of each."""
        dollars = [Fraction(p) * Fraction(10) ** e / 10 ** DECIMALS[k] for k, (p, e) in (("collateral", collateral), ("loan", loan))]
        return int(t["price_unit"] * dollars[0] / dollars[1])

    def owed(shares, index):
        return ceil_div(shares * index, INDEX_ONE)

    def total(b):
        return b["cash"] + owed(b["debt"], b["index"])

    def accrue(b, at, t=terms):
        b = dict(b)
        seconds = max(at - b["updated"], 0)
        b["updated"] += seconds
        if not seconds or not b["debt"] or b["cash"] >= MOST:
            return b
        use = owed(b["debt"], b["index"]) * ONE // total(b)
        rate = t["base"] + (t["below"] * use // t["kink"] if use <= t["kink"] else t["below"] + t["above"] * (use - t["kink"]) // (ONE - t["kink"]))
        growth = ceil_div(rate * 1000 * seconds, YEAR)
        grown = b["index"] + ceil_div(b["index"] * growth, INDEX_ONE)
        b["index"] = max(b["index"], min(grown, (MOST - b["cash"]) * INDEX_ONE // b["debt"], TOP))
        return b

    def bought(b, most):
        shares = most * (b["supply"] + 1) // (total(b) + 1)
        return shares, ceil_div(shares * (total(b) + 1), b["supply"] + 1)

    def worth(b, shares, lost=0):
        return shares * (total(b) - lost + 1) // (b["supply"] + 1)

    def group_of(b, ratio):
        """The groups go down from the largest ratio. Between a power of two and the next there are 32, equally wide."""
        low = Fraction(2) ** (b["scale"] - 10)
        power = max(k for k in range(-1, 64) if k < 0 or low * 2**k <= ratio)
        step = 0 if power < 0 else 32 * power + int((ratio / (low * 2**power) - 1) * 32)
        return GROUPS + 1 - min(max(step, 1), GROUPS)

    def loan_group(b, collateral, debt, t=terms):
        return group_of(b, min(debt * t["price_unit"] // collateral, TOP) if collateral else TOP)

    def loans_data(b, loans, t=terms):
        """The `loans` account for all of the market's loans, (collateral, debt shares) each: every entry is a sum over the groups that it stands for."""
        entries = {}
        for collateral, debt in loans:
            if debt:
                g = loan_group(b, collateral, debt, t)
                for e in range(1, GROUPS + 1):
                    if e - (e & -e) < g <= e:
                        had = entries.get(e, (0, 0))
                        entries[e] = (had[0] + debt) % 2**64, (had[1] + collateral) % 2**64
        data, at = ["u8:3"], 1
        for e, pair in sorted(entries.items()):
            data += [f"zero:{e * 16 - at}"] * (e * 16 > at) + u64s(*pair)
            at = e * 16 + 16
        return data + [f"zero:{loans_size - at}"] * (at < loans_size)

    def true_loss(b, loans, t=terms):
        """What the lenders lose when every bad loan is liquidated now, one by one."""
        return sum(max(0, owed(debt, b["index"]) - whole(b, collateral, t)) for collateral, debt in loans if debt)

    def unbooked(b, loans, t=terms):
        """What the program counts of it: whole groups, with or without the one in which the losses start."""
        if not b["debt"]:
            return 0
        assert sum(d for _, d in loans) <= b["debt"]
        start_ = group_of(b, b["price"] * ONE * INDEX_ONE // ((ONE + t["bonus"]) * b["index"]))
        found = []
        for last in (start_, start_ - 1):
            chosen = [(c, d) for c, d in loans if d and loan_group(b, c, d, t) <= last]
            debt, collateral = sum(d for _, d in chosen), sum(c for c, _ in chosen)
            found.append(max(0, owed(debt, b["index"]) - collateral * b["price"] // t["price_unit"] * ONE // (ONE + t["bonus"])))
        # It is never more than the truth, but for two units that are rounded for each loan, and never misses more than a part of one group.
        units = 2 * len(loans) + 3
        edge = [d for c, d in loans if d and loan_group(b, c, d, t) == start_]
        if 1 < start_ < GROUPS:
            assert -units <= true_loss(b, loans, t) - max(found) <= owed(sum(edge), b["index"]) // 32 + units, (max(found), true_loss(b, loans, t))
        else:
            assert max(found) <= true_loss(b, loans, t) + units
        return max(found)

    def too_much_lost(b, loans, t=terms):
        return unbooked(b, loans, t) > total(b) // 1000

    def allowed(b, collateral, part, t=terms):
        return collateral * b["price"] // t["price_unit"] * part // ONE

    def repaid(b, debt, most):
        shares = min(debt, most * INDEX_ONE // b["index"])
        return shares, owed(shares, b["index"])

    def whole(b, collateral, t=terms):
        """What all of the collateral costs a liquidator."""
        return ceil_div(ceil_div(collateral * b["price"], t["price_unit"]) * ONE, ONE + t["bonus"])

    def liquidated(b, collateral, debt, most, t=terms):
        """The debt shares that end, what is paid, what is got, and the error if there is one."""
        if owed(debt, b["index"]) >= whole(b, collateral, t):
            return debt, whole(b, collateral, t), collateral, "Custom(6008)" if most < whole(b, collateral, t) else None
        shares, paid = repaid(b, debt, most)
        got = paid * (ONE + t["bonus"]) // ONE * t["price_unit"] // b["price"]
        # What is left of the collateral still pays for what is left of the debt, but for a rounded unit.
        assert got < collateral and owed(debt - shares, b["index"]) <= whole(b, collateral - got, t) + 1
        return shares, paid, got, None if got else "Custom(6001)"

    def tail(t):
        return u64s(*(t[k] for k in ("price_unit", "price_lasts", "price_spread", "base", "below", "above", "kink", "ltv", "threshold", "bonus")))

    def market_data(b, t=terms, kind=1, bump="bump:market", creator="creator"):
        return [f"u8:{kind}", bump] + u64s(*list(b.values())[:-1]) + [f"u8:{b['scale']}", f"key:{creator}", "u64:7"] + [f"key:{k}" for k in ("loan_mint", "collateral_mint", "loan_vault", "collateral_vault", "loans")] + \
            [f"key:{t.get('pyth', PYTH)}", t.get("feed", SOL), USDC, "u8:9", "u8:6"] + tail(t)

    def position_data(supply=0, collateral=0, debt=0, kind=2, market="market", owner="user", bump="bump:position"):
        return [f"u8:{kind}", bump, f"key:{market}", f"key:{owner}"] + u64s(supply, collateral, debt)

    market_seeds = ["str:market", "key:creator", "u64:7"]
    vaults = {"loan_vault": {"pda": ["str:loan_vault", "key:market"]}, "collateral_vault": {"pda": ["str:collateral_vault", "key:market"]}, "loans": {"pda": ["str:loans", "key:market"]}}
    mints = {"loan_mint": {"owner": "token", "data": ["mint:6"]}, "collateral_mint": {"owner": "token", "data": ["mint:9"]}}

    def rows(r):
        return [{"name": k, **v} for k, v in r.items()]

    def hide(r):
        return {k: v | {"hidden": True} for k, v in r.items()}

    # --- Creating a market.
    def ask_create(**changed):
        t = terms | changed
        return ["u8:0", f"u64:{changed.get('id', 7)}", f"key:{t.get('pyth', PYTH)}", SOL, USDC] + tail(t)

    create = {**hide({"mallory": plain}), "creator": {"signer": True, "writable": True, "lamports": 10**10}, "market": {"pda": market_seeds, **NEW}, **mints,
              **{k: {**v, **NEW} for k, v in vaults.items()}, "token": {}, "system": {}}
    paid = rent(market_size) + 2 * rent(165) + rent(loans_size)
    empty = books(updated=start, price=0, priced=0)
    after = {"market": {"data": market_data(empty), "owner": "program", "lamports": rent(market_size)},
             "loan_vault": {"data": ["tokens:loan_mint,market,0"], "owner": "token", "lamports": rent(165)},
             "collateral_vault": {"data": ["tokens:collateral_mint,market,0"], "owner": "token", "lamports": rent(165)},
             "loans": {"data": loans_data(empty, []), "owner": "program", "lamports": rent(loans_size)}, "creator": {"lamports": 10**10 - paid}}
    exists = {"missing": False, "lamports": RENT}
    out = broken("create", ask_create(), create, {"after": after}, [
        ("an unsigned creator", "MissingRequiredSignature", {"creator": {"signer": False}}),
        *((f"a read-only {n}", "InvalidArgument", {n: {"writable": False}}) for n in ("creator", "market", "loan_vault", "collateral_vault", "loans")),
        ("a loans account that exists", "AccountAlreadyInitialized", {"loans": {**exists, "owner": "program", "data": loans_data(empty, [])}}),
        ("a loans account at another address", "InvalidSeeds", {"loans": {"pda": ["str:vault_x", "key:market"]}}),
        ("a market that exists", "AccountAlreadyInitialized", {"market": {**exists, "owner": "program", "data": market_data(empty)}}),
        ("a loan vault that exists", "AccountAlreadyInitialized", {"loan_vault": {"missing": False, **bag("loan_mint", "market", 0)}}),
        ("a collateral vault that exists", "AccountAlreadyInitialized", {"collateral_vault": {"missing": False, **bag("collateral_mint", "market", 0)}}),
        ("another creator's address", "InvalidSeeds", {"market": {"pda": ["str:market", "key:mallory", "u64:7"]}}),
        ("another number than the address is for", "InvalidSeeds", ask_create(id=8)),
        ("a loan vault at another address", "InvalidSeeds", {"loan_vault": {"pda": ["str:vault_x", "key:market"]}}),
        ("a collateral vault at another address", "InvalidSeeds", {"collateral_vault": {"pda": ["str:vault_x", "key:market"]}}),
        ("a loan mint that is none", "InvalidAccountOwner", {"loan_mint": {"owner": "system"}}),
        ("a collateral mint that is none", "InvalidAccountData", {"collateral_mint": {"data": ["zero:81"]}}),
        ("one mint for both", "InvalidArgument", {"collateral_mint": {"name": "loan_mint", "again": True}}),
        ("a fake token program", "IncorrectProgramId", {"token": fake}),
        ("a fake system program", "IncorrectProgramId", {"system": fake}),
        ("a kink of 0", "InvalidArgument", ask_create(kink=0)),
        ("a kink of 100%", "InvalidArgument", ask_create(kink=ONE)),
        ("a rate above 1,000%", "InvalidArgument", ask_create(above=10 * ONE - terms["base"] - terms["below"] + 1)),
        ("rates that overflow", "InvalidArgument", ask_create(base=TOP)),
        ("a price for nothing", "InvalidArgument", ask_create(price_unit=0)),
        ("loans to within 1% of the threshold", "InvalidArgument", ask_create(ltv=terms["threshold"] - 10_000_000 + 1)),
        ("a threshold below 1%", "InvalidArgument", ask_create(ltv=0, threshold=9_999_999)),
        ("the largest threshold", "InvalidArgument", ask_create(threshold=TOP, bonus=ONE)),
        ("a threshold above 100%", "InvalidArgument", ask_create(threshold=ONE + 1, bonus=0)),
        ("a bonus above 100%", "InvalidArgument", ask_create(ltv=1, threshold=20_000_000, bonus=ONE + 1)),
        ("a bonus that overflows", "InvalidArgument", ask_create(bonus=TOP)),
        ("new loans in the group where losses start", "InvalidArgument", ask_create(ltv=923_520_923, threshold=952_380_952)),
        ("a liquidation that must lose", "InvalidArgument", ask_create(threshold=952_380_953)),
        ("prices of a program that is not Pyth's", "InvalidArgument", ask_create(pyth="mallory")),
        ("prices that last longer than ten minutes", "InvalidArgument", ask_create(price_lasts=601)),
        ("one feed for both", "InvalidArgument", [x.replace(USDC, SOL) for x in ask_create()]),
        ("a spread above 10%", "InvalidArgument", ask_create(price_spread=100_000_001)),
        ("short data", "InvalidInstructionData", ask_create()[:-1]),
        ("long data", "InvalidInstructionData", ask_create() + ["u8:0"]),
        ("too few accounts", "NotEnoughAccountKeys", {"system": {"drop": True}}),
    ], now=start)
    limits = dict(price_unit=1, price_lasts=0, above=10 * ONE - terms["base"] - terms["below"], ltv=923_520_922, threshold=952_380_952)
    out.append(case("create: allows every limit", now=start, data=ask_create(**limits), accounts=rows(create), after={"market": {"data": market_data(empty, terms | limits)}}))
    for name, edge in [("a threshold of 100%", dict(ltv=969_696_969, threshold=ONE, bonus=0)), ("a bonus of 100%", dict(ltv=400_000_000, threshold=500_000_000, bonus=ONE)), ("a threshold of 1%", dict(ltv=0, threshold=10_000_000)),
                       ("Pyth's other program", dict(pyth=COMPATIBLE)), ("prices that last ten minutes, with a spread of 10%", dict(price_lasts=600, price_spread=100_000_000)), ("only exact prices", dict(price_spread=0))]:
        out.append(case(f"create: allows {name}", now=start, data=ask_create(**edge), accounts=rows(create), after={"market": {"data": market_data(empty, terms | edge)}}))
    early = {k: (r | {"missing": False, "lamports": 7} if r.get("missing") else r) for k, r in create.items()}
    out.append(case("create: works when a stranger sent lamports to every address first", now=start, data=ask_create(), accounts=rows(early), after=after | {"creator": {"lamports": 10**10 - paid + 28}}))

    # --- A market in use, and what each instruction is given of it.
    def world(b, supply=0, collateral=0, debt=0, have_loan=0, have_collateral=0, t=terms, gift=0, all_collateral=None, owner="user", others=()):
        """`gift` was sent to both vaults. `all_collateral` counts other positions too, and `others` are their loans, (collateral, debt shares) each."""
        held = collateral if all_collateral is None else all_collateral
        # Accounts that the program or the market owns too stand by, to take the place of the right ones.
        return {**hide({"mallory": plain, "creator": plain, "user0": plain | {"name": "user", "writable": True, "lamports": 10**9}, **mints}),
                "other_market": {"owner": "program", "writable": True, "data": market_data(b, t), "hidden": True},
                "other_loan": bag("loan_mint", "market", b["cash"], hidden=True), "other_collateral": bag("collateral_mint", "market", held, hidden=True),
                "market": {"pda": market_seeds, "owner": "program", "writable": True, "data": market_data(b, t)},
                "position": {"pda": ["str:position", "key:market", f"key:{owner}"], "owner": "program", "writable": True, "lamports": rent(position_size), "data": position_data(supply, collateral, debt, owner=owner)},
                "loan_vault": {**vaults["loan_vault"], **bag("loan_mint", "market", b["cash"] + gift)},
                "collateral_vault": {**vaults["collateral_vault"], **bag("collateral_mint", "market", held + gift)},
                "loans": {**vaults["loans"], "owner": "program", "writable": True, "data": loans_data(b, [(collateral, debt), *others], t)},
                "other_loans": {"owner": "program", "writable": True, "data": loans_data(b, [(collateral, debt), *others], t), "hidden": True},
                "user": {"name": "user", "again": True, "signer": True, "writable": True},
                "collateral_price": {"owner": PYTH, "data": quote(SOL, 25 * 10**8)}, "loan_price": {"owner": PYTH, "data": quote(USDC, 10**8)},
                "user_loan": bag("loan_mint", "user", have_loan), "user_collateral": bag("collateral_mint", "user", have_collateral), "token": {}, "system": {}}

    takes = {
        "price": ("market", "collateral_price", "loan_price"), "deposit": ("user", "market", "position", "loan_vault", "user_loan", "loans", "token"), "close": ("user", "position"),
        "add": ("user", "market", "position", "collateral_vault", "user_collateral", "loans", "token"),
        "liquidate": ("user", "market", "position", "loan_vault", "collateral_vault", "user_loan", "user_collateral", "loans", "token"),
    }
    takes |= {"withdraw": takes["deposit"], "borrow": takes["deposit"], "repay": takes["deposit"], "remove": takes["add"]}
    tags = {n: f"u8:{i}" for i, n in enumerate(["create", "price", "open", "deposit", "withdraw", "add", "remove", "borrow", "repay", "liquidate", "close"])}

    def given(what, w):
        """The accounts of `what` in its order, after all others, which it is not given."""
        order = takes[what]
        w = dict(w)
        if "user" not in order:
            w.pop("user")
        rest = {k: r | {"hidden": True} for k, r in w.items() if k not in order and k not in ("token", "system")}
        # An address that is made from the market's comes after it.
        late = {k: rest.pop(k) for k in ("position", "loan_vault", "collateral_vault", "loans") if k in rest}
        # What can take the place of an account stands next to it.
        places = [n for k in order for n in (k, {"market": "other_market", "loan_vault": "other_loan", "collateral_vault": "other_collateral", "loans": "other_loans"}.get(k)) if n]
        return {k: r for k, r in rest.items() if k not in places} | {k: rest.get(k, w[k]) for k in places} | late

    def ends(b=None, t=terms, position=None, owner="user", others=(), **tokens):
        found = {k: {"tokens": v} for k, v in tokens.items()}
        if b:
            found["market"] = {"data": market_data(b, t)}
        if position:
            found["position"] = {"data": position_data(*position, owner=owner)}
            found["loans"] = {"data": loans_data(b, [position[1:], *others], t)}
        return found

    def wrongs(what, amount_wrongs=()):
        order = takes[what]
        list_ = []
        if "user" in order:
            list_.append(("an unsigned user", "MissingRequiredSignature", {"user": {"name": "user", "again": True, "writable": True}}))
        for n in order:
            if n not in ("user", "token", "collateral_price", "loan_price") and (what, n) not in (("add", "market"), ("deposit", "loans"), ("withdraw", "loans")):
                list_.append((f"a read-only {n}", "InvalidArgument", {n: {"writable": False}}))
        if "market" in order:
            b = SAMPLE
            list_ += [("a forged market", "InvalidAccountOwner", {"market": {"owner": "system"}}),
                      ("a market's account of another kind", "InvalidAccountData", {"market": {"data": market_data(b, kind=2)}}),
                      ("a market's account of another length", "InvalidAccountData", {"market": {"data": market_data(b) + ["u8:0"]}})]
        if "position" in order:
            list_ += [("a forged position", "InvalidAccountOwner", {"position": {"owner": "system"}}),
                      ("a position's account of another kind", "InvalidAccountData", {"position": {"data": position_data(*HELD, kind=1)}}),
                      ("a position's account of another length", "InvalidAccountData", {"position": {"data": position_data(*HELD) + ["u8:0"]}})]
            if "market" in order:
                list_ += [("a position in another market", "InvalidAccountData", {"position": {"data": position_data(*HELD, market="other_market")}}),
                          ("another market than the position's", "InvalidAccountData", {"market": {"hidden": True}, "other_market": {"hidden": False}})]
            if what not in ("repay", "liquidate"):
                list_.append(("someone else's position", "InvalidAccountData", {"position": {"data": position_data(*HELD, owner="mallory")}}))
        for vault, other in (("loan_vault", "other_loan"), ("collateral_vault", "other_collateral"), ("loans", "other_loans")):
            if vault in order:
                list_.append((f"a {vault.replace('_', ' ')} that is not the market's", "InvalidAccountData", {vault: {"hidden": True}, other: {"hidden": False}}))
        if "token" in order:
            list_.append(("a fake token program", "IncorrectProgramId", {"token": fake}))
        for purse, mint, other in (("user_loan", "loan_mint", "collateral_mint"), ("user_collateral", "collateral_mint", "loan_mint")):
            if purse in order:
                list_.append((f"a {purse.replace('_', ' ')} account of another mint", "Custom(3)", {purse: bag(other, "user", 10**15)}))
        if (what in ("deposit", "repay", "liquidate")):
            list_ += [("someone else's tokens", "Custom(4)", {"user_loan": bag("loan_mint", "mallory", 10**15)}), ("more than the user has", "Custom(1)", {"user_loan": bag("loan_mint", "user", 1)})]
        if what == "add":
            list_ += [("someone else's tokens", "Custom(4)", {"user_collateral": bag("collateral_mint", "mallory", 10**15)}), ("more than the user has", "Custom(1)", {"user_collateral": bag("collateral_mint", "user", 1)})]
        return list_ + list(amount_wrongs)

    def lengths(what, *numbers):
        ask = [tags[what]] + u64s(*numbers)
        return [("short data", "InvalidInstructionData", ask[:-1]), ("long data", "InvalidInstructionData", ask + ["u8:0"])]

    # 1,000 tokens of collateral worth 25 each, and a debt of about 10,000 since a day, of 40,000 that were lent out.
    index = 1_100_000_000_000
    SAMPLE = books(cash=60_000 * 10**6, supply=95_000 * 10**6, debt=36_000 * 10**6, index=index, updated=start, priced=now - 60)
    HELD = (5_000 * 10**6, 1_000 * ONE, 9_000 * 10**6)
    PURSE = dict(have_loan=50_000 * 10**6, have_collateral=500 * ONE, all_collateral=7_000 * ONE)
    late = accrue(SAMPLE, now)

    def sample(b=SAMPLE, held=HELD, **more):
        return world(b, *held, **(PURSE | more))

    vault, purse, held_all, purse_c = SAMPLE["cash"], PURSE["have_loan"], PURSE["all_collateral"], PURSE["have_collateral"]

    def prices(collateral, loan, b=SAMPLE, t=terms):
        w = world(b, *HELD, t=t, **PURSE)
        return given("price", w | {"collateral_price": {"owner": PYTH, "data": collateral}, "loan_price": {"owner": PYTH, "data": loan}})

    # 25.12 dollars and 0.9998, each with a spread of just 2% of it.
    dear, cheap = quote(SOL, 2_512_345_678, 50_246_913, time=now - 5), quote(USDC, 99_980_001, 1_999_600, time=now - 5)
    price = priced_at((2_512_345_678, -8), (99_980_001, -8))
    assert price == 25_128_482
    newer = SAMPLE | {"price": price, "priced": now - 5}

    def either(what, error, change):
        """What is wrong with the price of the collateral, then with that of the loan."""
        return [(f"{what} for the {k}", error, {f"{k}_price": change(*args)}) for k, args in (("collateral", (SOL, 2_512_345_678)), ("loan", (USDC, 99_980_001)))]

    out += broken("refresh price", [tags["price"]], prices(dear, cheap), {"after": ends(newer)}, wrongs("price") + [
        *either("a forged price", "InvalidAccountOwner", lambda *a: {"owner": "system"}),
        *either("a price of Pyth's other program", "InvalidAccountOwner", lambda *a: {"owner": COMPATIBLE}),
        *either("a price of the market's own program", "InvalidAccountOwner", lambda *a: {"owner": "program"}),
        *either("another account of Pyth's", "InvalidAccountData", lambda *a: {"data": quote(*a, tag="0x22f123639d7ef4ce")}),
        *either("a price that few guardians signed", "InvalidAccountData", lambda *a: {"data": quote(*a, level=("u8:0", "u8:12"))}),
        *either("a price that no guardian signed", "InvalidAccountData", lambda *a: {"data": quote(*a, level=("u8:0", "u8:0"))}),
        *either("an unknown verification", "InvalidAccountData", lambda *a: {"data": quote(*a, level=("u8:2",))}),
        *either("a short price", "InvalidAccountData", lambda *a: {"data": quote(*a)[:-2] + ["zero:7"]}),
        *either("no data", "InvalidAccountData", lambda *a: {"data": ["zero:0"]}),
        *either("the price of another feed", "Custom(6009)", lambda feed, p: {"data": quote(feed[:-1] + "0", p)}),
        ("two prices in the wrong order", "Custom(6009)", {"collateral_price": {"data": cheap}, "loan_price": {"data": dear}}),
        ("one price for both", "Custom(6009)", {"loan_price": {"name": "collateral_price", "again": True}}),
        *either("a price of 0", "InvalidAccountData", lambda feed, p: {"data": quote(feed, 0)}),
        *either("a negative price", "InvalidAccountData", lambda feed, p: {"data": quote(feed, -p)}),
        ("a spread above 2% for the loan, by a hair", "Custom(6010)", {"loan_price": {"data": quote(USDC, 99_980_001, 1_999_601, time=now - 5)}}),
        *either("a spread above 2%", "Custom(6010)", lambda feed, p: {"data": quote(feed, p, p // 50 + 1, time=now - 5)}),
        *either("the largest spread", "Custom(6010)", lambda feed, p: {"data": quote(feed, p, TOP, time=now - 5)}),
        ("too few accounts", "NotEnoughAccountKeys", {"loan_price": {"drop": True}})], now=now)

    def price_case(name, collateral, loan, times=(now - 5, now - 5), b=SAMPLE, t=terms, at=now, expect=None, spreads=(0, 0)):
        """A new price from (price, exponent) of each. It is written when it is newer than the market's."""
        rows_ = rows(prices(quote(SOL, collateral[0], spreads[0], collateral[1], times[0]), quote(USDC, loan[0], spreads[1], loan[1], times[1]), b, t))
        if expect:
            return case(name, now=at, data=[tags["price"]], accounts=rows_, expect=expect)
        after = b | {"price": priced_at(collateral, loan, t), "priced": times[0]} if times[0] > b["priced"] else b
        if not b["price"] and after["price"]:
            after["scale"] = after["price"].bit_length() - 1
        return case(name, now=at, data=[tags["price"]], accounts=rows_, after=ends(after, t))

    sol, usd = (2_512_345_678, -8), (99_980_001, -8)
    both, first = SAMPLE | {"priced": now - 10}, SAMPLE | {"price": 0, "priced": 0, "scale": 0}
    apart, ahead = "Custom(6012)", now + 60
    out += [
        price_case("refresh price: the first", sol, usd, b=first),
        price_case("refresh price: the first with six digits", (1, 0), (10_000, 0), b=first, t=terms | {"price_unit": 10**12}),
        price_case("refresh price: refuses a first one with five digits", (99_999, 0), (10**9, 0), b=first, t=terms | {"price_unit": 10**12}, expect="Custom(6011)"),
        price_case("refresh price: a later one may have a single digit", (1, 0), (10**9, 0), t=terms | {"price_unit": 10**12}),
        price_case("refresh price: an old pair changes nothing, though it is good", sol, usd, (now - 11, now - 11), both),
        price_case("refresh price: a pair of the same second changes nothing", sol, usd, (now - 10, now - 10), both),
        price_case("refresh price: a pair of the next second", sol, usd, (now - 9, now - 9), both),
        price_case("refresh price: an old pair changes nothing, however uncertain or low", (1, -30), (1, 8), (now - 5000, now - 5000), both, spreads=(TOP, 0)),
        price_case("refresh price: from before 1970 changes nothing", sol, usd, (-5, -5), first),
        price_case("refresh price: from the first time there is changes nothing", sol, usd, (-2**63, -2**63), first),
        price_case("refresh price: as old as a price may be", sol, usd, (now - 60, now - 60), first),
        price_case("refresh price: refuses one that is too old to use, though newer", sol, usd, (now - 61, now - 61), first, expect="Custom(6002)"),
        price_case("refresh price: refuses a second between them, the loan's older", sol, usd, (now, now - 1), SAMPLE, expect=apart),
        price_case("refresh price: refuses a second between them, the collateral's older", sol, usd, (now - 1, now), SAMPLE, expect=apart),
        price_case("refresh price: refuses all the time there is between them", sol, usd, (2**63 - 1, -2**63), SAMPLE, expect=apart),
        price_case("refresh price: a minute ahead of the chain's clock", sol, usd, (ahead, ahead), SAMPLE),
        price_case("refresh price: refuses more than a minute ahead", sol, usd, (ahead + 1, ahead + 1), SAMPLE, expect=apart),
        price_case("refresh price: refuses the largest time", sol, usd, (2**63 - 1, 2**63 - 1), SAMPLE, expect=apart),
        price_case("refresh price: a product that fits only after the power of ten", (2**62, 0), (3, 0), t=terms | {"price_unit": 10**4}),
        price_case("refresh price: a divisor that does not fit with its power of ten", (2**62, -9), (2**62 - 1, 8), t=terms | {"price_unit": 10**19}, expect="Custom(6011)"),
        price_case("refresh price: such a divisor, with a result above 0", (2**62, -8), (2**61, 0), t=terms | {"price_unit": 10**12}),
        price_case("refresh price: exponents that differ", (2512, -2), (99_980_001_234, -11)),
        price_case("refresh price: exponents above 0", (2512, 3), (9, 1)),
        price_case("refresh price: a product that needs 128 bits", (6_512_345_678_901_234, -11), (99_980_001, -8)),
        price_case("refresh price: a token worth far less than the other", (1234, -12), (6_512_345_678_901, -8), t=terms | {"price_unit": 10**19}),
        price_case("refresh price: ten to the 19th below", (3, -16), (2, 0), t=terms | {"price_unit": 10**19}),
        price_case("refresh price: ten to the 18th below", (3, -15), (2, 0), t=terms | {"price_unit": 10**19}),
        price_case("refresh price: ten to the 19th above", (1, 22), (1, 0), t=terms | {"price_unit": 1}),
        price_case("refresh price: ten to the 18th above", (1, 21), (1, 0), t=terms | {"price_unit": 1}),
        price_case("refresh price: refuses one that rounds to 0", (1, -8), (3 * 10**15, -8), expect="Custom(6011)"),
        price_case("refresh price: refuses one far below 0", (1, -30), (1, 8), expect="Custom(6011)"),
        price_case("refresh price: refuses the smallest exponent", (1, -2**31), (1, 2**31 - 1), expect="Custom(6011)"),
        price_case("refresh price: refuses one that does not fit", (2**63 - 1, 0), (1, 0), expect="ArithmeticOverflow"),
        price_case("refresh price: refuses the largest exponent", (1, 2**31 - 1), (1, -2**31), expect="ArithmeticOverflow"),
        price_case("refresh price: a unit that turns the power of ten around", (15, 4), (10, 0), t=terms | {"price_unit": 10**17}),
        price_case("refresh price: refuses a unit that is too large for the power of ten", (15, 6), (10**15, 0), t=terms | {"price_unit": 10**17}, expect="ArithmeticOverflow"),
    ]
    # Two pairs of real prices, 50 seconds apart, in which both tokens are worth the same and fell together. One of each would say that the collateral lost 6%, or won it.
    out += [price_case(f"refresh price: refuses {what} of now with {other} of 50 seconds ago", c, l, times, SAMPLE, expect=apart) for what, other, c, l, times in [
        ("a collateral's price", "a loan's", (94 * 10**8, -8), (100 * 10**8, -8), (now, now - 50)), ("a loan's price", "a collateral's", (100 * 10**8, -8), (94 * 10**8, -8), (now - 50, now))]]
    rng = random.Random(23)
    for i in range(12):
        exponents = rng.randint(-12, -2), rng.randint(-12, -2)
        t = terms | {"price_unit": 10 ** rng.randint(3, 12)}
        pair = [rng.getrandbits(rng.randint(20, 52)) + 1 for _ in range(2)]
        got = priced_at(*zip(pair, exponents), t)
        raw = Fraction(t["price_unit"] * pair[0], pair[1])
        out.append(price_case(f"refresh price: random {i}", *zip(pair, exponents), t=t, expect="ArithmeticOverflow" if got > TOP or (raw >= 2**64 and exponents[0] - exponents[1] < 3) else None if got else "Custom(6011)"))
    # An account in the bytes that Pyth's own Rust library, `pyth-solana-receiver-sdk` 2.0.0, writes for it: 25.12345678, published 10 seconds ago. The second is the
    # same, signed by five guardians.
    theirs = ["22f123639d7ef4cd" + "09" * 32 + level + SOL[2:] + "4e5abf950000000087d6120000000000f8ffffff7642556500000000754255650000000001f9029500000000824f12000000000003a3e11100000000" + rest
              for level, rest in (("01", "00"), ("0005", ""))]
    assert all(len(x) == 268 for x in theirs) and 0x65554276 == now - 10
    out.append(case("refresh price: an account that Pyth's own library wrote", now=now, data=[tags["price"]], accounts=rows(prices(["0x" + theirs[0]], quote(USDC, 99_980_001, time=now - 10))),
                    after=ends(SAMPLE | {"price": priced_at((2_512_345_678, -8), (99_980_001, -8)), "priced": now - 10})))
    out.append(case("refresh price: refuses one that Pyth's own library wrote as partly verified", now=now, data=[tags["price"]], accounts=rows(prices(["0x" + theirs[1]], cheap)), expect="InvalidAccountData"))
    for size, change in (("a byte less than Pyth gives it", lambda d: d[:-1]), ("a byte more", lambda d: d + ["u8:0"])):
        out.append(case(f"refresh price: takes accounts with {size}", now=now, data=[tags["price"]], accounts=rows(prices(change(dear), change(cheap))), after=ends(newer)))
    other = terms | {"pyth": COMPATIBLE}
    w = prices(dear, cheap, t=other)
    out.append(case("refresh price: from Pyth's other program, when the market names it", now=now, data=[tags["price"]],
                    accounts=rows({k: r | ({"owner": COMPATIBLE} if k.endswith("_price") else {}) for k, r in w.items()}), after=ends(newer, other)))

    used = sample()
    opening = {k: used[k] for k in ("mallory", "creator", "loan_mint", "collateral_mint", "other_market")} | {
        "user": {"signer": True, "writable": True, "lamports": 10**10}, "market": used["market"] | {"writable": False}, "position": {"pda": ["str:position", "key:market", "key:user"], **NEW}, "system": {},
        **hide({k: used[k] for k in ("loan_vault", "collateral_vault", "loans")})}
    out += broken("open", [tags["open"]], opening, {"after": {"position": {"data": position_data(), "owner": "program", "lamports": rent(position_size)}, "user": {"lamports": 10**10 - rent(position_size)}}}, [
        ("an unsigned owner", "MissingRequiredSignature", {"user": {"signer": False}}),
        ("a read-only owner", "InvalidArgument", {"user": {"writable": False}}),
        ("a read-only position", "InvalidArgument", {"position": {"writable": False}}),
        ("a position that exists", "AccountAlreadyInitialized", {"position": {"missing": False, "owner": "program", "lamports": RENT, "data": position_data(1, 2, 3)}}),
        ("someone else's address", "InvalidSeeds", {"position": {"pda": ["str:position", "key:market", "key:mallory"]}}),
        ("an address in another market", "InvalidSeeds", {"position": {"pda": ["str:position", "key:other_market", "key:user"]}}),
        ("a forged market", "InvalidAccountOwner", {"market": {"owner": "system"}}),
        ("a market's account of another kind", "InvalidAccountData", {"market": {"data": market_data(SAMPLE, kind=2)}}),
        ("a market's account of another length", "InvalidAccountData", {"market": {"data": market_data(SAMPLE) + ["u8:0"]}}),
        ("a fake system program", "IncorrectProgramId", {"system": fake}),
        ("too few accounts", "NotEnoughAccountKeys", {"system": {"drop": True}}),
    ], now=now)

    # --- Lenders.
    supply, collateral, debt = HELD
    most = 1_234_567_891
    shares, cost = bought(late, most)
    out += broken("deposit", [tags["deposit"]] + u64s(most, shares), given("deposit", sample()),
                  {"after": ends(late | {"cash": vault + cost, "supply": late["supply"] + shares}, position=(supply + shares, collateral, debt), loan_vault=vault + cost, user_loan=purse - cost)},
                  wrongs("deposit") + [("fewer shares than the least", "Custom(6000)", [tags["deposit"]] + u64s(most, shares + 1)),
                                       ("a deposit of nothing", "Custom(6001)", [tags["deposit"]] + u64s(0, 0)), *lengths("deposit", most, 0)], now=now)

    def supply_case(name, b, most, at=now, held=(0, 0, 0), expect=None, **more):
        was = accrue(b, at)
        shares, cost = bought(was, most)
        fields = dict(now=at, data=[tags["deposit"]] + u64s(most, shares), accounts=rows(given("deposit", world(b, *held, have_loan=min(cost + 5, TOP - b["cash"]), **more))))
        assert shares > 0 and cost <= most
        assert too_much_lost(was, [held[1:], *more.get("others", ())], more.get("t", terms)) == (expect is not None)
        if expect:
            return case(name, expect=expect, **fields)
        return case(name, **fields, after=ends(was | {"cash": b["cash"] + cost, "supply": b["supply"] + shares}, more.get("t", terms), position=(held[0] + shares, *held[1:]), others=more.get("others", ()), user_loan=min(cost + 5, TOP - b["cash"]) - cost))

    out += [
        supply_case("deposit: the first, one share for each token", books(price=0, priced=0), 10**9),
        supply_case("deposit: tokens that were sent to the vault change nothing", books(), 10**9, gift=10**12),
        supply_case("deposit: takes only what the shares cost", books(cash=999, supply=1), 1400),
        supply_case("deposit: after a loss", books(cash=400, supply=1000), 1000),
        supply_case("deposit: after everyone left interest behind", books(cash=77, supply=0), 1000),
        supply_case("deposit: the most there can be", books(), MOST),
        supply_case("deposit: the last shares that fit", books(supply=65534), 281479271743488),
        supply_case("deposit: from a clock that went back", books(cash=500, supply=400, debt=100), 1000, at=now - 5),
    ]
    out += [case(name, now=now, expect=error, data=[tags["deposit"]] + u64s(most, 0), accounts=rows(given("deposit", world(b, have_loan=10**6)))) for name, error, b, most in [
        ("deposit: refuses what is too little for a share", "Custom(6001)", books(cash=999, supply=1), 499),
        ("deposit: refuses more than the most there can be", "ArithmeticOverflow", books(), MOST + 1),
        ("deposit: refuses one more than fits", "ArithmeticOverflow", books(cash=MOST - 10, supply=MOST - 10), 11),
        ("deposit: refuses more shares than fit", "ArithmeticOverflow", books(cash=1, supply=TOP - 5), 1),
        ("deposit: refuses one share more than fits", "ArithmeticOverflow", books(supply=2**32 - 1), 2**32 - 1),
        ("deposit: refuses to buy into a market that lost everything", "ArithmeticOverflow", books(supply=10**15), 10**6)]]

    part = 1_000_000_007
    amount = worth(late, part)
    out += broken("withdraw", [tags["withdraw"]] + u64s(part, amount), given("withdraw", sample()),
                  {"after": ends(late | {"cash": vault - amount, "supply": late["supply"] - part}, position=(supply - part, collateral, debt), loan_vault=vault - amount, user_loan=purse + amount)},
                  wrongs("withdraw") + [("a price that is too old", "Custom(6002)", {"market": {"data": market_data(SAMPLE | {"priced": now - 61})}}),
                                        ("a price that is a week old", "Custom(6002)", {"market": {"data": market_data(SAMPLE | {"priced": now - 604_800})}}),
                                        ("less than the least", "Custom(6000)", [tags["withdraw"]] + u64s(part, amount + 1)),
                                        ("more shares than the position has", "Custom(6006)", [tags["withdraw"]] + u64s(supply + 1, 0)), *lengths("withdraw", part, 0)], now=now)

    def leave_case(name, b, shares, held, at=now, **more):
        was = accrue(b, at)
        t, others = more.get("t", terms), more.get("others", ())
        amount = worth(was, shares, unbooked(was, [held[1:], *others], t))
        fields = dict(now=at, data=[tags["withdraw"]] + u64s(shares, amount), accounts=rows(given("withdraw", world(b, *held, have_loan=3, **more))))
        if amount > b["cash"]:
            return case(name, expect="Custom(6005)", **fields)
        return case(name, **fields, after=ends(was | {"cash": b["cash"] - amount, "supply": b["supply"] - shares}, t, position=(held[0] - shares, *held[1:]), others=others, user_loan=3 + amount))

    out += [
        leave_case("withdraw: all of it when nobody owes, though the price is old", books(cash=5000, supply=4000, priced=start), 4000, (4000, 0, 0)),
        leave_case("withdraw: rounds down", books(cash=999, supply=500), 1, (500, 0, 0)),
        leave_case("withdraw: shares that a loss left worthless", books(supply=500), 500, (500, 0, 0)),
        leave_case("withdraw: the last shares after a loss", books(cash=100, supply=500), 500, (500, 0, 0)),
        leave_case("withdraw: no shares", books(cash=100, supply=500), 0, (500, 0, 0)),
        leave_case("withdraw: refuses what is lent out", books(cash=100, supply=1000, debt=900), 200, (1000, 0, 0)),
        leave_case("withdraw: refuses what is lent out, though it was sent to the vault", books(cash=100, supply=1000, debt=900), 200, (1000, 0, 0), gift=10**6),
        leave_case("withdraw: all the cash there is", books(cash=101, supply=1000, debt=900), 101, (1000, 0, 0)),
    ]

    # --- Losses that no liquidation has booked yet: a unit of collateral is worth 100, and with the bonus pays for 95.2 of debt.
    unit = dict(terms, price_unit=1)
    crashed = lambda debt, **kw: books(cash=100_000, supply=100_000 + debt, debt=debt, price=100, **kw)
    bad, worse, fine = (50, 6_000), (30, 9_000), (400, 12_000)
    owes = lambda *loans: sum(d for _, d in loans)
    assert [unbooked(crashed(owes(*x)), x, unit) for x in ([bad], [worse], [fine], [bad, worse, fine])] == [1_239, 6_143, 0, 7_381]
    assert [unbooked(crashed(owes(*x)), x, unit) for x in ([(100, 9_590), (100, 9_500)], [(100, 9_550), (100, 9_460)], [bad, (1_000, 94_000)])] == [43, 0, 1_239]
    out += [
        leave_case("withdraw: bears its part of a loss that is not booked", crashed(6_000), 50_000, (50_000, 0, 0), t=unit, others=[bad]),
        leave_case("withdraw: bears its part of several, while other loans are fine", crashed(owes(bad, worse, fine)), 50_000, (50_000, 0, 0), t=unit, others=[bad, fine, worse]),
        leave_case("withdraw: bears the loss of one's own loan", crashed(9_000), 50_000, (50_000, 30, 9_000), t=unit),
        leave_case("withdraw: bears nothing for loans that are merely above the threshold", crashed(9_400), 50_000, (50_000, 0, 0), t=unit, others=[(100, 9_400)]),
        leave_case("withdraw: everything was lost", books(cash=0, supply=9_000, debt=9_000, price=1), 9_000, (9_000, 0, 0), t=unit, others=[(1, 9_000)]),
        leave_case("withdraw: a price as old as it may be", crashed(6_000, updated=now) | {"priced": now - 60}, 1_000, (50_000, 0, 0), t=unit, others=[bad]),
        leave_case("withdraw: a price from a clock that is ahead", crashed(6_000) | {"priced": now + 50}, 1_000, (50_000, 0, 0), t=unit, others=[bad]),
        leave_case("withdraw: no price for more than a week, so the last one counts", crashed(6_000) | {"priced": now - 604_801}, 50_000, (50_000, 0, 0), t=unit, others=[bad]),
        leave_case("withdraw: interest makes a loan bad", crashed(9_500, updated=now - 300 * day), 50_000, (50_000, 0, 0), t=unit, others=[(100, 9_500)]),
        leave_case("withdraw: the bad loan of a market that charged much interest", crashed(3_000, index=3 * INDEX_ONE), 50_000, (50_000, 0, 0), t=unit, others=[(50, 3_000)]),
        # In the one group where losses start, from 94 to 96 here, what others have to spare counts against a loss.
        leave_case("withdraw: a loss that is larger than what others in its group have to spare", crashed(9_590 + 9_500), 50_000, (50_000, 0, 0), t=unit, others=[(100, 9_590), (100, 9_500)]),
        leave_case("withdraw: a loss that is smaller, and so is not seen", crashed(9_550 + 9_460), 50_000, (50_000, 0, 0), t=unit, others=[(100, 9_550), (100, 9_460)]),
        leave_case("withdraw: what others have to spare in the next group does not hide a loss", crashed(6_000 + 94_000), 50_000, (50_000, 0, 0), t=unit, others=[bad, (1_000, 94_000)]),
        leave_case("withdraw: collateral whose value does not fit has no loss", books(cash=10**6, supply=10**6, debt=5, price=TOP), 10, (10**6, 0, 0), t=unit, others=[(TOP, 5)]),
        leave_case("withdraw: such a loan above all groups", books(cash=10**9, supply=2**50, debt=2**50, price=2**45) | {"scale": 16}, 10**6, (10**9, 0, 0), t=unit, others=[(2**20, 2**50)]),
        leave_case("withdraw: a loan with next to no collateral, far above all groups", crashed(10**12), 50_000, (50_000, 0, 0), t=unit, others=[(1, 10**12)]),
        leave_case("withdraw: a price far below the first one", crashed(6_000) | {"price": 1, "scale": 40}, 50_000, (50_000, 0, 0), t=unit, others=[(50, 6_000)]),
        leave_case("withdraw: a price far above the first one", books(cash=10**9, supply=10**12, debt=10**12, price=2**39) | {"scale": 16}, 50_000, (50_000, 0, 0), t=unit, others=[(1, 10**12)]),
        leave_case("withdraw: a loss counts, though the next group has more to spare", crashed(9_900 + 960_000) | {"price": 101}, 50_000, (50_000, 0, 0), t=unit, others=[(100, 9_900), (10_000, 960_000)]),
        leave_case("withdraw: what the group after that has to spare hides nothing", crashed(9_590 + 930_000), 50_000, (50_000, 0, 0), t=unit, others=[(100, 9_590), (10_000, 930_000)]),
        leave_case("withdraw: a loss without a bonus", crashed(10_500), 50_000, (50_000, 0, 0), t=dict(unit, bonus=0), others=[(100, 10_500)]),
        leave_case("withdraw: a loss with the largest bonus", crashed(6_000), 50_000, (50_000, 0, 0), t=dict(unit, ltv=4 * 10**8, threshold=5 * 10**8, bonus=ONE), others=[(100, 6_000)]),
        leave_case("withdraw: a loss at a price with few digits", crashed(172_600_000 + 40_000, index=1_111_111_000_000) | {"price": 192, "scale": 17}, 50_000, (50_000, 0, 0), t=unit, others=[(10**6, 172_600_000 - 8_500_000), (200, 40_000)]),
        supply_case("deposit: refuses a loss that interest made since the last one", crashed(9_500, updated=now - 300 * day), 1_000, t=unit, others=[(100, 9_500)], expect="Custom(6013)"),
        supply_case("deposit: refuses to buy a part of a loss", crashed(6_000), 1_000, t=unit, others=[bad], expect="Custom(6013)"),
        supply_case("deposit: refuses it at an old price too", crashed(6_000) | {"priced": 0}, 1_000, t=unit, others=[bad], expect="Custom(6013)"),
        supply_case("deposit: at a loss of a thousandth, for the full price", books(cash=1_239_000 - 6_000, supply=1_239_000, debt=6_000, price=100), 5_000, t=unit, others=[bad]),
        supply_case("deposit: refuses a loss just above a thousandth", books(cash=1_239_000 - 6_001, supply=1_239_000, debt=6_000, price=100), 5_000, t=unit, others=[bad], expect="Custom(6013)"),
        supply_case("deposit: while every loan is fine", crashed(12_000), 1_000, t=unit, others=[fine]),
    ]

    # --- Collateral.
    amount = 123_456_789
    out += broken("add collateral", [tags["add"], f"u64:{amount}"], given("add", sample()),
                  {"after": ends(SAMPLE, position=(supply, collateral + amount, debt), collateral_vault=held_all + amount, user_collateral=purse_c - amount)},
                  wrongs("add", [("more than a position can count", "ArithmeticOverflow", {"position": {"data": position_data(0, TOP - amount + 1, 0)}}), *lengths("add", amount)]), now=now)
    # Enough stays when 75% of its value is the debt.
    needed = next(c for c in range(ceil_div(owed(debt, late["index"]) * ONE, 750_000_000) * ONE // SAMPLE["price"] - 100, 10**13) if allowed(late, c, terms["ltv"]) >= owed(debt, late["index"]))
    most_out = collateral - needed
    out += broken("remove collateral", [tags["remove"], f"u64:{most_out}"], given("remove", sample()),
                  {"after": ends(late, position=(supply, needed, debt), collateral_vault=held_all - most_out, user_collateral=purse_c + most_out)},
                  wrongs("remove", [("one unit that the loan needs", "Custom(6003)", [tags["remove"], f"u64:{most_out + 1}"]),
                                    ("more than the position has", "Custom(6006)", [tags["remove"], f"u64:{collateral + 1}"]),
                                    ("a price that is too old", "Custom(6002)", {"market": {"data": market_data(SAMPLE | {"priced": now - 61})}}),

                                    ("no price at all", "Custom(6002)", {"market": {"data": market_data(SAMPLE | {"price": 0, "priced": now})}}), *lengths("remove", 1)]), now=now)
    out.append(case("remove collateral: all of it without a loan, though the price is old", now=now, data=[tags["remove"], "u64:900"],
                    accounts=rows(given("remove", world(books(cash=5, supply=5, debt=7, updated=start, priced=0), 5, 900, 0)))
                    , after=ends(books(cash=5, supply=5, debt=7, updated=start, priced=0), position=(5, 0, 0), collateral_vault=0, user_collateral=900)))

    # --- Borrowers.
    def loan(b, debt, amount):
        return ceil_div(amount * INDEX_ONE, b["index"])

    room = allowed(late, collateral, terms["ltv"])
    most = next(a for a in range(room - owed(debt, late["index"]) + 3, 0, -1) if owed(debt + loan(late, debt, a), late["index"]) <= room)
    more = loan(late, debt, most)
    lent_out = {"after": ends(late | {"cash": vault - most, "debt": late["debt"] + more}, position=(supply, collateral, debt + more), loan_vault=vault - most, user_loan=purse + most)}
    out += broken("borrow", [tags["borrow"], f"u64:{most}"], given("borrow", sample()), lent_out, wrongs("borrow") + [
        ("one unit more than the collateral covers", "Custom(6003)", [tags["borrow"], f"u64:{most + 1}"]),
        ("a loan without collateral", "Custom(6003)", {"position": {"data": position_data(supply, 0, 0)}}),
        ("a loan of nothing", "Custom(6001)", [tags["borrow"], "u64:0"]),
        ("a price that is too old", "Custom(6002)", {"market": {"data": market_data(SAMPLE | {"priced": now - 61})}}),

        ("no price at all", "Custom(6002)", {"market": {"data": market_data(SAMPLE | {"price": 0, "priced": now})}}),
        ("more than there is", "Custom(6005)", [tags["borrow"], f"u64:{vault + 1}"]), *lengths("borrow", 1)], now=now)

    def borrow_case(name, b, amount, held, at=now, t=terms, expect=None, **kw):
        was = accrue(b, at, t)
        more = loan(was, held[2], amount)
        fields = dict(now=at, data=[tags["borrow"], f"u64:{amount}"], accounts=rows(given("borrow", world(b, *held, t=t, **kw))))
        if expect:
            return case(name, expect=expect, **fields)
        assert owed(held[2] + more, was["index"]) <= allowed(was, held[1], t["ltv"], t) and amount <= b["cash"]
        return case(name, **fields, after=ends(was | {"cash": b["cash"] - amount, "debt": b["debt"] + more}, t, position=(*held[:2], held[2] + more), user_loan=amount))

    rich = (0, 10**15, 0)
    out += [
        borrow_case("borrow: all there is", books(cash=10**9, supply=10**9), 10**9, rich),
        borrow_case("borrow: a loan in the first group", books(cash=2**29, supply=2**29, price=2**30) | {"scale": 16}, 2**28, (0, 1, 0), t=dict(terms, price_unit=1)),
        borrow_case("borrow: a unit costs a whole share", books(cash=10**9, supply=10**9, index=3 * INDEX_ONE), 1, rich),
        borrow_case("borrow: a price from a clock that is ahead", books(cash=10**9, supply=10**9, priced=now + 100), 5, rich),
        borrow_case("borrow: refuses tokens that were only sent to the vault", books(cash=10, supply=10), 11, rich, expect="Custom(6005)", gift=10**6),
        borrow_case("borrow: up to the most a market can owe", books(cash=MOST, supply=10**9, index=2 * INDEX_ONE), 2, rich),
        borrow_case("borrow: refuses more than a market can owe", books(cash=MOST, supply=10**9, index=3 * INDEX_ONE), 1, rich, expect="ArithmeticOverflow"),
        borrow_case("borrow: refuses collateral whose value does not fit", books(cash=10**9, supply=10**9, price=TOP), 5, (0, TOP, 0), expect="ArithmeticOverflow"),
    ]

    pay = 2_000_000_001
    ended, cost = repaid(late, debt, pay)
    assert cost <= pay < cost + 2
    out += broken("repay", [tags["repay"], f"u64:{pay}"], given("repay", sample()),
                  {"after": ends(late | {"cash": vault + cost, "debt": late["debt"] - ended}, position=(supply, collateral, debt - ended), loan_vault=vault + cost, user_loan=purse - cost)},
                  wrongs("repay") + [("nothing", "Custom(6001)", [tags["repay"], "u64:0"]), ("a loan of nothing", "Custom(6001)", {"position": {"data": position_data(5, 5, 0)}}), *lengths("repay", 1)], now=now)

    def repay_case(name, b, most, held, at=now, owner="user", **kw):
        was = accrue(b, at)
        ended, cost = repaid(was, held[2], most)
        return case(name, now=at, data=[tags["repay"], f"u64:{most}"], accounts=rows(given("repay", world(b, *held, have_loan=cost + 1, owner=owner, **kw))),
                    after=ends(was | {"cash": b["cash"] + cost, "debt": b["debt"] - ended}, position=(*held[:2], held[2] - ended), owner=owner, user_loan=1))

    out += [
        repay_case("repay: all of it, with interest", SAMPLE, TOP, HELD),
        repay_case("repay: all of it, though the price is old", SAMPLE | {"priced": 0}, TOP, HELD),
        repay_case("repay: someone else's loan", SAMPLE, TOP, HELD, owner="mallory"),
        repay_case("repay: the last loan", books(cash=5, supply=900, debt=900, index=INDEX_ONE + 7), 10**6, (0, 5, 900)),
    ]
    # A share is worth 3 units, so 2 pay for none, and 5 for one.
    out.append(repay_case("repay: takes only what whole shares cost", books(cash=5, supply=900, debt=900, index=3 * INDEX_ONE), 5, (0, 5, 900)))
    out.append(case("repay: refuses what is too little for a share", now=now, expect="Custom(6001)", data=[tags["repay"], "u64:2"], accounts=rows(given("repay", world(books(cash=5, supply=900, debt=900, index=3 * INDEX_ONE), 0, 5, 900, have_loan=5)))))

    # --- Liquidation: at 12.3 for one, 1,000 of collateral are worth 12,300, and 80% of that is less than the debt.
    low = SAMPLE | {"price": 12_300_000}
    late = accrue(low, now)
    assert allowed(late, collateral, terms["threshold"]) < owed(debt, late["index"]) < allowed(late, collateral, ONE)
    ended, cost, got, _ = liquidated(late, collateral, debt, pay)
    assert ended < debt and got < collateral
    out += broken("liquidate", [tags["liquidate"]] + u64s(pay, got), given("liquidate", sample(low)),
                  {"after": ends(late | {"cash": vault + cost, "debt": late["debt"] - ended}, position=(supply, collateral - got, debt - ended), loan_vault=vault + cost, user_loan=purse - cost,
                                 collateral_vault=held_all - got, user_collateral=purse_c + got)},
                  wrongs("liquidate") + [
        ("less collateral than the least", "Custom(6000)", [tags["liquidate"]] + u64s(pay, got + 1)),
        ("a payment of nothing", "Custom(6001)", [tags["liquidate"]] + u64s(0, 0)),
        ("a loan that is covered", "Custom(6004)", {"market": {"data": market_data(low | {"price": 12_500_000})}}),
        ("a loan of nothing", "Custom(6004)", {"position": {"data": position_data(supply, collateral, 0)}}),
        ("a price that is too old", "Custom(6002)", {"market": {"data": market_data(low | {"priced": now - 61})}}),

        ("no price at all", "Custom(6002)", {"market": {"data": market_data(low | {"price": 0, "priced": now})}}), *lengths("liquidate", 1, 0)], now=now)

    def liquidate_case(name, b, most, held, at=now, t=terms, owner="mallory", expect=None, **kw):
        was = accrue(b, at, t)
        ended, cost, got, error = liquidated(was, *held[1:], most, t)
        error = error or expect
        fields = dict(now=at, data=[tags["liquidate"]] + u64s(most, got if not expect else 0), accounts=rows(given("liquidate", world(b, *held, have_loan=cost + 1, owner=owner, t=t, **kw))))
        safe = owed(held[2], was["index"]) <= allowed(was, held[1], t["threshold"], t)
        assert safe == (expect == "Custom(6004)") and error == expect, (name, error)
        if error:
            return case(name, expect=error, **fields)
        return case(name, **fields, after=ends(was | {"cash": b["cash"] + cost, "debt": b["debt"] - ended}, t, position=(held[0], held[1] - got, held[2] - ended), owner=owner,
                                               user_loan=1, collateral_vault=(kw.get("all_collateral") or held[1]) - got, user_collateral=got))

    # 10 of collateral at a price of 100 are worth 1,000, of which 800 can be owed.
    small = lambda debt, **kw: books(cash=10_000, supply=10_500, debt=debt, price=100, **kw)
    out += [
        liquidate_case("liquidate: all of a loan", low, TOP, HELD),
        liquidate_case("liquidate: one's own loan", low, TOP, HELD, owner="user"),
        liquidate_case("liquidate: refuses a loan at the threshold", small(800), TOP, (0, 10, 800), t=unit, expect="Custom(6004)"),
        liquidate_case("liquidate: a loan just above the threshold", small(801), TOP, (0, 10, 801), t=unit),
        liquidate_case("liquidate: a loss that all lenders bear", small(2000), TOP, (0, 10, 2000), t=unit),
        liquidate_case("liquidate: a loss, by who offers just enough for the collateral", small(2000), 953, (0, 10, 2000), t=unit),
        liquidate_case("liquidate: refuses a part of a loan that will be lost", small(2000), 952, (0, 10, 2000), t=unit, expect="Custom(6008)"),
        liquidate_case("liquidate: refuses a part of a loan that all the collateral just pays for", small(953), 952, (0, 10, 953), t=unit, expect="Custom(6008)"),
        liquidate_case("liquidate: all of a loan that all the collateral just pays for", small(953), 953, (0, 10, 953), t=unit),
        liquidate_case("liquidate: a part of a loan that the collateral pays for with a unit to spare", small(952), 951, (0, 10, 952), t=unit),
        liquidate_case("liquidate: refuses a payment too small for a unit of collateral", small(900), 95, (0, 10, 900), t=unit, expect="Custom(6001)"),
        liquidate_case("liquidate: the least payment for a unit of collateral", small(900), 96, (0, 10, 900), t=unit),
        liquidate_case("liquidate: a large loan after a crash", books(cash=100, supply=25 * 10**9, debt=20 * 10**9, price=1), TOP, (0, 5, 20 * 10**9)),
        liquidate_case("liquidate: the largest loan, with the largest bonus", books(supply=MOST, debt=MOST, price=100), TOP, (0, 10, MOST), t=dict(unit, ltv=4 * 10**8, threshold=5 * 10**8, bonus=ONE)),
        liquidate_case("liquidate: collateral that is worth nothing any more costs one unit", books(cash=100, supply=1000, debt=900, price=1), TOP, (0, 5, 900)),
        liquidate_case("liquidate: the only loan, so that the lenders are left with nothing but its collateral's price", books(supply=2000, debt=2000, price=100), TOP, (2000, 10, 2000), t=unit),
        liquidate_case("liquidate: with interest that made it too large", books(cash=10_000, supply=10_800, debt=800, price=100, updated=start, priced=now), TOP, (0, 10, 800), t=unit),
    ]

    # --- The end of a position.
    closing = given("close", sample(held=(0, 0, 0)))
    out += broken("close", [tags["close"]], closing, {"after": {"position": {"exists": False}, "user": {"lamports": 10**9 + rent(position_size)}}}, wrongs("close") + [
        ("a read-only owner", "InvalidArgument", {"user": {"name": "user", "again": True, "signer": True}}),
        *((f"a position with {what}", "Custom(6007)", {"position": {"data": position_data(*held)}}) for what, held in [("a deposit", (1, 0, 0)), ("collateral", (0, 1, 0)), ("a debt", (0, 0, 1))]),
        ("too few accounts", "NotEnoughAccountKeys", {"position": {"drop": True}})], now=now)

    # --- Interest that would no longer fit stops, and everything still works.
    full = books(cash=10, supply=10**9, debt=10**9, index=TOP - 5, updated=start)
    out.append(repay_case("interest: stops when the index is the largest number", full, TOP, (0, 5, 3)))
    huge = books(cash=5, supply=MOST - 100, debt=MOST - 105, updated=start)
    assert MOST - 10**7 <= total(accrue(huge, now)) <= MOST
    out.append(leave_case("interest: stops at the most there can be", huge, 5, (10**6, 0, 0)))
    out += [leave_case(name, b, shares, (500, 0, 0)) for name, b, shares in [
        ("interest: stops at the most there can be, cash included", books(cash=2**61, supply=2**62, debt=2**62, updated=now - 40 * YEAR), 7),
        ("interest: an index that no longer fits stops at the largest number", books(cash=10, supply=10**6, debt=1, index=2**63, updated=now - 20 * YEAR), 0),
        ("interest: never takes back what was charged", books(cash=MOST - 3, supply=10**6, debt=3, index=INDEX_ONE + 1, updated=start), 1),
        ("interest: repayments that were rounded up do not stop a full market", books(cash=MOST + 1, supply=10**6, debt=3, index=INDEX_ONE + 1, updated=start), 1),
        ("interest: above the kink", books(cash=1000, supply=10_000, debt=9001, updated=start), 7)]]
    assert [accrue(b, now)["index"] for b in (books(cash=2**61, debt=2**62, updated=now - 40 * YEAR), books(cash=10, debt=1, index=2**63, updated=now - 20 * YEAR), books(cash=1000, debt=9001, updated=start))] == \
        [1_500_000_000_000, TOP, 1_001_643_972_590]
    out.append(repay_case("interest: a loan can still be repaid at the most there can be", huge, 10**6, (0, 0, 10**7)))

    # --- Stories: each case starts from what the one before it must have left, so together they are one long use by three
    # people who do anything they like, while time passes and the price moves.
    all_lost, refused, early = [], 0, 0
    for number, seed in stories(50, 123, 198, 222, 224, 307, 376, 400):  # in each of these someone is liquidated
        rng = random.Random(seed)
        t = dict(terms, price_unit=rng.choice([1, 10**6, ONE]), above=rng.choice([ONE, 3 * ONE]), price_lasts=600)
        fair = rng.choice([1, 3, 25]) * t["price_unit"] // rng.choice([1, 2])
        fair = max(fair, 2)
        at = start
        b = books(updated=at, priced=at, price=fair)
        people = {n: {"loan": 10**8, "collateral": 10**8, "held": [0, 0, 0]} for n in ("ann", "ben", "cat")}
        lost = 0
        done, soon = set(), []
        steps = 45
        for i in range(steps + 9):
            ending = i >= steps
            what = rng.choice(["deposit", "deposit", "withdraw", "add", "add", "remove", "borrow", "borrow", "borrow", "borrow", "repay", "liquidate", "price", "wait"])
            name = rng.choice(list(people))
            crash = False
            if soon:  # what often follows a loan, or few would ever be liquidated, and a new price after a while
                what = soon.pop(0)
                crash, what = what != "refresh", "price" if what == "refresh" else what
            if ending:  # everyone repays, then everyone leaves
                name = list(people)[i % 3]
                what = ["repay", "remove", "withdraw"][(i - steps) // 3]
            if i < 4:
                what, name = ("deposit", "ann") if i == 0 else ("add", list(people)[i - 1])
            who = people[name]
            held, was = who["held"], accrue(b, at, t)
            if what == "wait":
                at += rng.choice([1, 60, day, 30 * day])
                if rng.random() < 0.7:
                    soon = ["refresh"]
                continue
            tokens = dict(b=b, t=t, all_collateral=sum(p["held"][1] for p in people.values()), others=[p["held"][1:] for n, p in people.items() if n != name], have_loan=who["loan"], have_collateral=who["collateral"], owner=name)
            error, target, after_b, price = None, name, was, None
            loan_in = collateral_in = 0
            new = list(held)
            loans = [p["held"][1:] for p in people.values()]
            if what == "price":
                price = max(1, int(fair * (rng.uniform(0.3, 0.8) if crash else rng.uniform(0.7, 1.3))))
                # The loan's token is worth a dollar, give or take, and the collateral what makes this price of it.
                dollar = rng.randint(99_000_000, 101_000_000)
                worth_ = max(1, price * dollar * 1000 // t["price_unit"]), dollar
                time_ = at - rng.randint(0, 5)
                fresh_ = time_ > b["priced"]
                numbers, after_b = [], b | {"price": priced_at((worth_[0], -8), (dollar, -8), t), "priced": time_} if fresh_ else b
            elif what == "deposit":
                most = rng.randint(1, max(who["loan"] // 2, 1)) if i else 5 * 10**7
                shares, cost = bought(was, most)
                numbers = [most, shares]
                if too_much_lost(was, loans, t):
                    error = "Custom(6013)"
                    refused += 1
                elif not shares:
                    error = "Custom(6001)"
                loan_in, new[0] = cost, held[0] + shares
                after_b = was | {"cash": was["cash"] + cost, "supply": was["supply"] + shares}
            elif what == "withdraw":
                shares = held[0] if ending else rng.randint(0, held[0])
                shared = unbooked(was, loans, t)
                amount = worth(was, shares, shared)
                early += shared > 0 and shares > 0 and at - b["priced"] <= t["price_lasts"]
                numbers = [shares, amount]
                if amount > was["cash"]:
                    error = "Custom(6005)"
                loan_in, new[0] = -amount, held[0] - shares
                after_b = was | {"cash": was["cash"] - amount, "supply": was["supply"] - shares}
            elif what == "add":
                amount = rng.randint(0, who["collateral"] // 2)
                numbers, collateral_in, new[1], after_b = [amount], amount, held[1] + amount, b
            elif what == "remove":
                amount = held[1] if ending else rng.randint(0, held[1])
                numbers, collateral_in, new[1] = [amount], -amount, held[1] - amount
                if not held[2]:
                    after_b = b
                elif owed(held[2], was["index"]) > allowed(was, new[1], t["ltv"], t):
                    error = "Custom(6003)"
            elif what == "borrow":
                room = max(allowed(was, held[1], t["ltv"], t) - owed(held[2], was["index"]), 0)
                amount = min(rng.choice([room, rng.randint(0, room), room + 5]), rng.choice([10**12, was["cash"]]))
                shares = ceil_div(amount * INDEX_ONE, was["index"])
                numbers, loan_in, new[2] = [amount], -amount, held[2] + shares
                after_b = was | {"cash": was["cash"] - amount, "debt": was["debt"] + shares}
                error = "Custom(6001)" if not amount else "Custom(6005)" if amount > was["cash"] else "Custom(6003)" if owed(new[2], was["index"]) > allowed(was, held[1], t["ltv"], t) else None
            elif what == "repay":
                most = TOP if ending else rng.randint(0, 10**8)
                ended, cost = repaid(was, held[2], most)
                numbers, loan_in, new[2] = [most], cost, held[2] - ended
                after_b = was | {"cash": was["cash"] + cost, "debt": was["debt"] - ended}
                error = None if ended else "Custom(6001)"
            else:
                target = max(people, key=lambda n: Fraction(owed(people[n]["held"][2], was["index"]), people[n]["held"][1] * was["price"] + 1))
                held = people[target]["held"]
                new = list(held)
                most = rng.choice([TOP, rng.randint(1, 10**8)])
                numbers = [most, 0]
                if owed(held[2], was["index"]) <= allowed(was, held[1], t["threshold"], t):
                    error = "Custom(6004)"
                else:
                    ended, loan_in, got, error = liquidated(was, held[1], held[2], most, t)
                    collateral_in = -got
                    new = [held[0], held[1] - got, held[2] - ended]
                    after_b = was | {"cash": was["cash"] + loan_in, "debt": was["debt"] - ended}
                    if got == held[1] and ended:
                        lost += total(was) - total(after_b)
            if not error and loan_in > who["loan"]:
                error = "Custom(1)"
            tokens["owner"], tokens["others"] = target, [p["held"][1:] for n, p in people.items() if n != target]
            stale = at - b["priced"] > t["price_lasts"]
            if stale and (what == "liquidate" or (what == "remove" and held[2]) or (what == "withdraw" and was["debt"] and at - b["priced"] <= 7 * day) or (what == "borrow" and error not in ("Custom(6001)", "Custom(6005)"))):
                error = "Custom(6002)"
            w = world(tokens.pop("b"), *held, **tokens)
            if what == "price":
                w |= {f"{k}_price": {"owner": PYTH, "data": quote(feed, p, p // 100, time=time_)} for k, feed, p in zip(("collateral", "loan"), (SOL, USDC), worth_)}
            # The person who asks is `user` in the accounts, and the position's owner may be someone else.
            swap = lambda x: json.loads(json.dumps(x).replace('"user"', f'"{name}"').replace("key:user", f"key:{name}").replace(",user,", f",{name},"))
            w = swap(given(what, w))
            if target != name:
                w = {target: plain | {"hidden": True}} | w
            title = f"story {number}, step {i + 1}: {name}, {what}" if what != "price" else f"story {number}, step {i + 1}: a new price"
            fields = dict(now=at, data=[tags[what]] + u64s(*numbers), accounts=rows(w))
            if error:
                if not ending or what != "repay" or held[2]:
                    out.append(case(title, expect=error, **fields))
                if FRESH and ending and what == "repay" and error == "Custom(1)":
                    break  # they have too few tokens left for their interest, so nobody ends this story
                assert not ending or not held[2] or what == "withdraw", (title, error)
                continue
            done.add(what)
            if what == "borrow" and rng.random() < 0.4:
                soon = rng.choice([["price", "liquidate", "liquidate"], ["price", "withdraw", "deposit", "liquidate", "liquidate"]])
            people[target]["held"] = new
            who["loan"] -= loan_in
            who["collateral"] -= collateral_in
            ending_tokens = {} if what == "price" else {"loan_vault": after_b["cash"], "user_loan": who["loan"]} if what in ("deposit", "withdraw", "borrow", "repay") else \
                {"collateral_vault": sum(p["held"][1] for p in people.values()), "user_collateral": who["collateral"]}
            if what == "liquidate":
                ending_tokens |= {"loan_vault": after_b["cash"], "user_loan": who["loan"]}
            out.append(case(title, **fields, after=ends(after_b, t, position=None if what == "price" else new, owner=target, others=tokens["others"], **ending_tokens)))
            # Nothing is made or lost, every share is counted, and no share loses value but by a loan that was lost.
            assert after_b["cash"] + sum(p["loan"] for p in people.values()) == 3 * 10**8
            assert sum(p["held"][1] + p["collateral"] for p in people.values()) == 3 * 10**8
            assert after_b["supply"] == sum(p["held"][0] for p in people.values()) and after_b["debt"] == sum(p["held"][2] for p in people.values())
            value = [Fraction(total(x) + 1, x["supply"] + 1) for x in (b, after_b)]
            assert value[1] >= value[0] or (what == "liquidate" and new[1:] == [0, 0]), title
            b = after_b
        else:
            # Whoever is left with shares has none that cash does not cover, and what nobody owns is less than a few units.
            assert not b["debt"] and not b["supply"] and all(p["held"] == [0, 0, 0] for p in people.values()), b
            assert FRESH or {"liquidate", "borrow", "repay", "withdraw", "remove"} <= done
            assert b["cash"] <= 1
        all_lost.append(lost)
    # --- A crash: two lenders with as much each, and loans of many people, of which several are bad at once. One lender does all to leave
    # before the losses show: they liquidate loans themselves, and withdraw all they can after each. The other one waits for the end.
    for (number, seed), usual in zip(stories(50, 51, 52, 53), [(10, 0.5, 30, 200), (16, 0.62, 40, 55), (24, 0.7, 24, 52), (12, 0.3, 45, 60)] if not FRESH else FRESH[0]):
        rng = random.Random(seed)
        count, fall, bits, lending = usual if not FRESH else (rng.randint(8, 30), rng.uniform(0.25, 0.75), rng.randint(20, 48), rng.randint(51, 200))
        t = terms
        was_price = 25 * 10**6
        loans = {}
        for n in range(count):
            collateral = rng.randint(2 ** (bits - 3), 2**bits)
            loans[f"p{n}"] = [collateral, collateral * was_price // ONE * rng.randint(300, 750) // 1000 + 1]
        lent = sum(d for _, d in loans.values())
        share = lent * lending // 100  # when it is little, most is lent out, and nobody can leave at once
        b = books(cash=2 * share - lent, supply=2 * share, debt=lent, price=int(was_price * fall), priced=now) | {"scale": was_price.bit_length() - 1}
        first, left = b, {"user": share, "ben": share}
        got = {"user": 0, "ben": 0}
        everyone = lambda *without: [x for n, x in loans.items() if n not in without]
        loss = true_loss(b, everyone())
        if FRESH and loss <= lent // 1000:
            continue  # no crash
        assert FRESH or loss > lent // 1000 and sum(true_loss(b, [x]) > 0 for x in everyone()) > 2

        def leaves(who, step):
            nonlocal b
            shares, lost = left[who], unbooked(b, everyone())
            amount = worth(b, shares, lost)
            if amount > b["cash"]:
                shares = b["cash"] * (b["supply"] + 1) // (total(b) - lost + 1)
                amount = worth(b, shares, lost)
            w = world(b, left[who], 0, 0, others=everyone(), all_collateral=sum(c for c, _ in loans.values()))
            before, left[who], got[who] = b, left[who] - shares, got[who] + amount
            b = b | {"cash": b["cash"] - amount, "supply": b["supply"] - shares}
            out.append(case(f"crash {number}, step {step}: {'the fast' if who == 'user' else 'the slow'} lender leaves", now=now, data=[tags["withdraw"]] + u64s(shares, amount), accounts=rows(given("withdraw", w)),
                            after=ends(b, position=(left[who], 0, 0), others=everyone(), loan_vault=b["cash"], user_loan=amount)))
            # Those who stay have no less for it, with the losses counted.
            assert (total(b) - loss_left() + 1) * (before["supply"] + 1) >= (total(before) - loss_left() + 1 - edge_part) * (b["supply"] + 1)

        def loss_left():
            return true_loss(b, everyone())

        edge_part = abs(loss - unbooked(b, everyone())) + 3
        order = [n for n in loans if owed(loans[n][1], INDEX_ONE) > allowed(b, loans[n][0], t["threshold"])]
        leaves("user", 1)
        for step, n in enumerate(order):
            collateral, debt = loans[n]
            ended, cost, seized, error = liquidated(b, collateral, debt, TOP)
            assert not error
            w = world(b, 0, collateral, debt, others=everyone(n), all_collateral=sum(c for c, _ in loans.values()), owner="mallory", have_loan=cost)
            loans[n] = [collateral - seized, debt - ended]
            b = b | {"cash": b["cash"] + cost, "debt": b["debt"] - ended}
            out.append(case(f"crash {number}, step {2 * step + 2}: a loan is liquidated", now=now, data=[tags["liquidate"]] + u64s(TOP, seized), accounts=rows(given("liquidate", w)),
                            after=ends(b, position=(0, *loans[n]), owner="mallory", others=everyone(n), loan_vault=b["cash"], user_loan=0, user_collateral=seized)))
            if left["user"]:
                leaves("user", 2 * step + 3)
        assert loss_left() == 0 == unbooked(b, everyone())
        # The other one's shares are worth as much as the first one got, but for a part of the one group that is not exact, and rounding.
        fair, first_, rest = share - loss // 2, got["user"] + worth(b, left["user"]), worth(b, share)
        assert FRESH or got["user"] > share // 10 and (lending > 100 or step > 2)
        assert abs(first_ - fair) <= edge_part + 2 * count and abs(rest - fair) <= edge_part + 2 * count, (first_, fair, rest, edge_part)
        assert edge_part <= loss // 20 + 3, (edge_part, loss)

    assert FRESH or 0 in all_lost and max(all_lost) > 10**6 and refused >= 9 and early >= 9, (all_lost, refused, early)
    out.append(case("refuses an unknown instruction", expect="InvalidInstructionData", data=["u8:11"]))
    write("lending_app", out)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--stories"]:
        first, count, folder = int(sys.argv[2]), int(sys.argv[3]), Path(sys.argv[4])
        FRESH = range(first, first + count), folder
        for make in (escrow_app, amm_app, lending_app):
            make()
        sys.exit()
    for make in (arithmetic, accounts, amm, lending, vault, escrow, small, guards, declared, escrow_app, amm_app, lending_app):
        make()
