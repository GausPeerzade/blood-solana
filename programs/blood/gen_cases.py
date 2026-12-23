#!/usr/bin/env python3
"""Writes cases.toml for the programs whose answers need arithmetic. The answers come from Python's
unbounded integers and the specification in each program's header, never from a program's output."""
import json
import random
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


def declared():
    """Every check of `solana.Check`: one case where all hold, then one for each that breaks only it."""
    plain = {"lamports": RENT}
    out = []

    def group(title, data, rows, good, bad):
        """`rows` are the accounts by name. A bad case gives an error, and patches rows or replaces the data."""
        def accs(patch):
            merged = {k: (patch[k] if patch.get(k, {}).get("again") or patch.get(k, {}).get("name") else {**r, **patch.get(k, {})}) for k, r in rows.items()}
            return [{"name": k, **r} for k, r in merged.items() if not r.pop("drop", False)]

        out.append(case(title, data=data, accounts=accs({}), **good))
        for name, expect, *change in bad:
            patch = next((c for c in change if isinstance(c, dict)), {})
            other = next((c for c in change if isinstance(c, list)), data)
            out.append(case(f"{title}: refuses {name}", data=other, expect=expect, accounts=accs(patch)))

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
    fake = {"name": "fake", **plain}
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
        ("an account that is not the holder", "InvalidAccountData", {"again": plain | {"name": "stranger"}}),
    ])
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


if __name__ == "__main__":
    for make in (arithmetic, accounts, amm, lending, vault, escrow, small, guards, declared):
        make()
